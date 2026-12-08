from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.auth import get_current_user
from app.db import engine, get_session
from app.models.erp.sincronizacion import ErpSincronizacion
from app.models.user import User
from app.services.erp_sincronizacion_service import (
    MAX_DIARIO, MAX_UPLOAD, MAX_PENDIENTES, claim, create_sync, execute_sync, store_files, sync_info, validate_configuration,
    replace_failed_sync, reopen_period,
)
from app.services import erp_sync_inbox as inbox

erp_sincronizacion_router = APIRouter(prefix='/erp/sincronizaciones', tags=['erp-sincronizaciones'],
                                     dependencies=[Depends(get_current_user)])


class StartSync(BaseModel):
    periodo: str
    archivos: list[int] = Field(min_length=3, max_length=3)
    cotizacion_dolar: str = ''
    tipo: Literal['COMPLETA', 'PENDIENTES'] = 'COMPLETA'
    cerrar_periodo: bool = False
    actualizar_pendientes: list[int] | None = None


class ReopenPeriod(BaseModel):
    periodo: str
    periodo_vigente: str


class ReopenRange(BaseModel):
    periodo_desde: str
    periodo_hasta: str


@erp_sincronizacion_router.get('/reapertura/alcance')
def reopen_range_scope(periodo_desde: str | None = None, session: Session = Depends(get_session)):
    from app.services.erp_reapertura_rango_service import alcance_reapertura
    try:
        return alcance_reapertura(session, periodo_desde)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@erp_sincronizacion_router.post('/reapertura')
def reopen_range(payload: ReopenRange, session: Session = Depends(get_session)):
    from app.services.erp_reapertura_rango_service import reabrir_rango
    try:
        return reabrir_rango(session, payload.periodo_desde, payload.periodo_hasta)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@erp_sincronizacion_router.post('/reabrir-periodo')
def reopen_sync_period(payload: ReopenPeriod, session: Session = Depends(get_session)):
    try:
        return reopen_period(session, payload.periodo, payload.periodo_vigente)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@erp_sincronizacion_router.get('/archivos')
def available_files():
    return [inbox.available(company) for company in inbox.EMPRESAS]


@erp_sincronizacion_router.post('/archivos')
async def upload_files(empresa_id: int = Form(...), actualizar_pendientes: bool = Form(False),
    diario_comprimido: bool = Form(False),
    diario: UploadFile | None = File(None), pendientes: UploadFile | None = File(None),
    session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    daily = await diario.read((MAX_UPLOAD if diario_comprimido else MAX_DIARIO) + 1) if diario else None
    pending = await pendientes.read(MAX_PENDIENTES + 1) if pendientes else None
    try:
        if diario_comprimido:
            import zlib
            if daily is None:
                raise ValueError('Falta el Diario comprimido')
            if len(daily) > MAX_UPLOAD:
                raise ValueError('El archivo comprimido supera el máximo de 24 MB')
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            try:
                daily = decoder.decompress(daily, MAX_DIARIO + 1)
            except zlib.error as exc:
                raise ValueError('No se pudo recibir el Diario comprimido') from exc
            if len(daily) > MAX_DIARIO or not decoder.eof or decoder.unused_data:
                raise ValueError('Diario comprimido incompleto o superior a 80 MB')
        return store_files(session, user.id, empresa_id, diario.filename if diario else None, daily,
            actualizar_pendientes or pendientes is not None, pendientes.filename if pendientes else None, pending)
    except (ValueError, UnicodeError) as exc:
        session.rollback()
        raise HTTPException(400, str(exc)) from exc


@erp_sincronizacion_router.get('/ultima')
def latest_sync(session: Session = Depends(get_session), anterior_a: int | None = None):
    query = select(ErpSincronizacion)
    if anterior_a is not None:
        query = query.where(ErpSincronizacion.id < anterior_a,
                            ErpSincronizacion.estado.in_(['COMPLETA', 'ERROR']))
    run = session.exec(query.order_by(ErpSincronizacion.id.desc()).limit(1)).first()
    if run is None:
        return None
    result = sync_info(run)
    if anterior_a is None and run.estado in ('PENDIENTE', 'EJECUTANDO'):
        previous = session.exec(select(ErpSincronizacion).where(
            ErpSincronizacion.id < run.id, ErpSincronizacion.estado.in_(['COMPLETA', 'ERROR']),
        ).order_by(ErpSincronizacion.id.desc()).limit(1)).first()
        result['anterior'] = sync_info(previous) if previous else None
    return result


@erp_sincronizacion_router.post('/alcance')
def get_scope(payload: StartSync, session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    try:
        start, end, _ = validate_configuration(session, payload.periodo, payload.archivos,
            payload.cotizacion_dolar, payload.cerrar_periodo, user.id, payload.actualizar_pendientes, payload.tipo)
        return {'periodo_desde': f'{start:%Y-%m}', 'periodo_hasta': f'{end:%Y-%m}',
                'incluye_siguiente_si_movimientos': payload.tipo == 'COMPLETA'}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_sincronizacion_router.get('/historial')
def sync_history(limit: int = Query(default=50, ge=1, le=100), session: Session = Depends(get_session)):
    runs = session.exec(select(ErpSincronizacion).where(ErpSincronizacion.deleted_at.is_(None))
                        .order_by(ErpSincronizacion.id.desc()).limit(limit)).all()
    return [{key: value for key, value in sync_info(run).items()
             if key in ('id', 'estado', 'created_at', 'periodo_desde', 'periodo_hasta')}
            for run in runs]


@erp_sincronizacion_router.get('/{run_id}')
def get_sync(run_id: int, session: Session = Depends(get_session)):
    run = session.get(ErpSincronizacion, run_id)
    if not run:
        raise HTTPException(404, 'Sincronización inexistente')
    return sync_info(run)


@erp_sincronizacion_router.post('', status_code=202)
def start_sync(payload: StartSync, tasks: BackgroundTasks, session: Session = Depends(get_session),
               user: User = Depends(get_current_user)):
    try:
        result = create_sync(session, start=payload.periodo, file_ids=payload.archivos,
            dollar_rate=payload.cotizacion_dolar, close_period=payload.cerrar_periodo, user_id=user.id,
            pending_companies=payload.actualizar_pendientes, tipo=payload.tipo)
        token = claim(session, result['id'])
        tasks.add_task(execute_sync, engine, result['id'], token)
        return sync_info(session.get(ErpSincronizacion, result['id']))
    except ValueError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc


@erp_sincronizacion_router.post('/{run_id}/reanudar', status_code=202)
def retry_sync(run_id: int, tasks: BackgroundTasks, session: Session = Depends(get_session)):
    if session.get(ErpSincronizacion, run_id) is None:
        raise HTTPException(404, 'Sincronización inexistente')
    try:
        token = claim(session, run_id)
        if token:
            tasks.add_task(execute_sync, engine, run_id, token)
        return sync_info(session.get(ErpSincronizacion, run_id))
    except ValueError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc


@erp_sincronizacion_router.post('/{run_id}/reemplazar', status_code=202)
def replace_sync(run_id: int, payload: StartSync, tasks: BackgroundTasks,
                 session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    if session.get(ErpSincronizacion, run_id) is None:
        raise HTTPException(404, 'Sincronización inexistente')
    try:
        result = replace_failed_sync(session, run_id, start=payload.periodo, file_ids=payload.archivos,
            dollar_rate=payload.cotizacion_dolar, close_period=payload.cerrar_periodo, user_id=user.id,
            pending_companies=payload.actualizar_pendientes, tipo=payload.tipo)
        token = claim(session, result['id'])
        tasks.add_task(execute_sync, engine, result['id'], token)
        return sync_info(session.get(ErpSincronizacion, result['id']))
    except ValueError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc

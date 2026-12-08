"""Coordinación durable: CSV -> libros locales -> ICC/presupuesto/pendientes/Cash."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import threading
import uuid
import hashlib
from time import perf_counter
from tempfile import TemporaryDirectory

from app.services import erp_sync_inbox as inbox

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.base import current_utc_time, normalize_datetime
from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cash_periodo import ErpCashPeriodo, validate_dollar_rate
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.sincronizacion import ErpSyncArchivo, ErpSincronizacion
from app.services import erp_actualizacion_service as actualizacion
from app.services.erp_actualizacion_csv import leer_csv, meses, movimiento, periodo, siguiente
from app.services.erp_cash_pendientes_import_service import parse_cash_pendientes_csv, import_cash_pendientes_csv
from app.services.erp_sync_guard import protect_sync, sync_mutex, sync_worker
from app.services.erp_sync_local_consumers import EMPRESAS, classify_books, update_budget


FILE_ROOT = Path(__file__).resolve().parents[2] / 'data' / 'erp' / 'sincronizacion'
MAX_DIARIO = 80 * 1024 * 1024
MAX_UPLOAD = 24 * 1024 * 1024
MAX_PENDIENTES = 5 * 1024 * 1024
LEASE_SECONDS = 180


def utcnow():
    return datetime.now(timezone.utc)


def record_validation(run, stage, state, message, detail=None):
    entry = {'fecha': current_utc_time().isoformat(), 'etapa': stage,
             'estado': state, 'mensaje': message}
    if detail is not None:
        entry['detalle'] = detail
    run.resultado = {**run.resultado,
        'validaciones': [*run.resultado.get('validaciones', []), entry]}


def store_files(session, user_id, company, daily_name=None, daily=None, update_pending=False, pending_name=None, pending=None):
    if company not in EMPRESAS:
        raise ValueError('Solo se admiten las empresas 1, 2 y 5')
    if not session.exec(select(ErpEmpresa.id).where(ErpEmpresa.empresa_id == company,
            ErpEmpresa.deleted_at.is_(None))).first():
        raise ValueError('La empresa no existe')
    if daily is None and not update_pending:
        raise ValueError('Seleccionar un archivo para subir')
    if daily is not None and (not daily_name or not daily_name.lower().endswith('.csv') or not daily or len(daily) > MAX_DIARIO):
        raise ValueError('Seleccionar Diario operativo CSV, máximo 80 MB')
    if update_pending:
        if not pending_name or not pending_name.lower().endswith('.csv') or not pending or len(pending) > MAX_PENDIENTES:
            raise ValueError('Seleccionar pendientes CSV, máximo 5 MB')
        parse_cash_pendientes_csv(pending)
    sync_mutex(session)
    if session.exec(select(ErpSincronizacion.id).where(
            ErpSincronizacion.estado.in_(['PENDIENTE', 'EJECUTANDO']))).first():
        raise ValueError('Hay una sincronización en curso; no se pueden reemplazar sus archivos')
    try:
        # Verificar ambos formatos antes de reemplazar objetos del inbox.
        encoding = inbox.validate_daily_header(daily) if daily is not None else None
        if update_pending:
            inbox.upload(company, 'pendientes', pending)
        if daily is not None:
            inbox.upload(company, 'diario_operativo', daily, encoding=encoding)
        session.commit()
    except Exception:
        session.rollback()
        raise
    result = inbox.available(company)
    result['actualizar_pendientes'] = update_pending
    return result


def materialize(row):
    """Compatibilidad para reanudar ejecuciones anteriores al inbox GCS."""
    folder = FILE_ROOT / str(row.id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / row.nombre_diario
    digest = hashlib.sha256(row.diario).digest()
    if path.is_file() and hashlib.sha256(path.read_bytes()).digest() == digest:
        return path
    temporary = folder / f'{uuid.uuid4().hex}.tmp'
    try:
        temporary.write_bytes(row.diario)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def reopen_period(session, selected_period, current_period):
    """Nivel superior: exclusión y alcance antes de reiniciar un único período."""
    from app.services.cash_projection_configuration import lock_projection_configuration
    from app.services.erp_cash_sync_period_service import _target_period
    from app.services.erp_periodo_reapertura_service import reabrir_periodo, accounting_budget_actuals
    from app.models.erp.cash_diario import ErpCashDiario
    from app.models.erp.cash_saldo import ErpCashSaldo
    from app.models.erp.libro_diario import ErpLibroDiario
    from app.models.erp.libro_mayor import ErpLibroMayor
    from app.models.erp.presupuesto import ErpPresupuesto
    from sqlalchemy import or_
    selected, current = periodo(selected_period), periodo(current_period)
    try:
        protect_sync(session, lock=True)
        lock_projection_configuration(session)
        _target_period(session, current)
        if selected > current:
            raise ValueError('Seleccionar el período vigente o uno anterior')
        if session.exec(select(ErpActualizacion.id).where(ErpActualizacion.estado == 'EJECUTANDO')).first():
            raise ValueError('Hay una Actualización ERP en curso')
        def reject_later():
            raise ValueError('Hay datos reales o períodos procesados posteriores; reabrir primero el último período procesado')
        for model in (ErpCashDiario, ErpCashSaldo, ErpLibroDiario, ErpLibroMayor):
            if session.exec(select(model.id).where(model.deleted_at.is_(None),
                    or_(model.periodo_anio > selected.year,
                        (model.periodo_anio == selected.year) & (model.periodo_mes > selected.month))).limit(1)).first():
                reject_later()
        if session.exec(select(ErpPresupuesto.id).where(ErpPresupuesto.fecha >= siguiente(selected),
                ErpPresupuesto.deleted_at.is_(None), accounting_budget_actuals()).limit(1)).first():
            reject_later()
        if session.exec(select(ErpActualizacionPeriodo.id).where(
                ErpActualizacionPeriodo.fecha_periodo > selected,
                ErpActualizacionPeriodo.deleted_at.is_(None),
                ErpActualizacionPeriodo.mayor_vigente == True).limit(1)).first():
            reject_later()
        if session.exec(select(ErpCashPeriodo.id).where(ErpCashPeriodo.fecha_periodo > selected,
                ErpCashPeriodo.deleted_at.is_(None), or_(ErpCashPeriodo.estado != 'ABIERTO',
                    ErpCashPeriodo.diario_cash_importado == True, ErpCashPeriodo.mayor_cash_importado == True,
                    ErpCashPeriodo.movimientos_count > 0, ErpCashPeriodo.saldos_count > 0,
                    ErpCashPeriodo.ultima_sincronizacion.is_not(None))).limit(1)).first():
            reject_later()
        result = reabrir_periodo(session, selected, auto_commit=False)
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise


def pending_scope(session, start):
    """Cash conserva el alcance de reales ya confirmado, sin leer los CSV de Diario."""
    from app.models.erp.libro_diario import ErpLibroDiario
    from app.models.erp.libro_mayor import ErpLibroMayor
    end = start
    for month in (start, siguiente(start)):
        p = session.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == month,
            ErpCashPeriodo.deleted_at.is_(None))).first()
        if month != start and (p is None or p.estado != 'ABIERTO'):
            break
        markers = [actualizacion._marker(session, company, month) for company in EMPRESAS]
        has_books = any(markers)
        if month != start and not has_books:
            for model in (ErpLibroDiario, ErpLibroMayor):
                has_books = has_books or session.exec(select(model.id).where(
                    model.empresa_id.in_(EMPRESAS), model.periodo_anio == month.year,
                    model.periodo_mes == month.month, model.deleted_at.is_(None))).first() is not None
            if not has_books and not (p.diario_cash_importado or p.mayor_cash_importado):
                break
        if not p or not p.diario_cash_importado or not p.mayor_cash_importado or any(
                marker is None or not marker.mayor_vigente for marker in markers):
            raise ValueError(f'Primero completar la sincronización de libros locales de {month:%Y-%m}')
        end = month
    return end


def resolve_dollar_rate(session, start, value):
    if value is None or str(value).strip() == '':
        value = session.exec(select(ErpCashPeriodo.cotizacion_dolar).where(
            ErpCashPeriodo.fecha_periodo <= start, ErpCashPeriodo.deleted_at.is_(None),
            ErpCashPeriodo.cotizacion_dolar > 0).order_by(ErpCashPeriodo.fecha_periodo.desc())).first()
    if value is None:
        raise ValueError('La cotización USD es obligatoria')
    return validate_dollar_rate(value)


def validate_configuration(session, start, file_ids, dollar_rate, close_period, user_id,
                           pending_companies=(), tipo='COMPLETA'):
    """Preflight breve: no descarga ni recorre CSV, ni valida consumidores."""
    from app.services.erp_cash_sync_period_service import _target_period
    from app.models.erp.libro_mayor import ErpLibroMayor
    start = periodo(start)
    _target_period(session, start)
    if tipo not in ('COMPLETA', 'PENDIENTES'):
        raise ValueError('Tipo de actualización inválido')
    if tipo == 'PENDIENTES' and close_period:
        raise ValueError('Actualizar solo pendientes no permite cerrar el período')
    if close_period:
        from zoneinfo import ZoneInfo
        if start >= utcnow().astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).date().replace(day=1):
            raise ValueError('El período actual todavía no puede cerrarse')
    if sorted(file_ids) != list(EMPRESAS):
        raise ValueError('Informar exactamente las empresas 1, 2 y 5')
    if pending_companies is not None and not set(pending_companies).issubset(EMPRESAS):
        raise ValueError('Empresa de pendientes inválida')
    files = [inbox.available(company) for company in EMPRESAS]
    if pending_companies is None:
        pending_companies = [file['empresa_id'] for file in files if file['pendientes']]
    if tipo == 'PENDIENTES' and not pending_companies:
        raise ValueError('Seleccionar al menos una empresa para procesar pendientes')
    end = pending_scope(session, start) if tipo == 'PENDIENTES' else start
    previous = siguiente(start, -1)
    for file in files:
        company = file['empresa_id']
        file['actualizar_pendientes'] = company in pending_companies
        if tipo == 'PENDIENTES':
            file['diario'] = file['nombre_diario'] = None
        if (tipo == 'COMPLETA' and not file['diario']) or (file['actualizar_pendientes'] and not file['pendientes']):
            raise ValueError(f'Faltan archivos requeridos de empresa {company} en GCP')
        if tipo == 'PENDIENTES':
            continue
        marker = actualizacion._marker(session, company, previous)
        base = session.exec(select(ErpLibroMayor.id).where(ErpLibroMayor.empresa_id == company,
            ErpLibroMayor.periodo_anio == previous.year, ErpLibroMayor.periodo_mes == previous.month,
            ErpLibroMayor.nivel == 'subcuenta', ErpLibroMayor.deleted_at.is_(None))).first()
        if (marker and not marker.mayor_vigente) or (base is None and not (marker and marker.mayor_vigente)):
            raise ValueError(f'Falta apertura local vigente de empresa {company}, {previous:%Y-%m}')
    resolve_dollar_rate(session, start, dollar_rate)
    return start, end, files


def create_sync(session, *, start, file_ids, dollar_rate, close_period, user_id, pending_companies=(), tipo='COMPLETA'):
    # Comparte el bloqueo de configuración/cierre durante validación y reserva.
    from app.services.cash_projection_configuration import lock_projection_configuration
    protect_sync(session, lock=True)
    lock_projection_configuration(session)
    if session.exec(select(ErpActualizacion.id).where(ErpActualizacion.estado == 'EJECUTANDO')).first():
        raise ValueError('Hay una Actualización ERP en curso')
    start, end, files = validate_configuration(session, start, file_ids, dollar_rate, close_period, user_id, pending_companies, tipo)
    dollar_rate = resolve_dollar_rate(session, start, dollar_rate)
    run = ErpSincronizacion(usuario_id=user_id, periodo_desde=start, periodo_hasta=end,
        configuracion={'fuente': 'GCS', 'tipo': tipo, 'archivos': list(EMPRESAS),
                       'entregas': {str(f['empresa_id']): f for f in files}, 'cotizacion_dolar': str(dollar_rate),
                       'cerrar_periodo': close_period}, resultado={'pasos': {}, 'hijas': {}})
    record_validation(run, 'validar', 'CORRECTO', 'Configuración, archivos y aperturas locales validados')
    session.add(run)
    try:
        session.flush()
        for month in meses(start, end) if tipo == 'COMPLETA' else ():
            p = session.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == month,
                ErpCashPeriodo.deleted_at.is_(None))).one()
            if p.estado == 'CERRADO':
                raise ValueError(f'El período {month:%Y-%m} está cerrado')
            p.diario_cash_importado = p.mayor_cash_importado = False
            session.add(p)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ValueError('Ya hay una sincronización pendiente o en curso') from exc
    session.refresh(run)
    return sync_info(run)


def sync_info(run):
    expired = run.estado == 'EJECUTANDO' and run.lease_hasta and normalize_datetime(run.lease_hasta) < utcnow()
    return {'id': run.id, 'estado': run.estado, 'etapa': run.etapa, 'fuente': run.configuracion.get('fuente'),
        'tipo': run.configuracion.get('tipo', 'COMPLETA'),
        'created_at': normalize_datetime(run.created_at).isoformat(),
        'servidor_ahora': current_utc_time().isoformat(),
        'periodo_desde': run.periodo_desde.isoformat()[:7], 'periodo_hasta': run.periodo_hasta.isoformat()[:7],
        'resultado': run.resultado, 'error': run.error, 'reintentable': bool(expired or run.estado in ('ERROR', 'PENDIENTE'))}


def claim(session, run_id):
    sync_mutex(session)
    run = session.exec(select(ErpSincronizacion).where(ErpSincronizacion.id == run_id).with_for_update()).one()
    if run.estado == 'COMPLETA':
        return None
    if run.estado == 'EJECUTANDO' and run.lease_hasta and normalize_datetime(run.lease_hasta) >= utcnow():
        raise ValueError('La sincronización todavía está en ejecución')
    if run.configuracion.get('fuente') == 'GCS':
        inbox.verify_delivery(run.configuracion['entregas'])
    run.estado, run.error = 'EJECUTANDO', None
    run.worker_token = uuid.uuid4().hex
    run.lease_hasta = utcnow() + timedelta(seconds=LEASE_SECONDS)
    session.add(run)
    session.commit()
    return run.worker_token


def replace_failed_sync(session, run_id, *, start, file_ids, dollar_rate, close_period, user_id, pending_companies=(), tipo='COMPLETA'):
    """Entrega corregida: reservar nueva ejecución y reemplazar el error en una transacción."""
    sync_mutex(session)
    previous = session.exec(select(ErpSincronizacion).where(ErpSincronizacion.id == run_id)
                            .with_for_update()).one()
    if previous.estado != 'ERROR' or periodo(start) != previous.periodo_desde:
        raise ValueError('Solo se puede reemplazar una ejecución en ERROR del mismo período operativo')
    if previous.configuracion.get('tipo', 'COMPLETA') != tipo:
        raise ValueError('Resolver primero la ejecución fallida con el mismo tipo de actualización')
    previous.estado = 'REEMPLAZADA'
    session.add(previous)
    for child_id in previous.resultado.get('hijas', {}).values():
        child = session.get(ErpActualizacion, child_id)
        if child and child.estado == 'EJECUTANDO':
            child.estado = 'ERROR'
            session.add(child)
    session.flush()
    # create_sync valida la nueva entrega antes de confirmar también el reemplazo.
    return create_sync(session, start=start, file_ids=file_ids, dollar_rate=dollar_rate,
                       close_period=close_period, user_id=user_id, pending_companies=pending_companies, tipo=tipo)


def _owned(session, run_id, token):
    sync_mutex(session)
    run = session.exec(select(ErpSincronizacion).where(ErpSincronizacion.id == run_id)
                       .with_for_update().execution_options(populate_existing=True)).one()
    if run.worker_token != token or run.estado != 'EJECUTANDO':
        raise ValueError('La ejecución fue recuperada por otro trabajador')
    run.lease_hasta = utcnow() + timedelta(seconds=LEASE_SECONDS)
    run.updated_at = current_utc_time()
    session.add(run)
    return run


def execute_sync(engine, run_id, token):
    from fastapi.encoders import jsonable_encoder
    context = sync_worker.set((run_id, token))
    stop = threading.Event()
    work = TemporaryDirectory(prefix='erp-sync-')
    parsed = {}
    active_stage = None
    stage_started = None
    cash_validation = None

    def begin_stage(run, key):
        nonlocal active_stage, stage_started
        active_stage, stage_started = key, perf_counter()
        timings = dict(run.resultado.get('tiempos', {}))
        attempts = list(timings.get(key, []))
        if attempts and attempts[-1]['estado'] == 'EJECUTANDO':
            attempts[-1] = {**attempts[-1], 'estado': 'INTERRUMPIDA'}
        timings[key] = [*attempts, {
            'inicio': current_utc_time().isoformat(), 'estado': 'EJECUTANDO',
        }]
        run.resultado = {**run.resultado, 'tiempos': timings}
        run.etapa = key

    def finish_stage(run, state):
        if active_stage is None:
            return
        timings = dict(run.resultado.get('tiempos', {}))
        if not timings.get(active_stage):
            return  # El fallo pudo ocurrir antes de confirmar el inicio de la etapa.
        attempts = list(timings[active_stage])
        attempts[-1] = {**attempts[-1], 'fin': current_utc_time().isoformat(),
                        'duracion_segundos': round(perf_counter() - stage_started, 6),
                        'estado': state}
        timings[active_stage] = attempts
        run.resultado = {**run.resultado, 'tiempos': timings}
    def heartbeat():
        while not stop.wait(20):
            try:
                with Session(engine) as session:
                    _owned(session, run_id, token)
                    session.commit()
            except Exception:
                return
    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        with Session(engine) as session:
            run = _owned(session, run_id, token)
            start, end, config = run.periodo_desde, run.periodo_hasta, dict(run.configuracion)
            session.commit()
        def step(key, operation):
            nonlocal active_stage
            with Session(engine) as session:
                run = _owned(session, run_id, token)
                if key in run.resultado['pasos']:
                    session.commit()
                    return
                begin_stage(run, key)
                session.add(run)
                session.commit()
            result = operation()
            with Session(engine) as session:
                run = _owned(session, run_id, token)
                run.resultado = {**run.resultado, 'pasos': {**run.resultado['pasos'], key: jsonable_encoder(result)}}
                finish_stage(run, 'COMPLETA')
                record_validation(run, key, 'CORRECTO', 'Etapa completada sin errores')
                session.add(run)
                session.commit()
            active_stage = None
        def local(operation):
            with Session(engine) as session:
                protect_sync(session, lock=True)
                return operation(session)
        def receive_movements():
            nonlocal end
            with Session(engine) as session:
                opened = session.exec(select(ErpCashPeriodo).where(
                    ErpCashPeriodo.fecha_periodo == siguiente(start),
                    ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.estado == 'ABIERTO')).first()
            candidate = siguiente(start) if opened else start
            for company in EMPRESAS:
                entry = config['entregas'][str(company)]
                csv = inbox.read_daily(company, entry['diario'], start, candidate, work.name)
                for month in meses(start, candidate):
                    for line, row in csv.rows[month]:
                        movimiento(row, line, company, csv.path.name, current_utc_time())
                parsed[company] = csv
            end = candidate if candidate != start and any(c.rows[candidate] for c in parsed.values()) else start
            with Session(engine) as session:
                run = _owned(session, run_id, token)
                run.periodo_hasta = end
                for month in meses(start, end):
                    p = session.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == month,
                        ErpCashPeriodo.deleted_at.is_(None))).one()
                    if p.estado == 'CERRADO':
                        raise ValueError('El período cambió durante la lectura')
                    p.diario_cash_importado = p.mayor_cash_importado = False
                    session.add(p)
                session.add(run)
                session.commit()
            return {'periodo_desde': f'{start:%Y-%m}', 'periodo_hasta': f'{end:%Y-%m}',
                    'movimientos': {str(c): sum(len(csv.rows[m]) for m in meses(start, end))
                                    for c, csv in parsed.items()}}
        if config.get('tipo', 'COMPLETA') == 'COMPLETA':
            if config.get('fuente') == 'GCS':
                step('lectura', receive_movements)
            from app.services.erp_cash_sync_period_service import begin_cash_sync
            step('preparar', lambda: local(lambda s: begin_cash_sync(s, f'{start:%Y-%m}',
                cotizacion_dolar=config['cotizacion_dolar'])))
            for file_id in config['archivos']:
                if config.get('fuente') == 'GCS':
                    company = file_id
                else:
                    with Session(engine) as session:
                        company = session.exec(select(ErpSyncArchivo.empresa_id).where(ErpSyncArchivo.id == file_id)).one()
                def books(company=company, file_id=file_id):
                    if config.get('fuente') == 'GCS':
                        csv = parsed.get(company)
                        if csv is None:
                            csv = inbox.read_daily(company, config['entregas'][str(company)]['diario'], start, end, work.name)
                    else:
                        with Session(engine) as session:
                            file = session.get(ErpSyncArchivo, file_id)
                            path = materialize(file)
                            csv = leer_csv(path, start, end, archive_dir=path.parent)
                    with Session(engine) as session:
                        run = _owned(session, run_id, token)
                        child_id = run.resultado['hijas'].get(str(company))
                        session.commit()
                    if not child_id:
                        def attach(session, child):
                            run = _owned(session, run_id, token)
                            run.resultado = {**run.resultado, 'hijas': {**run.resultado['hijas'], str(company): child.id}}
                            session.add(run)
                        child_id = actualizacion._start(engine, company, start, end, csv, limitado=True, on_start=attach)
                    with Session(engine) as session:
                        protect_sync(session, lock=True)
                        child = session.get(ErpActualizacion, child_id)
                        if child.archivo_sha256 != csv.sha256:
                            raise ValueError('El archivo recibido no coincide con la copia de la ejecución contable')
                        # Reconstituir rutas de trabajo aunque la instancia o su directorio hayan cambiado.
                        child.archivo_conservado, child.archivo_origen = str(csv.archived), str(csv.path)
                        session.add(child)
                        if child.estado == 'COMPLETA':
                            session.commit()
                            return {'ejecucion_id': child_id,
                                    'meses': [{k: v for k, v in m.items() if k != 'lineas'}
                                              for m in child.resultado.get('meses', [])],
                                    'advertencias': child.resultado.get('advertencias', [])}
                        if child.estado == 'EJECUTANDO' and child.resultado['meses']:
                            child.estado = 'ERROR'
                            session.add(child)
                            session.commit()
                        state = child.estado
                        session.commit()
                    result = (actualizacion.reanudar_actualizacion(engine, child_id, csv_recibido=csv) if state == 'ERROR'
                              else actualizacion._execute(engine, company, start, end, csv, run_id=child_id))
                    return {'ejecucion_id': child_id,
                            'meses': [{k: v for k, v in m.items() if k != 'lineas'} for m in result['meses']],
                            'advertencias': result['advertencias']}
                step(f'libros:{company}', books)
            step('clasificar', lambda: local(lambda s: classify_books(s, start, end)))
            def ready(session):
                for month in meses(start, end):
                    for company in EMPRESAS:
                        marker = actualizacion._marker(session, company, month)
                        if marker is None or not marker.mayor_vigente:
                            raise ValueError(f'Mayor pendiente {company}, {month:%Y-%m}')
                    p = session.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == month,
                        ErpCashPeriodo.deleted_at.is_(None))).one()
                    p.diario_cash_importado = p.mayor_cash_importado = True
                    session.add(p)
                session.commit()
                return {'meses': [f'{m:%Y-%m}' for m in meses(start, end)]}
            step('libros-completos', lambda: local(ready))
            from app.services.erp_libro_mayor_index_service import update_libro_mayor_totals_by_icc
            step('icc', lambda: local(lambda s: update_libro_mayor_totals_by_icc(s, empresa_ids=EMPRESAS,
                periodo_destino=utcnow().date().replace(day=1))))
            for month in meses(start, end):
                step(f'presupuesto:{month:%Y-%m}', lambda month=month: local(lambda s: update_budget(s, month)))
        for file_id in config['archivos']:
            def pending(file_id=file_id):
                with Session(engine) as session:
                    protect_sync(session, lock=True)
                    if config.get('fuente') == 'GCS':
                        entry = config['entregas'][str(file_id)]
                        if not entry['actualizar_pendientes']:
                            return {'omitido': True}
                        content = inbox.read_pending(file_id, entry['pendientes'])
                        name, company_id = 'pendientes.csv', file_id
                        user_id = session.get(ErpSincronizacion, run_id).usuario_id
                    else:
                        file = session.get(ErpSyncArchivo, file_id)
                        if not file.actualizar_pendientes:
                            return {'omitido': True}
                        content, name, company_id, user_id = file.pendientes, file.nombre_pendientes, file.empresa_id, file.usuario_id
                    company = session.exec(select(ErpEmpresa).where(ErpEmpresa.empresa_id == company_id)).one()
                    return import_cash_pendientes_csv(session, content=content,
                        file_name=name, erp_empresa_id=company.id,
                        uploaded_by=user_id, mode='replace')
            step(f'pendientes:{file_id}', pending)
        with Session(engine) as session:
            run = _owned(session, run_id, token)
            begin_stage(run, 'cash')
            session.add(run)
            session.commit()
        # Cash, cierre y confirmación final del coordinador en una transacción.
        from app.services.erp_cash_rebuild_service import rebuild_cash
        with Session(engine) as session:
            _owned(session, run_id, token)
            if config.get('tipo') == 'PENDIENTES' and config.get('cotizacion_dolar'):
                p = session.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == start,
                    ErpCashPeriodo.deleted_at.is_(None))).one()
                rate = resolve_dollar_rate(session, start, config['cotizacion_dolar'])
                if p.cotizacion_dolar != rate:
                    p.cotizacion_dolar, p.updated_at = rate, current_utc_time()
                    p.version += 1
                    session.add(p)
            result = rebuild_cash(session, f'{start:%Y-%m}', actuals_to=f'{end:%Y-%m}',
                                  close_period=config['cerrar_periodo'], auto_commit=False)
            cash_validation = jsonable_encoder(result.get('conciliacion', {}))
            if cash_validation.get('detalle'):
                from app.models.erp.cuenta import ErpCuenta
                numbers = {item['cuenta_codigo'] for item in cash_validation['detalle'] if item.get('cuenta_codigo') is not None}
                names = dict(session.exec(select(ErpCuenta.nro_cuenta, ErpCuenta.descripcion)
                             .where(ErpCuenta.nro_cuenta.in_(numbers))).all()) if numbers else {}
                cash_validation['detalle'] = [{**item, **({'cuenta_descripcion': names.get(item['cuenta_codigo'])}
                    if item.get('cuenta_codigo') is not None else {})} for item in cash_validation['detalle']]
            if result.get('conciliacion', {}).get('consistente') is False:
                count = cash_validation.get('diferencias', 0)
                noun = 'diferencia' if count == 1 else 'diferencias'
                raise ValueError(f'La conciliación Cash encontró {count} {noun}. '
                                 'Consultá empresa, período, cuenta e importes en el registro de validaciones.')
            run = _owned(session, run_id, token)
            run.resultado = {**run.resultado, 'pasos': {**run.resultado['pasos'], 'cash': jsonable_encoder(result)}}
            finish_stage(run, 'COMPLETA')
            record_validation(run, 'cash', 'CORRECTO', 'Cash reconstruido y conciliado', cash_validation)
            run.estado, run.etapa = 'COMPLETA', 'completa'
            session.add(run)
            session.commit()
    except Exception as exc:
        with Session(engine) as session:
            run = session.get(ErpSincronizacion, run_id)
            if run.worker_token == token:
                finish_stage(run, 'ERROR')
                run.estado, run.error = 'ERROR', str(exc)
                record_validation(run, active_stage or run.etapa, 'ERROR', str(exc), cash_validation)
                session.add(run)
                session.commit()
    finally:
        stop.set()
        sync_worker.reset(context)
        work.cleanup()

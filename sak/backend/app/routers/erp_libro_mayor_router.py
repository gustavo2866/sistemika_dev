from datetime import date
import json
from typing import Literal

from fastapi import Body, Depends, HTTPException, Query
from sqlmodel import Session

from app.core.generic_crud import GenericCRUD
from app.core.router import create_generic_router
from app.db import get_session
from app.models.erp.cash_diario_sync import get_fondo_mappings_by_cuenta
from app.models.erp.libro_mayor import ErpLibroMayor, get_libro_mayor_saldos
from app.models.erp.libro_mayor_sync import (
    sync_libro_mayor_periodo,
    sync_libro_mayor_rango,
)
from app.services.erp_libro_mayor_index_service import (
    update_libro_mayor_totals_by_icc,
)
from app.services.erp_libro_mayor_panel_service import get_libro_mayor_reales_panel


erp_libro_mayor_crud = GenericCRUD(ErpLibroMayor)

erp_libro_mayor_router = create_generic_router(
    model=ErpLibroMayor,
    crud=erp_libro_mayor_crud,
    prefix="/erp/libro-mayor",
    tags=["erp-libro-mayor"],
)


@erp_libro_mayor_router.get('/salud-negocio')
def get_salud_negocio(periodo: str | None = None, empresas: list[int] | None = Query(default=None),
                      session: Session = Depends(get_session)):
    from app.services.erp_business_health_service import get_business_health
    try:
        return get_business_health(session, period=periodo, company_ids=empresas)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/salud-negocio/detalle')
def get_salud_negocio_detalle(periodo: str, concepto: str, empresas: list[int] | None = Query(default=None),
                              session: Session = Depends(get_session)):
    from app.services.erp_business_health_service import get_business_health_detail
    try:
        return get_business_health_detail(session, period=periodo, base_key=concepto, company_ids=empresas)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/panel-contable')
def get_contable_panel(periodo: str | None = None, empresas: list[int] | None = Query(default=None),
                       session: Session = Depends(get_session)):
    from app.services.erp_libro_mayor_contable_service import get_panel
    try:
        return get_panel(session, period=periodo, company_ids=empresas)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/panel-contable/detail')
def get_contable_detail(periodo: str, columna: Literal['debe', 'haber', 'neto'],
                        cuentas: list[int] = Query(..., min_length=1), empresas: list[int] | None = Query(default=None),
                        dimensiones: str | None = None,
                        modo: Literal['movimientos', 'saldo'] = 'movimientos',
                        interanual: bool = False,
                        session: Session = Depends(get_session)):
    from app.services.erp_libro_mayor_contable_service import get_detail
    try:
        return get_detail(session, period=periodo, accounts=cuentas, side=columna, company_ids=empresas,
                          dimensions=json.loads(dimensiones) if dimensiones is not None else None,
                          include_opening=modo == 'saldo', interanual=interanual)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/panel-patrimonial')
def get_patrimonial(periodo: str | None = None, empresas: list[int] | None = Query(default=None), interanual: bool = False,
                    session: Session = Depends(get_session)):
    from app.services.erp_libro_mayor_contable_service import get_patrimonial_panel
    try:
        return get_patrimonial_panel(session, period=periodo, company_ids=empresas, interanual=interanual)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/panel-resultados')
def get_resultados(periodo: str | None = None, empresas: list[int] | None = Query(default=None), acumulado: bool = False,
                   interanual: bool = False,
                    session: Session = Depends(get_session)):
    from app.services.erp_libro_mayor_contable_service import get_resultados_panel
    try:
        return get_resultados_panel(session, period=periodo, company_ids=empresas, acumulado=acumulado, interanual=interanual)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.get('/panel-resultados/detail')
def get_resultados_movements(periodo: str, cuentas: list[int] = Query(..., min_length=1),
        empresas: list[int] | None = Query(default=None), dimensiones: str | None = None,
        centro_costo: str | None = None,
        modo: Literal['mes', 'variacion'] = 'mes', acumulado: bool = False, interanual: bool = False, session: Session = Depends(get_session)):
    from app.services.erp_libro_mayor_contable_service import get_resultados_detail
    try:
        return get_resultados_detail(session, period=periodo, accounts=cuentas, company_ids=empresas,
            dimensions=json.loads(dimensiones) if dimensiones is not None else None,
            compare_previous=modo == 'variacion', acumulado=acumulado, interanual=interanual,
            cost_center=centro_costo)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@erp_libro_mayor_router.post("/sync")
def sync_erp_libro_mayor(
    payload: dict = Body(...),
    session: Session = Depends(get_session),
):
    raise HTTPException(410, "La copia externa fue reemplazada por /erp/sincronizaciones")


@erp_libro_mayor_router.post("/sync-range")
def sync_erp_libro_mayor_range(
    payload: dict = Body(...),
    session: Session = Depends(get_session),
):
    raise HTTPException(410, "La copia externa fue reemplazada por /erp/sincronizaciones")


@erp_libro_mayor_router.post("/update-icc")
def update_erp_libro_mayor_by_icc(
    periodo_destino: date | None = Query(
        default=None,
        description=(
            "Mes destino; por defecto se utiliza el mes actual. "
            "Si no tiene ICC, se usa el último período anterior disponible"
        ),
    ),
    session: Session = Depends(get_session),
):
    try:
        return update_libro_mayor_totals_by_icc(
            session,
            periodo_destino=periodo_destino,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@erp_libro_mayor_router.get("/panel")
def get_erp_libro_mayor_panel(
    anio_desde: int = Query(default=2024, ge=2024),
    anio_hasta: int | None = Query(default=None),
    estado: str | None = Query(default="02-ejecucion"),
    proyecto_id: int | None = Query(default=None),
    incluir_meses: bool = Query(
        default=False,
        description="Incluir movimientos mensuales reales y ajustados, sin repetir el saldo inicial",
    ),
    incluir_trabajos_terceros: bool = Query(
        default=True, description="Incluye las cuentas del concepto mo_terceros",
    ),
    session: Session = Depends(get_session),
):
    try:
        return get_libro_mayor_reales_panel(
            session,
            anio_desde=anio_desde,
            anio_hasta=anio_hasta,
            estado=estado,
            proyecto_id=proyecto_id,
            incluir_meses=incluir_meses,
            incluir_trabajos_terceros=incluir_trabajos_terceros,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@erp_libro_mayor_router.get("/saldos")
def get_erp_libro_mayor_saldos(
    periodo: str = Query(..., description="Periodo en formato YYYY-MM o YYYYMM"),
    session: Session = Depends(get_session),
):
    try:
        fondo_account_codes = set(get_fondo_mappings_by_cuenta(session))
        return get_libro_mayor_saldos(periodo, fondo_account_codes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

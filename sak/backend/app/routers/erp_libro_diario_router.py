from typing import Iterator

from fastapi import Body, Depends, HTTPException, Query, Response
from sqlmodel import Session

from app.core.generic_crud import GenericCRUD
from app.core.router import create_generic_router
from app.db import get_session
from app.services.erp_sync_periods_service import get_available_sync_periods
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_diario_sync import parse_periodo, run_sync

erp_libro_diario_crud = GenericCRUD(ErpLibroDiario)
erp_libro_diario_router = create_generic_router(
    model=ErpLibroDiario,
    crud=erp_libro_diario_crud,
    prefix="/erp/libro-diario",
    tags=["erp-libro-diario"],
)


@erp_libro_diario_router.get("/periodos-disponibles")
def get_erp_sync_periods(periodo_desde: str = Query(...), session: Session = Depends(get_session)):
    try:
        return get_available_sync_periods(session, periodo_desde)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@erp_libro_diario_router.post("/sync", status_code=204)
def sync_erp_libro_diario(payload: dict = Body(...)):
    raise HTTPException(410, "La copia externa fue reemplazada por /erp/sincronizaciones")


def _parse_dry_run(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _iter_periods(periodo_desde: str, periodo_hasta: str) -> Iterator[str]:
    anio_desde, mes_desde = parse_periodo(periodo_desde)
    anio_hasta, mes_hasta = parse_periodo(periodo_hasta)

    start_idx = anio_desde * 12 + (mes_desde - 1)
    end_idx = anio_hasta * 12 + (mes_hasta - 1)
    if end_idx < start_idx:
        raise ValueError("periodo_hasta debe ser mayor o igual a periodo_desde")

    for month_idx in range(start_idx, end_idx + 1):
        anio = month_idx // 12
        mes = (month_idx % 12) + 1
        yield f"{anio:04d}{mes:02d}"


@erp_libro_diario_router.post("/sync-range")
def sync_erp_libro_diario_range(payload: dict = Body(...)):
    raise HTTPException(410, "La copia externa fue reemplazada por /erp/sincronizaciones")

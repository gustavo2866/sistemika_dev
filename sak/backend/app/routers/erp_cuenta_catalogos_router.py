"""Mantenimiento de clasificaciones contables y consulta de fases del ERP."""
from fastapi import APIRouter

from app.core.generic_crud import GenericCRUD
from app.core.router import create_generic_router
from app.models.erp.cuenta_catalogos import (
    ErpAnalisisContable, ErpFaseContable, ErpRubroContable, ErpSubrubroContable,
)

erp_cuenta_catalogos_router = APIRouter()
for model, resource in (
    (ErpRubroContable, "rubros-contables"),
    (ErpSubrubroContable, "subrubros-contables"),
    (ErpFaseContable, "fases-contables"),
    (ErpAnalisisContable, "analisis-contables"),
):
    router = create_generic_router(model=model, crud=GenericCRUD(model),
        prefix=f"/erp/{resource}", tags=["erp-clasificacion-contable"],
        filter_responses=model is ErpFaseContable)
    if model is ErpFaseContable:
        router.routes = [route for route in router.routes if "GET" in (route.methods or set())]
    erp_cuenta_catalogos_router.include_router(router)

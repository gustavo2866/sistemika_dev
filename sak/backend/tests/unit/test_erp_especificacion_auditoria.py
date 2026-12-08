"""Reproducciones de desvios encontrados al contrastar el contrato ERP.

Los xfail estrictos son pendientes abiertos, no verificaciones aprobadas.
Ver doc/03-devs/auditoria_especificacion_erp.md.
"""
from datetime import date

import pytest

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.sincronizacion import ErpSincronizacion
from app.routers.erp_cuenta_router import erp_cuenta_crud
from app.services.erp_sincronizacion_service import claim
from app.services.erp_cuenta_initial_import_service import import_initial_accounts, preview_initial_accounts


@pytest.mark.xfail(strict=True, reason="AUD-02: claim admite una ejecucion REEMPLAZADA")
def test_replaced_sync_cannot_be_resumed(db_session):
    run = ErpSincronizacion(usuario_id=7, periodo_desde=date(2026, 1, 1),
        periodo_hasta=date(2026, 1, 1), estado='REEMPLAZADA',
        configuracion={}, resultado={'pasos': {}, 'hijas': {}})
    db_session.add(run); db_session.commit()
    with pytest.raises(ValueError):
        claim(db_session, run.id)


def test_incomplete_csv_account_cannot_be_marked_complete(db_session):
    account = ErpCuenta(nro_cuenta=999, descripcion='Desde CSV', origen_alta='CSV',
                        estado_clasificacion='PENDIENTE')
    db_session.add(account); db_session.commit()
    with pytest.raises(ValueError):
        erp_cuenta_crud.update(db_session, account.id,
            {'estado_clasificacion': 'COMPLETA', 'version': account.version})


@pytest.mark.xfail(strict=True, reason="AUD-03: la vista previa inicial anuncia PENDIENTE")
def test_initial_preview_agrees_with_applied_classification(db_session):
    rows = [dict(nro_cta=999, extendido='5.01.01.001', nombre='Desde ERP',
        rubro='Resultados', tipo='Resultado', moneda='ARS', activa=True)]
    preview = preview_initial_accounts(db_session, rows)
    import_initial_accounts(db_session, rows, expected_fingerprint=preview['huella'])
    account = db_session.get(ErpCuenta, 1)
    assert preview['reglas']['clasificacion_altas'] == account.estado_clasificacion == 'COMPLETA'

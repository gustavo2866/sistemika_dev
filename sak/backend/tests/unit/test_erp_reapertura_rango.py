from datetime import date

import pytest
from sqlmodel import select

from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.libro_diario import ErpLibroDiario
from app.services import erp_reapertura_rango_service as service
from tests.unit.test_erp_periodo_reapertura import processed, snapshot  # noqa: F401
from tests.unit.test_erp_sincronizacion import configured, receive  # noqa: F401


def test_alcance_y_ejecucion_descendente_dejan_todos_abiertos(processed):
    s = processed
    assert service.alcance_reapertura(s) == {'periodo_desde': '2026-11',
        'periodo_hasta': '2026-12', 'periodos': ['2026-12', '2026-11']}
    scope = service.alcance_reapertura(s, '2026-11')
    assert scope['periodos'] == ['2026-12', '2026-11']
    result = service.reabrir_rango(s, '2026-11', '2026-12')
    assert result['estado'] == 'COMPLETA' and result['pendientes'] == []
    assert [r['periodo'] for r in result['completados']] == scope['periodos']
    assert not s.exec(select(ErpLibroDiario)).all()
    assert all(p.estado == 'ABIERTO' for p in s.exec(select(ErpCashPeriodo)))
    # La apertura contable de octubre se conserva, fuera del rango solicitado.
    assert service.ultimo_procesado(s) == date(2026, 10, 1)


def test_fallo_intermedio_conserva_confirmados_y_permite_continuar(processed, monkeypatch):
    s = processed
    reopen = service.reabrir_periodo
    def fail(session, month, **kwargs):
        if month == '2026-11':
            raise RuntimeError('Fallo controlado')
        return reopen(session, month, **kwargs)
    monkeypatch.setattr(service, 'reabrir_periodo', fail)
    result = service.reabrir_rango(s, '2026-11', '2026-12')
    assert result['estado'] == 'ERROR' and result['error'] == 'Fallo controlado'
    assert result['pendientes'] == ['2026-11']
    assert [r['periodo'] for r in result['completados']] == ['2026-12']
    assert {r.periodo_mes for r in s.exec(select(ErpLibroDiario))} == {11}
    assert service.alcance_reapertura(s, '2026-11')['periodo_hasta'] == '2026-11'
    monkeypatch.setattr(service, 'reabrir_periodo', reopen)
    assert service.reabrir_rango(s, '2026-11', '2026-11')['estado'] == 'COMPLETA'


@pytest.mark.parametrize('start,end', [('2025-12', '2026-12'), ('2027-01', '2026-12'),
                                      ('2026-11', '2026-11'), ('2026-10', '2026-12')])
def test_rango_invalido_o_limite_obsoleto_no_borra_datos(processed, start, end):
    before = snapshot(processed)
    with pytest.raises(ValueError):
        service.reabrir_rango(processed, start, end)
    assert snapshot(processed) == before


def test_sync_pendiente_bloquea_validacion_y_ejecucion(configured):
    from app.services.erp_sincronizacion_service import create_sync
    s = configured
    create_sync(s, start='2026-11', file_ids=receive(s), dollar_rate='1000',
                close_period=False, user_id=7)
    for operation in (lambda: service.alcance_reapertura(s),
                      lambda: service.reabrir_rango(s, '2026-11', '2026-11')):
        with pytest.raises(ValueError, match='Sincronización ERP'):
            operation()
        s.rollback()


def test_datos_posteriores_sin_flags_determinan_hasta(processed):
    s = processed
    s.add(ErpLibroDiario(empresa_id=1, fecha=date(2027, 1, 2), periodo_anio=2027,
                       periodo_mes=1, cuenta_codigo=1, debe=10))
    s.commit()
    assert service.alcance_reapertura(s)['periodo_hasta'] == '2027-01'


def test_http_valida_antes_de_borrar_y_expone_resultado(processed):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.api.auth import get_current_user
    from app.db import get_session
    from app.routers.erp_sincronizacion_router import erp_sincronizacion_router
    app = FastAPI()
    app.include_router(erp_sincronizacion_router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=7)
    app.dependency_overrides[get_session] = lambda: processed
    before = snapshot(processed)
    with TestClient(app) as client:
        scope = client.get('/erp/sincronizaciones/reapertura/alcance', params={'periodo_desde': '2026-11'})
        assert scope.status_code == 200 and scope.json()['periodo_hasta'] == '2026-12'
        assert snapshot(processed) == before
        assert client.post('/erp/sincronizaciones/reapertura', json={
            'periodo_desde': '2025-12', 'periodo_hasta': '2026-12'}).status_code == 409
        assert snapshot(processed) == before
        response = client.post('/erp/sincronizaciones/reapertura', json={
            'periodo_desde': '2026-11', 'periodo_hasta': '2026-12'})
        assert response.status_code == 200 and response.json()['estado'] == 'COMPLETA'
        assert len(response.json()['completados']) == 2

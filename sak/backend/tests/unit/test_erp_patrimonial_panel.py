from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import select

from app.db import get_session
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.routers.erp_libro_mayor_router import erp_libro_mayor_router
from app.services.erp_libro_mayor_contable_service import get_patrimonial_panel, get_detail


@pytest.fixture
def patrimonial(db_session):
    session = db_session
    session.add(ErpCashPeriodo(fecha_periodo=date(2026, 1, 1), estado='EN_CIERRE'))
    for number, kind in [(100, 'Activo'), (200, 'Pasivo'), (300, 'Patrimonio'), (400, 'Resultado')]:
        session.add(ErpCuenta(nro_cuenta=number, descripcion=f'Cuenta {number}', tipo=kind))
    # December-to-January comparison, negative liabilities and zero/new/departed accounts.
    for company, number, before, current in [
        (1, 100, 1_000_000, 1_500_000), (2, 100, 2_000_000, 2_500_000),
        (1, 200, -400_000, -500_000), (1, 300, 0, 250_000),
        (1, 400, -600_000, -750_000), (1, 999, 20, 30),
    ]:
        for year, month, balance in [(2025, 12, before), (2026, 1, current)]:
            session.add(ErpLibroMayor(empresa_id=company, cuenta_codigo=number, nivel='subcuenta',
                periodo_anio=year, periodo_mes=month, saldo_acumulado=balance))
    session.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, nivel='cuenta',
        periodo_anio=2026, periodo_mes=1, saldo_acumulado=999_000_000))
    session.commit()
    return session


def test_interanual_balances_use_same_month_without_summing_openings(patrimonial):
    s = patrimonial
    s.add(ErpCuenta(nro_cuenta=950, descripcion='Activo interanual', tipo='Activo'))
    for year, month, balance in [(2025, 2, 100), (2026, 1, 9999), (2026, 2, 300)]:
        s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=950, nivel='subcuenta',
            periodo_anio=year, periodo_mes=month, saldo_acumulado=balance))
    for year, month, debit in [(2025, 2, 999), (2025, 12, 50), (2026, 2, 150), (2026, 3, 888)]:
        s.add(ErpLibroDiario(empresa_id=1, cuenta_codigo=950, periodo_anio=year,
            periodo_mes=month, fecha=date(year, month, 5), debe=debit))
    s.commit()
    data = get_patrimonial_panel(s, period='2026-02', company_ids=[1], interanual=True)
    node = data['total']['children'][0]
    assert data['periodo_anterior'] == '2025-02'
    assert [p['periodo'] for p in data['periodos']] == ['2025-02', '2026-02']
    assert node['saldo_neto'] == 300 and node['saldo_anterior'] == 100
    assert node['variacion_neta'] == 200 and node['variacion_porcentual'] == 200
    detail = get_detail(s, period='2026-02', accounts=[950], side='neto', company_ids=[1], interanual=True)
    assert detail['total'] == 200 and detail['movement_count'] == 2
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: s
    with TestClient(app) as client:
        params = dict(periodo='2026-02', empresas=[1], interanual=True)
        response = client.get('/erp/libro-mayor/panel-patrimonial', params=params)
        assert response.status_code == 200
        assert response.json()['total']['children'][0]['variacion_neta'] == 200
        response = client.get('/erp/libro-mayor/panel-contable/detail',
            params={**params, 'cuentas': [950], 'columna': 'neto', 'modo': 'movimientos'})
        assert response.status_code == 200
        assert response.json()['total'] == 200


def test_net_balances_previous_calendar_month_signs_and_percentages(patrimonial):
    data = get_patrimonial_panel(patrimonial)
    assert data['periodo'] == '2026-01' and data['periodo_anterior'] == '2025-12'
    assert data['comparacion_disponible'] is True
    nodes = data['total']['children']
    assert [n['label'] for n in nodes] == ['Activo', 'Pasivo', 'Patrimonio']
    active, liability, equity = nodes
    assert active['saldo_neto'] == 4_000_000 and active['saldo_anterior'] == 3_000_000
    assert active['variacion_neta'] == 1_000_000
    assert active['variacion_porcentual'] == pytest.approx(100 / 3)
    assert liability['saldo_neto'] == -500_000 and liability['variacion_neta'] == -100_000
    assert liability['variacion_porcentual'] == -25
    assert equity['variacion_neta'] == 250_000 and equity['variacion_porcentual'] is None
    account = active['children'][0]['children'][0]['children'][0]
    assert account['cuentas'] == [100] and account['saldo_neto'] == 4_000_000
    assert data['cuentas_sin_tipo'] == [999]
    selected = get_patrimonial_panel(patrimonial, company_ids=[1])['total']['children'][0]
    assert selected['saldo_neto'] == 1_500_000 and selected['variacion_porcentual'] == 50


def test_accounts_only_in_one_period_remain_in_comparison(patrimonial):
    s = patrimonial
    for number, year, month, balance in [(101, 2025, 12, 100), (102, 2026, 1, 200)]:
        s.add(ErpCuenta(nro_cuenta=number, descripcion=f'Extra {number}', tipo='Activo'))
        s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=number, nivel='subcuenta',
            periodo_anio=year, periodo_mes=month, saldo_acumulado=balance))
    s.commit()
    nodes = get_patrimonial_panel(s, company_ids=[1])['total']['children'][0]['children'][0]['children'][0]['children']
    accounts = {n['cuentas'][0]: n for n in nodes}
    assert get_patrimonial_panel(s, company_ids=[1])['total']['children'][0]['cuentas'] == [100, 101, 102]
    assert accounts[101]['saldo_neto'] == 0 and accounts[101]['variacion_porcentual'] == -100
    assert accounts[102]['saldo_anterior'] == 0 and accounts[102]['variacion_porcentual'] is None


def test_missing_period_or_company_is_not_zero_and_pending_books_block(patrimonial):
    empty = get_patrimonial_panel(patrimonial, period='2025-12', company_ids=[1])
    assert not empty['comparacion_disponible'] and not empty['hay_mayor_anterior']
    assert empty['total']['children'][0]['saldo_anterior'] is None
    assert empty['total']['children'][0]['variacion_neta'] is None
    partial = get_patrimonial_panel(patrimonial, company_ids=[1, 5])
    assert partial['empresas_sin_mayor_actual'] == [5]
    assert partial['total']['children'][0]['saldo_neto'] is None
    completely_empty = get_patrimonial_panel(patrimonial, period='2024-01')
    assert completely_empty['total']['children'][0]['saldo_neto'] is None
    with pytest.raises(ValueError, match='al menos una empresa'):
        get_patrimonial_panel(patrimonial, company_ids=[])
    s = patrimonial
    run = ErpActualizacion(empresa_id=1, periodo_desde=date(2025, 12, 1),
        periodo_hasta=date(2025, 12, 1), tipo='CSV', estado='ERROR')
    s.add(run); s.flush()
    s.add(ErpActualizacionPeriodo(empresa_id=1, fecha_periodo=date(2025, 12, 1),
        mayor_vigente=False, ejecucion_id=run.id)); s.commit()
    with pytest.raises(ValueError, match='Mayor pendiente'):
        get_patrimonial_panel(s)


def test_http_comparison_contract(patrimonial):
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: patrimonial
    with TestClient(app) as client:
        response = client.get('/erp/libro-mayor/panel-patrimonial', params={'empresas': [1]})
        assert response.status_code == 200, response.text
        assert response.json()['total']['children'][0]['variacion_porcentual'] == 50
        assert client.get('/erp/libro-mayor/panel-patrimonial', params={'periodo': '2026-13'}).status_code == 400


def test_three_months_chronological_and_each_variation_uses_its_previous_month(patrimonial):
    for month, balance in [(10, 600_000), (11, 800_000)]:
        patrimonial.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, nivel='subcuenta',
            periodo_anio=2025, periodo_mes=month, saldo_acumulado=balance))
    patrimonial.commit()
    result = get_patrimonial_panel(patrimonial, company_ids=[1])
    assert [item['periodo'] for item in result['periodos']] == ['2025-11', '2025-12', '2026-01']
    assert [item['actual'] for item in result['periodos']] == [False, False, True]
    assert all(item['comparacion_disponible'] for item in result['periodos'])
    active = result['total']['children'][0]
    assert list(active['periodos']) == ['2025-11', '2025-12', '2026-01']
    assert active['periodos']['2025-11']['saldo_neto'] == 800_000
    assert active['periodos']['2025-11']['variacion_neta'] == 200_000
    assert active['periodos']['2025-11']['variacion_porcentual'] == pytest.approx(100 / 3)
    assert active['periodos']['2025-12']['variacion_porcentual'] == 25
    assert active['periodos']['2026-01']['variacion_porcentual'] == 50
    # Missing the hidden baseline does not suppress a known historical balance.
    row = patrimonial.exec(select(ErpLibroMayor).where(
        ErpLibroMayor.empresa_id == 1, ErpLibroMayor.periodo_mes == 10)).one()
    patrimonial.delete(row); patrimonial.commit()
    result = get_patrimonial_panel(patrimonial, company_ids=[1])
    oldest = result['total']['children'][0]['periodos']['2025-11']
    assert oldest['saldo_neto'] == 800_000 and oldest['variacion_neta'] is None
    assert result['total']['children'][0]['periodos']['2026-01']['variacion_porcentual'] == 50

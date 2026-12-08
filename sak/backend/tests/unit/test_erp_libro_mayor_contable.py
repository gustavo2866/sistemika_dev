from datetime import date
from decimal import Decimal

import pytest
from sqlmodel import select

from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpSubrubroContable
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services.erp_libro_mayor_contable_service import get_panel, get_detail, resolve_period


@pytest.fixture
def ledger(db_session):
    s = db_session
    rubro = ErpRubroContable(nombre='Disponibilidades')
    s.add(rubro); s.flush()
    sub = ErpSubrubroContable(nombre='Bancos', rubro_contable_id=rubro.id)
    s.add(sub); s.flush()
    s.add_all([ErpCashPeriodo(fecha_periodo=date(2026, 1, 1), estado='EN_CIERRE'),
        ErpCashPeriodo(fecha_periodo=date(2026, 2, 1), estado='ABIERTO'),
        ErpCuenta(nro_cuenta=100, descripcion='Banco', cod_cuenta='1.01.01.001', tipo='Activo',
                  rubro_contable_id=rubro.id, subrubro_contable_id=sub.id)])
    for company, initial, debit, credit in [(1, 10, 5, -2), (2, 20, 7, -3)]:
        s.add(ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=1, nivel='subcuenta',
            cuenta_codigo=100, saldo_anterior=initial, total_debe=debit, total_haber=credit,
            saldo_acumulado=initial + debit + credit))
        s.add(ErpLibroDiario(empresa_id=company, fecha=date(2026, 1, 2), periodo_anio=2026,
            periodo_mes=1, cuenta_codigo=100, debe=debit, haber=credit))
    # Sin maestro: conservar su importe. Nivel cuenta: no duplicar los subtotales.
    s.add_all([ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=1, nivel='subcuenta',
        cuenta_codigo=999, total_debe=3, saldo_acumulado=3),
        ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=1, nivel='cuenta',
        cuenta_codigo=100, total_debe=999, saldo_acumulado=999),
        ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=2, nivel='subcuenta',
        cuenta_codigo=100, total_debe=90, saldo_acumulado=90),
        ErpLibroDiario(empresa_id=1, fecha=date(2026, 1, 3), periodo_anio=2026, periodo_mes=1,
        cuenta_codigo=999, debe=3),
        ErpLibroDiario(empresa_id=1, fecha=date(2026, 2, 3), periodo_anio=2026, periodo_mes=2,
        cuenta_codigo=100, debe=90)])
    s.commit()
    return s


def test_hierarchy_uses_only_subaccount_level_and_keeps_unclassified_accounts(ledger):
    result = get_panel(ledger)
    assert result['periodo'] == '2026-01'
    total = result['total']
    assert [total[key] for key in ('saldo_inicial', 'debe', 'haber', 'saldo_final')] == [30, 15, -5, 40]
    assert [n['label'] for n in total['children']] == ['Activo', 'Sin tipo']
    rubro = total['children'][0]['children'][0]
    assert rubro['label'] == 'Disponibilidades'
    sub = rubro['children'][0]
    assert sub['label'] == 'Bancos'
    account = sub['children'][0]
    assert account['level'] == 'cuenta' and account['cuentas'] == [100]
    master = ledger.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 100)).one()
    assert account['cuenta_id'] == master.id
    assert account['debe'] == 12 and account['saldo_final'] == 37
    orphan = total['children'][1]['children'][0]['children'][0]['children'][0]
    assert orphan['cuentas'] == [999] and orphan['debe'] == 3
    assert orphan['cuenta_id'] is None
    detail = get_detail(ledger, period='2026-01', accounts=total['cuentas'], side='debe')
    assert detail['total'] == total['debe'] and detail['movement_count'] == 3


def test_detail_filters_period_account_side_and_preserves_sign_and_duplicate_rows(ledger):
    s = ledger
    for debit in (-1, -1, 0):
        s.add(ErpLibroDiario(empresa_id=1, fecha=date(2026, 1, 4), periodo_anio=2026,
            periodo_mes=1, cuenta_codigo=100, debe=Decimal(debit)))
    s.commit()
    debit = get_detail(s, period='2026-01', accounts=[100], side='debe')
    assert debit['total'] == 10 and debit['movement_count'] == 4
    assert sum(r['importe'] for r in debit['movements']) == 10
    credit = get_detail(s, period='2026-01', accounts=[100], side='haber')
    assert credit['total'] == -5 and credit['movement_count'] == 2
    assert all(r['importe'] == r['haber'] for r in credit['movements'])
    assert get_detail(s, period='2026-02', accounts=[100], side='debe')['total'] == 90


def test_combined_subaccount_level_and_exact_detail_filters(ledger):
    import json
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.db import get_session
    from app.routers.erp_libro_mayor_router import erp_libro_mayor_router

    # Same account, separate combinations; zero and empty numbers are equivalent.
    for company, kind, number, cost, debit in [
        (1, '1', '4391', '20', 11), (1, '1', '4391', '21', 13),
        (2, '2', '4391', '20', 17), (1, None, '0', None, 19),
        (1, ' 1 ', ' 4391 ', ' 20 ', 23),
    ]:
        values = dict(empresa_id=company, periodo_anio=2026, periodo_mes=1, cuenta_codigo=100,
                      tipo_subcuenta=kind, nro_subcuenta=number, centro_costo=cost)
        ledger.add(ErpLibroMayor(**values, nivel='subcuenta', total_debe=debit, saldo_acumulado=debit))
        ledger.add(ErpLibroDiario(**values, fecha=date(2026, 1, 5), debe=debit))
    ledger.commit()
    total = get_panel(ledger)['total']
    account = total['children'][0]['children'][0]['children'][0]['children'][0]
    assert account['cuentas'] == [100] and sorted(total['cuentas']) == [100, 999]
    assert account['debe'] == 95 and len(account['children']) == 4
    assert sum(child['debe'] for child in account['children']) == account['debe']
    for node in account['children']:
        assert node['level'] == 'subcuenta' and node['children'] == []
        detail = get_detail(ledger, period='2026-01', accounts=[100], side='debe',
                            dimensions=node['dimensiones'])
        assert detail['total'] == node['debe']
    scope = dict(tipo_subcuenta='1', nro_subcuenta='4391', centro_costo='20')
    assert get_detail(ledger, period='2026-01', accounts=[100], side='debe',
                      dimensions=scope, company_ids=[2])['movement_count'] == 0
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: ledger
    with TestClient(app) as client:
        params = dict(periodo='2026-01', columna='debe', cuentas=[100], dimensiones=json.dumps(scope))
        response = client.get('/erp/libro-mayor/panel-contable/detail', params=params)
        assert response.status_code == 200, response.text
        assert response.json()['total'] == 34 and response.json()['movement_count'] == 2
        for invalid in ('bad json', '[]', '{"otro": "20"}'):
            params['dimensiones'] = invalid
            assert client.get('/erp/libro-mayor/panel-contable/detail', params=params).status_code == 400


def test_explicit_period_empty_month_and_default_without_closing(ledger):
    s = ledger
    row = s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.estado == 'EN_CIERRE')).one()
    row.estado = 'ABIERTO'; s.add(row); s.commit()
    assert resolve_period(s) == date(2026, 1, 1)
    assert get_panel(s, period='2026-02')['total']['debe'] == 90
    assert get_panel(s, period='2026-03')['total']['children'] == []
    with pytest.raises(ValueError, match='inválido'):
        get_panel(s, period='2026-13')


def test_company_multiselect_filters_all_totals_and_the_diary_detail(ledger):
    first = get_panel(ledger, company_ids=[1])['total']
    second = get_panel(ledger, company_ids=[2])['total']
    combined = get_panel(ledger, company_ids=[1, 2])['total']
    assert [first[k] for k in ('saldo_inicial', 'debe', 'haber', 'saldo_final')] == [10, 8, -2, 16]
    assert [second[k] for k in ('saldo_inicial', 'debe', 'haber', 'saldo_final')] == [20, 7, -3, 24]
    assert combined['saldo_final'] == get_panel(ledger)['total']['saldo_final'] == 40
    detail = get_detail(ledger, period='2026-01', accounts=[100, 999], side='debe', company_ids=[2])
    assert detail['total'] == second['debe'] and detail['movement_count'] == 1
    assert detail['movements'][0]['empresa_id'] == 2
    with pytest.raises(ValueError, match='al menos una empresa'):
        get_panel(ledger, company_ids=[])


def test_pending_major_is_not_presented_as_empty_or_current(ledger):
    s = ledger
    run = ErpActualizacion(empresa_id=1, periodo_desde=date(2026, 1, 1),
        periodo_hasta=date(2026, 1, 1), tipo='CSV', estado='ERROR')
    s.add(run); s.flush()
    s.add(ErpActualizacionPeriodo(empresa_id=1, fecha_periodo=date(2026, 1, 1),
        mayor_vigente=False, ejecucion_id=run.id)); s.commit()
    with pytest.raises(ValueError, match='Mayor pendiente'):
        get_panel(s, period='2026-01')
    with pytest.raises(ValueError, match='Mayor pendiente'):
        get_detail(s, period='2026-01', accounts=[100], side='debe')
    assert get_panel(s, company_ids=[2])['total']['debe'] == 7
    assert get_detail(s, period='2026-01', accounts=[100], side='debe', company_ids=[2])['total'] == 7


def test_http_panel_and_reused_dialog_detail_contract(ledger):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.db import get_session
    from app.routers.erp_libro_mayor_router import erp_libro_mayor_router
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: ledger
    with TestClient(app) as client:
        response = client.get('/erp/libro-mayor/panel-contable')
        assert response.status_code == 200, response.text
        assert response.json()['periodo'] == '2026-01'
        response = client.get('/erp/libro-mayor/panel-contable/detail',
            params={'periodo': '2026-01', 'columna': 'haber', 'cuentas': [100, 999]})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data['total'] == -5 and data['movement_count'] == 2
        assert data['movements'][0]['fecha'] == '2026-01-02'
        assert data['movements'][0]['importe'] == -2
        filtered = client.get('/erp/libro-mayor/panel-contable', params={'empresas': [2]})
        assert filtered.status_code == 200 and filtered.json()['total']['debe'] == 7
        filtered = client.get('/erp/libro-mayor/panel-contable/detail',
            params={'periodo': '2026-01', 'columna': 'debe', 'cuentas': [100, 999], 'empresas': [2]})
        assert filtered.status_code == 200 and filtered.json()['total'] == 7


def test_net_detail_opening_and_journal_movements_reconcile_with_balance(ledger):
    net = get_detail(ledger, period='2026-01', accounts=[100], side='neto', company_ids=[1])
    assert net['total'] == 3 and net['movement_count'] == 1
    assert 'saldo_inicial' not in net
    balance = get_detail(ledger, period='2026-01', accounts=[100], side='neto', include_opening=True)
    assert balance['saldo_inicial'] == 30 and balance['total'] == 37
    assert sum(row['importe'] for row in balance['movements']) == 7
    assert all(row['importe'] == row['debe'] + row['haber'] for row in balance['movements'])
    selected = get_detail(ledger, period='2026-01', accounts=[100], side='neto', include_opening=True, company_ids=[2])
    assert selected['saldo_inicial'] == 20 and selected['total'] == 24
    dims = dict(tipo_subcuenta=None, nro_subcuenta=None, centro_costo=None)
    assert get_detail(ledger, period='2026-01', accounts=[100], side='neto',
                      include_opening=True, dimensions=dims)['total'] == 37
    dims['centro_costo'] = 'other'
    empty = get_detail(ledger, period='2026-01', accounts=[100], side='neto', include_opening=True, dimensions=dims)
    assert empty['total'] == 0 and empty['movement_count'] == 0
    with pytest.raises(ValueError, match='requiere columna neto'):
        get_detail(ledger, period='2026-01', accounts=[100], side='debe', include_opening=True)
    ledger.add(ErpLibroMayor(empresa_id=3, cuenta_codigo=100, nivel='subcuenta',
        periodo_anio=2026, periodo_mes=1, saldo_anterior=40, saldo_acumulado=40))
    ledger.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, nivel='subcuenta',
        periodo_anio=2026, periodo_mes=1, tipo_subcuenta='1', centro_costo='20',
        saldo_anterior=50, total_debe=2, saldo_acumulado=52))
    ledger.add(ErpLibroDiario(empresa_id=1, cuenta_codigo=100, fecha=date(2026, 1, 5),
        periodo_anio=2026, periodo_mes=1, tipo_subcuenta='1', nro_subcuenta='0', centro_costo='20', debe=2))
    ledger.commit()
    carry = get_detail(ledger, period='2026-01', accounts=[100], side='neto', include_opening=True, company_ids=[3])
    assert carry['total'] == 40 and carry['saldo_inicial'] == 40 and carry['movement_count'] == 0
    scoped = get_detail(ledger, period='2026-01', accounts=[100], side='neto', include_opening=True,
                        dimensions=dict(tipo_subcuenta='1', nro_subcuenta=None, centro_costo='20'))
    assert scoped['total'] == 52 and scoped['saldo_inicial'] == 50 and scoped['movement_count'] == 1
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.db import get_session
    from app.routers.erp_libro_mayor_router import erp_libro_mayor_router
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: ledger
    with TestClient(app) as client:
        result = client.get('/erp/libro-mayor/panel-contable/detail', params={
            'periodo': '2026-01', 'cuentas': [100], 'empresas': [2], 'columna': 'neto', 'modo': 'saldo'})
        assert result.status_code == 200, result.text
        assert result.json()['total'] == 24 and result.json()['saldo_inicial'] == 20

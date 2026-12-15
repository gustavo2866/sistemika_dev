from datetime import date
import json

import pytest
from sqlalchemy import event
from sqlmodel import select
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import get_session
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpAnalisisContable, ErpRubroContable, ErpSubrubroContable
from app.models.proyecto import Proyecto
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.routers.erp_libro_mayor_router import erp_libro_mayor_router
from app.services.erp_libro_mayor_contable_service import get_resultados_panel, get_resultados_detail


@pytest.fixture
def resultados(db_session):
    s = db_session
    s.add(ErpCashPeriodo(fecha_periodo=date(2026, 1, 1), estado='EN_CIERRE'))
    income_analysis = ErpAnalisisContable(nombre='Ingresos')
    expense_analysis = ErpAnalisisContable(nombre='Gastos')
    s.add_all([income_analysis, expense_analysis]); s.flush()
    for account, name, kind in [(100, 'Ingresos', 'Resultado'), (200, 'Gastos', 'Resultado'),
                                (300, 'Reversion ingreso', 'Resultado'), (900, 'Activo', 'Activo')]:
        s.add(ErpCuenta(nro_cuenta=account, descripcion=name, tipo=kind,
            analisis_id=income_analysis.id if account == 100 else expense_analysis.id if account == 200 else None))
    for year, month, income, expense in [(2025, 11, 100, 60), (2025, 12, 200, 80), (2026, 1, 300, 120)]:
        for account, debit, credit in [(100, 0, -income), (200, expense, 0), (300, 10 if year == 2026 else 0, 0)]:
            # Deliberately different cumulative balances: this report must use monthly movements.
            dims = dict(tipo_subcuenta='1', nro_subcuenta='0', centro_costo='20') if account == 100 else {}
            values = dict(empresa_id=1, cuenta_codigo=account, periodo_anio=year, periodo_mes=month, **dims)
            s.add(ErpLibroMayor(**values, nivel='subcuenta', saldo_anterior=99999,
                saldo_acumulado=88888, total_debe=debit, total_haber=credit))
            s.add(ErpLibroDiario(**values, fecha=date(year, month, 5), debe=debit, haber=credit))
        s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=900, periodo_anio=year, periodo_mes=month,
            nivel='subcuenta', total_debe=9000, saldo_acumulado=9000))
    s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, periodo_anio=2026, periodo_mes=1,
        nivel='cuenta', total_haber=-10000))
    for year, month, amount in [(2025, 12, 25), (2026, 1, 50)]:
        s.add(ErpLibroMayor(empresa_id=2, cuenta_codigo=100, periodo_anio=year, periodo_mes=month,
            nivel='subcuenta', total_haber=-amount))
        s.add(ErpLibroDiario(empresa_id=2, cuenta_codigo=100, periodo_anio=year, periodo_mes=month,
            fecha=date(year, month, 5), haber=-amount))
    s.commit()
    return s


def test_monthly_result_signs_reversals_and_month_over_month_comparison(resultados):
    result = get_resultados_panel(resultados, company_ids=[1])
    assert result['periodo'] == '2026-01'
    assert [n['label'] for n in result['total']['children']] == ['Resultado']
    total = result['total']['children'][0]
    assert total['saldo_neto'] == 170 and total['saldo_anterior'] == 120
    assert total['variacion_neta'] == 50 and total['variacion_porcentual'] == pytest.approx(100 * 50 / 120)
    assert total['periodos']['2025-12']['variacion_porcentual'] == 200
    analyses = total['children'][0]['children'][0]['children']
    assert all(n['level'] == 'analisis' for n in analyses)
    assert {n['label']: n['saldo_neto'] for n in analyses} == {'Ingresos': 300, 'Gastos': -120, 'Sin análisis': -10}
    assert sum(n['saldo_neto'] for n in analyses) == total['saldo_neto']
    for analysis in analyses:
        assert all(account['level'] == 'cuenta' for account in analysis['children'])
        detail = get_resultados_detail(resultados, period=result['periodo'], accounts=analysis['cuentas'], company_ids=[1])
        assert detail['total'] == analysis['saldo_neto']
    accounts = {n['cuentas'][0]: n for analysis in analyses for n in analysis['children']}
    assert accounts[100]['saldo_neto'] == 300
    assert accounts[200]['saldo_neto'] == -120
    assert accounts[300]['saldo_neto'] == -10  # Reversal keeps its economic effect.
    assert accounts[300]['variacion_porcentual'] is None
    assert result['cuentas_sin_tipo'] == []  # Known non-result types are excluded, not unclassified.
    assert get_resultados_panel(resultados)['total']['children'][0]['saldo_neto'] == 220
    missing = get_resultados_panel(resultados, company_ids=[1, 5])
    assert missing['total']['children'][0]['saldo_neto'] is None


def test_detail_month_and_variation_reconcile_and_keep_original_debit_credit(resultados):
    monthly = get_resultados_detail(resultados, period='2026-01', accounts=[100, 200, 300], company_ids=[1])
    assert monthly['total'] == 170 and monthly['movement_count'] == 3
    assert all(r['importe'] == -(r['debe'] + r['haber']) for r in monthly['movements'])
    variation = get_resultados_detail(resultados, period='2026-01', accounts=[100, 200, 300],
                                       company_ids=[1], compare_previous=True)
    assert variation['total'] == 50 and variation['movement_count'] == 5
    assert sum(r['importe'] for r in variation['movements']) == 50
    prior = [r for r in variation['movements'] if r['fecha'].year == 2025]
    assert sum(r['importe'] for r in prior) == -120
    assert all('resta' in r['descripcion'] for r in prior)
    dims = dict(tipo_subcuenta='1', nro_subcuenta=None, centro_costo='20')
    assert get_resultados_detail(resultados, period='2026-01', accounts=[100], dimensions=dims)['total'] == 300
    assert get_resultados_detail(resultados, period='2026-01', accounts=[100], company_ids=[2])['total'] == 50
    with pytest.raises(ValueError, match='tipo Resultado'):
        get_resultados_detail(resultados, period='2026-01', accounts=[900])


def test_http_results_and_detail_contract(resultados):
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: resultados
    with TestClient(app) as client:
        response = client.get('/erp/libro-mayor/panel-resultados', params={'empresas': [1]})
        assert response.status_code == 200, response.text
        assert response.json()['total']['children'][0]['saldo_neto'] == 170
        params = dict(periodo='2026-01', cuentas=[100], empresas=[1], modo='variacion',
                      dimensiones=json.dumps(dict(tipo_subcuenta='1', nro_subcuenta=None, centro_costo='20')))
        response = client.get('/erp/libro-mayor/panel-resultados/detail', params=params)
        assert response.status_code == 200, response.text
        assert response.json()['total'] == 100
        params['dimensiones'] = '[]'
        assert client.get('/erp/libro-mayor/panel-resultados/detail', params=params).status_code == 400


def test_annual_accumulation_comparison_detail_and_year_reset(resultados):
    s = resultados
    for month in range(1, 11):
        values = dict(empresa_id=1, cuenta_codigo=100, periodo_anio=2025, periodo_mes=month)
        s.add(ErpLibroMayor(**values, nivel='subcuenta', total_haber=-7))
        s.add(ErpLibroDiario(**values, fecha=date(2025, month, 5), haber=-7))
    for month, income, expense in [(2, 100, 40), (3, 200, 80)]:
        for account, debit, credit in [(100, 0, -income), (200, expense, 0)]:
            values = dict(empresa_id=1, cuenta_codigo=account, periodo_anio=2026, periodo_mes=month)
            s.add(ErpLibroMayor(**values, nivel='subcuenta', saldo_anterior=99999,
                               total_debe=debit, total_haber=credit))
            s.add(ErpLibroDiario(**values, fecha=date(2026, month, 5), debe=debit, haber=credit))
    s.commit()
    total = get_resultados_panel(s, period='2026-03', company_ids=[1], acumulado=True)['total']['children'][0]
    assert total['saldo_neto'] == 350
    assert total['saldo_anterior'] == 230
    assert total['variacion_neta'] == 120
    assert total['variacion_porcentual'] == pytest.approx(120 / 230 * 100)
    assert total['periodos']['2026-01']['saldo_neto'] == 170
    assert total['periodos']['2026-01']['saldo_anterior'] == 230  # Prior January-December, not only December.
    assert total['periodos']['2026-01']['variacion_neta'] == -60
    detail = get_resultados_detail(s, period='2026-03', accounts=total['cuentas'], company_ids=[1], acumulado=True)
    assert detail['total'] == 350
    assert {row['fecha'].month for row in detail['movements']} == {1, 2, 3}
    variation = get_resultados_detail(s, period='2026-03', accounts=total['cuentas'],
                                    company_ids=[1], acumulado=True, compare_previous=True)
    assert variation['total'] == 120
    january = get_resultados_detail(s, period='2026-01', accounts=total['cuentas'],
                                   company_ids=[1], acumulado=True, compare_previous=True)
    assert january['total'] == -60
    assert get_resultados_panel(s, period='2026-03', company_ids=[1])['total']['children'][0]['saldo_neto'] == 120
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: s
    with TestClient(app) as client:
        params = dict(periodo='2026-03', empresas=[1], acumulado=True)
        response = client.get('/erp/libro-mayor/panel-resultados', params=params)
        assert response.status_code == 200
        assert response.json()['total']['children'][0]['saldo_neto'] == 350
        response = client.get('/erp/libro-mayor/panel-resultados/detail',
                              params={**params, 'cuentas': total['cuentas'], 'modo': 'variacion'})
        assert response.status_code == 200
        assert response.json()['total'] == 120


def test_annual_accumulation_missing_month_is_not_zero(resultados):
    # January exists, but January-December of the previous year is incomplete.
    total = get_resultados_panel(resultados, period='2026-01', company_ids=[1], acumulado=True)['total']['children'][0]
    assert total['saldo_neto'] == 170
    assert total['saldo_anterior'] is None
    assert total['variacion_neta'] is None


@pytest.mark.parametrize('month,current,previous', [(1, 170, 20), (2, 230, 50)])
def test_interanual_matches_same_year_to_date_window_and_detail(resultados, month, current, previous):
    s = resultados
    for year, m, income in [(2025, 1, 20), (2025, 2, 30), (2026, 2, 60)]:
        s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, periodo_anio=year,
            periodo_mes=m, nivel='subcuenta', total_haber=-income, saldo_acumulado=99999))
        s.add(ErpLibroDiario(empresa_id=1, cuenta_codigo=100, periodo_anio=year,
            periodo_mes=m, fecha=date(year, m, 5), haber=-income))
    s.commit()
    period = f'2026-{month:02d}'
    data = get_resultados_panel(s, period=period, company_ids=[1], acumulado=True, interanual=True)
    node = data['total']['children'][0]
    assert [p['periodo'] for p in data['periodos']] == [f'2025-{month:02d}', period]
    assert data['periodo_anterior'] == f'2025-{month:02d}'
    assert node['saldo_neto'] == current
    assert node['saldo_anterior'] == previous
    assert node['variacion_neta'] == current - previous
    assert node['variacion_porcentual'] == pytest.approx((current - previous) / previous * 100)
    assert node['periodos'][f'2025-{month:02d}']['saldo_neto'] == previous
    detail = get_resultados_detail(s, period=period, accounts=node['cuentas'], company_ids=[1],
        acumulado=True, interanual=True, compare_previous=True)
    assert detail['total'] == current - previous
    assert {r['fecha'].year for r in detail['movements']} == {2025, 2026}
    assert all(r['fecha'].month <= month for r in detail['movements'])
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: s
    with TestClient(app) as client:
        params = dict(periodo=period, empresas=[1], acumulado=True, interanual=True)
        response = client.get('/erp/libro-mayor/panel-resultados', params=params)
        assert response.status_code == 200
        assert response.json()['total']['children'][0]['variacion_neta'] == current - previous
        response = client.get('/erp/libro-mayor/panel-resultados/detail',
            params={**params, 'cuentas': node['cuentas'], 'modo': 'variacion'})
        assert response.status_code == 200
        assert response.json()['total'] == current - previous


def test_interanual_missing_prior_year_keeps_current_result(resultados):
    data = get_resultados_panel(resultados, period='2026-01', company_ids=[1],
        acumulado=True, interanual=True)
    node = data['total']['children'][0]
    assert node['saldo_neto'] == 170
    assert node['saldo_anterior'] is None and node['variacion_neta'] is None
    assert not data['comparacion_disponible']
    assert data['empresas_sin_mayor_anterior'] == [1]


@pytest.mark.parametrize('period', ['2026-01', '2026-11'])
def test_accumulated_panel_query_count_is_independent_of_month_count(resultados, period):
    statements = []
    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    engine = resultados.get_bind()
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        get_resultados_panel(resultados, period=period, company_ids=[1], acumulado=True, interanual=True)
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    selects = [sql for sql in statements if sql.lstrip().upper().startswith('SELECT')]
    assert len(selects) == 3
    assert sum('erp_libro_mayor' in sql for sql in selects) == 2


@pytest.mark.parametrize('accumulated,year_over_year', [(False, False), (True, False), (True, True)])
def test_obras_group_by_cost_center_and_detail_keeps_project_scope(resultados, accumulated, year_over_year):
    s = resultados
    rubro = ErpRubroContable(nombre='01 - RESULTADO ACTIVIDADES')
    s.add(rubro); s.flush()
    obras = ErpSubrubroContable(nombre='01 - OBRAS', rubro_contable_id=rubro.id)
    other = ErpSubrubroContable(nombre='03 - INMOBILIARIA', rubro_contable_id=rubro.id)
    s.add_all([obras, other]); s.flush()
    for account in s.exec(select(ErpCuenta)).all():
        account.rubro_contable_id = rubro.id
        account.subrubro_contable_id = obras.id if account.nro_cuenta in (100, 200) else other.id
        s.add(account)
    s.add_all([
        Proyecto(nombre='AXION - Nombre extenso de la obra para resumir en el balance', centro_costo=20, responsable_id=1),
        Proyecto(nombre='ZZ Proyecto historico con el mismo centro', centro_costo=20, responsable_id=1),
        Proyecto(nombre='Obra B', centro_costo=30, responsable_id=1),
    ])
    for account, center, debit, credit in [(200, '20', 30, 0), (100, '30', 0, -90),
                                          (200, '30', 20, 0), (100, '99', 0, -10)]:
        values = dict(empresa_id=1, cuenta_codigo=account, periodo_anio=2026, periodo_mes=1,
            centro_costo=center, tipo_subcuenta='2', nro_subcuenta='5')
        s.add(ErpLibroMayor(**values, nivel='subcuenta', total_debe=debit, total_haber=credit))
        s.add(ErpLibroDiario(**values, fecha=date(2026, 1, 7), debe=debit, haber=credit))
    s.commit()
    data = get_resultados_panel(s, period='2026-01', company_ids=[1],
        acumulado=accumulated, interanual=year_over_year)
    total = data['total']['children'][0]
    subrubros = {n['label']: n for n in total['children'][0]['children']}
    works = subrubros['01 - OBRAS']
    centers = {n['centro_costo']: n for n in works['children']}
    assert list(centers) == ['20', '30', '99', None]
    assert all(n['level'] == 'centro_costo' for n in centers.values())
    assert centers['20']['label'].startswith('20 - AXION') and centers['20']['label'].endswith('...')
    assert centers['30']['label'] == '30 - Obra B'
    assert centers['99']['label'] == '99 - Sin obra identificada'
    assert centers[None]['label'] == 'Sin centro de costo'
    assert {k:n['saldo_neto'] for k,n in centers.items()} == {'20':270, '30':70, '99':10, None:-120}
    assert works['saldo_neto'] == sum(n['saldo_neto'] for n in centers.values()) == 230
    assert total['saldo_neto'] == 220
    assert all(n['level'] == 'analisis' for n in subrubros['03 - INMOBILIARIA']['children'])
    assert 'centro_costo' not in subrubros['03 - INMOBILIARIA']['children'][0]
    if not accumulated:
        assert centers['20']['saldo_anterior'] == 200 and centers['20']['variacion_neta'] == 70
    for center, node in centers.items():
        detail = get_resultados_detail(s, period='2026-01', accounts=node['cuentas'], company_ids=[1],
            acumulado=accumulated, cost_center=center or '')
        assert detail['total'] == node['saldo_neto']
        assert all(child['level'] == 'analisis' for child in node['children'])
        for analysis in node['children']:
            assert analysis['centro_costo'] == center
            assert all(account['centro_costo'] == center and account['level'] == 'cuenta'
                       for account in analysis['children'])
    app = FastAPI()
    app.include_router(erp_libro_mayor_router)
    app.dependency_overrides[get_session] = lambda: s
    with TestClient(app) as client:
        for center, expected in [('20',270), ('30',70), ('',-120)]:
            response = client.get('/erp/libro-mayor/panel-resultados/detail', params=dict(
                periodo='2026-01', cuentas=[100,200], empresas=[1], modo='mes',
                centro_costo=center, acumulado=accumulated))
            assert response.status_code == 200
            assert response.json()['total'] == expected


@pytest.mark.parametrize('accumulated,year_over_year', [(False, False), (True, False), (True, True)])
def test_obras_only_shows_activity_in_the_two_visible_windows(resultados, accumulated, year_over_year):
    s = resultados
    rubro = ErpRubroContable(nombre='01 - RESULTADO ACTIVIDADES')
    s.add(rubro); s.flush()
    works = ErpSubrubroContable(nombre='01 - OBRAS', rubro_contable_id=rubro.id)
    s.add(works); s.flush()
    account = s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 100)).one()
    account.rubro_contable_id = rubro.id
    account.subrubro_contable_id = works.id
    s.add(account)
    for center, year, month, debit, credit in [
        ('10',2025,12,0,0), ('10',2026,1,0,0),  # Solo arrastre de saldo.
        ('11',2025,11,0,-5),  # Base historica fuera de los meses visibles.
        ('12',2025,12,0,-40),  # Solo mes anterior.
        ('13',2025,1,0,-30),  # Solo mismo mes del año anterior.
        ('14',2026,1,50,-50),  # Movimiento con resultado cero.
        ('15',2026,1,20,0), ('15',2026,1,-20,0),  # Reversiones en la misma apertura.
    ]:
        s.add(ErpLibroMayor(empresa_id=1, cuenta_codigo=100, nivel='subcuenta',
            periodo_anio=year, periodo_mes=month, centro_costo=center,
            total_debe=debit, total_haber=credit, saldo_anterior=9999, saldo_acumulado=9999))
    s.commit()
    data = get_resultados_panel(s, period='2026-01', company_ids=[1],
        acumulado=accumulated, interanual=year_over_year)
    node = next(sub for rubro_node in data['total']['children'][0]['children']
        for sub in rubro_node['children'] if sub['label'] == '01 - OBRAS')
    centers = {child['centro_costo']:child for child in node['children']}
    expected = {'20','14','15'}
    if not year_over_year:
        expected.add('12')
    if accumulated:
        expected.add('13')
        if not year_over_year:
            expected.add('11')
    assert set(centers) == expected
    assert centers['14']['saldo_neto'] == centers['15']['saldo_neto'] == 0
    assert centers['14']['children'] and centers['15']['children']
    assert node['saldo_neto'] == sum(child['saldo_neto'] for child in centers.values())

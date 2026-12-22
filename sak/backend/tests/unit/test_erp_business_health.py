from datetime import date
from decimal import Decimal
from collections import defaultdict

import pytest
from sqlalchemy import event
from sqlmodel import select

from app.models.setting import Setting
from app.crud.setting_crud import setting_crud
from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cash_cuenta import ErpCashCuenta
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_map import ErpCashMap
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpAnalisisContable
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.sincronizacion import ErpSincronizacion
from app.services.erp_business_health_service import (
    accounting_values, build_base_details, cash_values, get_business_health, get_business_health_detail,
    seed_targets, setting_definitions,
)


def row(kind, movement=0, balance=0, rubro=None, sub=None, analysis=None, marker=None):
    return {'empresa_id': 1, 'tipo': kind, 'movimiento': Decimal(movement), 'saldo': Decimal(balance),
            'actividad': abs(Decimal(movement)), 'rubro': rubro, 'subrubro': sub, 'analisis': analysis,
            'prueba_acida_x_y': marker}


def accounting_rows():
    return [
        row('Activo', balance=200, marker='X'), row('Activo', balance=800),
        row('Pasivo', balance=-250, marker='Y'), row('Pasivo', balance=-150),
        row('Patrimonio', balance=50),
        row('Resultado', -1000, -1480, '01 - RESULTADO ACTIVIDADES', analysis='01-INGRESOS'),
        row('Resultado', 700, 700, '01 - RESULTADO ACTIVIDADES', analysis='04-MO Propia'),
        row('Resultado', 100, 100, '02 - GASTOS DE ESTRUCUTURA', sub='02 - ADMINISTRATIVOS'),
        row('Resultado', 20, 20, '02 - GASTOS DE ESTRUCUTURA', sub='03 - FINANCIEROS'),
        row('Resultado', 10, 10, '02 - GASTOS DE ESTRUCUTURA', sub='04 - IMPUESTOS'),
    ]


def test_margins_distinguish_direct_costs_structure_financial_and_taxes():
    values, reasons, net, bases = accounting_values(accounting_rows())
    assert not reasons
    assert net == 170
    assert values['margen_bruto'] == 30
    assert values['margen_operativo'] == 20
    assert values['margen_final'] == 17
    assert values['costos_ingresos'] == 70
    assert values['estructura_ingresos'] == 10
    assert float(values['estructura_bruto']) == pytest.approx(100 / 3)
    assert bases['resultado_bruto'] == 300
    assert bases['gastos_administrativos'] == 100
    assert bases['gastos_financieros'] == 20
    assert bases['impuestos'] == 10
    assert bases['otros_resultados'] == 0
    assert bases['resultado_final'] == net


def test_equity_includes_entire_accumulated_result_and_acid_uses_only_xy():
    values, _, _, bases = accounting_values(accounting_rows())
    assert values['endeudamiento'] == 40
    assert values['autonomia'] == 60
    assert float(values['pasivo_patrimonio']) == pytest.approx(200 / 3)
    assert values['prueba_acida'] == Decimal('.8')
    assert bases['patrimonio_contable'] + bases['resultados_acumulados'] == bases['patrimonio_economico'] == 600
    assert bases['activos_x'] == 200
    assert bases['pasivos_y'] == 250


def test_unreconciled_equity_and_unknown_accounts_do_not_produce_healthy_values():
    rows = accounting_rows()
    rows[4]['saldo'] += 10
    values, reasons, _, _ = accounting_values(rows)
    assert values['autonomia'] is None
    assert 'no concilia' in reasons['autonomia']
    assert values['pasivo_patrimonio'] is None
    assert values['endeudamiento'] == 40
    rows.append(row(None, 5, 5))
    values, reasons, net, bases = accounting_values(rows)
    assert all(value is None for value in values.values())
    assert net is None
    assert all(value is None for value in bases.values())


def test_zero_or_negative_bases_and_missing_classification_remain_unknown():
    values, reasons, _, _ = accounting_values([])
    assert all(value is None for value in values.values())
    rows = accounting_rows()
    rows[5]['analisis'] = None
    values, reasons, net, _ = accounting_values(rows)
    assert values['margen_bruto'] is None
    assert net is None
    assert values['prueba_acida'] == Decimal('.8')


def test_cash_obeys_exclusions_and_includes_unclassified_as_operating_varios():
    def cash_row(name, movement, code=100):
        return {'empresa_id': 1, 'descripcion': name, 'cuenta_codigo': code,
                'movimiento': Decimal(movement), 'actividad': abs(Decimal(movement)),
                'pagos': max(Decimal(movement), 0)}
    rows = [cash_row('INGR x COBRO OBRAS', -1000), cash_row('EGR x CHEQUES EMITIDOS', 200),
            cash_row('CAJAS COMPENS', 50), cash_row('EGR x SUELDOS Y ALQUILERES SOCIOS', 100),
            cash_row('INGR x ALQUILERES SOCIOS', -20), cash_row('INGR x VTA DE INMUEBLES', -30),
            cash_row('EGR x INVERSIONES EN PROYECTOS', 900),
            cash_row('EGR x INVERSIONES EN PROYECTOS SOCIOS', 100),
            cash_row('INGR x APORTES DE SOCIOS', -500), cash_row('INGR x DIF DE COTIZACION', -50),
            cash_row(None, -550, 999)]
    result = cash_values(rows, {999})
    assert result['flujo'] == 700
    assert result['egresos'] == 350
    rows.append(cash_row('NUEVO CONCEPTO', -50))
    rows.append(cash_row(None, 75, 1344))
    rows.append(cash_row(None, -25, 1347))
    result = cash_values(rows, {999})
    assert result['flujo'] == 700
    assert result['egresos'] == 425


def test_targets_seed_is_idempotent_and_preserves_user_values(db_session):
    session = db_session
    session.add(Setting(clave='ERP_SALUD_OBJ_MARGEN_FINAL', valor='12,5'))
    session.flush()
    assert len(seed_targets(session)) == 12
    assert seed_targets(session) == []
    session.commit()
    assert session.exec(select(Setting).where(Setting.clave == 'ERP_SALUD_OBJ_MARGEN_FINAL')).one().valor == '12,5'
    assert len(setting_definitions()) == 13


@pytest.fixture()
def health_data(db_session):
    session = db_session
    activity = ErpRubroContable(nombre='01 - RESULTADO ACTIVIDADES')
    income = ErpAnalisisContable(nombre='01-INGRESOS')
    session.add_all([activity, income])
    session.flush()
    accounts = [
        ErpCuenta(nro_cuenta=1, descripcion='Ingresos', tipo='Resultado', rubro_contable_id=activity.id, analisis_id=income.id),
        ErpCuenta(nro_cuenta=2, descripcion='Disponibilidades', tipo='Activo', prueba_acida_x_y='X'),
        ErpCuenta(nro_cuenta=3, descripcion='Pasivo', tipo='Pasivo', prueba_acida_x_y='Y'),
        ErpCuenta(nro_cuenta=4, descripcion='Patrimonio', tipo='Patrimonio'),
    ]
    cash_income = ErpCashCuenta(descripcion='INGR x COBRO OBRAS', tipo='Ingreso')
    cash_expense = ErpCashCuenta(descripcion='EGR x SUELDOS', tipo='Egreso')
    fund = ErpCashCuenta(descripcion='FONDO', tipo='Fondo')
    session.add_all([*accounts, cash_income, cash_expense, fund])
    session.flush()
    session.add(ErpCashMap(nro_cta=2, moneda='ARS', categoria='general', map_debe_id=fund.id, map_haber_id=fund.id))
    for month in (8, 9, 10, 11):
        session.add(ErpCashPeriodo(fecha_periodo=date(2026, month, 1), estado='EN_CIERRE' if month == 11 else 'CERRADO'))
        for company in (1, 2, 5):
            session.add_all([
                ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=month, nivel='subcuenta', cuenta_codigo=1, total_haber=-100, saldo_acumulado=-100),
                ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=month, nivel='subcuenta', cuenta_codigo=2, saldo_acumulado=1000),
                ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=month, nivel='subcuenta', cuenta_codigo=3, saldo_acumulado=-400),
                ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=month, nivel='subcuenta', cuenta_codigo=4, saldo_acumulado=-500),
                ErpCashDiario(empresa_id=company, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month, cuenta_codigo=1, cuenta_cash_id=cash_income.id, haber=-500),
                ErpCashDiario(empresa_id=company, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month, cuenta_codigo=10, cuenta_cash_id=cash_expense.id, debe=300),
                ErpCashSaldo(empresa_id=company, periodo_anio=2026, periodo_mes=month, nivel='subcuenta', cuenta_codigo=2, saldo_acumulado=1200),
            ])
    session.commit()
    return session


def indicators(report):
    return {item['id']: item for item in report['indicadores']}


def test_service_has_twelve_months_gaps_company_scope_real_cash_and_three_closed_months(health_data):
    report = get_business_health(health_data, period='2026-11', company_ids=[1, 2, 5])
    rows = indicators(report)
    assert len(rows) == 13
    assert report['provisional'] is True
    assert rows['margen_final']['actual'] == 100
    assert rows['flujo_operativo']['actual'] == 600
    assert rows['conversion_caja']['actual'] == 200
    assert rows['cobertura_caja']['actual'] == 4
    for key, target in [('flujo_operativo', 0), ('conversion_caja', 100), ('cobertura_caja', 3)]:
        assert rows[key]['objetivo'] == target
        assert rows[key]['direccion'] == 'min'
        assert rows[key]['estado'] == 'en_objetivo'
        assert rows[key]['setting_clave'] == f'ERP_SALUD_OBJ_{key.upper()}'
    assert len(rows['prueba_acida']['serie']) == 12
    assert rows['prueba_acida']['serie'][0] == {'periodo': '2025-12', 'valor': None, 'provisional': False}
    one_company = indicators(get_business_health(health_data, period='2026-11', company_ids=[1]))
    assert one_company['flujo_operativo']['actual'] == 200
    assert one_company['prueba_acida']['actual'] == 2.5
    assert one_company['cobertura_caja']['actual'] == 4
    for item in rows.values():
        assert item['bases']
    cash_bases = {item['clave']: item['valor'] for item in rows['flujo_operativo']['bases']}
    assert cash_bases['cobros_operativos'] == 1500
    assert cash_bases['pagos_operativos'] == 900
    assert cash_bases['flujo_operativo'] == 600
    coverage_bases = {item['clave']: item for item in rows['cobertura_caja']['bases']}
    assert coverage_bases['saldo_cash']['valor'] == 3600
    assert coverage_bases['promedio_pagos']['valor'] == 900
    assert coverage_bases['pagos_2026_08']['periodo'] == '2026-08'
    assert coverage_bases['pagos_2026_08']['valor'] == 900


def test_unclassified_cash_contributes_to_current_history_and_coverage_without_changing_mapping(health_data):
    for month in (8, 9, 10, 11):
        health_data.add_all([
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026,
                         periodo_mes=month, cuenta_codigo=1344, debe=100),
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026,
                         periodo_mes=month, cuenta_codigo=1347, haber=-50),
        ])
    health_data.commit()
    report = get_business_health(health_data, period='2026-11')
    rows = indicators(report)
    assert rows['flujo_operativo']['actual'] == 550
    assert rows['conversion_caja']['actual'] == pytest.approx(550 / 300 * 100)
    assert rows['cobertura_caja']['actual'] == 3.6
    assert rows['flujo_operativo']['motivo'] is None
    assert next(point for point in rows['flujo_operativo']['serie'] if point['periodo'] == '2026-10')['valor'] == 550
    bases = {item['clave']: item['valor'] for item in rows['flujo_operativo']['bases']}
    assert bases['cobros_operativos'] == 1550
    assert bases['pagos_operativos'] == 1000
    coverage = {item['clave']: item['valor'] for item in rows['cobertura_caja']['bases']}
    assert coverage['pagos_2026_08'] == 1000
    assert 'Varios operativos' in report['criterio_caja']
    unclassified = health_data.exec(select(ErpCashDiario).where(ErpCashDiario.cuenta_codigo.in_([1344, 1347]))).all()
    assert all(row.cuenta_cash_id is None for row in unclassified)


def test_service_respects_setup_changes_and_exposes_invalid_targets(health_data):
    health_data.add(Setting(clave='ERP_SALUD_OBJ_MARGEN_FINAL', valor='101'))
    health_data.add(Setting(clave='ERP_SALUD_OBJ_PRUEBA_ACIDA', valor='NaN'))
    health_data.commit()
    rows = indicators(get_business_health(health_data, period='2026-11'))
    assert rows['margen_final']['estado'] == 'revisar'
    assert rows['margen_final']['objetivo'] == 101
    assert rows['margen_final']['objetivo_origen'] == 'settings'
    assert rows['prueba_acida']['objetivo'] is None
    assert rows['prueba_acida']['estado'] == 'sin_objetivo'
    assert 'inválido' in rows['prueba_acida']['error_objetivo']


def test_cash_targets_saved_through_settings_crud_update_health_and_keep_other_targets(health_data):
    seed_targets(health_data)
    health_data.commit()
    for key, value in [('flujo_operativo', '1000'), ('conversion_caja', '300'), ('cobertura_caja', '5')]:
        setting_key = f'ERP_SALUD_OBJ_{key.upper()}'
        records, total = setting_crud.list(health_data, filters={'clave': {'eq': setting_key}})
        assert total == 1
        original = records[0]
        description = original.descripcion
        setting_crud.update(health_data, original.id, {'valor': value}, check_version=True)
        rows = indicators(get_business_health(health_data, period='2026-11'))
        assert rows[key]['objetivo'] == float(value)
        assert rows[key]['objetivo_origen'] == 'settings'
        assert rows[key]['estado'] == 'revisar'
        assert health_data.get(Setting, original.id).descripcion == description
        assert rows['margen_final']['objetivo'] == 8
    assert len(health_data.exec(select(Setting)).all()) == 13


def test_account_details_reconcile_all_bases_and_preserve_company_scope(health_data):
    report = get_business_health(health_data, period='2026-11')
    bases = {base['clave']: base for indicator in report['indicadores'] for base in indicator['bases']}
    assert 'detalle_bases' not in report  # El dashboard no precarga las cuentas.
    for key, base in bases.items():
        detail = get_business_health_detail(health_data, period='2026-11', base_key=key)
        assert detail['valor'] == base['valor']
        assert detail['disponible'] is True
        assert sum(item['importe'] for item in detail['cuentas']) == pytest.approx(base['valor'])
        assert all(item['empresa_id'] in (1, 2, 5) for item in detail['cuentas'])
    detail = get_business_health_detail(health_data, period='2026-11', base_key='activo', company_ids=[1])
    assert detail['valor'] == 1000
    assert len(detail['cuentas']) == 1
    assert detail['cuentas'][0]['empresa_id'] == 1
    assert detail['cuentas'][0]['descripcion'] == 'Disponibilidades'
    assert detail['cuentas'][0]['tipo'] == 'Saldo acumulado'
    average = get_business_health_detail(health_data, period='2026-11', base_key='promedio_pagos')
    assert {item['periodo'] for item in average['cuentas']} == {'2026-08', '2026-09', '2026-10'}
    assert all(item['divisor'] == 3 and item['importe_original'] == 300 for item in average['cuentas'])


def test_account_details_reuse_accounting_signs_and_classification_for_derived_concepts():
    rows = [
        row('Resultado', -1000, rubro='RESULTADO ACTIVIDADES', analysis='01-INGRESOS'),
        row('Resultado', 400, rubro='RESULTADO ACTIVIDADES', analysis='02-COSTOS'),
        row('Resultado', 50, rubro='ESTRUCTURA', sub='COMERCIALES'),
        row('Resultado', 40, rubro='ESTRUCTURA', sub='ADMINISTRATIVOS'),
        row('Resultado', 20, rubro='ESTRUCTURA', sub='FINANCIEROS'),
        row('Resultado', 10, rubro='ESTRUCTURA', sub='IMPUESTOS'),
        row('Resultado', -5, rubro='OTROS RESULTADOS'),
        row('Activo', balance=1000, marker='X'),
        row('Pasivo', balance=-400, marker='Y'),
        row('Patrimonio', balance=-500),
        row('Resultado', balance=-100, rubro='RESULTADO ACTIVIDADES', analysis='01-INGRESOS'),
    ]
    rows = [{**item, 'cuenta_codigo': index, 'descripcion': f'Cuenta {index}',
             'periodo_anio': 2026, 'periodo_mes': 11} for index, item in enumerate(rows, 1)]
    details = build_base_details(rows, defaultdict(list), [], date(2026, 11, 1), set())
    bases = accounting_values(rows)[3]
    for key, amount in bases.items():
        assert sum(item['importe'] for item in details[key]) == pytest.approx(float(amount))
    assert next(item for item in details['resultado_operativo'] if item['cuenta_codigo'] == 3)['importe'] == -50
    assert details['costos_directos'][0]['importe'] == 400
    assert details['pasivo'][0]['importe'] == 400
    assert details['pasivos_y'][0]['importe'] == 400
    assert details['otros_resultados'][0]['importe'] == 5


def test_unavailable_details_do_not_expose_partial_values_and_reject_invalid_concepts(health_data):
    health_data.add(ErpSincronizacion(usuario_id=1, periodo_desde=date(2026, 11, 1),
        periodo_hasta=date(2026, 11, 1), estado='ERROR'))
    health_data.commit()
    for key in ('activo', 'resultado_final', 'flujo_operativo', 'saldo_cash'):
        detail = get_business_health_detail(health_data, period='2026-11', base_key=key)
        assert detail['valor'] is None
        assert detail['disponible'] is False
        assert detail['cuentas'] == []
    for key in ('no_existe', 'pagos_2025_01'):
        with pytest.raises(ValueError, match='concepto|Concepto'):
            get_business_health_detail(health_data, period='2026-11', base_key=key)


def test_cash_detail_includes_varios_but_excludes_investments_and_funds(health_data):
    investment = ErpCashCuenta(descripcion='EGR X INVERSIONES EN PROYECTOS', tipo='Egreso')
    health_data.add(investment)
    health_data.flush()
    for month in (8, 9, 10, 11):
        health_data.add_all([
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month, cuenta_codigo=1344, debe=75),
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month, cuenta_codigo=1347, haber=-30),
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month, cuenta_codigo=2, debe=999),
            ErpCashDiario(empresa_id=1, fecha=date(2026, month, 1), periodo_anio=2026, periodo_mes=month,
                         cuenta_codigo=5000, cuenta_cash_id=investment.id, debe=555),
        ])
    health_data.commit()
    for key in ('cobros_operativos', 'pagos_operativos', 'flujo_operativo', 'promedio_pagos', 'pagos_2026_08'):
        detail = get_business_health_detail(health_data, period='2026-11', base_key=key)
        assert sum(item['importe'] for item in detail['cuentas']) == pytest.approx(detail['valor'])
        assert all(item['cuenta_codigo'] not in (2, 5000) for item in detail['cuentas'])
        assert any(item.get('concepto_cash') == 'Varios operativos' for item in detail['cuentas'])


def test_service_masks_missing_company_and_preserves_cash_independently(health_data):
    records = health_data.exec(select(ErpLibroMayor).where(ErpLibroMayor.empresa_id == 5, ErpLibroMayor.periodo_mes == 11)).all()
    for record in records:
        health_data.delete(record)
    health_data.commit()
    rows = indicators(get_business_health(health_data, period='2026-11'))
    assert rows['margen_final']['actual'] is None
    assert rows['prueba_acida']['actual'] is None
    assert all(item['valor'] is None for item in rows['prueba_acida']['bases'])
    assert rows['flujo_operativo']['actual'] == 600
    assert rows['conversion_caja']['actual'] is None


def test_queries_are_batched_and_endpoint_never_seeds_settings(health_data):
    statements = []
    engine = health_data.get_bind()
    def observe(*args):
        statements.append(args[2])
    event.listen(engine, 'before_cursor_execute', observe)
    try:
        get_business_health(health_data, period='2026-11')
    finally:
        event.remove(engine, 'before_cursor_execute', observe)
    assert len(statements) <= 8
    assert all(statement.lstrip().upper().startswith('SELECT') for statement in statements)
    assert health_data.exec(select(Setting)).all() == []


def test_pending_books_mask_only_their_month_and_closed_cash_history_is_required(health_data):
    run = ErpActualizacion(empresa_id=1, periodo_desde=date(2026, 10, 1),
        periodo_hasta=date(2026, 10, 1), tipo='MAYOR', estado='COMPLETA')
    health_data.add(run)
    health_data.flush()
    health_data.add(ErpActualizacionPeriodo(empresa_id=1, fecha_periodo=date(2026, 10, 1),
        mayor_vigente=False, ejecucion_id=run.id))
    period = health_data.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026, 9, 1))).one()
    period.estado = 'ABIERTO'
    health_data.add(period)
    health_data.commit()
    rows = indicators(get_business_health(health_data, period='2026-11'))
    assert rows['margen_final']['actual'] == 100
    assert next(point for point in rows['margen_final']['serie'] if point['periodo'] == '2026-10')['valor'] is None
    assert rows['flujo_operativo']['actual'] == 600
    assert rows['cobertura_caja']['actual'] is None


def test_rejects_empty_or_unknown_companies(health_data):
    for companies in ([], [3], [1, 6]):
        with pytest.raises(ValueError, match='empresas'):
            get_business_health(health_data, period='2026-11', company_ids=companies)


def test_unfinished_sync_never_reports_cash_or_accounting_as_healthy(health_data):
    health_data.add(ErpSincronizacion(usuario_id=1, periodo_desde=date(2026, 11, 1),
        periodo_hasta=date(2026, 11, 1), estado='ERROR'))
    health_data.commit()
    rows = indicators(get_business_health(health_data, period='2026-11'))
    assert all(item['actual'] is None and item['estado'] == 'sin_datos' for item in rows.values())
    assert 'Sincronización' in rows['flujo_operativo']['motivo']
    assert all(item['valor'] is None for item in rows['flujo_operativo']['bases'])
    assert next(point for point in rows['margen_final']['serie'] if point['periodo'] == '2026-10')['valor'] == 100

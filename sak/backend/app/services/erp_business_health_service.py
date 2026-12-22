"""Salud mensual del negocio desde libros locales. Consultas sin escrituras."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from sqlalchemy import case, func
from sqlmodel import select

from app.models.setting import Setting
from app.models.erp.actualizacion import ErpActualizacionPeriodo
from app.models.erp.cash_cuenta import ErpCashCuenta
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpSubrubroContable, ErpAnalisisContable
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.sincronizacion import ErpSincronizacion
from app.services.erp_cash_mapping_service import get_fondo_mappings_by_cuenta
from app.services.erp_libro_mayor_contable_service import resolve_period, _period_filter


# Las metas porcentuales se guardan en puntos porcentuales, no en fracciones.
INDICATORS = (
    ('margen_bruto', 'Margen bruto', 'rentabilidad', 'percent', 'min', '25'),
    ('margen_operativo', 'Margen operativo', 'rentabilidad', 'percent', 'min', '9'),
    ('margen_final', 'Margen final', 'rentabilidad', 'percent', 'min', '8'),
    ('costos_ingresos', 'Costos / ingresos', 'eficiencia', 'percent', 'max', '75'),
    ('estructura_ingresos', 'Estructura / ingresos', 'eficiencia', 'percent', 'max', '13'),
    ('estructura_bruto', 'Estructura / resultado bruto', 'eficiencia', 'percent', 'max', '55'),
    ('endeudamiento', 'Endeudamiento total', 'solvencia', 'percent', 'max', '45'),
    ('autonomia', 'Autonomía financiera', 'solvencia', 'percent', 'min', '55'),
    ('pasivo_patrimonio', 'Pasivo / patrimonio', 'solvencia', 'percent', 'max', '80'),
    ('prueba_acida', 'Prueba ácida', 'solvencia', 'ratio', 'min', '1.20'),
    ('flujo_operativo', 'Flujo de caja operativo', 'caja', 'money', 'min', '0'),
    ('conversion_caja', 'Conversión del resultado en caja', 'caja', 'percent', 'min', '100'),
    ('cobertura_caja', 'Meses de cobertura', 'caja', 'months', 'min', '3'),
)
SETTING_PREFIX = 'ERP_SALUD_OBJ_'


def normalize(value):
    value = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode()
    return ' '.join(value.upper().split())


def setting_definitions():
    units = {'percent': '%', 'ratio': 'veces', 'money': 'ARS', 'months': 'meses'}
    return [{'clave': SETTING_PREFIX + key.upper(), 'valor': default,
             'descripcion': f'Salud del negocio: {label}. {"Mínimo" if direction == "min" else "Máximo"} en {units[unit]}.'}
            for key, label, _, unit, direction, default in INDICATORS if default is not None]


def seed_targets(session):
    """Agrega solo claves ausentes. El llamador decide confirmar la transacción."""
    definitions = setting_definitions()
    existing = set(session.exec(select(Setting.clave).where(
        Setting.clave.in_([row['clave'] for row in definitions]))).all())
    missing = [row for row in definitions if row['clave'] not in existing]
    session.add_all([Setting(**row) for row in missing])
    session.flush()
    return [row['clave'] for row in missing]


def shift_month(value, offset):
    absolute = value.year * 12 + value.month - 1 + offset
    return date(absolute // 12, absolute % 12 + 1, 1)


def quotient(numerator, denominator, scale=100):
    return numerator / denominator * scale if denominator > 0 else None


def accounting_values(rows):
    """Cada fila está agrupada por cuenta, empresa y mes. Conservar signos ERP."""
    totals = defaultdict(Decimal)
    result_incomplete = balance_incomplete = False
    for row in rows:
        kind = row['tipo']
        movement = row['movimiento'] or Decimal(0)
        balance = row['saldo'] or Decimal(0)
        active = bool(row['actividad'] or balance)
        if kind not in ('Activo', 'Pasivo', 'Patrimonio', 'Resultado'):
            if active:
                result_incomplete = balance_incomplete = True
            continue
        totals[kind] += balance
        if row['prueba_acida_x_y'] in ('X', 'Y'):
            totals[row['prueba_acida_x_y']] += balance
        if kind != 'Resultado':
            continue
        totals['neto'] -= movement
        rubro = normalize(row['rubro'])
        sub = normalize(row['subrubro'])
        analysis = normalize(row['analisis'])
        if 'RESULTADO ACTIVIDADES' in rubro:
            totals['bruto'] -= movement
            if re.match(r'^01(?:\D|$)', analysis):
                totals['ingresos'] -= movement
            elif analysis:
                totals['costos'] += movement
            elif row['actividad']:
                result_incomplete = True
        elif 'ESTRUC' in rubro:
            if 'COMERCIAL' in sub or 'ADMINISTRATIV' in sub:
                totals['estructura'] += movement
                totals['comerciales' if 'COMERCIAL' in sub else 'administrativos'] += movement
            elif 'FINANCIER' in sub:
                totals['financieros'] += movement
            elif 'IMPUEST' in sub:
                totals['impuestos'] += movement
            elif row['actividad']:
                result_incomplete = True
        elif not rubro and row['actividad']:
            result_incomplete = True

    income, gross, structure = (totals[name] for name in ('ingresos', 'bruto', 'estructura'))
    assets = totals['Activo']
    liabilities = -totals['Pasivo']
    # Resultado usa el saldo acumulado completo del Mayor, no solo el mes ni el año.
    equity = -(totals['Patrimonio'] + totals['Resultado'])
    equity_reconciled = abs(assets - liabilities - equity) <= Decimal('1.00')
    values = {
        'margen_bruto': quotient(gross, income),
        'margen_operativo': quotient(gross - structure, income),
        'margen_final': quotient(totals['neto'], income),
        'costos_ingresos': quotient(totals['costos'], income),
        'estructura_ingresos': quotient(structure, income),
        'estructura_bruto': quotient(structure, gross),
        'endeudamiento': quotient(liabilities, assets) if liabilities >= 0 else None,
        'autonomia': quotient(equity, assets) if equity_reconciled else None,
        'pasivo_patrimonio': quotient(liabilities, equity) if equity_reconciled and liabilities >= 0 else None,
        'prueba_acida': quotient(totals['X'], -totals['Y'], 1),
    }
    reasons = {}
    for key in values:
        if (key in ('endeudamiento', 'autonomia', 'pasivo_patrimonio', 'prueba_acida') and balance_incomplete
                or key not in ('endeudamiento', 'autonomia', 'pasivo_patrimonio', 'prueba_acida') and result_incomplete):
            values[key] = None
            reasons[key] = 'Hay cuentas con importes sin clasificación suficiente.'
        elif values[key] is None:
            reasons[key] = ('El patrimonio económico no concilia con Activo menos Pasivo.'
                            if key in ('autonomia', 'pasivo_patrimonio') and not equity_reconciled
                            else 'La base del indicador no es positiva o no permite un cociente válido.')
    bases = {
        'ingresos': income, 'costos_directos': totals['costos'], 'resultado_bruto': gross,
        'gastos_comerciales': totals['comerciales'], 'gastos_administrativos': totals['administrativos'],
        'estructura_operativa': structure, 'resultado_operativo': gross - structure,
        'gastos_financieros': totals['financieros'], 'impuestos': totals['impuestos'],
        'otros_resultados': totals['neto'] - (gross - structure - totals['financieros'] - totals['impuestos']),
        'resultado_final': totals['neto'],
        'activo': assets, 'pasivo': liabilities, 'patrimonio_contable': -totals['Patrimonio'],
        'resultados_acumulados': -totals['Resultado'], 'patrimonio_economico': equity,
        'diferencia_patrimonial': assets - liabilities - equity,
        'activos_x': totals['X'], 'pasivos_y': -totals['Y'],
    }
    balance_keys = {'activo', 'pasivo', 'patrimonio_contable', 'resultados_acumulados',
                    'patrimonio_economico', 'diferencia_patrimonial', 'activos_x', 'pasivos_y'}
    for key in bases:
        if (key in balance_keys and balance_incomplete) or (key not in balance_keys and result_incomplete):
            bases[key] = None
    return values, reasons, None if result_incomplete else totals['neto'], bases


BASE_LABELS = {
    'ingresos': 'Ingresos de actividades', 'costos_directos': 'Costos directos',
    'resultado_bruto': 'Resultado bruto de actividades', 'gastos_comerciales': 'Gastos comerciales',
    'gastos_administrativos': 'Gastos administrativos', 'estructura_operativa': 'Estructura operativa',
    'resultado_operativo': 'Resultado operativo', 'gastos_financieros': 'Gastos financieros',
    'impuestos': 'Impuestos', 'otros_resultados': 'Otros resultados', 'resultado_final': 'Resultado final del mes',
    'activo': 'Activo al cierre', 'pasivo': 'Pasivo al cierre',
    'patrimonio_contable': 'Patrimonio contable, con signo económico',
    'resultados_acumulados': 'Resultados acumulados pendientes de cierre',
    'patrimonio_economico': 'Patrimonio económico', 'diferencia_patrimonial': 'Diferencia de conciliación patrimonial',
    'activos_x': 'Saldos de cuentas marcadas X', 'pasivos_y': 'Obligaciones de cuentas marcadas Y',
    'cobros_operativos': 'Cobros operativos', 'pagos_operativos': 'Pagos operativos',
    'flujo_operativo': 'Flujo operativo neto', 'saldo_cash': 'Saldo Cash real al cierre',
    'promedio_pagos': 'Promedio mensual de pagos operativos (3 meses cerrados)',
}
INDICATOR_BASES = {
    'margen_bruto': ('ingresos', 'costos_directos', 'resultado_bruto'),
    'margen_operativo': ('resultado_bruto', 'gastos_comerciales', 'gastos_administrativos', 'resultado_operativo', 'ingresos'),
    'margen_final': ('resultado_operativo', 'gastos_financieros', 'impuestos', 'otros_resultados', 'resultado_final', 'ingresos'),
    'costos_ingresos': ('costos_directos', 'ingresos'),
    'estructura_ingresos': ('gastos_comerciales', 'gastos_administrativos', 'estructura_operativa', 'ingresos'),
    'estructura_bruto': ('estructura_operativa', 'resultado_bruto'),
    'endeudamiento': ('pasivo', 'activo'),
    'autonomia': ('patrimonio_contable', 'resultados_acumulados', 'patrimonio_economico', 'activo', 'pasivo', 'diferencia_patrimonial'),
    'pasivo_patrimonio': ('pasivo', 'patrimonio_contable', 'resultados_acumulados', 'patrimonio_economico', 'diferencia_patrimonial'),
    'prueba_acida': ('activos_x', 'pasivos_y'),
    'flujo_operativo': ('cobros_operativos', 'pagos_operativos', 'flujo_operativo'),
    'conversion_caja': ('flujo_operativo', 'resultado_final'),
    'cobertura_caja': ('saldo_cash', 'promedio_pagos'),
}


# Solo para indicadores: los conceptos sin clasificación se incluyen como Varios operativos.
CASH_OPERATING = {
    'CAJAS COMPENS', 'EGR X DIVERSOS', 'EGR X CARGAS SOCIALES', 'EGR X CHEQUES EMITIDOS',
    'EGR X INTERESES Y GS BANCARIOS', 'EGR X PAGO IMPUESTOS DIVERSOS',
    'EGR X PLANES DE PAGOS IMPOSITIVOS', 'EGR X PROVEEDORES ADMINISTRACION',
    'EGR X PROVEEDORES INMOBILIARIA', 'EGR X PROVEEDORES OBRAS',
    'EGR X PROVEEDORES Y GASTOS LOTEOS', 'EGR X SUELDOS', 'EGR X SUELDOS Y ALQUILERES SOCIOS',
    'INGR X ALQUILERES SOCIOS', 'INGR X COBRO LOTEOS', 'INGR X COBRO OBRAS',
    'INGR X COMISIONES INMOBILIARIAS', 'INGR X DIVERSOS', 'INGR X VTA DE INMUEBLES',
}
CASH_NON_OPERATING = {
    'EGR X COMPRA BIENES DE USO', 'EGR X INVERSIONES EN PROYECTOS',
    'EGR X INVERSIONES EN PROYECTOS SOCIOS', 'INGR X INVERSIONES FINANCIEROS',
    'EGR X PAGO PRESTAMOS BANCARIOS', 'EGR X RETIROS SOCIOS',
    'INGR X APORTES DE SOCIOS', 'INGR X PRESTAMOS OBTENIDOS',
    'EGR X DIF DE COTIZACION', 'INGR X DIF DE COTIZACION',
    'EGR X RENDICIONES ALQ TERCEROS', 'INGR X ALQUILERES TERCEROS', 'FONDO',
}


def cash_values(rows, fund_codes):
    result = {'flujo': Decimal(0), 'egresos': Decimal(0), 'empresas': set()}
    for row in rows:
        result['empresas'].add(row['empresa_id'])
        if row['cuenta_codigo'] in fund_codes:
            continue
        name = normalize(row['descripcion'])
        if name in CASH_OPERATING or name not in CASH_NON_OPERATING:
            amount = -(row['movimiento'] or Decimal(0))
            result['flujo'] += amount
            # Se agregan solo los pagos reales, sin compensarlos con cobros del mismo concepto.
            result['egresos'] += row['pagos'] or Decimal(0)
    return result


def get_business_health(session, *, period=None, company_ids=None, include_details=False):
    month = resolve_period(session, period)
    companies = sorted(set(company_ids if company_ids is not None else (1, 2, 5)))
    if not companies or any(company not in (1, 2, 5) for company in companies):
        raise ValueError('Seleccionar empresas contables válidas: 1, 2 o 5')
    months = [shift_month(month, offset) for offset in range(-11, 1)]
    # Tres meses extra para calcular cobertura del primer punto de la tendencia.
    cash_months = [shift_month(months[0], offset) for offset in (-3, -2, -1)] + months
    pending = set(session.exec(select(ErpActualizacionPeriodo.fecha_periodo).where(
        ErpActualizacionPeriodo.empresa_id.in_(companies),
        ErpActualizacionPeriodo.fecha_periodo.in_(months),
        ErpActualizacionPeriodo.mayor_vigente == False)).all())
    sync_runs = session.exec(select(ErpSincronizacion).where(
        ErpSincronizacion.estado.in_(['PENDIENTE', 'EJECUTANDO', 'ERROR']),
        ErpSincronizacion.periodo_desde <= month,
        ErpSincronizacion.periodo_hasta >= cash_months[0])).all()
    sync_pending = {value for value in cash_months if any(
        run.periodo_desde <= value <= run.periodo_hasta for run in sync_runs)}
    stmt = select(
        ErpLibroMayor.periodo_anio, ErpLibroMayor.periodo_mes, ErpLibroMayor.empresa_id,
        ErpLibroMayor.cuenta_codigo, ErpCuenta.descripcion, ErpCuenta.tipo, ErpCuenta.prueba_acida_x_y,
        ErpRubroContable.nombre.label('rubro'), ErpSubrubroContable.nombre.label('subrubro'),
        ErpAnalisisContable.nombre.label('analisis'),
        func.sum(ErpLibroMayor.total_debe + ErpLibroMayor.total_haber).label('movimiento'),
        func.sum(ErpLibroMayor.saldo_acumulado).label('saldo'),
        func.sum(func.abs(ErpLibroMayor.total_debe) + func.abs(ErpLibroMayor.total_haber)).label('actividad'),
    ).select_from(ErpLibroMayor).outerjoin(ErpCuenta,
        (ErpCuenta.nro_cuenta == ErpLibroMayor.cuenta_codigo) & ErpCuenta.deleted_at.is_(None)
    ).outerjoin(ErpRubroContable, ErpRubroContable.id == ErpCuenta.rubro_contable_id
    ).outerjoin(ErpSubrubroContable, ErpSubrubroContable.id == ErpCuenta.subrubro_contable_id
    ).outerjoin(ErpAnalisisContable, ErpAnalisisContable.id == ErpCuenta.analisis_id
    ).where(ErpLibroMayor.deleted_at.is_(None), ErpLibroMayor.nivel == 'subcuenta',
        ErpLibroMayor.empresa_id.in_(companies), _period_filter(months)
    ).group_by(ErpLibroMayor.periodo_anio, ErpLibroMayor.periodo_mes, ErpLibroMayor.empresa_id,
        ErpLibroMayor.cuenta_codigo, ErpCuenta.descripcion, ErpCuenta.tipo, ErpCuenta.prueba_acida_x_y,
        ErpRubroContable.nombre, ErpSubrubroContable.nombre, ErpAnalisisContable.nombre)
    ledger = defaultdict(list)
    for row in session.execute(stmt).mappings():
        ledger[date(row['periodo_anio'], row['periodo_mes'], 1)].append(row)
    periods = {row.fecha_periodo: row for row in session.exec(select(ErpCashPeriodo).where(
        ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.fecha_periodo.in_(cash_months))).all()}
    cash_stmt = select(
        ErpCashDiario.periodo_anio, ErpCashDiario.periodo_mes, ErpCashDiario.empresa_id,
        ErpCashDiario.cuenta_codigo, ErpCashCuenta.descripcion,
        ErpCuenta.descripcion.label('cuenta_descripcion'),
        func.sum(ErpCashDiario.debe + ErpCashDiario.haber).label('movimiento'),
        func.sum(func.abs(ErpCashDiario.debe) + func.abs(ErpCashDiario.haber)).label('actividad'),
        func.sum(case((ErpCashDiario.debe + ErpCashDiario.haber > 0,
                       ErpCashDiario.debe + ErpCashDiario.haber), else_=0)).label('pagos'),
    ).outerjoin(ErpCashCuenta, (ErpCashCuenta.id == ErpCashDiario.cuenta_cash_id) & ErpCashCuenta.deleted_at.is_(None)
    ).outerjoin(ErpCuenta, (ErpCuenta.nro_cuenta == ErpCashDiario.cuenta_codigo) & ErpCuenta.deleted_at.is_(None)
    ).where(ErpCashDiario.deleted_at.is_(None), ErpCashDiario.empresa_id.in_(companies),
        ErpCashDiario.fecha >= cash_months[0], ErpCashDiario.fecha < shift_month(month, 1)
    ).group_by(ErpCashDiario.periodo_anio, ErpCashDiario.periodo_mes, ErpCashDiario.empresa_id,
        ErpCashDiario.cuenta_codigo, ErpCashCuenta.descripcion, ErpCuenta.descripcion)
    fund_codes = set(get_fondo_mappings_by_cuenta(session))
    grouped_cash = defaultdict(list)
    for row in session.execute(cash_stmt).mappings():
        grouped_cash[date(row['periodo_anio'], row['periodo_mes'], 1)].append(row)
    cash = {value: cash_values(grouped_cash[value], fund_codes) for value in cash_months}
    saldo_rows = session.execute(select(
        ErpCashSaldo.periodo_anio, ErpCashSaldo.periodo_mes, ErpCashSaldo.empresa_id,
        ErpCashSaldo.cuenta_codigo, ErpCuenta.descripcion,
        func.sum(ErpCashSaldo.saldo_acumulado).label('saldo'),
    ).outerjoin(ErpCuenta, (ErpCuenta.nro_cuenta == ErpCashSaldo.cuenta_codigo) & ErpCuenta.deleted_at.is_(None)
    ).where(ErpCashSaldo.deleted_at.is_(None), ErpCashSaldo.nivel == 'subcuenta',
        ErpCashSaldo.empresa_id.in_(companies), ErpCashSaldo.cuenta_codigo.in_(fund_codes),
        _cash_period_filter(months)
    ).group_by(ErpCashSaldo.periodo_anio, ErpCashSaldo.periodo_mes, ErpCashSaldo.empresa_id,
               ErpCashSaldo.cuenta_codigo, ErpCuenta.descripcion)).mappings().all()
    balances = defaultdict(lambda: {'empresas': set(), 'saldo': Decimal(0), 'cuentas': []})
    for row in saldo_rows:
        item = balances[date(row['periodo_anio'], row['periodo_mes'], 1)]
        item['empresas'].add(row['empresa_id'])
        item['saldo'] += row['saldo'] or Decimal(0)
        if include_details and row['saldo']:
            item['cuentas'].append(account_contribution(row, row['saldo'], 'Cash', 'Saldo acumulado'))
    keys = [SETTING_PREFIX + item[0].upper() for item in INDICATORS if item[-1] is not None]
    settings = {row.clave: row.valor for row in session.exec(select(Setting).where(
        Setting.deleted_at.is_(None), Setting.clave.in_(keys))).all()}
    history = []
    for value in months:
        values, reasons, net, bases = accounting_values(ledger[value])
        present = {row['empresa_id'] for row in ledger[value]}
        if present != set(companies) or value in pending or value in sync_pending:
            reason = ('Sincronización ERP pendiente de completar para este mes.' if value in sync_pending
                      else 'Mayor incompleto o pendiente de actualización para las empresas seleccionadas.')
            reasons = {key: reason for key in values}
            values = {key: None for key in values}
            bases = {key: None for key in bases}
            net = None
        cash_data = cash[value]
        cash_complete = cash_data['empresas'] == set(companies) and value not in sync_pending
        values['flujo_operativo'] = cash_data['flujo'] if cash_complete else None
        values['conversion_caja'] = quotient(cash_data['flujo'], net) if cash_complete and net is not None else None
        prior = [shift_month(value, offset) for offset in (-3, -2, -1)]
        prior_complete = all(item in cash and item not in sync_pending and cash[item]['empresas'] == set(companies)
            and periods.get(item) is not None
            and periods[item].estado == 'CERRADO' for item in prior)
        burn = sum((cash[item]['egresos'] for item in prior), Decimal(0)) / 3 if prior_complete else Decimal(0)
        values['cobertura_caja'] = quotient(balances[value]['saldo'], burn, 1) if (
            cash_complete and balances[value]['empresas'] == set(companies) and prior_complete) else None
        bases.update({
            'cobros_operativos': cash_data['flujo'] + cash_data['egresos'] if cash_complete else None,
            'pagos_operativos': cash_data['egresos'] if cash_complete else None,
            'flujo_operativo': values['flujo_operativo'],
            'saldo_cash': balances[value]['saldo'] if balances[value]['empresas'] == set(companies) and value not in sync_pending else None,
            'promedio_pagos': burn if prior_complete else None,
        })
        coverage_bases = [{'clave': f'pagos_{item:%Y_%m}', 'nombre': 'Pagos operativos del mes cerrado',
            'periodo': f'{item:%Y-%m}', 'valor': float(cash[item]['egresos']) if (
                item in cash and item not in sync_pending and cash[item]['empresas'] == set(companies)
                and item in periods and periods[item].estado == 'CERRADO') else None}
            for item in prior]
        if not cash_complete:
            reason = ('Sincronización ERP pendiente de completar para este mes.' if value in sync_pending
                      else 'Cash sin cobertura completa de las empresas seleccionadas.')
            reasons.update({key: reason for key in ('flujo_operativo', 'conversion_caja', 'cobertura_caja')})
        if values['conversion_caja'] is None:
            reasons.setdefault('conversion_caja', 'Requiere flujo operativo y resultado final positivo del mismo mes y empresas.')
        if values['cobertura_caja'] is None:
            reasons.setdefault('cobertura_caja', 'Requiere saldo Cash real y egresos operativos de los tres meses anteriores cerrados.')
        history.append({'periodo': f'{value:%Y-%m}', 'estado': periods[value].estado if value in periods else 'SIN_ESTADO',
            'provisional': value.year >= 2026 and (value not in periods or periods[value].estado != 'CERRADO'),
            'valores': values, 'motivos': reasons, 'bases': bases, 'bases_cobertura': coverage_bases})
    indicators = []
    for key, label, group, unit, direction, default in INDICATORS:
        setting_key = SETTING_PREFIX + key.upper() if default is not None else None
        target = None
        target_error = None
        if default is not None:
            try:
                target = Decimal(settings.get(setting_key, default).strip().replace(',', '.'))
                if not target.is_finite() or target < 0:
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                target = None
                target_error = f'Objetivo inválido en Setup general: {setting_key}'
        actual = history[-1]['valores'][key]
        status = 'sin_datos' if actual is None else 'sin_objetivo' if target is None else (
            'en_objetivo' if (actual >= target if direction == 'min' else actual <= target) else 'revisar')
        indicators.append({'id': key, 'nombre': label, 'grupo': group, 'unidad': unit,
            'actual': float(actual) if actual is not None else None,
            'objetivo': float(target) if target is not None else None, 'direccion': direction,
            'setting_clave': setting_key, 'objetivo_origen': 'settings' if setting_key in settings else 'inicial',
            'estado': status, 'motivo': history[-1]['motivos'].get(key), 'error_objetivo': target_error,
            'bases': [{'clave': name, 'nombre': BASE_LABELS[name], 'periodo': f'{month:%Y-%m}',
                       'valor': float(history[-1]['bases'][name]) if history[-1]['bases'][name] is not None else None}
                      for name in INDICATOR_BASES[key]] + (history[-1]['bases_cobertura'] if key == 'cobertura_caja' else []),
            'serie': [{'periodo': item['periodo'], 'valor': float(item['valores'][key]) if item['valores'][key] is not None else None,
                       'provisional': item['provisional']} for item in history]})
    report = {'periodo': f'{month:%Y-%m}', 'empresas': companies, 'estado_periodo': history[-1]['estado'],
        'provisional': history[-1]['provisional'], 'indicadores': indicators,
        'fuente': 'Mayor y Cash locales; nominales; mismas empresas seleccionadas.',
        'criterio_caja': 'Proyectos y proyectos socios: inversión. Cheques, compensaciones, sueldos/alquileres socios y venta de inmuebles: operación. Terceros, financiación y diferencias de cambio: excluidos. Solo para estos indicadores, los conceptos pendientes de clasificar se incluyen como Varios operativos, respetando sus cobros y pagos originales.',
        'cobertura': 'Saldo Cash registrado / promedio de pagos operativos de los tres meses anteriores cerrados; no implica fondos libres de restricciones.'}
    if include_details:
        report['detalle_bases'] = build_base_details(ledger[month], grouped_cash, balances[month]['cuentas'], month, fund_codes)
    return report


BALANCE_BASES = {'activo', 'pasivo', 'patrimonio_contable', 'resultados_acumulados',
                 'patrimonio_economico', 'diferencia_patrimonial', 'activos_x', 'pasivos_y'}


def account_contribution(row, amount, source, kind, *, divisor=1):
    """El aporte conserva el signo de la base, que puede invertir el signo ERP."""
    return {'empresa_id': row['empresa_id'], 'cuenta_codigo': row['cuenta_codigo'],
            'descripcion': row.get('cuenta_descripcion') or row.get('descripcion') or f"Cuenta ERP {row['cuenta_codigo']}",
            'periodo': f"{row['periodo_anio']:04d}-{row['periodo_mes']:02d}",
            'origen': source, 'tipo': kind, 'importe_original': float(amount),
            'divisor': divisor, 'importe': float(amount / divisor)}


def build_base_details(ledger_rows, cash_rows, balances, month, fund_codes):
    details = defaultdict(list)
    for row in ledger_rows:
        # Todas las bases contables son aditivas. Reutilizar el mismo cálculo por
        # cuenta evita que el detalle tenga otra clasificación o convención de signos.
        bases = accounting_values([row])[3]
        for key, amount in bases.items():
            if amount:
                details[key].append(account_contribution(row, amount, 'Mayor',
                    'Saldo acumulado' if key in BALANCE_BASES else 'Movimiento del mes'))
    for value in [month] + [shift_month(month, offset) for offset in (-3, -2, -1)]:
        for row in cash_rows[value]:
            amounts = cash_values([row], fund_codes)
            payments, flow = amounts['egresos'], amounts['flujo']
            bases = {'cobros_operativos': flow + payments, 'pagos_operativos': payments, 'flujo_operativo': flow}
            for key, amount in bases.items():
                if not amount:
                    continue
                entry = account_contribution(row, amount, 'Cash', 'Movimiento del mes')
                entry['concepto_cash'] = row['descripcion'] if normalize(row['descripcion']) in CASH_OPERATING else 'Varios operativos'
                if value == month:
                    details[key].append(entry)
                elif key == 'pagos_operativos':
                    details[f'pagos_{value:%Y_%m}'].append(entry)
                    averaged = {**entry, 'divisor': 3, 'importe': float(amount / 3)}
                    details['promedio_pagos'].append(averaged)
    details['saldo_cash'] = balances
    return details


def get_business_health_detail(session, *, period, base_key, company_ids=None):
    if base_key not in BASE_LABELS and not re.fullmatch(r'pagos_\d{4}_\d{2}', base_key):
        raise ValueError('Concepto de indicador inválido')
    report = get_business_health(session, period=period, company_ids=company_ids, include_details=True)
    base = next((base for indicator in report['indicadores'] for base in indicator['bases']
                 if base['clave'] == base_key), None)
    if base is None:
        raise ValueError('El concepto no pertenece al período consultado')
    # No exponer composiciones parciales como si explicaran una base no disponible.
    accounts = report['detalle_bases'].get(base_key, []) if base['valor'] is not None else []
    accounts = sorted(accounts, key=lambda row: (row['periodo'], row['empresa_id'], row['cuenta_codigo'], row.get('concepto_cash', '')))
    return {**base, 'empresas': report['empresas'], 'periodo_consulta': report['periodo'],
            'cuentas': accounts, 'disponible': base['valor'] is not None,
            'criterio': 'Los importes son aportes con el signo utilizado en el cálculo. En promedios, cada pago aporta un tercio de su importe original.'}


def _cash_period_filter(months):
    from sqlalchemy import or_
    return or_(*((ErpCashSaldo.periodo_anio == value.year) & (ErpCashSaldo.periodo_mes == value.month) for value in months))

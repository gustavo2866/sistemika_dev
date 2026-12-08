"""Consulta mensual del Mayor local por clasificación contable."""
from datetime import date, timedelta
from decimal import Decimal
import json

from sqlalchemy import func, or_
from sqlmodel import select

from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.actualizacion import ErpActualizacionPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpSubrubroContable, ErpAnalisisContable
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services.erp_sync_guard import require_current_books
from app.services.erp_actualizacion_csv import texto_sql


AMOUNTS = ('saldo_inicial', 'debe', 'haber', 'saldo_final')
DIMENSIONS = ('tipo_subcuenta', 'nro_subcuenta', 'centro_costo')


def _dimension_columns(model):
    return tuple(func.nullif(texto_sql(getattr(model, name)), '0')
                 if name == 'nro_subcuenta' else texto_sql(getattr(model, name))
                 for name in DIMENSIONS)


def resolve_period(session, value=None):
    if value:
        try:
            return date.fromisoformat(value + '-01')
        except (ValueError, TypeError):
            raise ValueError('Período inválido: usar YYYY-MM') from None
    periods = session.exec(select(ErpCashPeriodo).where(
        ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.fecha_periodo >= date(2026, 1, 1),
        ErpCashPeriodo.estado.in_(['ABIERTO', 'EN_CIERRE']),
    ).order_by(ErpCashPeriodo.fecha_periodo)).all()
    closing = [p for p in periods if p.estado == 'EN_CIERRE']
    if len(closing) > 1:
        raise ValueError('Hay más de un período en cierre; revisar los estados')
    selected = closing[0] if closing else next(iter(periods), None)
    if selected is None:
        raise ValueError('No hay un período operativo vigente')
    return selected.fecha_periodo


def _require_books(session, month, company_ids):
    if company_ids is None:
        require_current_books(session, month, month)
        return
    if not company_ids:
        raise ValueError('Seleccionar al menos una empresa')
    pending = session.exec(select(ErpActualizacionPeriodo).where(
        ErpActualizacionPeriodo.empresa_id.in_(company_ids),
        ErpActualizacionPeriodo.fecha_periodo == month,
        ErpActualizacionPeriodo.mayor_vigente == False)).first()
    if pending:
        raise ValueError(f'Mayor pendiente de empresa {pending.empresa_id}, {month:%Y-%m}')


def get_panel(session, *, period=None, company_ids=None, include_analysis=False):
    month = resolve_period(session, period)
    _require_books(session, month, company_ids)
    dimensions = _dimension_columns(ErpLibroMayor)
    stmt = select(
        ErpLibroMayor.cuenta_codigo, ErpCuenta.id.label('cuenta_id'), ErpCuenta.cod_cuenta, ErpCuenta.descripcion, ErpCuenta.tipo,
        *(column.label(name) for column, name in zip(dimensions, DIMENSIONS)),
        ErpRubroContable.id.label('rubro_id'), ErpRubroContable.nombre.label('rubro_nombre'),
        ErpSubrubroContable.id.label('subrubro_id'), ErpSubrubroContable.nombre.label('subrubro_nombre'),
        ErpAnalisisContable.id.label('analisis_id'), ErpAnalisisContable.nombre.label('analisis_nombre'),
        *(func.sum(field).label(name) for field, name in zip(
            (ErpLibroMayor.saldo_anterior, ErpLibroMayor.total_debe,
             ErpLibroMayor.total_haber, ErpLibroMayor.saldo_acumulado), AMOUNTS)),
    ).select_from(ErpLibroMayor).outerjoin(ErpCuenta,
        (ErpCuenta.nro_cuenta == ErpLibroMayor.cuenta_codigo) & ErpCuenta.deleted_at.is_(None),
    ).outerjoin(ErpRubroContable, ErpRubroContable.id == ErpCuenta.rubro_contable_id
    ).outerjoin(ErpSubrubroContable, ErpSubrubroContable.id == ErpCuenta.subrubro_contable_id
    ).outerjoin(ErpAnalisisContable, ErpAnalisisContable.id == ErpCuenta.analisis_id
    ).where(ErpLibroMayor.deleted_at.is_(None), ErpLibroMayor.nivel == 'subcuenta',
            ErpLibroMayor.periodo_anio == month.year, ErpLibroMayor.periodo_mes == month.month
    ).group_by(ErpLibroMayor.cuenta_codigo, ErpCuenta.id, ErpCuenta.cod_cuenta, ErpCuenta.descripcion, ErpCuenta.tipo,
        ErpRubroContable.id, ErpRubroContable.nombre, ErpSubrubroContable.id, ErpSubrubroContable.nombre,
        ErpAnalisisContable.id, ErpAnalisisContable.nombre,
        *dimensions,
    ).order_by(ErpCuenta.cod_cuenta, ErpLibroMayor.cuenta_codigo, *dimensions)
    if company_ids is not None:
        stmt = stmt.where(ErpLibroMayor.empresa_id.in_(company_ids))
    root = {'id': 'total', 'label': 'Total', 'level': 'total', 'cuentas': [], 'children': [],
            **{name: Decimal(0) for name in AMOUNTS}}
    nodes = {}
    for row in session.execute(stmt).mappings():
        number = row['cuenta_codigo']
        scope = {name: row[name] for name in DIMENSIONS}
        dimension_label = (f"Tipo {scope['tipo_subcuenta'] or '—'} · "
                           f"Nro. {scope['nro_subcuenta'] or '—'} · "
                           f"CC {scope['centro_costo'] or '—'}")
        path = (
            ('tipo', row['tipo'] or 'Sin tipo', row['tipo'] or 'Sin tipo'),
            ('rubro', row['rubro_id'], row['rubro_nombre'] or 'Sin rubro contable'),
            ('subrubro', row['subrubro_id'], row['subrubro_nombre'] or 'Sin subrubro contable'),
            *((('analisis', row['analisis_id'], row['analisis_nombre'] or 'Sin análisis'),) if include_analysis else ()),
            ('cuenta', number, f"{number} · {row['descripcion'] or 'Sin nombre'}"),
            ('subcuenta', json.dumps(scope, ensure_ascii=True), dimension_label),
        )
        parent = root
        for level, key, label in path:
            node_id = f"{parent['id']}/{level}:{key}"
            if node_id not in nodes:
                nodes[node_id] = {'id': node_id, 'label': label, 'level': level,
                    'codigo': row['cod_cuenta'] if level == 'cuenta' else None,
                    'cuenta_id': row['cuenta_id'] if level == 'cuenta' else None,
                    'dimensiones': scope if level == 'subcuenta' else None,
                    'cuentas': [], 'children': [], **{name: Decimal(0) for name in AMOUNTS}}
                parent['children'].append(nodes[node_id])
            node = nodes[node_id]
            if number not in node['cuentas']:
                node['cuentas'].append(number)
            for name in AMOUNTS:
                node[name] += row[name] or Decimal(0)
            parent = node
        if number not in root['cuentas']:
            root['cuentas'].append(number)
        for name in AMOUNTS:
            root[name] += row[name] or Decimal(0)
    order = {'Activo': 0, 'Pasivo': 1, 'Patrimonio': 2, 'Resultado': 3, 'Sin tipo': 4}
    root['children'].sort(key=lambda n: order.get(n['label'], 5))
    def serialize(node):
        return {**node, **{name: float(node[name]) for name in AMOUNTS},
                'children': [serialize(child) for child in node['children']]}
    return {'periodo': f'{month:%Y-%m}', 'total': serialize(root),
            'signo_haber': 'Se conserva el signo contable: saldo final = inicial + debe + haber.'}


def get_detail(session, *, period, accounts, side, company_ids=None, dimensions=None, include_opening=False):
    month = resolve_period(session, period)
    if side not in ('debe', 'haber', 'neto') or not accounts:
        raise ValueError('Indicar cuentas y columna debe, haber o neto')
    if include_opening and side != 'neto':
        raise ValueError('El detalle de saldo requiere columna neto')
    _require_books(session, month, company_ids)
    amount = ErpLibroDiario.debe + ErpLibroDiario.haber if side == 'neto' else getattr(ErpLibroDiario, side)
    opening_stmt = select(func.sum(ErpLibroMayor.saldo_anterior)).where(
        ErpLibroMayor.deleted_at.is_(None), ErpLibroMayor.nivel == 'subcuenta',
        ErpLibroMayor.periodo_anio == month.year, ErpLibroMayor.periodo_mes == month.month,
        ErpLibroMayor.cuenta_codigo.in_(accounts))
    stmt = select(ErpLibroDiario).where(
        ErpLibroDiario.deleted_at.is_(None), ErpLibroDiario.periodo_anio == month.year,
        ErpLibroDiario.periodo_mes == month.month, ErpLibroDiario.cuenta_codigo.in_(accounts), amount != 0,
    ).order_by(ErpLibroDiario.fecha, ErpLibroDiario.empresa_id,
               ErpLibroDiario.nro_asiento, ErpLibroDiario.nro_renglon, ErpLibroDiario.id)
    if company_ids is not None:
        stmt = stmt.where(ErpLibroDiario.empresa_id.in_(company_ids))
        opening_stmt = opening_stmt.where(ErpLibroMayor.empresa_id.in_(company_ids))
    if dimensions is not None:
        if (not isinstance(dimensions, dict) or set(dimensions) != set(DIMENSIONS)
                or any(value is not None and not isinstance(value, str) for value in dimensions.values())):
            raise ValueError('Dimensiones de subcuenta inválidas')
        for name, column, opening_column in zip(DIMENSIONS, _dimension_columns(ErpLibroDiario), _dimension_columns(ErpLibroMayor)):
            value = dimensions[name]
            stmt = stmt.where(column.is_(None) if value is None else column == value)
            opening_stmt = opening_stmt.where(opening_column.is_(None) if value is None else opening_column == value)
    rows = session.exec(stmt).all()
    def row_amount(row):
        return row.debe + row.haber if side == 'neto' else getattr(row, side)
    opening = (session.exec(opening_stmt).one() or Decimal(0)) if include_opening else Decimal(0)
    return {'periodo': f'{month:%Y-%m}', 'movement_count': len(rows),
        **({'saldo_inicial': float(opening)} if include_opening else {}),
        'total': float(opening + sum((row_amount(row) for row in rows), Decimal(0))),
        'movements': [{**{name: getattr(row, name) for name in (
            'id', 'empresa_id', 'fecha', 'tipo_asiento', 'nro_asiento', 'nro_renglon',
            'cuenta_codigo', 'tipo_subcuenta', 'nro_subcuenta', 'descripcion', 'debe', 'haber')},
            'importe': row_amount(row), 'cuenta_cash_id': None, 'cuenta_cash_nombre': None} for row in rows]}


def get_patrimonial_panel(session, *, period=None, company_ids=None):
    return _get_comparative_panel(session, period=period, company_ids=company_ids)


def get_resultados_panel(session, *, period=None, company_ids=None, acumulado=False):
    return _get_comparative_panel(session, period=period, company_ids=company_ids, resultados=True, acumulado=acumulado)


def _get_comparative_panel(session, *, period=None, company_ids=None, resultados=False, acumulado=False):
    """Comparativo de saldos contables, sin recalcular ni modificar libros."""
    month = resolve_period(session, period)
    months = [month]
    for _ in range(3):
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    keys = [f'{value:%Y-%m}' for value in months]
    windows = [[date(value.year, m, 1) for m in range(1, value.month + 1)]
               if acumulado else [value] for value in months]
    source_months = sorted({value for window in windows for value in window})
    panels = [get_panel(session, period=f'{value:%Y-%m}', company_ids=company_ids,
                        include_analysis=resultados) for value in source_months]
    coverage_stmt = select(ErpLibroMayor.empresa_id, ErpLibroMayor.periodo_anio, ErpLibroMayor.periodo_mes).where(
        ErpLibroMayor.deleted_at.is_(None), ErpLibroMayor.nivel == 'subcuenta',
        or_(*((ErpLibroMayor.periodo_anio == value.year) & (ErpLibroMayor.periodo_mes == value.month)
              for value in source_months)),
    ).distinct()
    if company_ids is not None:
        coverage_stmt = coverage_stmt.where(ErpLibroMayor.empresa_id.in_(company_ids))
    coverage = list(session.exec(coverage_stmt).all())
    companies = [{company for company, year, m in coverage if (year, m) == (value.year, value.month)}
                 for value in source_months]
    expected = set(company_ids) if company_ids is not None else set().union(*companies)
    presence = dict(zip(source_months, companies))
    missing = [sorted(set().union(*(expected - presence[value] for value in window))) for window in windows]
    available = [all(bool(presence[value]) for value in window) and not absent
                 for window, absent in zip(windows, missing)]
    metadata = [{'periodo': keys[i], 'periodo_anterior': keys[i - 1], 'actual': i == 3,
        'comparacion_disponible': available[i] and available[i - 1],
        'hay_mayor_actual': available[i] if acumulado else bool(presence[months[i]]),
        'hay_mayor_anterior': available[i - 1] if acumulado else bool(presence[months[i - 1]]),
        'empresas_sin_mayor_actual': missing[i], 'empresas_sin_mayor_anterior': missing[i - 1]}
        for i in range(1, 4)]

    def merge(node_lists):
        maps = [{node['id']: node for node in nodes} for nodes in node_lists]
        result = []
        for node_id in dict.fromkeys(key for mapping in reversed(maps) for key in mapping):
            entries = [mapping.get(node_id) for mapping in maps]
            source = next(node for node in reversed(entries) if node)
            amounts = {value: (-(Decimal(str(node['debe'])) + Decimal(str(node['haber'])))
                         if resultados else Decimal(str(node['saldo_final']))) if node else Decimal(0)
                       for value, node in zip(source_months, entries)}
            balances = [sum((amounts[value] for value in window), Decimal(0)) for window in windows]
            values = {}
            for i in range(1, 4):
                delta = balances[i] - balances[i - 1]
                comparable = available[i] and available[i - 1]
                values[keys[i]] = {
                    'saldo_neto': float(balances[i]) if available[i] else None,
                    'saldo_anterior': float(balances[i - 1]) if available[i - 1] else None,
                    'variacion_neta': float(delta) if comparable else None,
                    'variacion_porcentual': float(delta / abs(balances[i - 1]) * 100)
                        if comparable and balances[i - 1] else None,
                }
            result.append({**source, **values[keys[-1]], 'periodos': values,
                'cuentas': sorted({account for node in entries if node for account in node['cuentas']}),
                'children': merge([node['children'] if node else [] for node in entries])})
        return result

    allowed = ('Resultado',) if resultados else ('Activo', 'Pasivo', 'Patrimonio')
    nodes = merge([[n for n in panel['total']['children'] if n['label'] in allowed] for panel in panels])
    for label in allowed:
        if not any(node['label'] == label for node in nodes):
            values = {keys[i]: {'saldo_neto': 0 if available[i] else None,
                'saldo_anterior': 0 if available[i - 1] else None,
                'variacion_neta': 0 if available[i] and available[i - 1] else None,
                'variacion_porcentual': None} for i in range(1, 4)}
            nodes.append({'id': f'total/tipo:{label}', 'label': label, 'level': 'tipo', 'children': [],
                'cuentas': [], **{name: 0 for name in AMOUNTS},
                **values[keys[-1]], 'periodos': values})
    nodes.sort(key=lambda node: allowed.index(node['label']))
    unclassified = sorted({account for panel in panels[1:] for node in panel['total']['children']
                           if node['label'] not in ('Activo', 'Pasivo', 'Patrimonio', 'Resultado') for account in node['cuentas']})
    return {**metadata[-1], 'periodos': metadata,
        'cuentas_sin_tipo': unclassified,
        'total': {**panels[-1]['total'], 'children': nodes},
        'signo_haber': (('Acumulado anual desde enero, en millones (M). ' if acumulado else 'Importes mensuales en millones (M). ')
            + 'Resultado = −(Debe + Haber): ingresos positivos y egresos negativos. '
            + ('Cada variación compara acumulados anuales; base cero: —.' if acumulado else
               'Cada variación compara resultados mensuales; base cero: —.')) if resultados else
            'Importes históricos en millones (M). Se conserva el signo del Mayor. '
            'Cada variación compara contra el mes anterior; base cero: —. '
            'Patrimonio no incorpora resultados sin cierre.'}


def get_resultados_detail(session, *, period, accounts, company_ids=None, dimensions=None, compare_previous=False, acumulado=False):
    month = resolve_period(session, period)
    result_accounts = session.exec(select(ErpCuenta.nro_cuenta).where(
        ErpCuenta.deleted_at.is_(None), ErpCuenta.tipo == 'Resultado', ErpCuenta.nro_cuenta.in_(accounts))).all()
    if not result_accounts:
        raise ValueError('Seleccionar cuentas de tipo Resultado')
    def movements_for(value):
        months = [date(value.year, m, 1) for m in range(1, value.month + 1)] if acumulado else [value]
        return [row for item in months for row in get_detail(session, period=f'{item:%Y-%m}',
            accounts=result_accounts, side='neto', company_ids=company_ids, dimensions=dimensions)['movements']]
    current = movements_for(month)
    movements = []
    if compare_previous:
        previous = (month - timedelta(days=1)).replace(day=1)
        prior = movements_for(previous)
        movements.extend({**row, 'descripcion': f"Mes anterior (resta) · {row['descripcion'] or ''}"}
                         for row in prior)
    movements.extend({**row, 'importe': -row['importe'],
        **({'descripcion': f"Mes seleccionado · {row['descripcion'] or ''}"} if compare_previous else {})}
        for row in current)
    return {'periodo': f'{month:%Y-%m}', 'movement_count': len(movements), 'movements': movements,
        'total': float(sum((Decimal(str(row['importe'])) for row in movements), Decimal(0)))}

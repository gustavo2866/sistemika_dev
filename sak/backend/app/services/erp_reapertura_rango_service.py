"""Coordina reaperturas descendentes, confirmando una transacción por mes."""
from datetime import date

from sqlalchemy import or_
from sqlmodel import select

from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.presupuesto import ErpPresupuesto
from app.services.cash_projection_configuration import lock_projection_configuration
from app.services.erp_actualizacion_csv import meses, periodo
from app.services.erp_periodo_reapertura_service import accounting_budget_actuals, reabrir_periodo
from app.services.erp_sync_guard import protect_sync


def ultimo_procesado(session):
    """Incluye datos reales aun si faltan los indicadores del período."""
    candidates = []
    for model in (ErpLibroDiario, ErpLibroMayor, ErpCashDiario, ErpCashSaldo):
        row = session.exec(select(model.periodo_anio, model.periodo_mes).where(
            model.deleted_at.is_(None), model.periodo_anio >= 2026,
        ).order_by(model.periodo_anio.desc(), model.periodo_mes.desc()).limit(1)).first()
        if row:
            candidates.append(date(row[0], row[1], 1))
    for field, conditions in (
        (ErpPresupuesto.fecha, [ErpPresupuesto.deleted_at.is_(None), accounting_budget_actuals()]),
        (ErpActualizacionPeriodo.fecha_periodo, [ErpActualizacionPeriodo.deleted_at.is_(None),
                                               ErpActualizacionPeriodo.mayor_vigente == True]),
        (ErpCashPeriodo.fecha_periodo, [ErpCashPeriodo.deleted_at.is_(None), or_(
            ErpCashPeriodo.estado != 'ABIERTO', ErpCashPeriodo.diario_cash_importado == True,
            ErpCashPeriodo.mayor_cash_importado == True, ErpCashPeriodo.movimientos_count > 0,
            ErpCashPeriodo.saldos_count > 0, ErpCashPeriodo.ultima_sincronizacion.is_not(None))]),
    ):
        value = session.exec(select(field).where(field >= date(2026, 1, 1), *conditions)
                             .order_by(field.desc()).limit(1)).first()
        if value:
            candidates.append(value.replace(day=1))
    return max(candidates) if candidates else None


def _guard(session):
    protect_sync(session, lock=True)
    lock_projection_configuration(session)
    if session.exec(select(ErpActualizacion.id).where(ErpActualizacion.estado == 'EJECUTANDO')).first():
        raise ValueError('Hay una Actualización ERP en curso')


def alcance_reapertura(session, desde=None):
    _guard(session)
    end = ultimo_procesado(session)
    if end is None:
        raise ValueError('No hay períodos procesados desde enero de 2026')
    if desde:
        start = periodo(desde)
    else:
        start = session.exec(select(ErpCashPeriodo.fecha_periodo).where(
            ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.estado == 'CERRADO',
            ErpCashPeriodo.fecha_periodo >= date(2026, 1, 1),
        ).order_by(ErpCashPeriodo.fecha_periodo.desc()).limit(1)).first()
        if start is None:
            raise ValueError('No hay períodos cerrados desde enero de 2026; seleccioná Desde para continuar')
    if start > end:
        raise ValueError('Desde no puede superar el último período procesado')
    months = list(meses(start, end))
    existing = set(session.exec(select(ErpCashPeriodo.fecha_periodo).where(
        ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.fecha_periodo.in_(months))).all())
    missing = [f'{m:%Y-%m}' for m in months if m not in existing]
    if missing:
        raise ValueError('Faltan períodos locales: ' + ', '.join(missing))
    return {'periodo_desde': f'{start:%Y-%m}', 'periodo_hasta': f'{end:%Y-%m}',
            'periodos': [f'{m:%Y-%m}' for m in reversed(months)]}


def reabrir_rango(session, desde, hasta):
    try:
        scope = alcance_reapertura(session, desde)
        if periodo(hasta) != periodo(scope['periodo_hasta']):
            raise ValueError('Cambió el último período procesado; revisar y confirmar nuevamente')
    except Exception:
        session.rollback()
        raise
    completed = []
    for index, month in enumerate(scope['periodos']):
        try:
            # Cada commit libera los bloqueos: volver a validar antes del mes siguiente.
            _guard(session)
            latest = ultimo_procesado(session)
            if latest and latest > periodo(month):
                raise ValueError('Hay un período posterior procesado; revisar el alcance')
            result = reabrir_periodo(session, month, auto_commit=False)
            session.commit()
            completed.append(result)
        except Exception as exc:
            session.rollback()
            return {**scope, 'estado': 'ERROR', 'completados': completed,
                    'pendientes': scope['periodos'][index:], 'error': str(exc)}
    return {**scope, 'estado': 'COMPLETA', 'completados': completed, 'pendientes': [], 'error': None}

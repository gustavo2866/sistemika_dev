"""Transiciones del período operativo durante la sincronización ERP."""
from datetime import date
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

from app.models.base import current_utc_time
from app.models.erp.cash_periodo import ErpCashPeriodo, validate_dollar_rate
from app.services.cash_projection_configuration import lock_projection_configuration
from app.services.cash_projection_horizon import (
    HISTORY_START, PROJECTION_MONTHS, ensure_projection_horizon, month_range, shift_month,
)
from app.models.erp.libro_diario_sync import parse_periodo


def _target_period(session: Session, month: date) -> ErpCashPeriodo:
    rows = session.exec(select(ErpCashPeriodo).where(
        ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.fecha_periodo >= HISTORY_START,
    ).order_by(ErpCashPeriodo.fecha_periodo).with_for_update()).all()
    closing = [row for row in rows if row.estado == "EN_CIERRE"]
    if len(closing) > 1:
        raise ValueError("Ya existe otro período en cierre; revisar los estados antes de sincronizar.")
    first = closing[0] if closing else next((row for row in rows if row.estado == "ABIERTO"), None)
    if first is None or first.fecha_periodo != month:
        expected = (f"El período vigente es {first.fecha_periodo:%Y-%m} ({first.estado.replace('_', ' ')})."
                    if first else "No hay un período abierto o en cierre disponible.")
        raise ValueError(f"Se solicitó procesar {month:%Y-%m}. {expected} "
                         "Solo se puede sincronizar o cerrar el primer período no cerrado. "
                         "Cerrá la confirmación y revisá el período actualizado.")
    if any(row.estado == "EN_CIERRE" and row.fecha_periodo != month for row in rows):
        raise ValueError("Ya existe otro período en cierre; revisar los estados antes de sincronizar.")
    return first


def begin_cash_sync(session: Session, period: str, *, cotizacion_dolar=None) -> dict:
    from app.services.erp_sync_guard import protect_sync
    protect_sync(session, lock=True)
    month = date(*parse_periodo(period), 1)
    dollar_rate = validate_dollar_rate(cotizacion_dolar)
    try:
        lock_projection_configuration(session)
        target = _target_period(session, month)
        current_month = current_utc_time().astimezone(ZoneInfo("America/Argentina/Buenos_Aires")).date().replace(day=1)
        changed = False
        if target.estado == "ABIERTO" and month < current_month:
            target.estado = "EN_CIERRE"
            changed = True
        if dollar_rate is not None and target.cotizacion_dolar != dollar_rate:
            target.cotizacion_dolar = dollar_rate
            changed = True
        if changed:
            target.updated_at = current_utc_time()
            target.version += 1
            session.add(target)
        session.commit()
        return {"periodo": month.strftime("%Y-%m"), "estado": target.estado}
    except Exception:
        session.rollback()
        raise


def close_cash_sync_period(session: Session, month: date) -> dict:
    """El llamador confirma el cierre junto con Cash y el nuevo horizonte."""
    lock_projection_configuration(session)
    target = _target_period(session, month)
    if target.estado != "EN_CIERRE":
        raise ValueError("El período debe estar en cierre para finalizar su sincronización.")
    if not target.diario_cash_importado or not target.mayor_cash_importado:
        raise ValueError("Para cerrar el período deben haberse importado ambos libros desde ERP.")
    target.estado = "CERRADO"
    target.cerrado_en = current_utc_time()
    target.updated_at = target.cerrado_en
    target.version += 1
    session.add(target)
    start = shift_month(month, 1)
    end = shift_month(start, PROJECTION_MONTHS - 1)
    existing = set(session.exec(select(ErpCashPeriodo.fecha_periodo).where(
        ErpCashPeriodo.deleted_at.is_(None), ErpCashPeriodo.fecha_periodo >= start,
        ErpCashPeriodo.fecha_periodo <= end,
    )).all())
    session.add_all(ErpCashPeriodo(fecha_periodo=period, estado="ABIERTO")
        for period in month_range(start, end) if period not in existing)
    session.flush()
    following = session.exec(select(ErpCashPeriodo).where(
        ErpCashPeriodo.fecha_periodo == start, ErpCashPeriodo.deleted_at.is_(None),
    ).with_for_update()).one()
    current_month = current_utc_time().astimezone(ZoneInfo("America/Argentina/Buenos_Aires")).date().replace(day=1)
    if (following.estado == "ABIERTO" and start < current_month
            and following.diario_cash_importado and following.mayor_cash_importado):
        following.estado = "EN_CIERRE"
        following.updated_at = current_utc_time()
        following.version += 1
        session.add(following)
        session.flush()
    horizon = ensure_projection_horizon(session)
    return {"periodo_cerrado": month.strftime("%Y-%m"), "horizonte": horizon}

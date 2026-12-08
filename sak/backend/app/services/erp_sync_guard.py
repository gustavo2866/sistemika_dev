"""Exclusión entre sincronización persistida y escrituras independientes."""
from contextvars import ContextVar

from sqlalchemy import inspect, text
from sqlmodel import select

from app.models.erp.sincronizacion import ErpSincronizacion
from app.models.erp.actualizacion import ErpActualizacionPeriodo


sync_worker = ContextVar("erp_sync_worker", default=None)


def sync_mutex(session):
    if session.get_bind().dialect.name == 'postgresql':
        session.execute(text('SELECT pg_advisory_xact_lock(821670431)'))


def protect_sync(session, *, lock=False):
    if lock:
        sync_mutex(session)
    # Compatibilidad con herramientas de carga inicial y esquemas de pruebas previos.
    if not inspect(session.connection()).has_table("erp_sincronizaciones"):
        return
    query = select(ErpSincronizacion).where(
        ErpSincronizacion.estado.in_(["PENDIENTE", "EJECUTANDO", "ERROR"]))
    if lock:
        query = query.with_for_update()
    run = session.exec(query).first()
    if run is None:
        return
    owner = sync_worker.get()
    if owner != (run.id, run.worker_token) or run.estado != "EJECUTANDO":
        raise ValueError(f"Sincronización ERP {run.id} {run.estado}: completar o reanudar antes de modificar sus datos")


def require_current_books(session, start, end):
    if not inspect(session.connection()).has_table('erp_actualizaciones_periodos'):
        return
    pending = session.exec(select(ErpActualizacionPeriodo).where(
        ErpActualizacionPeriodo.empresa_id.in_((1, 2, 5)),
        ErpActualizacionPeriodo.fecha_periodo >= start,
        ErpActualizacionPeriodo.fecha_periodo <= end,
        ErpActualizacionPeriodo.mayor_vigente == False)).first()
    if pending:
        raise ValueError(f'Mayor pendiente de empresa {pending.empresa_id}, {pending.fecha_periodo:%Y-%m}')


def protect_sync_connection(connection):
    """Mismo bloqueo para la entrada histórica de presupuesto que usa psycopg local."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(821670431)')
        cursor.execute("SELECT to_regclass('public.erp_sincronizaciones')")
        if cursor.fetchone()[0] is None:
            return
        cursor.execute("SELECT id,worker_token,estado FROM public.erp_sincronizaciones "
                       "WHERE estado IN ('PENDIENTE','EJECUTANDO','ERROR') FOR UPDATE")
        row = cursor.fetchone()
        if row and (sync_worker.get() != (row[0], row[1]) or row[2] != 'EJECUTANDO'):
            raise ValueError(f'Sincronización ERP {row[0]} {row[2]}: completar o reanudar antes de actualizar presupuesto')

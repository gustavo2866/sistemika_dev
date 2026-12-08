"""Reinicio de un solo período; las validaciones de alcance pertenecen al llamador."""
from sqlalchemy import case, delete, func, or_, update
from sqlmodel import select

from app.models.base import current_utc_time
from app.models.erp.actualizacion import ErpActualizacionPeriodo
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.erp.rubro import ErpRubro
from app.services.erp_actualizacion_csv import periodo, siguiente


def income_account_ids():
    """Misma distinción entre ingresos contables y manuales que usa presupuesto."""
    return select(ErpCuenta.id).join(ErpRubro, ErpRubro.id == ErpCuenta.rubro_id).where(
        func.lower(func.trim(ErpRubro.nombre)) == 'ingresos')


def accounting_budget_actuals():
    return or_(func.coalesce(ErpPresupuesto.real_egreso, 0) != 0,
        ErpPresupuesto.erp_cuenta_id.in_(income_account_ids())
        & (func.coalesce(ErpPresupuesto.real_ingreso, 0) != 0))


def reabrir_periodo(session, period, *, auto_commit=True):
    """Vacía los reales de todas las empresas del mes y lo deja ABIERTO.

    No confirma alcance, consulta meses posteriores, modifica proyecciones ni
    controla ejecuciones activas. El nivel superior debe validarlos antes.
    auto_commit=False permite confirmar junto con las operaciones del llamador.
    """
    month = periodo(period)
    try:
        target = session.exec(select(ErpCashPeriodo).where(
            ErpCashPeriodo.fecha_periodo == month, ErpCashPeriodo.deleted_at.is_(None),
        ).with_for_update()).one_or_none()
        if target is None:
            raise ValueError(f'El período {month:%Y-%m} no existe')
        now = current_utc_time()
        # Los triggers permiten borrar datos únicamente después de reabrir su mes.
        # Este cambio aún no se confirma y se revierte con cualquier fallo posterior.
        target.estado = 'ABIERTO'
        target.cerrado_en = target.cerrado_por_id = target.ultima_sincronizacion = None
        target.diario_cash_importado = target.mayor_cash_importado = False
        target.movimientos_count = target.saldos_count = 0
        target.updated_at = now
        target.version += 1
        session.add(target)
        session.flush()

        result = {'periodo': f'{month:%Y-%m}', 'estado': 'ABIERTO'}
        # Eliminar primero los derivados para respetar las referencias a sus libros.
        for model, key in (
            (ErpCashDiario, 'cash_movimientos_eliminados'),
            (ErpCashSaldo, 'cash_saldos_eliminados'),
            (ErpLibroDiario, 'diario_eliminados'),
            (ErpLibroMayor, 'mayor_eliminados'),
        ):
            removed = session.execute(delete(model).where(
                model.periodo_anio == month.year, model.periodo_mes == month.month))
            result[key] = removed.rowcount

        budgets = session.execute(update(ErpPresupuesto).where(
            ErpPresupuesto.fecha >= month, ErpPresupuesto.fecha < siguiente(month),
            ErpPresupuesto.deleted_at.is_(None), accounting_budget_actuals(),
        ).values(real_egreso=0, real_ingreso=case(
            (ErpPresupuesto.erp_cuenta_id.in_(income_account_ids()), 0),
            else_=ErpPresupuesto.real_ingreso), updated_at=now, version=ErpPresupuesto.version + 1)
            .execution_options(synchronize_session=False))
        result['presupuestos_actualizados'] = budgets.rowcount
        markers = session.execute(update(ErpActualizacionPeriodo).where(
            ErpActualizacionPeriodo.fecha_periodo == month,
            ErpActualizacionPeriodo.deleted_at.is_(None), ErpActualizacionPeriodo.mayor_vigente == True,
        ).values(mayor_vigente=False, updated_at=now, version=ErpActualizacionPeriodo.version + 1))
        result['marcas_mayor_invalidadas'] = markers.rowcount
        session.flush()
        if auto_commit:
            session.commit()
        session.expire_all()
        return result
    except Exception:
        session.rollback()
        raise

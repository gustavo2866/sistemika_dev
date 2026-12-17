"""Clasificación operativa y presupuesto desde libros y maestros locales."""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, update
from sqlmodel import select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.erp.rubro import ErpRubro
from app.models.proyecto import Proyecto
from app.models.base import current_utc_time
from app.services.erp_actualizacion_csv import meses, siguiente, texto, texto_sql


EMPRESAS = (1, 2, 5)


def classify_books(session, start, end):
    """Obra depende de la imputacion al centro de costo de un proyecto local."""
    centers = {str(c) for c in session.exec(select(Proyecto.centro_costo).where(
        Proyecto.deleted_at.is_(None), Proyecto.centro_costo.is_not(None), Proyecto.centro_costo != 0))}
    count = 0
    session.flush()
    now = current_utc_time()
    for model in (ErpLibroDiario, ErpLibroMayor):
        scope = (model.empresa_id.in_(EMPRESAS), model.deleted_at.is_(None),
                 ((model.periodo_anio > start.year) | ((model.periodo_anio == start.year) & (model.periodo_mes >= start.month))),
                 ((model.periodo_anio < end.year) | ((model.periodo_anio == end.year) & (model.periodo_mes <= end.month))))
        count += session.exec(select(func.count()).select_from(model).where(*scope)).one()
        is_work = func.coalesce(texto_sql(model.centro_costo).in_(centers), False)
        session.execute(update(model).where(*scope, model.es_obra.is_distinct_from(is_work))
            .values(es_obra=is_work, updated_at=now, version=model.version + 1)
            .execution_options(synchronize_session=False))
    for row in list(session.identity_map.values()):
        if isinstance(row, (ErpLibroDiario, ErpLibroMayor)):
            session.expire(row)
    session.commit()
    return {'filas': count}


def update_budget(session, month):
    """Reales solo de cuentas Resultado; conservar ingreso manual de gestion."""
    accounts = {a.nro_cuenta: a for a in session.exec(select(ErpCuenta).where(ErpCuenta.deleted_at.is_(None)))}
    income = {r.id for r in session.exec(select(ErpRubro)) if (r.nombre or '').strip().lower() == 'ingresos'}
    projects = defaultdict(list)
    for project in session.exec(select(Proyecto).where(Proyecto.deleted_at.is_(None))):
        if project.centro_costo:
            projects[str(project.centro_costo)].append(project.id)
    totals = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for row in session.exec(select(ErpLibroDiario).where(
            ErpLibroDiario.empresa_id.in_(EMPRESAS), ErpLibroDiario.periodo_anio == month.year,
            ErpLibroDiario.periodo_mes == month.month, ErpLibroDiario.es_obra == True,
            ErpLibroDiario.deleted_at.is_(None))):
        account = accounts.get(row.cuenta_codigo)
        if account is None or account.tipo != 'Resultado':
            continue
        for project_id in projects.get(texto(row.centro_costo), []):
            amounts = totals[(project_id, account.id)]
            if account.rubro_id in income:
                amounts[0] -= row.debe + row.haber
            else:
                amounts[1] += row.debe + row.haber
    income_accounts = {a.id for a in accounts.values() if a.rubro_id in income}
    result_accounts = {a.id for a in accounts.values() if a.tipo == 'Resultado'}
    existing = session.exec(select(ErpPresupuesto).where(ErpPresupuesto.fecha >= month,
        ErpPresupuesto.fecha < siguiente(month), ErpPresupuesto.deleted_at.is_(None))).all()
    found, updated = set(), 0
    for row in existing:
        key = row.proyecto_id, row.erp_cuenta_id
        amounts = totals.get(key, (Decimal(0), Decimal(0)))
        if row.erp_cuenta_id not in result_accounts:
            row.real_ingreso = Decimal(0)
        elif row.erp_cuenta_id in income_accounts:
            row.real_ingreso = amounts[0]
        row.real_egreso = amounts[1]
        row.version += 1
        row.updated_at = current_utc_time()
        session.add(row)
        found.add(key)
        updated += 1
        if all((getattr(row, field) or 0) == 0 for field in (
            'egreso', 'ingres', 'real_ingreso', 'real_egreso', 'obreros_cantidad', 'obreros_costo')):
            session.delete(row)
    created = 0
    for (project_id, account_id), (ingreso, egreso) in totals.items():
        if (project_id, account_id) not in found:
            session.add(ErpPresupuesto(fecha=month, proyecto_id=project_id, erp_cuenta_id=account_id,
                                       real_ingreso=ingreso, real_egreso=egreso))
            created += 1
    session.commit()
    return {'actualizados': updated, 'creados': created}

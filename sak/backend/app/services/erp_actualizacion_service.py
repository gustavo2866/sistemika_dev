"""Actualización ERP local: Diario CSV y Mayor, con confirmación por mes."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from time import perf_counter

from sqlalchemy import bindparam, cast, column, delete, func, insert, text, update, values as sql_values
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.base import current_utc_time
from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services.erp_actualizacion_csv import leer_csv, meses, movimiento, periodo, siguiente, subcuenta_mayor, texto, texto_sql


class ActualizacionError(RuntimeError):
    def __init__(self, resultado):
        self.resultado = resultado
        super().__init__(resultado["error"]["motivo"])


def _filtro(model, empresa_id, month):
    return (model.empresa_id == empresa_id, model.periodo_anio == month.year,
            model.periodo_mes == month.month)


def _key(row):
    return (row['cuenta_codigo'], texto(row['tipo_subcuenta']), subcuenta_mayor(row['nro_subcuenta']), texto(row['centro_costo']))


def _totals(session, model, empresa_id, month, *amounts):
    """PostgreSQL agrega NUMERIC en origen sin cargar entidades completas.

    SQLite no suma decimales exactamente: las pruebas mantienen suma Decimal.
    """
    filters = [*_filtro(model, empresa_id, month), model.deleted_at.is_(None)]
    if model is ErpLibroMayor:
        filters.append(model.nivel == 'subcuenta')
    if session.get_bind().dialect.name == 'postgresql':
        keys = (model.cuenta_codigo, texto_sql(model.tipo_subcuenta),
                func.nullif(texto_sql(model.nro_subcuenta), '0'), texto_sql(model.centro_costo))
        rows = session.execute(select(*keys, *(func.sum(c) for c in amounts))
                               .where(*filters).group_by(*keys))
        return {tuple(row[:4]): tuple(row[4:]) for row in rows}
    rows = session.execute(select(model.cuenta_codigo, model.tipo_subcuenta, model.nro_subcuenta,
                                  model.centro_costo, *amounts).where(*filters)).mappings()
    totals = defaultdict(lambda: [Decimal(0) for _ in amounts])
    for row in rows:
        result = totals[_key(row)]
        for i, column in enumerate(amounts):
            result[i] += row[column.key]
    return totals


def _marker(session, empresa_id, month):
    return session.exec(select(ErpActualizacionPeriodo).where(
        ErpActualizacionPeriodo.empresa_id == empresa_id,
        ErpActualizacionPeriodo.fecha_periodo == month)).first()


def _lock(session):
    from app.services.erp_sync_guard import protect_sync
    protect_sync(session, lock=True)
    if session.bind.dialect.name == "postgresql":
        session.execute(text("SET LOCAL lock_timeout = '15s'"))
        session.execute(text("LOCK TABLE erp_cuentas, erp_libro_diario, erp_libro_mayor, "
                             "erp_actualizaciones_periodos IN SHARE ROW EXCLUSIVE MODE"))


def _cuentas(session, rows, names, warnings):
    numbers = {r["cuenta_codigo"] for r in rows}
    found = {r.nro_cuenta: r for r in session.exec(select(ErpCuenta).where(
        ErpCuenta.nro_cuenta.in_(numbers))).all()} if numbers else {}
    added, restored = [], []
    for number in sorted(numbers):
        account = found.get(number)
        if account is None:
            name = names.get(number) or f"Cuenta {number}"
            if len(name) > 500:
                raise ValueError(f"Nombre de cuenta {number} excede 500 caracteres")
            account = ErpCuenta(nro_cuenta=number, descripcion=name, activo=True,
                                origen_alta="CSV", estado_clasificacion="PENDIENTE")
            added.append(number)
        elif account.deleted_at is not None:
            account.deleted_at = None
            account.activo = True
            account.estado_clasificacion = "PENDIENTE_REACTIVADA"
            restored.append(number)
        elif not account.activo:
            warnings.append({"tipo": "cuenta_inactiva", "cuenta": number})
        before = (account.deleted_at, account.activo, account.estado_clasificacion,
                  account.nivel_1, account.nivel_2, account.nivel_3, account.es_resultado)
        code = texto(account.cod_cuenta)
        segments = code.split(".") if code else []
        if (len(segments) >= 3 and all(x.isdigit() for x in segments[:3])
                and all(int(x) <= 2**31 - 1 for x in segments[:3])):
            account.nivel_1, account.nivel_2, account.nivel_3 = (int(x) for x in segments[:3])
        else:
            warnings.append({"tipo": "niveles_no_calculables", "cuenta": number})
        account.es_resultado = None if not account.tipo else ("S" if account.tipo == "Resultado" else "N")
        after = (account.deleted_at, account.activo, account.estado_clasificacion,
                 account.nivel_1, account.nivel_2, account.nivel_3, account.es_resultado)
        if account.id is not None and (before != after or number in restored):
            account.updated_at = current_utc_time()
            account.version += 1
        session.add(account)
    session.flush()
    return added, restored


def actualizar_diario_mes(session, empresa_id, month, csv, warnings):
    """No confirma transacción ni recalcula Mayor. Conserva todas las filas."""
    now = current_utc_time()
    lines = csv.rows[month]
    rows = [movimiento(row, line, empresa_id, csv.path.name, now) for line, row in lines]
    added, restored = _cuentas(session, rows, csv.names, warnings)
    session.execute(delete(ErpLibroDiario).where(*_filtro(ErpLibroDiario, empresa_id, month)))
    inserted = []
    for offset in range(0, len(rows), 1000):
        inserted.extend(session.execute(insert(ErpLibroDiario.__table__).returning(
            ErpLibroDiario.id, sort_by_parameter_order=True), rows[offset:offset + 1000]).scalars().all())
    balance = sum((r["debe"] + r["haber"] for r in rows), Decimal(0))
    if balance:
        warnings.append({"tipo": "desbalance", "empresa_id": empresa_id,
                         "periodo": month.strftime("%Y-%m"), "diferencia": str(balance)})
    return {"movimientos": len(rows), "cuentas_nuevas": added, "cuentas_reactivadas": restored,
            "lineas": [[record_id, line] for record_id, (line, _) in zip(inserted, lines)]}


def recalcular_mayor_mes(session, empresa_id, month):
    """Cálculo reutilizable, solo datos locales. La transacción la conduce el llamador."""
    month = periodo(month)
    previous = siguiente(month, -1)
    marker = _marker(session, empresa_id, previous)
    if marker is not None and not marker.mayor_vigente:
        raise ValueError(f"Mayor anterior pendiente: empresa {empresa_id}, {previous:%Y-%m}")
    openings = _totals(session, ErpLibroMayor, empresa_id, previous, ErpLibroMayor.saldo_acumulado)
    if not openings and not (marker is not None and marker.mayor_vigente):
        raise ValueError(f"Falta saldo anterior local: empresa {empresa_id}, {previous:%Y-%m}")
    movements = _totals(session, ErpLibroDiario, empresa_id, month,
                        ErpLibroDiario.debe, ErpLibroDiario.haber)
    table = ErpLibroMayor.__table__
    columns = [c for c in table.c if c.name not in (
        'created_at', 'updated_at', 'version', 'recalculado_en', 'es_obra')]
    existing = defaultdict(list)
    removed, changed, added = [], [], []
    for row in session.execute(select(*columns).where(
        *_filtro(ErpLibroMayor, empresa_id, month)).order_by(table.c.id)).mappings():
        if row['nivel'] == "subcuenta":
            existing[_key(row)].append(row)
        else:
            removed.append(row['id'])
    keys = set(openings) | set(movements)
    now = current_utc_time()
    for key in sorted(keys, key=lambda k: tuple("" if v is None else str(v) for v in k)):
        debit, credit = movements.get(key, (Decimal(0), Decimal(0)))
        opening = openings.get(key, (Decimal(0),))[0]
        candidates = existing.pop(key, [])
        row = candidates[0] if candidates else None
        reset_icc = (row is None or len(candidates) > 1
                     or row['total_debe'] != debit or row['total_haber'] != credit)
        values = dict(empresa_id=empresa_id, periodo_anio=month.year, periodo_mes=month.month,
            nivel='subcuenta', cuenta_codigo=key[0], tipo_subcuenta=key[1],
            nro_subcuenta=key[2], centro_costo=key[3], source_id=None, deleted_at=None,
            total_debe=debit, total_haber=credit, saldo_anterior=opening,
            saldo_periodo=debit + credit, saldo_acumulado=opening + debit + credit,
            fecha_periodo=month,
            total_debe_actualizado=None if reset_icc else row['total_debe_actualizado'],
            total_haber_actualizado=None if reset_icc else row['total_haber_actualizado'])
        if row is None:
            added.append({**values, 'es_obra': False, 'created_at': now, 'updated_at': now,
                          'recalculado_en': now, 'version': 1})
        elif len(candidates) > 1 or any(row[field] != value for field, value in values.items()):
            changed.append({**values, '_pk_id': row['id']})
        removed.extend(r['id'] for r in candidates[1:])
    for obsolete in existing.values():
        removed.extend(r['id'] for r in obsolete)
    for offset in range(0, len(removed), 1000):
        session.execute(delete(table).where(table.c.id.in_(removed[offset:offset + 1000])))
    if changed:
        if session.get_bind().dialect.name == 'postgresql':
            fields = [field for field in changed[0] if field != '_pk_id']
            for offset in range(0, len(changed), 1000):
                batch = changed[offset:offset + 1000]
                incoming = sql_values(column('_pk_id', table.c.id.type),
                    *(column(field, table.c[field].type) for field in fields), name='incoming').data(
                        [(row['_pk_id'], *(row[field] for field in fields)) for row in batch])
                session.execute(update(table).where(table.c.id == incoming.c._pk_id).values(
                    **{field: cast(incoming.c[field], table.c[field].type) for field in fields},
                    updated_at=now, recalculado_en=now, version=table.c.version + 1))
        else:
            statement = update(table).where(table.c.id == bindparam('_pk_id')).values(
                **{field: bindparam(field) for field in changed[0] if field != '_pk_id'},
                updated_at=now, recalculado_en=now, version=table.c.version + 1)
            for offset in range(0, len(changed), 1000):
                session.execute(statement, changed[offset:offset + 1000])
    for offset in range(0, len(added), 1000):
        session.execute(insert(table).values(added[offset:offset + 1000]))
    session.flush()
    for row in list(session.identity_map.values()):
        if isinstance(row, ErpLibroMayor):
            session.expire(row)
    return len(keys)


def _start(engine, empresa_id, desde, hasta, csv, *, limitado=False, on_start=None):
    with Session(engine) as session:
        from app.services.erp_sync_guard import protect_sync
        protect_sync(session, lock=True)
        if not session.exec(select(ErpEmpresa.id).where(ErpEmpresa.empresa_id == empresa_id,
                                                       ErpEmpresa.deleted_at.is_(None))).first():
            raise ValueError(f"Empresa inexistente: {empresa_id}")
        run = ErpActualizacion(empresa_id=empresa_id, periodo_desde=desde, periodo_hasta=hasta,
            tipo="CSV" if csv else "RECALCULO", archivo_origen=str(csv.path) if csv else None,
            archivo_conservado=str(csv.archived) if csv else None,
            archivo_sha256=csv.sha256 if csv else None,
            resultado={"meses": [], "advertencias": [], "limitado": limitado, "excluidos": csv.excluded if csv else 0,
                       "codificacion": csv.encoding if csv else None})
        session.add(run)
        try:
            session.flush()
            if on_start is not None:
                on_start(session, run)
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError(f"Ya existe una Actualización ERP ejecutándose para empresa {empresa_id}") from exc
        return run.id


def _invalidation(session, empresa_id, start, end, run_id):
    for month in meses(start, end):
        marker = _marker(session, empresa_id, month)
        if marker is None:
            marker = ErpActualizacionPeriodo(empresa_id=empresa_id, fecha_periodo=month,
                                             ejecucion_id=run_id)
        marker.mayor_vigente, marker.ejecucion_id = False, run_id
        marker.updated_at = current_utc_time()
        session.add(marker)
    session.flush()


def _execute(engine, empresa_id, desde, hasta, csv=None, *, run_id=None, completed=()):
    run_id = run_id or _start(engine, empresa_id, desde, hasta, csv)
    current, operation = desde, "preparacion"
    try:
        with Session(engine) as session:
            limitado = session.get(ErpActualizacion, run_id).resultado.get("limitado", False)
            tail = session.exec(select(ErpLibroMayor.periodo_anio, ErpLibroMayor.periodo_mes).where(
                ErpLibroMayor.empresa_id == empresa_id, ErpLibroMayor.deleted_at.is_(None)).order_by(
                    ErpLibroMayor.periodo_anio.desc(), ErpLibroMayor.periodo_mes.desc())).first()
            tracked = session.exec(select(ErpActualizacionPeriodo.fecha_periodo).where(
                ErpActualizacionPeriodo.empresa_id == empresa_id).order_by(
                    ErpActualizacionPeriodo.fecha_periodo.desc())).first()
            pending = session.exec(select(ErpActualizacionPeriodo.fecha_periodo).where(
                ErpActualizacionPeriodo.empresa_id == empresa_id,
                ErpActualizacionPeriodo.mayor_vigente == False).order_by(
                    ErpActualizacionPeriodo.fecha_periodo)).first()
        end = hasta if limitado else max(hasta, date(*tail, 1) if tail else hasta, tracked or hasta)
        start = desde if limitado else (min(desde, pending) if pending else desde)
        for current in meses(start, end):
            if current.strftime("%Y-%m") in completed:
                continue
            operation = "actualizar_diario" if csv and desde <= current <= hasta else "recalcular_mayor"
            with Session(engine) as session, session.begin(), localcontext() as decimal_context:
                decimal_context.prec = 80
                _lock(session)
                run = session.get(ErpActualizacion, run_id)
                outcome, warnings, timings = {}, [], {}
                _invalidation(session, empresa_id, current, end, run_id)
                if operation == "actualizar_diario":
                    started = perf_counter()
                    outcome = actualizar_diario_mes(session, empresa_id, current, csv, warnings)
                    timings['diario_segundos'] = round(perf_counter() - started, 6)
                operation = "recalcular_mayor"
                started = perf_counter()
                count = recalcular_mayor_mes(session, empresa_id, current)
                timings['mayor_segundos'] = round(perf_counter() - started, 6)
                marker = _marker(session, empresa_id, current)
                marker.mayor_vigente = True
                session.add(marker)
                outcome.update(periodo=current.strftime("%Y-%m"), mayor=count, tiempos=timings,
                    etapa="VENTANA" if desde <= current <= hasta else ("PREVIO" if current < desde else "POSTERIOR"))
                result = dict(run.resultado)
                result["meses"] = [*result["meses"], outcome]
                result["advertencias"] = [*result["advertencias"], *warnings]
                run.resultado, run.updated_at = result, current_utc_time()
                session.add(run)
        with Session(engine) as session:
            run = session.get(ErpActualizacion, run_id)
            from app.services.erp_sync_guard import protect_sync
            protect_sync(session, lock=True)
            run.estado, run.updated_at = "COMPLETA", current_utc_time()
            session.add(run)
            session.commit()
            return {"ejecucion_id": run_id, "empresa_id": empresa_id, "estado": run.estado, **run.resultado}
    except Exception as exc:
        with Session(engine) as session:
            from app.services.erp_sync_guard import protect_sync
            protect_sync(session, lock=True)
            run = session.get(ErpActualizacion, run_id)
            result = dict(run.resultado)
            result["error"] = {"empresa_id": empresa_id, "periodo": current.strftime("%Y-%m"),
                               "operacion": operation, "motivo": str(exc)}
            result["errores"] = [*result.get("errores", []), result["error"]]
            run.estado, run.resultado, run.updated_at = "ERROR", result, current_utc_time()
            session.add(run)
            session.commit()
            report = {"ejecucion_id": run_id, "empresa_id": empresa_id, "estado": "ERROR", **result}
        raise ActualizacionError(report) from exc


def actualizar_erp(engine, empresa_id: int, periodo_desde, periodo_hasta, archivo_csv, *, encoding=None, archive_dir=None):
    desde, hasta = periodo(periodo_desde), periodo(periodo_hasta)
    if hasta < desde:
        raise ValueError("periodo_hasta debe ser mayor o igual a periodo_desde")
    csv = leer_csv(archivo_csv, desde, hasta, encoding=encoding, archive_dir=archive_dir)
    return _execute(engine, empresa_id, desde, hasta, csv)


def recalcular_mayor(engine, empresa_id: int, periodo_desde, periodo_hasta):
    """Entrada independiente: no requiere archivo ni conexión al ERP."""
    desde, hasta = periodo(periodo_desde), periodo(periodo_hasta)
    if hasta < desde:
        raise ValueError("periodo_hasta debe ser mayor o igual a periodo_desde")
    return _execute(engine, empresa_id, desde, hasta)


def reanudar_actualizacion(engine, ejecucion_id: int, *, csv_recibido=None):
    """Reintenta ERROR sin repetir meses confirmados.

    El coordinador GCS puede proporcionar el CSV ya leído; el proceso independiente
    conserva la lectura de su archivo archivado. Ambos verifican la misma huella.
    """
    with Session(engine) as session:
        run = session.get(ErpActualizacion, ejecucion_id)
        if run is None or run.estado != "ERROR":
            raise ValueError("Solo se pueden reanudar ejecuciones registradas en ERROR")
        empresa, desde, hasta = run.empresa_id, run.periodo_desde, run.periodo_hasta
        csv = None
        if run.tipo == "CSV":
            from pathlib import Path
            csv = csv_recibido or leer_csv(run.archivo_conservado, desde, hasta,
                           encoding=run.resultado.get("codificacion"),
                           archive_dir=Path(run.archivo_conservado).parent)
            if csv.sha256 != run.archivo_sha256:
                raise ValueError("El CSV conservado cambió; no se puede reanudar esta ejecución")
            csv.path = Path(run.archivo_origen)
        completed = {r["periodo"] for r in run.resultado["meses"]}
        for value in completed:
            marker = _marker(session, empresa, date.fromisoformat(value + "-01"))
            if marker is None or not marker.mayor_vigente or marker.ejecucion_id != ejecucion_id:
                raise ValueError("Los meses confirmados cambiaron; iniciar una nueva actualización")
        # Reclamar la ejecución después de validar su archivo y resultados previos.
        run = session.exec(select(ErpActualizacion).where(
            ErpActualizacion.id == ejecucion_id).with_for_update().execution_options(populate_existing=True)).one()
        if run.estado != "ERROR":
            raise ValueError("La ejecución ya está siendo procesada")
        result = dict(run.resultado)
        result.pop("error", None)
        run.resultado, run.estado, run.updated_at = result, "EJECUTANDO", current_utc_time()
        session.add(run)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError("Otra actualización de la empresa está ejecutándose") from exc
    return _execute(engine, empresa, desde, hasta, csv, run_id=ejecucion_id, completed=completed)

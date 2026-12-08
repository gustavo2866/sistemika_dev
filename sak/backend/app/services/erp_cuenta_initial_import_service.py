"""Carga inicial del maestro ERP. No importa asientos ni saldos."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from sqlalchemy import inspect, text
from sqlmodel import Session, select

from app.models.base import current_utc_time
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import (
    ErpAnalisisContable, ErpFaseContable, ErpRubroContable, ErpSubrubroContable,
)
from app.models.erp.libro_diario_sync import get_source_connection_kwargs

ERP_FIELDS = (
    "nro_cta", "extendido", "nombre", "rubro", "tipo", "moneda", "activa",
    "es_resultado", "nivel_1", "nivel_2", "nivel_3", "sub_rubro", "fases",
    "analisis", "creado_en", "prueba_acida_x_y",
)
DIRECT_FIELDS = {
    "extendido": "cod_cuenta", "nombre": "descripcion", "tipo": "tipo",
    "moneda": "moneda", "es_resultado": "es_resultado", "nivel_1": "nivel_1",
    "nivel_2": "nivel_2", "nivel_3": "nivel_3", "creado_en": "creado_en_erp",
    "prueba_acida_x_y": "prueba_acida_x_y",
}
CATALOGS = (
    ("rubro", "rubro_contable_id", ErpRubroContable),
    ("sub_rubro", "subrubro_contable_id", ErpSubrubroContable),
    ("fases", "fase_id", ErpFaseContable),
    ("analisis", "analisis_id", ErpAnalisisContable),
)


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def _serialized(value):
    return json.loads(json.dumps(value, default=_json_value))


def _label(value):
    return (str(value).strip() or None) if value is not None else None


def fetch_erp_account_master() -> list[dict[str, Any]]:
    # La conexión de origen es siempre de solo lectura, incluso durante --apply.
    with psycopg.connect(**get_source_connection_kwargs(), connect_timeout=20, row_factory=dict_row) as conn:
        conn.read_only = True
        conn.execute("SET LOCAL statement_timeout = '60s'")
        return list(conn.execute(f"SELECT {', '.join(ERP_FIELDS)} FROM public.dim_cuenta ORDER BY nro_cta"))


def _source_accounts(source_rows):
    accounts, errors = {}, []
    for raw in source_rows:
        row = {field: raw.get(field) for field in ERP_FIELDS}
        number = row["nro_cta"]
        if not isinstance(number, int) or isinstance(number, bool):
            errors.append({"control": "numero_invalido", "numero": number})
            continue
        if number in accounts:
            errors.append({"control": "numero_erp_duplicado", "numero": number})
        for field, length in (("extendido", 50), ("nombre", 500), ("rubro", 100), ("sub_rubro", 100), ("fases", 100), ("analisis", 100), ("tipo", 30), ("moneda", 5)):
            value = _label(row[field])
            if value and len(value) > length:
                errors.append({"control": "longitud", "numero": number, "campo": field})
            if field in ("extendido", "nombre", "tipo", "moneda", "rubro") and not value:
                errors.append({"control": "campo_erp_faltante", "numero": number, "campo": field})
        for field, values in (("es_resultado", (None, "S", "N")), ("prueba_acida_x_y", (None, "X", "Y"))):
            if row[field] not in values:
                errors.append({"control": "valor_invalido", "numero": number, "campo": field})
        if row["activa"] is not None and not isinstance(row["activa"], bool):
            errors.append({"control": "actividad_invalida", "numero": number})
        for field in ("nivel_1", "nivel_2", "nivel_3"):
            if row[field] is not None and (not isinstance(row[field], int) or isinstance(row[field], bool)):
                errors.append({"control": "nivel_invalido", "numero": number, "campo": field})
        if row["creado_en"] is not None and (not isinstance(row["creado_en"], datetime) or row["creado_en"].tzinfo is not None):
            errors.append({"control": "fecha_erp_invalida", "numero": number})
        if _label(row["sub_rubro"]) and not _label(row["rubro"]):
            errors.append({"control": "subrubro_sin_rubro", "numero": number})
        accounts[number] = row
    if not accounts:
        errors.append({"control": "maestro_erp_vacio"})
    return accounts, errors


def preview_initial_accounts(session: Session, source_rows, *, recover_numbers=()) -> dict:
    """Sin escrituras. Compatible con la base anterior a la migración."""
    source, conflicts = _source_accounts(source_rows)
    local_rows = [dict(row) for row in session.execute(text("SELECT * FROM erp_cuentas ORDER BY id")).mappings()]
    by_number = {}
    for row in local_rows:
        number = row["nro_cuenta"]
        if number in by_number:
            conflicts.append({"control": "numero_local_duplicado", "numero": number})
        by_number[number] = row
    recover = set(recover_numbers)
    for number in recover:
        if number not in source or number not in by_number or by_number[number]["deleted_at"] is None:
            conflicts.append({"control": "recuperacion_no_aplicable", "numero": number})
    tables = set(inspect(session.connection()).get_table_names())
    catalog_rows = {}
    labels = {}
    for field, _, model in CATALOGS:
        rows = [dict(row) for row in session.execute(text(f"SELECT * FROM {model.__tablename__} ORDER BY id")).mappings()] if model.__tablename__ in tables else []
        catalog_rows[field] = rows
        for row in rows:
            labels[(field, row["id"])] = row

    changes, additions = [], []
    for number, row in sorted(source.items()):
        old = by_number.get(number)
        if old is None:
            additions.append({"numero": number, "codigo": row["extendido"], "nombre": row["nombre"]})
        elif old["deleted_at"] is not None and number not in recover:
            conflicts.append({"control": "cuenta_local_eliminada", "numero": number, "id": old["id"]})
        diff = {}
        if old:
            for field, destination in DIRECT_FIELDS.items():
                if _serialized(old.get(destination)) != _serialized(row[field]):
                    diff[destination] = {"local": _serialized(old.get(destination)), "erp": _serialized(row[field])}
            if number in recover:
                diff["deleted_at"] = {"local": _serialized(old["deleted_at"]), "erp": None}
            for field, destination, _ in CATALOGS:
                old_label = labels.get((field, old.get(destination)), {}).get("nombre")
                if old_label != _label(row[field]):
                    diff[destination] = {"local": old_label, "erp": _label(row[field])}
            if diff:
                changes.append({"numero": number, "id": old["id"], "campos": diff})
        for field, _, _ in CATALOGS:
            value = _label(row[field])
            for category in catalog_rows[field]:
                if category["nombre"] == value:
                    if field == "sub_rubro":
                        parent = labels.get(("rubro", category["rubro_contable_id"]), {}).get("nombre")
                        if parent != _label(row["rubro"]):
                            continue
                    if category["deleted_at"] is not None or not category["activo"]:
                        conflicts.append({"control": "categoria_no_disponible", "numero": number, "campo": field, "valor": value})
    # Incluye valores locales y catálogos: un plan viejo no puede pisar ediciones nuevas.
    fingerprint = hashlib.sha256(json.dumps(
        {"erp": sorted(source.items()), "local": local_rows, "catalogos": catalog_rows, "recuperar": sorted(recover)},
        sort_keys=True, default=_json_value, ensure_ascii=False,
    ).encode()).hexdigest()
    return {
        "huella": fingerprint, "conflictos": conflicts, "altas": additions, "cambios": changes,
        "resumen": {"cuentas_erp": len(source), "cuentas_locales": len(local_rows),
            "altas": len(additions), "actualizaciones": len(changes), "conflictos": len(conflicts),
            "locales_sin_correspondencia_erp": sorted(set(by_number) - set(source))},
        "reglas": {"actividad_existentes": "se conserva", "clasificacion_existentes": "se conserva",
            "clasificacion_altas": "PENDIENTE", "nombre": "desde ERP"},
    }


def _catalog_assignments(session, source):
    """Resolver todos los catálogos antes de modificar FK de cuentas existentes."""
    cache, assignments = {}, {}
    for number, row in sorted(source.items()):
        assigned, parent_id = {}, None
        for field, destination, model in CATALOGS:
            value = _label(row[field])
            category_id = None
            if value:
                key = (field, value, parent_id if field == "sub_rubro" else None)
                if key not in cache:
                    stmt = select(model).where(model.nombre == value)
                    if field == "sub_rubro":
                        stmt = stmt.where(model.rubro_contable_id == parent_id)
                    category = session.exec(stmt).first()
                    if category is None:
                        attrs = {"nombre": value}
                        if field == "sub_rubro":
                            attrs["rubro_contable_id"] = parent_id
                        category = model(**attrs)
                        session.add(category)
                        session.flush()
                    cache[key] = category.id
                category_id = cache[key]
            assigned[destination] = category_id
            if field == "rubro":
                parent_id = category_id
        assignments[number] = assigned
    return assignments


def _align_sequences(session):
    # Copias históricas pueden conservar IDs explícitos con secuencias atrasadas.
    # Solo se avanza; nunca se renumeran filas ni se retrocede una secuencia.
    if session.get_bind().dialect.name != "postgresql":
        return
    for table in ("erp_cuentas", *(model.__tablename__ for _, _, model in CATALOGS)):
        session.execute(text(f"""SELECT setval(pg_get_serial_sequence('{table}', 'id'),
            GREATEST(COALESCE((SELECT MAX(id) FROM {table}), 0),
            COALESCE(pg_sequence_last_value(pg_get_serial_sequence('{table}', 'id')::regclass), 0), 1), true)"""))


def import_initial_accounts(session: Session, source_rows, *, expected_fingerprint: str, recover_numbers=()) -> dict:
    """Confirma todo el maestro en una transacción después de validar el plan revisado."""
    source_rows = list(source_rows)
    try:
        if session.get_bind().dialect.name == "postgresql":
            # Serializa la carga frente a otras escrituras sobre estos maestros.
            session.execute(text("LOCK TABLE erp_cuentas, erp_rubros_contables, erp_subrubros_contables, erp_fases_contables, erp_analisis_contables IN SHARE ROW EXCLUSIVE MODE"))
        preview = preview_initial_accounts(session, source_rows, recover_numbers=recover_numbers)
        if preview["conflictos"]:
            raise ValueError("La carga inicial tiene conflictos; resolverlos antes de aplicar.")
        if not expected_fingerprint or preview["huella"] != expected_fingerprint:
            raise ValueError("La vista previa cambió; generar y revisar un nuevo informe antes de aplicar.")
        source, _ = _source_accounts(source_rows)
        _align_sequences(session)
        assignments = _catalog_assignments(session, source)
        accounts = {row.nro_cuenta: row for row in session.exec(select(ErpCuenta)).all()}
        now = current_utc_time()
        writes = 0
        for number, row in sorted(source.items()):
            account = accounts.get(number)
            is_new = account is None
            if is_new:
                account = ErpCuenta(nro_cuenta=number, descripcion=row["nombre"],
                    activo=True if row["activa"] is None else row["activa"],
                    origen_alta="ERP_INICIAL", estado_clasificacion="COMPLETA")
            before = account.model_dump()
            for field, destination in DIRECT_FIELDS.items():
                setattr(account, destination, row[field])
            for destination, category_id in assignments[number].items():
                setattr(account, destination, category_id)
            account.erp_origen = _serialized(row)
            if number in set(recover_numbers):
                account.deleted_at = None
            if is_new or account.model_dump() != before:
                account.ultima_sincronizacion_erp = now
                account.updated_at = now
                if not is_new:
                    account.version += 1
                session.add(account)
                writes += 1
        session.flush()
        session.commit()
        return {**preview, "cuentas_escritas": writes, "aplicado": True}
    except Exception:
        session.rollback()
        raise

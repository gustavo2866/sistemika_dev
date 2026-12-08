from datetime import datetime

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpSubrubroContable
from app.models.erp.rubro import ErpRubro
from app.services.erp_cuenta_initial_import_service import import_initial_accounts, preview_initial_accounts


def source(number=2902, **overrides):
    return dict(nro_cta=number, extendido="5.01.06.003", nombre=f"Cuenta ERP {number}",
        rubro="Resultado actividades", tipo="Resultado", moneda="ARS", activa=True,
        es_resultado="S", nivel_1=5, nivel_2=1, nivel_3=6, sub_rubro="Obras",
        fases="Pintura", analisis="Materiales", creado_en=datetime(2024, 1, 1),
        prueba_acida_x_y=None, **overrides)


def apply(session, rows, **kwargs):
    preview = preview_initial_accounts(session, rows, **kwargs)
    return import_initial_accounts(session, rows, expected_fingerprint=preview["huella"], **kwargs)


@pytest.fixture
def enforce_sqlite_fks(db_session):
    db_session.execute(text("PRAGMA foreign_keys=ON"))
    try:
        yield
    finally:
        # El fixture general elimina todas las tablas y sus ciclos externos.
        db_session.rollback()
        db_session.execute(text("PRAGMA foreign_keys=OFF"))
        db_session.commit()


def test_initial_master_preserves_existing_and_accepts_repeated_codes(db_session):
    rubro = ErpRubro(nombre="Pintura local")
    db_session.add(rubro)
    db_session.flush()
    existing = ErpCuenta(nro_cuenta=2902, descripcion="Nombre anterior", cod_cuenta="5.01.06.003-2902-1",
        rubro_id=rubro.id, activo=False, origen_alta="LEGADO", estado_clasificacion="COMPLETA")
    db_session.add(existing)
    db_session.commit()
    existing_id = existing.id
    rows = [source(), source(3897)]
    preview = preview_initial_accounts(db_session, rows)
    assert preview["resumen"]["altas"] == 1
    assert preview["cambios"][0]["campos"]["descripcion"]["erp"] == "Cuenta ERP 2902"
    assert db_session.get(ErpCuenta, existing_id).descripcion == "Nombre anterior"
    result = apply(db_session, rows)
    accounts = db_session.exec(select(ErpCuenta).order_by(ErpCuenta.nro_cuenta)).all()
    assert result["cuentas_escritas"] == 2
    assert [a.cod_cuenta for a in accounts] == ["5.01.06.003"] * 2
    assert accounts[0].id == existing_id
    assert accounts[0].rubro_id == rubro.id
    assert accounts[0].activo is False
    assert accounts[0].estado_clasificacion == "COMPLETA"
    assert accounts[0].descripcion == "Cuenta ERP 2902"
    assert accounts[1].origen_alta == "ERP_INICIAL"
    assert accounts[1].estado_clasificacion == "COMPLETA"
    assert accounts[1].rubro_id is None
    assert accounts[1].erp_origen["creado_en"] == "2024-01-01T00:00:00"
    assert accounts[0].subrubro_contable_id == accounts[1].subrubro_contable_id
    assert apply(db_session, rows)["cuentas_escritas"] == 0


def test_initial_master_null_activity_and_optional_classifications(db_session):
    row = source()
    row.update(activa=None, sub_rubro=None, fases=None, analisis=None, es_resultado="N")
    apply(db_session, [row])
    account = db_session.exec(select(ErpCuenta)).one()
    assert account.activo is True
    assert account.erp_origen["activa"] is None
    assert account.es_resultado == "N"
    assert account.subrubro_contable_id is None
    assert account.fase_id is None
    assert account.analisis_id is None
    assert account.estado_clasificacion == "COMPLETA"


def test_initial_master_preserves_pending_state_of_existing_csv_account(db_session):
    account = ErpCuenta(nro_cuenta=2902, descripcion="Desde CSV", origen_alta="CSV",
                        estado_clasificacion="PENDIENTE")
    db_session.add(account); db_session.commit()
    apply(db_session, [source()])
    db_session.refresh(account)
    assert account.origen_alta == "CSV"
    assert account.estado_clasificacion == "PENDIENTE"


def test_initial_master_stale_preview_does_not_overwrite_local_changes(db_session):
    row = source()
    apply(db_session, [row])
    preview = preview_initial_accounts(db_session, [row])
    account = db_session.exec(select(ErpCuenta)).one()
    account.descripcion = "Editado mientras se revisaba"
    db_session.add(account)
    db_session.commit()
    with pytest.raises(ValueError, match="vista previa cambió"):
        import_initial_accounts(db_session, [row], expected_fingerprint=preview["huella"])
    db_session.refresh(account)
    assert account.descripcion == "Editado mientras se revisaba"


@pytest.mark.parametrize("problem", ["empty", "duplicate", "missing", "deleted"])
def test_initial_master_conflicts_never_write(db_session, problem):
    rows = [source()]
    if problem == "empty":
        rows = []
    elif problem == "duplicate":
        rows *= 2
    elif problem == "missing":
        rows[0]["nombre"] = "   "
    else:
        db_session.add(ErpCuenta(nro_cuenta=2902, descripcion="Eliminada", deleted_at=datetime(2025, 1, 1)))
        db_session.commit()
    preview = preview_initial_accounts(db_session, rows)
    assert preview["conflictos"]
    with pytest.raises(ValueError, match="conflictos"):
        import_initial_accounts(db_session, rows, expected_fingerprint=preview["huella"])
    assert db_session.exec(select(ErpRubroContable)).all() == []


def test_initial_master_explicit_recovery_preserves_id(db_session):
    old = ErpCuenta(nro_cuenta=2902, descripcion="Eliminada", deleted_at=datetime(2025, 1, 1),
        estado_clasificacion="COMPLETA", origen_alta="LEGADO")
    db_session.add(old)
    db_session.commit()
    previous_id = old.id
    apply(db_session, [source()], recover_numbers=[2902])
    db_session.refresh(old)
    assert old.id == previous_id
    assert old.deleted_at is None
    assert old.estado_clasificacion == "COMPLETA"


def test_initial_master_failure_rolls_back_accounts_and_catalogs(db_session):
    bind = db_session.get_bind()
    def fail(_conn, _cursor, statement, *_):
        if statement.startswith("INSERT INTO erp_cuentas"):
            raise RuntimeError("Falla de persistencia")
    event.listen(bind, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="persistencia"):
            apply(db_session, [source()])
    finally:
        event.remove(bind, "before_cursor_execute", fail)
    assert db_session.exec(select(ErpCuenta)).all() == []
    assert db_session.exec(select(ErpRubroContable)).all() == []


def test_existing_subrubro_can_change_parent_without_transient_fk_violation(db_session, enforce_sqlite_fks):
    row = source()
    apply(db_session, [row])
    row.update(rubro="Otro rubro", sub_rubro="Otra subclasificación")
    apply(db_session, [row])
    account = db_session.exec(select(ErpCuenta)).one()
    sub = db_session.get(ErpSubrubroContable, account.subrubro_contable_id)
    assert sub.rubro_contable_id == account.rubro_contable_id
    assert db_session.get(ErpRubroContable, account.rubro_contable_id).nombre == "Otro rubro"


def test_initial_master_rejects_inactive_catalog_without_reviving_it(db_session):
    db_session.add(ErpRubroContable(nombre="Resultado actividades", activo=False))
    db_session.commit()
    preview = preview_initial_accounts(db_session, [source()])
    assert any(c["control"] == "categoria_no_disponible" for c in preview["conflictos"])
    with pytest.raises(ValueError, match="conflictos"):
        import_initial_accounts(db_session, [source()], expected_fingerprint=preview["huella"])
    assert db_session.exec(select(ErpCuenta)).all() == []


def test_subrubro_must_belong_to_selected_rubro(db_session, enforce_sqlite_fks):
    first, second = ErpRubroContable(nombre="Primero"), ErpRubroContable(nombre="Segundo")
    db_session.add_all([first, second])
    db_session.flush()
    sub = ErpSubrubroContable(nombre="Sub", rubro_contable_id=first.id)
    db_session.add(sub)
    db_session.flush()
    db_session.add(ErpCuenta(nro_cuenta=1, descripcion="Inconsistente", rubro_contable_id=second.id, subrubro_contable_id=sub.id))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_removing_operational_rubro_does_not_delete_account(db_session):
    rubro = ErpRubro(nombre="Operativo")
    account = ErpCuenta(nro_cuenta=1, descripcion="Cuenta", rubro=rubro)
    db_session.add(account)
    db_session.commit()
    rubro.cuentas.remove(account)
    db_session.commit()
    db_session.refresh(account)
    assert account.rubro_id is None
    assert db_session.get(ErpCuenta, account.id) is not None


def test_phase_catalog_routes_remain_read_only():
    from app.routers.erp_cuenta_catalogos_router import erp_cuenta_catalogos_router
    routes = [route for route in erp_cuenta_catalogos_router.routes
              if route.path.startswith('/erp/fases-contables')]
    assert len(routes) == 2
    assert all(route.methods == {"GET"} for route in routes)

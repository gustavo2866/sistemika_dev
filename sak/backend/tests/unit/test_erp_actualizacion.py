import csv
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, create_engine, select

from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services import erp_actualizacion_service as service
from app.services.erp_actualizacion_csv import HEADER, importe, leer_csv, leer_csv_secuencial, periodo


@pytest.fixture
def target():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    tables = [m.__table__ for m in (ErpEmpresa, ErpCuenta, ErpLibroDiario, ErpLibroMayor,
                                    ErpActualizacion, ErpActualizacionPeriodo)]
    SQLModel.metadata.create_all(engine, tables=tables)
    with Session(engine) as s:
        s.add_all([ErpEmpresa(empresa_id=1, empresa_nombre="Empresa 1"),
                   ErpEmpresa(empresa_id=2, empresa_nombre="Empresa 2"),
                   ErpCuenta(nro_cuenta=100, descripcion="Nombre local", cod_cuenta="1.01.02.002",
                             tipo="Activo", es_resultado="N", origen_alta="LEGADO", estado_clasificacion="COMPLETA"),
                   mayor(2025, 12, closing="100", source_id=5)])
        s.commit()
    yield engine
    engine.dispose()


def mayor(year, month, *, closing="100", company=1, account=100, source_id=None, **extra):
    return ErpLibroMayor(empresa_id=company, periodo_anio=year, periodo_mes=month,
        cuenta_codigo=account, nivel="subcuenta", saldo_anterior=Decimal(closing),
        saldo_periodo=Decimal(0), saldo_acumulado=Decimal(closing),
        source_id=source_id, **extra)


def fila(day="01/01/2026", account=100, name="Nombre CSV", debit="10,00", credit="0", **extra):
    row = [""] * 22
    for position, value in {0: day, 1: "40", 2: "001", 3: "1", 5: "Movimiento",
                            6: str(account), 7: name, 19: debit, 20: credit}.items():
        row[position] = value
    for position, value in extra.items():
        row[int(position)] = value
    return row


def archivo(tmp_path, rows, encoding="utf-8"):
    path = tmp_path / "diario.csv"
    with path.open("w", encoding=encoding, newline="") as out:
        writer = csv.writer(out, delimiter=";")
        writer.writerow([*HEADER, ""])
        for row in rows:
            writer.writerow([*row, ""])
    return path


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig', 'cp1252'])
def test_stream_reader_preserves_encoding_multiline_and_selected_rows(tmp_path, encoding):
    path = archivo(tmp_path, [
        fila(day='01/12/2025', debit='fuera de alcance'),
        fila(day='01/01/2026', name='Cuenta ñ', debit='1.234,567891', **{'5': 'Descripción\nsegunda línea'}),
        fila(day='01/02/2026', credit='-5,123456'),
        fila(day='01/03/2026', debit='fuera de alcance'),
    ], encoding=encoding)
    first, last = date(2026,1,1), date(2026,2,1)
    legacy = leer_csv(path, first, last, encoding=encoding, archive_dir=tmp_path/'legacy')
    stream = leer_csv_secuencial(path, first, last, encoding=encoding)
    assert stream.rows == legacy.rows
    assert stream.names == legacy.names == {100: 'Cuenta ñ'}
    assert stream.sha256 == legacy.sha256
    assert stream.excluded == 2
    assert stream.archived == path


def run(target, tmp_path, rows, start="2026-01", end="2026-01"):
    return service.actualizar_erp(target, 1, start, end, archivo(tmp_path, rows), archive_dir=tmp_path / "archive")


def test_window_order_duplicates_empty_month_and_tail_only_once(target, tmp_path, monkeypatch):
    with Session(target) as s:
        s.add_all([mayor(2026, 3), mayor(2026, 4), mayor(2026, 1, company=2, source_id=6),
            ErpLibroDiario(empresa_id=1, fecha=date(2026, 3, 1), periodo_anio=2026, periodo_mes=3,
                          cuenta_codigo=100, debe=Decimal(7), haber=Decimal(0)),
            ErpLibroDiario(empresa_id=1, fecha=date(2026, 4, 1), periodo_anio=2026, periodo_mes=4,
                          cuenta_codigo=100, debe=Decimal(2), haber=Decimal(0))])
        s.commit()
        tail_ids = s.exec(select(ErpLibroDiario.id).order_by(ErpLibroDiario.id)).all()
    events = []
    d, m = service.actualizar_diario_mes, service.recalcular_mayor_mes
    def diario(s, e, p, *args):
        events.append(("D", p.month)); return d(s, e, p, *args)
    def recalculo(s, e, p):
        events.append(("M", p.month)); return m(s, e, p)
    monkeypatch.setattr(service, "actualizar_diario_mes", diario)
    monkeypatch.setattr(service, "recalcular_mayor_mes", recalculo)
    result = run(target, tmp_path, [fila(), fila()], end="2026-02")
    assert events == [("D", 1), ("M", 1), ("D", 2), ("M", 2), ("M", 3), ("M", 4)]
    assert result["estado"] == "COMPLETA"
    assert any(w["tipo"] == "desbalance" for w in result["advertencias"])
    with Session(target) as s:
        rows = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.empresa_id == 1,
            ErpLibroMayor.periodo_anio == 2026).order_by(ErpLibroMayor.periodo_mes)).all()
        assert [r.saldo_acumulado for r in rows] == [120, 120, 127, 129]
        assert all(r.source_id is None for r in rows)
        assert s.exec(select(ErpLibroMayor).where(ErpLibroMayor.source_id == 5)).one().saldo_acumulado == 100
        assert s.exec(select(ErpLibroMayor).where(ErpLibroMayor.empresa_id == 2)).one().source_id == 6
        assert s.exec(select(ErpLibroDiario.id).where(ErpLibroDiario.periodo_mes.in_([3, 4]))).all() == tail_ids
        january = s.exec(select(ErpLibroDiario).where(ErpLibroDiario.periodo_mes == 1)).all()
        assert len(january) == 2 and january[0].id != january[1].id


def test_monthly_rollback_keeps_prior_month_and_restores_accounts(target, tmp_path, monkeypatch):
    with Session(target) as s:
        old = ErpCuenta(nro_cuenta=200, descripcion="Borrada", origen_alta="ERP_INICIAL",
                        estado_clasificacion="COMPLETA", deleted_at=datetime.now(timezone.utc))
        s.add(old); s.commit(); account_id = old.id
    original = service.recalcular_mayor_mes
    def fail(s, company, month):
        if month.month == 2:
            raise RuntimeError("Fallo simulado en Mayor")
        return original(s, company, month)
    monkeypatch.setattr(service, "recalcular_mayor_mes", fail)
    with pytest.raises(service.ActualizacionError) as error:
        run(target, tmp_path, [fila(), fila("01/02/2026", account=200),
                               fila("01/02/2026", account=300)], end="2026-03")
    report = error.value.resultado
    assert [x["periodo"] for x in report["meses"]] == ["2026-01"]
    assert report["error"]["periodo"] == "2026-02"
    assert report["error"]["operacion"] == "recalcular_mayor"
    with Session(target) as s:
        assert [r.periodo_mes for r in s.exec(select(ErpLibroDiario))] == [1]
        restored = s.get(ErpCuenta, account_id)
        assert restored.deleted_at is not None and restored.estado_clasificacion == "COMPLETA"
        assert s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 300)).first() is None
        marks = s.exec(select(ErpActualizacionPeriodo).order_by(ErpActualizacionPeriodo.fecha_periodo)).all()
        assert [r.mayor_vigente for r in marks] == [True, False, False]


def test_technical_error_in_next_diario_stops_after_confirmed_month(target, tmp_path):
    with pytest.raises(service.ActualizacionError) as error:
        run(target, tmp_path, [fila(), fila("01/02/2026", debit="incorrecto")], end="2026-02")
    assert error.value.resultado["error"]["operacion"] == "actualizar_diario"
    with Session(target) as s:
        assert s.exec(select(ErpLibroDiario.periodo_mes)).all() == [1]


def test_accounts_first_name_reactivation_inactive_and_local_fields(target, tmp_path):
    with Session(target) as s:
        erased = ErpCuenta(nro_cuenta=200, descripcion="Conservar", cod_cuenta="5.01.06.003",
                            tipo="Resultado", estado_clasificacion="COMPLETA", origen_alta="ERP_INICIAL",
                            deleted_at=datetime.now(timezone.utc), activo=False)
        inactive = ErpCuenta(nro_cuenta=400, descripcion="Inactiva", activo=False)
        s.add_all([erased, inactive]); s.commit(); erased_id = erased.id
    rows = [fila(account=300, name=""), fila(account=200), fila(account=400),
            fila("01/02/2026", account=300, name="Primera descripción"),
            fila("02/02/2026", account=300, name="Otra")]
    run(target, tmp_path, rows, end="2026-02")
    with Session(target) as s:
        new = s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 300)).one()
        assert new.descripcion == "Primera descripción" and new.origen_alta == "CSV"
        assert new.estado_clasificacion == "PENDIENTE" and new.cod_cuenta is None
        erased = s.get(ErpCuenta, erased_id)
        assert erased.deleted_at is None and erased.activo
        assert erased.descripcion == "Conservar" and erased.origen_alta == "ERP_INICIAL"
        assert erased.estado_clasificacion == "PENDIENTE_REACTIVADA"
        assert (erased.nivel_1, erased.nivel_2, erased.nivel_3, erased.es_resultado) == (5, 1, 6, "S")
        assert not s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 400)).one().activo


def test_grouping_dimensions_and_unchanged_icc_are_preserved(target, tmp_path):
    with Session(target) as s:
        s.add(mayor(2026, 1, total_debe=10, total_haber=0,
                    total_debe_actualizado=15, total_haber_actualizado=0))
        s.commit()
    run(target, tmp_path, [fila()])
    with Session(target) as s:
        row = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).one()
        assert row.total_debe_actualizado == 15
    run(target, tmp_path, [fila(debit="11"), fila(**{"9": "T", "10": "001", "21": "001"}),
                           fila(**{"9": "T", "10": "001", "21": "002"})])
    with Session(target) as s:
        rows = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).all()
        assert len(rows) == 3 and all(r.nivel == "subcuenta" for r in rows)
        assert all(r.total_debe_actualizado is None for r in rows)
        assert {r.centro_costo for r in rows} == {None, "001", "002"}


def test_unchanged_major_preserves_id_audit_and_icc_but_period_is_confirmed(target, tmp_path):
    first = run(target, tmp_path, [fila()])
    with Session(target) as s:
        row = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).one()
        row.total_debe_actualizado, row.total_haber_actualizado, row.es_obra = 15, 0, True
        s.add(row); s.commit(); s.refresh(row)
        saved = (row.id, row.version, row.updated_at, row.recalculado_en)
    second = run(target, tmp_path, [fila()])
    assert first['ejecucion_id'] != second['ejecucion_id']
    assert all(value >= 0 for value in second['meses'][0]['tiempos'].values())
    with Session(target) as s:
        row = s.get(ErpLibroMayor, saved[0])
        assert (row.id, row.version, row.updated_at, row.recalculado_en) == saved
        assert row.total_debe_actualizado == 15 and row.es_obra
        marker = s.exec(select(ErpActualizacionPeriodo)).one()
        assert marker.mayor_vigente and marker.ejecucion_id == second['ejecucion_id']
    run(target, tmp_path, [fila(debit='11')])
    with Session(target) as s:
        row = s.get(ErpLibroMayor, saved[0])
        assert row.version == saved[1] + 1
        assert row.saldo_acumulado == 111 and row.total_debe_actualizado is None


def test_repeat_replace_delete_stale_rows_and_independent_recalculation(target, tmp_path, monkeypatch):
    run(target, tmp_path, [fila(), fila()])
    run(target, tmp_path, [fila(), fila()])
    with Session(target) as s:
        assert len(s.exec(select(ErpLibroDiario)).all()) == 2
    run(target, tmp_path, [])
    monkeypatch.setattr(service, "leer_csv", lambda *a, **k: pytest.fail("No debe leer CSV"))
    report = service.recalcular_mayor(target, 1, "2026-01", "2026-02")
    assert report["estado"] == "COMPLETA"
    with Session(target) as s:
        assert not s.exec(select(ErpLibroDiario)).all()
        assert [r.saldo_acumulado for r in s.exec(select(ErpLibroMayor).where(
            ErpLibroMayor.periodo_anio == 2026))] == [100, 100]


def test_zero_subaccount_merges_openings_movements_and_existing_rows(target, tmp_path):
    with Session(target) as s:
        s.add_all([
            mayor(2025, 12, closing="20", nro_subcuenta="0"),
            mayor(2026, 1, closing="999", nro_subcuenta="0"),
            mayor(2026, 1, closing="999"),
        ])
        s.commit()
    run(target, tmp_path, [fila(debit="10", **{"10": "0"}),
                           fila(debit="5"),
                           fila(debit="3", **{"10": "001"}),
                           fila(debit="7", **{"9": "0", "10": "0", "21": "0"})],
        end="2026-02")
    with Session(target) as s:
        january = s.exec(select(ErpLibroMayor).where(
            ErpLibroMayor.periodo_anio == 2026, ErpLibroMayor.periodo_mes == 1)).all()
        merged = next(r for r in january if r.tipo_subcuenta is None and r.nro_subcuenta is None)
        assert len(january) == 3
        assert (merged.saldo_anterior, merged.total_debe, merged.saldo_acumulado) == (120, 15, 135)
        assert any(r.nro_subcuenta == "001" and r.saldo_acumulado == 3 for r in january)
        assert any(r.tipo_subcuenta == "0" and r.centro_costo == "0"
                   and r.nro_subcuenta is None and r.saldo_acumulado == 7 for r in january)
        february = s.exec(select(ErpLibroMayor).where(
            ErpLibroMayor.periodo_anio == 2026, ErpLibroMayor.periodo_mes == 2)).all()
        assert sorted(r.saldo_acumulado for r in february) == [3, 7, 135]
        diary = s.exec(select(ErpLibroDiario).order_by(ErpLibroDiario.id)).all()
        assert [r.nro_subcuenta for r in diary] == ["0", None, "001", "0"]
        historical = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2025)).all()
        assert len(historical) == 2 and any(r.nro_subcuenta == "0" for r in historical)


def test_missing_base_is_not_zero(target, tmp_path):
    with pytest.raises(service.ActualizacionError, match="Falta saldo anterior"):
        run(target, tmp_path, [fila("01/03/2026")], start="2026-03", end="2026-03")
    with Session(target) as s:
        assert not s.exec(select(ErpLibroDiario)).all()


def test_closed_period_is_controlled_by_caller_and_state_is_preserved(target, tmp_path):
    from app.models.erp.cash_periodo import ErpCashPeriodo
    ErpCashPeriodo.__table__.create(target)
    with Session(target) as s:
        s.add(ErpCashPeriodo(fecha_periodo=date(2026, 1, 1), estado="CERRADO"))
        s.commit()
    assert run(target, tmp_path, [fila()])["estado"] == "COMPLETA"
    with Session(target) as s:
        assert s.exec(select(ErpCashPeriodo.estado)).one() == "CERRADO"


@pytest.mark.parametrize("value", ["2025-12", "2026-13", "202601"])
def test_invalid_periods(value):
    with pytest.raises(ValueError):
        periodo(value)


@pytest.mark.parametrize("raw,expected", [("-,07", "-0.07"), (",07", "0.07"),
    ("+,07", "0.07"), ("-1.234,56", "-1234.56"), ("0", "0"), ("", "0")])
def test_decimal_locale_formats(raw, expected):
    assert importe(raw) == Decimal(expected)


def test_parser_repeated_headers_locale_and_raw_snapshot(tmp_path):
    path = archivo(tmp_path, [fila("01/01/2025"), fila(name="Descripción", debit="-1.234,56",
                                                   **{"5": "", "16": "Descripción de asiento", "10": "001"})], encoding="cp1252")
    parsed = leer_csv(path, date(2026, 1, 1), date(2026, 1, 1), archive_dir=tmp_path / "archive")
    assert parsed.excluded == 1 and parsed.encoding == "cp1252"
    assert parsed.archived.read_bytes() == path.read_bytes()
    assert importe("-1.234,56") == Decimal("-1234.56")
    assert len(parsed.rows[date(2026, 1, 1)]) == 1


def test_zero_company_with_processed_empty_base_can_continue(target, tmp_path):
    with Session(target) as s:
        row = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.source_id == 5)).one()
        s.delete(row)
        run_record = ErpActualizacion(empresa_id=1, periodo_desde=date(2025, 12, 1),
            periodo_hasta=date(2025, 12, 1), tipo="RECALCULO", estado="COMPLETA")
        s.add(run_record); s.flush()
        s.add(ErpActualizacionPeriodo(empresa_id=1, fecha_periodo=date(2025, 12, 1),
                                      mayor_vigente=True, ejecucion_id=run_record.id))
        s.commit()
    assert run(target, tmp_path, [], end="2026-02")["estado"] == "COMPLETA"


def test_resume_does_not_reimport_confirmed_month(target, tmp_path, monkeypatch):
    original = service.recalcular_mayor_mes
    def fail(s, company, month):
        if month.month == 2:
            raise RuntimeError("Reintentar")
        return original(s, company, month)
    monkeypatch.setattr(service, "recalcular_mayor_mes", fail)
    with pytest.raises(service.ActualizacionError) as error:
        run(target, tmp_path, [fila(), fila("01/02/2026")], end="2026-02")
    with Session(target) as s:
        january_id = s.exec(select(ErpLibroDiario.id)).one()
    monkeypatch.setattr(service, "recalcular_mayor_mes", original)
    result = service.reanudar_actualizacion(target, error.value.resultado["ejecucion_id"])
    assert result["estado"] == "COMPLETA"
    assert [x["periodo"] for x in result["meses"]] == ["2026-01", "2026-02"]
    with Session(target) as s:
        assert s.exec(select(ErpLibroDiario.id).where(ErpLibroDiario.periodo_mes == 1)).one() == january_id


def test_pending_filter_includes_reactivated(target):
    from app.routers.erp_cuenta_router import erp_cuenta_crud
    with Session(target) as s:
        s.add_all([ErpCuenta(nro_cuenta=200, descripcion="Pendiente"),
                   ErpCuenta(nro_cuenta=300, descripcion="Recuperada", estado_clasificacion="PENDIENTE_REACTIVADA")])
        s.commit()
        stmt = erp_cuenta_crud._apply_filters(select(ErpCuenta), {"estado_clasificacion": "PENDIENTE"})
        assert {x.nro_cuenta for x in s.exec(stmt)} == {200, 300}


def test_invalid_company_file_and_reversed_range(target, tmp_path):
    path = archivo(tmp_path, [fila()])
    with pytest.raises(ValueError, match="Empresa inexistente"):
        service.actualizar_erp(target, 99, "2026-01", "2026-01", path, archive_dir=tmp_path / "archive")
    with pytest.raises(FileNotFoundError):
        service.actualizar_erp(target, 1, "2026-01", "2026-01", tmp_path / "ausente.csv")
    with pytest.raises(ValueError, match="periodo_hasta"):
        service.actualizar_erp(target, 1, "2026-02", "2026-01", path)
    with Session(target) as s:
        assert not s.exec(select(ErpLibroDiario)).all()
        assert not s.exec(select(ErpActualizacion)).all()


def test_failure_in_posterior_month_preserves_window_and_stops_tail(target, tmp_path, monkeypatch):
    with Session(target) as s:
        s.add_all([mayor(2026, 3, closing="999"), mayor(2026, 4, closing="999")])
        s.commit()
    original = service.recalcular_mayor_mes
    calls = []
    def fail(s, company, month):
        calls.append(month.month)
        count = original(s, company, month)
        if month.month == 3:
            raise RuntimeError("Fallo en recorrido posterior")
        return count
    monkeypatch.setattr(service, "recalcular_mayor_mes", fail)
    with pytest.raises(service.ActualizacionError) as error:
        run(target, tmp_path, [fila()], end="2026-02")
    assert calls == [1, 2, 3]
    assert error.value.resultado["error"]["periodo"] == "2026-03"
    with Session(target) as s:
        rows = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026).order_by(
            ErpLibroMayor.periodo_mes)).all()
        assert [r.saldo_acumulado for r in rows] == [110, 110, 999, 999]
        diary_id = s.exec(select(ErpLibroDiario.id)).one()
    monkeypatch.setattr(service, "recalcular_mayor_mes", original)
    assert service.reanudar_actualizacion(target, error.value.resultado["ejecucion_id"])["estado"] == "COMPLETA"
    with Session(target) as s:
        assert s.exec(select(ErpLibroDiario.id)).one() == diary_id
        rows = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).all()
        assert all(r.saldo_acumulado == 110 for r in rows)

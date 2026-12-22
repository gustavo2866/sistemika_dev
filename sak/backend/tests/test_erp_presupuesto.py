import asyncio
from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import UploadFile
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, text
from sqlmodel import Session

from app.models.erp.presupuesto import ErpPresupuesto
from app.routers.erp_presupuesto_router import (
    _iter_month_range,
    EXPECTED_PRESUPUESTO_IMPORT_HEADERS,
    HONORARIOS_PROYECTO_CUENTA,
    HONORARIOS_INGRESO_CUENTA,
    distribute_presupuesto_conceptos_to_erp_rows,
    distribute_presupuesto_ingresos_to_erp_rows,
    erp_presupuesto_router,
    export_erp_presupuesto_panel_project,
    get_erp_presupuesto_panel,
    import_erp_presupuesto_panel_project,
)


def test_erp_presupuesto_model_and_router_registration():
    presupuesto = ErpPresupuesto(
        fecha=date.today(),
        proyecto_id=1,
        erp_cuenta_id=2,
        egreso=Decimal("100.50"),
        ingres=Decimal("200.25"),
        obreros_cantidad=Decimal("5"),
        obreros_costo=Decimal("300.00"),
    )

    assert presupuesto.proyecto_id == 1
    assert presupuesto.erp_cuenta_id == 2
    assert presupuesto.egreso == Decimal("100.50")
    assert presupuesto.ingres == Decimal("200.25")
    assert presupuesto.obreros_cantidad == Decimal("5")

    routes = [route.path for route in erp_presupuesto_router.routes]
    assert "/erp/presupuestos" in routes
    assert "/erp/presupuestos/panel" in routes
    assert "/erp/presupuestos/panel/copy" in routes
    assert "/erp/presupuestos/panel/clear" in routes
    assert "/erp/presupuestos/panel/real-income" in routes
    assert "/erp/presupuestos/sync-reales-range" in routes


def test_iter_month_range_includes_year_boundary():
    assert list(_iter_month_range("2025-11", "2026-02")) == [
        (2025, 11),
        (2025, 12),
        (2026, 1),
        (2026, 2),
    ]


def test_erp_presupuesto_export_import_headers_include_real_values():
    assert EXPECTED_PRESUPUESTO_IMPORT_HEADERS == [
        "centro costo",
        "periodo",
        "rubro",
        "cuenta",
        "empleados",
        "egresos",
        "ingresos",
        "real_ingresos",
        "real_egresos",
    ]


@pytest.mark.parametrize(
    "codigo,subrubro_id,es_obra",
    [
        ("5.01.01.001", 1, True),
        ("4.01.02.001", 1, True),
        ("50111017", 1, True),  # El codigo no determina la seleccion.
        ("5.01.01.001", 2, False),  # Prefijo de obra con otro subrubro.
        ("1.01.01.001", None, False),
        ("4.03.01.001", 2, False),
        ("5.01.01.001", 3, False),  # Mismo nombre, otro rubro contable padre.
        ("5.01.01.001", 4, False),  # Subrubro eliminado.
    ],
)
@pytest.mark.parametrize(
    "activo,rubro_id,cuenta_deleted,rubro_deleted,registro,expected",
    [
        (True, 1, False, False, None, True),  # Plantilla vacia de obra.
        (True, None, False, False, None, True),  # No requiere rubro operativo.
        (False, 1, False, False, None, False),
        (True, 1, False, True, None, True),
        (False, None, False, False, "cero", True),
        (True, None, False, False, "real", True),
        (True, None, False, False, "presupuesto", True),
        (True, 1, False, True, "real", True),
        (True, None, False, False, "otro_proyecto", True),
        (True, None, False, False, "otro_mes", True),
        (True, None, False, False, "otro_anio", True),
        (True, None, False, False, "eliminado", True),
        (True, 1, True, False, "real", False),
    ],
)
def test_erp_presupuesto_export_filters_accounts_and_preserves_existing_records(
    codigo, subrubro_id, es_obra, activo, rubro_id, cuenta_deleted, rubro_deleted,
    registro, expected,
):
    # Ejecutar la consulta real en una base aislada, sin acceder a datos locales.
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE erp_cuentas (
                id INTEGER PRIMARY KEY, rubro_id INTEGER, cod_cuenta TEXT,
                descripcion TEXT, nro_cuenta INTEGER, activo BOOLEAN, deleted_at TEXT,
                subrubro_contable_id INTEGER
            )
        """))
        connection.execute(text("""
            CREATE TABLE erp_rubros (id INTEGER PRIMARY KEY, nombre TEXT, deleted_at TEXT)
        """))
        connection.execute(text("""
            CREATE TABLE erp_rubros_contables (
                id INTEGER PRIMARY KEY, nombre TEXT, deleted_at TEXT
            )
        """))
        connection.execute(text("""
            CREATE TABLE erp_subrubros_contables (
                id INTEGER PRIMARY KEY, nombre TEXT, rubro_contable_id INTEGER,
                deleted_at TEXT
            )
        """))
        connection.execute(text("""
            INSERT INTO erp_rubros_contables VALUES
            (1, '01 - RESULTADO ACTIVIDADES', NULL), (2, 'Otro rubro', NULL)
        """))
        connection.execute(text("""
            INSERT INTO erp_subrubros_contables VALUES
            (1, '01 - OBRAS', 1, NULL), (2, '03 - INMOBILIARIA', 1, NULL),
            (3, '01 - OBRAS', 2, NULL), (4, '01 - OBRAS', 1, '2026-01-01')
        """))
        connection.execute(text("""
            CREATE TABLE erp_presupuestos (
                id INTEGER PRIMARY KEY, erp_cuenta_id INTEGER, proyecto_id INTEGER,
                fecha DATE, deleted_at TEXT, ingres NUMERIC, egreso NUMERIC,
                real_ingreso NUMERIC, real_egreso NUMERIC, obreros_cantidad NUMERIC
            )
        """))
        connection.execute(
            text("INSERT INTO erp_rubros VALUES (1, 'Pintura', :deleted)"),
            {"deleted": "2026-01-01" if rubro_deleted else None},
        )
        connection.execute(
            text("INSERT INTO erp_cuentas VALUES (1, :rubro, :codigo, 'Cuenta', 1, :activo, :deleted, :subrubro)"),
            {"rubro": rubro_id, "activo": activo, "codigo": codigo,
             "subrubro": subrubro_id,
             "deleted": "2026-01-01" if cuenta_deleted else None},
        )
        if registro:
            connection.execute(
                text("""
                    INSERT INTO erp_presupuestos VALUES
                    (1, 1, :proyecto, :fecha, :deleted, 0, :egreso, 0, :real, 0)
                """),
                {
                    "proyecto": 2 if registro == "otro_proyecto" else 1,
                    "fecha": {"otro_mes": "2026-10-01", "otro_anio": "2025-09-01"}.get(
                        registro, "2026-09-01"
                    ),
                    "deleted": "2026-01-01" if registro == "eliminado" else None,
                    "egreso": 50 if registro == "presupuesto" else 0,
                    "real": 100 if registro == "real" else 0,
                },
            )

    async def read_export(response):
        return b"".join([chunk async for chunk in response.body_iterator])

    try:
        with Session(engine) as db_session:
            session = MagicMock()
            session.get.return_value = SimpleNamespace(
                nombre="Obra", centro_costo="123", deleted_at=None,
            )
            session.exec.side_effect = db_session.exec
            response = export_erp_presupuesto_panel_project(
                periodo="2026-09", proyecto_id=1, session=session,
            )
            workbook = load_workbook(BytesIO(asyncio.run(read_export(response))))
            rows = list(workbook.active.values)
            assert list(rows[0]) == EXPECTED_PRESUPUESTO_IMPORT_HEADERS
            expected = expected and (es_obra or registro in {"cero", "real", "presupuesto"})
            assert len(rows) == (2 if expected else 1)
            if expected:
                assert rows[1][3] == f"{codigo} - Cuenta"
                assert workbook.active["H2"].protection.locked is (codigo == HONORARIOS_PROYECTO_CUENTA)
                assert rows[1][5] == (50 if registro == "presupuesto" else 0)
                assert rows[1][8] == (100 if registro == "real" else 0)
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "incluir_honorarios",
    [True, False],
)
def test_erp_presupuesto_panel_can_toggle_honorarios_account(
    incluir_honorarios,
):
    session = MagicMock()
    session.exec.return_value.all.return_value = []

    result = get_erp_presupuesto_panel(
        fecha_desde=date(2026, 9, 1),
        fecha_hasta=date(2026, 9, 30),
        estado="all",
        proyecto_id=None,
        incluir_honorarios=incluir_honorarios,
        session=session,
    )

    statement = session.exec.call_args.args[0]
    assert "erp_cuentas.cod_cuenta !=" not in str(statement)
    assert HONORARIOS_PROYECTO_CUENTA not in statement.compile().params.values()
    assert result["incluir_honorarios"] is incluir_honorarios
    assert result["rows"] == []


@pytest.mark.parametrize("incluir_gestion", [True, False])
def test_erp_presupuesto_panel_gestion_excludes_both_accounts(incluir_gestion):
    session = MagicMock()
    common = dict(proyecto_id=1, proyecto_nombre="Proyecto", year=2026, month=9,
                  ingresos=Decimal(0), egresos=Decimal(0), empleados=Decimal(0),
                  presupuesto_id=1, record_count=1)
    session.exec.return_value.all.return_value = [
        SimpleNamespace(**common, rubro_id=10, rubro_nombre="Trab Prelim", cuenta_id=100,
                        cuenta_codigo=HONORARIOS_PROYECTO_CUENTA, cuenta_nombre="Gestion",
                        cuenta_orden=1, real_ingresos=Decimal(0), real_egresos=Decimal(300)),
        SimpleNamespace(**common, rubro_id=20, rubro_nombre="Ingresos", cuenta_id=200,
                        cuenta_codigo=HONORARIOS_INGRESO_CUENTA, cuenta_nombre="Direccion",
                        cuenta_orden=2, real_ingresos=Decimal(5000), real_egresos=Decimal(0)),
        SimpleNamespace(**common, rubro_id=20, rubro_nombre="Ingresos", cuenta_id=201,
                        cuenta_codigo="4.01.01.001", cuenta_nombre="Otros ingresos",
                        cuenta_orden=3, real_ingresos=Decimal(7000), real_egresos=Decimal(0)),
    ]
    result = get_erp_presupuesto_panel(
        fecha_desde=date(2026, 9, 1), fecha_hasta=date(2026, 9, 30), estado="all",
        proyecto_id=None, incluir_honorarios=incluir_gestion,
        incluir_trabajos_terceros=True, session=session,
    )
    project = result["rows"][0]
    codes = {c["cuenta_codigo"] for r in project["rubros"] for c in r["cuentas"]}
    assert (HONORARIOS_PROYECTO_CUENTA in codes) is incluir_gestion
    assert (HONORARIOS_INGRESO_CUENTA in codes) is incluir_gestion
    assert "4.01.01.001" in codes
    assert project["months"]["2026-09"]["real_egresos"] == (300 if incluir_gestion else 0)
    income = next(r for r in project["rubros"] if r["rubro_nombre"] == "Ingresos")
    assert income["months"]["2026-09"]["real_ingresos"] == (12000 if incluir_gestion else 7000)


def _presupuesto_import_file(
    *,
    empleados=0,
    egresos=0,
    ingresos=0,
    real_ingresos=0,
    real_egresos=0,
):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(EXPECTED_PRESUPUESTO_IMPORT_HEADERS)
    sheet.append(
        [
            "123 - Proyecto de prueba",
            "2026-09",
            "1 - Rubro",
            "5.01 - Cuenta de prueba",
            empleados,
            egresos,
            ingresos,
            real_ingresos,
            real_egresos,
        ]
    )
    content = BytesIO()
    workbook.save(content)
    content.seek(0)
    return UploadFile(filename="presupuesto.xlsx", file=content)


def _presupuesto_import_session():
    session = MagicMock()
    session.get.return_value = SimpleNamespace(
        id=1,
        nombre="Proyecto de prueba",
        centro_costo=123,
        deleted_at=None,
    )
    session.exec.return_value.all.return_value = [
        SimpleNamespace(id=10, cod_cuenta="5.01")
    ]
    return session


@pytest.mark.asyncio
async def test_erp_presupuesto_import_validation_allows_negative_real_values():
    result = await import_erp_presupuesto_panel_project(
        periodo="2026-09",
        proyecto_id=1,
        process=False,
        file=_presupuesto_import_file(real_ingresos=-1250.50, real_egresos=-375.25),
        session=_presupuesto_import_session(),
    )

    assert result["valid"] is True
    assert result["errors"] == []
    assert result["rows_budgeted"] == 1
    assert result["processed"] is False


@pytest.mark.asyncio
async def test_erp_presupuesto_import_validation_still_rejects_negative_budget_values():
    result = await import_erp_presupuesto_panel_project(
        periodo="2026-09",
        proyecto_id=1,
        process=False,
        file=_presupuesto_import_file(egresos=-1),
        session=_presupuesto_import_session(),
    )

    assert result["valid"] is False
    assert result["errors"] == [
        "Fila 2: empleados, egresos e ingresos no pueden ser negativos."
    ]


def test_distribute_presupuesto_conceptos_to_erp_rows_uses_real_egreso_weights():
    rows = [
        {"erp_cuenta_id": 1, "concepto_id": 10, "real_egreso": Decimal("100")},
        {"erp_cuenta_id": 2, "concepto_id": 10, "real_egreso": Decimal("300")},
        {"erp_cuenta_id": 3, "concepto_id": 20, "real_egreso": Decimal("200")},
    ]

    result = distribute_presupuesto_conceptos_to_erp_rows(
        rows=rows,
        concepto_montos={10: Decimal("1200"), 20: Decimal("400")},
    )

    assert result == [
        {"erp_cuenta_id": 1, "concepto_id": 10, "real_egreso": Decimal("100"), "monto_distribuido": Decimal("300")},
        {"erp_cuenta_id": 2, "concepto_id": 10, "real_egreso": Decimal("300"), "monto_distribuido": Decimal("900")},
        {"erp_cuenta_id": 3, "concepto_id": 20, "real_egreso": Decimal("200"), "monto_distribuido": Decimal("400")},
    ]


def test_distribute_presupuesto_ingresos_to_erp_rows_uses_egreso_weights():
    rows = [
        {"erp_cuenta_id": 1, "egreso": Decimal("100"), "ingres": Decimal("0")},
        {"erp_cuenta_id": 2, "egreso": Decimal("300"), "ingres": Decimal("0")},
        {"erp_cuenta_id": 3, "egreso": Decimal("0"), "ingres": Decimal("0")},
    ]

    result = distribute_presupuesto_ingresos_to_erp_rows(
        rows=rows,
        monto_total=Decimal("400"),
    )

    assert result == [
        {"erp_cuenta_id": 1, "egreso": Decimal("100"), "ingres": Decimal("0"), "monto_distribuido": Decimal("100")},
        {"erp_cuenta_id": 2, "egreso": Decimal("300"), "ingres": Decimal("0"), "monto_distribuido": Decimal("300")},
    ]

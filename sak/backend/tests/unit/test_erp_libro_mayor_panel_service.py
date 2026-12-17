from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.indice import ErpIndice
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.rubro import ErpRubro
from app.models.proyecto import Proyecto
from app.models.user import User
from app.models.constructora.proyectos_conceptos import ProyectosConceptos
from app.models.erp.presupuesto import ErpPresupuesto
from app.routers.erp_presupuesto_router import (
    _build_panel_movimientos_stmt,
    get_erp_presupuesto_panel,
)
from app.services.erp_libro_mayor_panel_service import get_libro_mayor_reales_panel


@pytest.mark.parametrize('tipo', ['Resultado', 'Activo', 'Pasivo', 'Patrimonio', None])
def test_panels_keep_amounts_of_accounts_without_operational_rubro(db_session, tipo):
    user = User(nombre="Pendientes", email="pendientes@panel.test")
    account = ErpCuenta(nro_cuenta=5999, descripcion="Cuenta pendiente", cod_cuenta="5.99", tipo=tipo)
    db_session.add_all([user, account])
    db_session.flush()
    project = Proyecto(nombre="Obra pendiente", estado="02-ejecucion", centro_costo=999, responsable_id=user.id)
    db_session.add(project)
    db_session.flush()
    db_session.add_all([
        ErpIndice(codigo="ICC", fecha=date(2023, 12, 1), valor=100),
        ErpIndice(codigo="ICC", fecha=date.today().replace(day=1), valor=200),
        ErpPresupuesto(erp_cuenta_id=account.id, proyecto_id=project.id, fecha=date(2024, 1, 1), egreso=100),
        ErpLibroMayor(source_id=5999, empresa_id=1, periodo_anio=2024, periodo_mes=1,
            nivel="subcuenta", cuenta_codigo=5999, centro_costo="999", total_debe=100,
            total_haber=0, total_debe_actualizado=200, total_haber_actualizado=0,
            saldo_anterior=0, fecha_periodo=date(2024, 1, 1)),
    ])
    db_session.commit()
    budget = get_erp_presupuesto_panel(fecha_desde=date(2024, 1, 1), fecha_hasta=date(2024, 1, 31),
        estado="all", proyecto_id=project.id, incluir_honorarios=True,
        incluir_trabajos_terceros=True, session=db_session)["rows"][0]
    assert budget["months"]["2024-01"]["egresos"] == 100
    assert budget["rubros"][0]["rubro_nombre"] == "Pendiente de clasificación"
    historical_rows = get_libro_mayor_reales_panel(db_session, anio_desde=2024, anio_hasta=2024)["rows"]
    if tipo != 'Resultado':
        assert historical_rows == []  # El plan se conserva; las cuentas patrimoniales no son resultado.
        return
    historical = historical_rows[0]
    assert historical["total"]["historico"] == -100
    assert historical["rubros"][0]["rubro_nombre"] == "Pendiente de clasificación"


@pytest.mark.parametrize("include_third_party", [True, False])
@pytest.mark.parametrize("include_months", [True, False])
def test_panel_filtra_terceros_por_concepto_y_recalcula_totales(
    db_session, include_third_party, include_months,
):
    user = User(nombre="Filtro terceros", email="terceros@panel.test")
    rubro = ErpRubro(nombre="Rubro mixto")
    third_party = ProyectosConceptos(nombre="mo_terceros", signo=-1)
    materials = ProyectosConceptos(nombre="materiales", signo=-1)
    db_session.add_all([user, rubro, third_party, materials])
    db_session.add_all([
        ErpIndice(codigo="ICC", fecha=date(2023, 12, 1), valor=100),
        ErpIndice(codigo="ICC", fecha=date.today().replace(day=1), valor=200),
    ])
    db_session.flush()
    project = Proyecto(
        nombre="Filtro terceros", estado="02-ejecucion",
        centro_costo=103, responsable_id=user.id,
    )
    db_session.add(project)
    db_session.flush()
    for index, (concept_id, amount) in enumerate([
        (third_party.id, 100), (materials.id, 20), (None, 30),
    ]):
        account = ErpCuenta(
            rubro_id=rubro.id, nro_cuenta=5300 + index,
            cod_cuenta=f"5.03.{index}", descripcion=f"Cuenta {index}",
            proyectos_concepto_id=concept_id,
            tipo='Resultado',
        )
        db_session.add(account)
        db_session.flush()
        db_session.add(ErpPresupuesto(
            fecha=date(2024, 1, 1), proyecto_id=project.id,
            erp_cuenta_id=account.id, egreso=amount, real_egreso=amount * 2,
            obreros_cantidad=amount / 10,
        ))
        db_session.add(ErpLibroMayor(
            source_id=93000 + index, empresa_id=1,
            periodo_anio=2024, periodo_mes=1, nivel="subcuenta",
            cuenta_codigo=account.nro_cuenta, centro_costo="103",
            total_debe=amount, total_haber=0,
            total_debe_actualizado=amount * 2, total_haber_actualizado=0,
            saldo_anterior=amount * 10, fecha_periodo=date(2024, 1, 1),
        ))
    db_session.commit()
    expected = 150 if include_third_party else 50
    expected_accounts = 3 if include_third_party else 2
    # La misma consulta sirve a las vistas mensual y anual.
    for end_date in (date(2024, 1, 31), date(2024, 12, 31)):
        budget = get_erp_presupuesto_panel(
            fecha_desde=date(2024, 1, 1), fecha_hasta=end_date,
            estado="all", proyecto_id=None, incluir_honorarios=True,
            incluir_trabajos_terceros=include_third_party, session=db_session,
        )["rows"][0]
        assert budget["months"]["2024-01"]["egresos"] == expected
        assert budget["months"]["2024-01"]["real_egresos"] == expected * 2
        assert budget["months"]["2024-01"]["empleados"] == expected / 10
        assert len(budget["rubros"][0]["cuentas"]) == expected_accounts
        assert budget["rubros"][0]["months"] == budget["months"]

    historical = get_libro_mayor_reales_panel(
        db_session, anio_desde=2024, anio_hasta=2024,
        incluir_meses=include_months,
        incluir_trabajos_terceros=include_third_party,
    )["rows"][0]
    assert historical["saldo_inicial"]["historico"] == -expected * 10
    assert historical["years"]["2024"]["historico"] == -expected
    assert historical["years"]["2024"]["actual"] == -expected * 2
    assert historical["total"]["historico"] == -expected * 11
    assert len(historical["rubros"][0]["cuentas"]) == expected_accounts
    assert historical["rubros"][0]["total"] == historical["total"]
    if include_months:
        assert historical["months"]["2024-01"] == historical["years"]["2024"]

    # El detalle de movimientos utiliza el mismo concepto y conserva cuentas sin concepto.
    statement = _build_panel_movimientos_stmt(
        2024, 1, project.id, "egreso",
        incluir_trabajos_terceros=include_third_party,
    )
    assert ("mo_terceros" in statement.compile().params.values()) is (not include_third_party)


def test_panel_reales_agrupa_historico_y_actual_por_anio(db_session):
    user = User(nombre="Panel Reales", email="panel@reales.test")
    rubro = ErpRubro(nombre="Materiales", activo=True)
    income_rubro = ErpRubro(nombre="Ingresos", activo=True)
    db_session.add(user)
    db_session.add(rubro)
    db_session.add(income_rubro)
    db_session.commit()
    db_session.refresh(user)
    db_session.refresh(rubro)
    db_session.refresh(income_rubro)

    project = Proyecto(
        nombre="Obra Panel",
        estado="02-ejecucion",
        centro_costo=101,
        responsable_id=user.id,
    )
    account = ErpCuenta(
        rubro_id=rubro.id,
        nro_cuenta=5101,
        cod_cuenta="5.01",
        descripcion="Materiales",
        tipo='Resultado',
    )
    income_account = ErpCuenta(
        rubro_id=income_rubro.id,
        nro_cuenta=4101,
        cod_cuenta="4.01",
        descripcion="Ingresos",
        tipo='Resultado',
    )
    db_session.add(project)
    db_session.add(account)
    db_session.add(income_account)
    db_session.add_all(
        [
            ErpIndice(
                codigo="ICC",
                fecha=date(2023, 12, 1),
                valor=Decimal("100"),
            ),
            ErpIndice(
                codigo="ICC",
                fecha=date.today().replace(day=1),
                valor=Decimal("200"),
            ),
        ]
    )
    db_session.commit()

    db_session.add_all(
        [
            ErpLibroMayor(
                source_id=91001,
                empresa_id=1,
                periodo_anio=2024,
                periodo_mes=1,
                nivel="subcuenta",
                cuenta_codigo=5101,
                centro_costo="101",
                total_debe=Decimal("100"),
                total_haber=Decimal("-20"),
                total_debe_actualizado=Decimal("150"),
                total_haber_actualizado=Decimal("-30"),
                saldo_periodo=Decimal("80"),
                saldo_acumulado=Decimal("1080"),
                saldo_anterior=Decimal("1000"),
                recalculado_en=datetime.now(timezone.utc),
                fecha_periodo=date(2024, 1, 1),
            ),
            ErpLibroMayor(
                source_id=91002,
                empresa_id=1,
                periodo_anio=2025,
                periodo_mes=1,
                nivel="subcuenta",
                cuenta_codigo=5101,
                centro_costo="101",
                total_debe=Decimal("200"),
                total_haber=Decimal("0"),
                total_debe_actualizado=Decimal("240"),
                total_haber_actualizado=Decimal("0"),
                saldo_periodo=Decimal("0"),
                saldo_acumulado=Decimal("0"),
                saldo_anterior=Decimal("0"),
                recalculado_en=datetime.now(timezone.utc),
                fecha_periodo=date(2025, 1, 1),
            ),
            ErpLibroMayor(
                source_id=91003,
                empresa_id=1,
                periodo_anio=2024,
                periodo_mes=1,
                nivel="subcuenta",
                cuenta_codigo=4101,
                centro_costo="101",
                total_debe=Decimal("0"),
                total_haber=Decimal("-500"),
                total_debe_actualizado=Decimal("0"),
                total_haber_actualizado=Decimal("-600"),
                saldo_periodo=Decimal("-500"),
                saldo_acumulado=Decimal("-2500"),
                saldo_anterior=Decimal("-2000"),
                recalculado_en=datetime.now(timezone.utc),
                fecha_periodo=date(2024, 1, 1),
            ),
            ErpLibroMayor(
                source_id=91004,
                empresa_id=1,
                periodo_anio=2024,
                periodo_mes=2,
                nivel="subcuenta",
                cuenta_codigo=5101,
                centro_costo="101",
                total_debe=Decimal("50"),
                total_haber=Decimal("0"),
                total_debe_actualizado=Decimal("60"),
                total_haber_actualizado=Decimal("0"),
                saldo_anterior=Decimal("1080"),
                fecha_periodo=date(2024, 2, 1),
            ),
        ]
    )
    db_session.commit()

    result = get_libro_mayor_reales_panel(
        db_session,
        anio_desde=2024,
        anio_hasta=2025,
    )

    assert result["years"] == [2024, 2025]
    assert len(result["rows"]) == 1
    project_row = result["rows"][0]
    assert project_row["saldo_inicial"] == {"historico": 1000.0, "actual": 2000.0}
    assert project_row["years"]["2024"] == {"historico": 370.0, "actual": 420.0}
    assert project_row["years"]["2025"] == {"historico": -200.0, "actual": -240.0}
    assert project_row["total"] == {"historico": 1170.0, "actual": 2180.0}

    material_row = next(
        item for item in project_row["rubros"] if item["rubro_nombre"] == "Materiales"
    )
    assert material_row["saldo_inicial"] == {"historico": -1000.0, "actual": -2000.0}
    assert material_row["years"]["2024"] == {"historico": -130.0, "actual": -180.0}
    assert material_row["cuentas"][0]["cuenta_codigo"] == "5.01"
    assert material_row["cuentas"][0]["cuenta_numero"] == 5101

    monthly = get_libro_mayor_reales_panel(
        db_session, anio_desde=2024, anio_hasta=2025, incluir_meses=True,
    )
    monthly_project = monthly["rows"][0]
    assert monthly_project["months"]["2024-01"] == {"historico": 420.0, "actual": 480.0}
    assert monthly_project["months"]["2024-02"] == {"historico": -50.0, "actual": -60.0}
    assert monthly_project["months"]["2025-01"] == {"historico": -200.0, "actual": -240.0}

    def assert_same_totals(annual_entity, monthly_entity):
        assert "months" not in annual_entity
        for field in ("saldo_inicial", "years", "total"):
            assert monthly_entity[field] == annual_entity[field]
        for year in (2024, 2025):
            for field in ("historico", "actual"):
                assert sum(
                    values[field]
                    for key, values in monthly_entity["months"].items()
                    if key.startswith(str(year))
                ) == monthly_entity["years"][str(year)][field]

    assert_same_totals(project_row, monthly_project)
    for annual_rubro, monthly_rubro in zip(project_row["rubros"], monthly_project["rubros"]):
        assert_same_totals(annual_rubro, monthly_rubro)
        for annual_account, monthly_account in zip(annual_rubro["cuentas"], monthly_rubro["cuentas"]):
            assert_same_totals(annual_account, monthly_account)

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models.erp.cash_periodo import ErpCashPeriodo


@pytest.mark.parametrize("rate", [None, "1500.123456", "0.000001"])
def test_periodo_admite_cotizacion_opcional_positiva(rate):
    periodo = ErpCashPeriodo.model_validate({"fecha_periodo": date(2026, 11, 1), "cotizacion_dolar": rate})
    assert periodo.cotizacion_dolar == (None if rate is None else Decimal(rate))


@pytest.mark.parametrize("rate", [0, -1, "NaN", "Infinity", "1.1234567", "1000000000000", True])
def test_periodo_rechaza_cotizacion_invalida(rate):
    with pytest.raises(ValueError):
        ErpCashPeriodo.model_validate({"fecha_periodo": date(2026, 11, 1), "cotizacion_dolar": rate})


@pytest.mark.parametrize("estado", ["CERRADO", "EN_CIERRE", "ABIERTO"])
def test_erp_cash_periodo_preserva_campos_y_normaliza_estado(estado) -> None:
    periodo = ErpCashPeriodo.model_validate(
        {
            "fecha_periodo": date(2026, 8, 1),
            "estado": f" {estado.lower()} ",
            "movimientos_count": 120,
            "saldos_count": 20,
        }
    )

    assert periodo.fecha_periodo == date(2026, 8, 1)
    assert periodo.estado == estado
    assert periodo.movimientos_count == 120
    assert periodo.saldos_count == 20


def test_erp_cash_periodo_rechaza_fecha_que_no_inicia_el_mes() -> None:
    with pytest.raises(ValidationError, match="primer dia del mes"):
        ErpCashPeriodo.model_validate(
            {
                "fecha_periodo": date(2026, 8, 15),
                "estado": "ABIERTO",
            }
        )


def test_erp_cash_periodo_rechaza_estado_desconocido() -> None:
    with pytest.raises(ValidationError, match="ABIERTO, EN_CIERRE o CERRADO"):
        ErpCashPeriodo.model_validate(
            {
                "fecha_periodo": date(2026, 8, 1),
                "estado": "EN_PROCESO",
            }
        )

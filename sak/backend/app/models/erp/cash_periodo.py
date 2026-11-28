from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, List, Optional

from pydantic import Field as PydanticField, TypeAdapter, field_validator
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Index, Integer, String, text
from sqlmodel import Field

from app.models.base import Base


_DOLLAR_RATE = TypeAdapter(Annotated[Decimal, PydanticField(gt=0, max_digits=18, decimal_places=6)])


def validate_dollar_rate(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return _DOLLAR_RATE.validate_python(value)
    except ValueError as exc:
        raise ValueError("La cotización del dólar debe ser mayor que cero, con hasta 12 enteros y 6 decimales") from exc


class ErpCashPeriodo(Base, table=True):
    """Estado operativo de cada periodo mensual del CashFlow."""

    __tablename__ = "erp_cash_periodos"
    __table_args__ = (
        CheckConstraint("cotizacion_dolar IS NULL OR cotizacion_dolar > 0", name="ck_erp_cash_periodos_cotizacion_dolar_positive"),
        CheckConstraint(
            "estado IN ('ABIERTO', 'EN_CIERRE', 'CERRADO')",
            name="ck_erp_cash_periodos_estado_valid",
        ),
        CheckConstraint(
            "movimientos_count >= 0",
            name="ck_erp_cash_periodos_movimientos_count_nonnegative",
        ),
        CheckConstraint(
            "saldos_count >= 0",
            name="ck_erp_cash_periodos_saldos_count_nonnegative",
        ),
        Index(
            "uq_erp_cash_periodos_activo_fecha_periodo",
            "fecha_periodo",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    __searchable_fields__: ClassVar[List[str]] = ["estado"]

    fecha_periodo: date = Field(
        index=True,
        description="Primer dia del mes controlado",
    )
    cotizacion_dolar: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=18, decimal_places=6,
        description="Cotización mensual, expresada en pesos por dólar estadounidense",
    )
    diario_cash_importado: bool = Field(default=False, sa_column=Column(Boolean, nullable=False, server_default="false"))
    mayor_cash_importado: bool = Field(default=False, sa_column=Column(Boolean, nullable=False, server_default="false"))
    estado: str = Field(
        default="ABIERTO",
        sa_column=Column(
            String(20),
            nullable=False,
            index=True,
            server_default=text("'ABIERTO'"),
        ),
        description="Estado operativo del periodo: ABIERTO, EN_CIERRE o CERRADO",
    )
    ultima_sincronizacion: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
        description="Fecha y hora de la ultima sincronizacion",
    )
    movimientos_count: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
        description="Cantidad de movimientos sincronizados",
    )
    saldos_count: int = Field(
        default=0,
        sa_column=Column(Integer, nullable=False, server_default=text("0")),
        description="Cantidad de saldos sincronizados",
    )
    cerrado_en: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
        description="Fecha y hora en que se cerro el periodo",
    )
    cerrado_por_id: Optional[int] = Field(
        default=None,
        foreign_key="users.id",
        index=True,
        description="Usuario que cerro el periodo",
    )

    @field_validator("fecha_periodo")
    @classmethod
    def validar_fecha_inicio_mes(cls, value: date) -> date:
        if value.day != 1:
            raise ValueError("fecha_periodo debe ser el primer dia del mes")
        return value

    @field_validator("cotizacion_dolar", mode="before")
    @classmethod
    def validar_cotizacion_dolar(cls, value):
        return validate_dollar_rate(value)

    @field_validator("estado", mode="before")
    @classmethod
    def normalizar_estado(cls, value: object) -> str:
        estado = str(value or "").strip().upper()
        if estado not in {"ABIERTO", "EN_CIERRE", "CERRADO"}:
            raise ValueError("estado debe ser ABIERTO, EN_CIERRE o CERRADO")
        return estado

    def __repr__(self) -> str:
        return (
            f"ErpCashPeriodo(id={self.id}, fecha_periodo={self.fecha_periodo}, "
            f"estado='{self.estado}')"
        )

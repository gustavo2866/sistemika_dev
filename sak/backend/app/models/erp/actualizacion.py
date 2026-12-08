"""Registro técnico de Actualización ERP; sin interfaz de seguimiento."""
from datetime import date
from typing import Optional

from sqlalchemy import Column, Index, JSON, UniqueConstraint, text
from sqlmodel import Field

from app.models.base import Base


class ErpActualizacion(Base, table=True):
    __tablename__ = "erp_actualizaciones"
    __table_args__ = (
        Index("uq_erp_actualizacion_activa", "empresa_id", unique=True,
              postgresql_where=text("estado = 'EJECUTANDO'"),
              sqlite_where=text("estado = 'EJECUTANDO'")),
    )

    empresa_id: int = Field(index=True)
    periodo_desde: date
    periodo_hasta: date
    tipo: str = Field(max_length=20)
    estado: str = Field(default="EJECUTANDO", max_length=20)
    archivo_origen: Optional[str] = None
    archivo_conservado: Optional[str] = None
    archivo_sha256: Optional[str] = Field(default=None, max_length=64)
    resultado: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class ErpActualizacionPeriodo(Base, table=True):
    __tablename__ = "erp_actualizaciones_periodos"
    __table_args__ = (
        UniqueConstraint("empresa_id", "fecha_periodo", name="uq_erp_actualizacion_periodo"),
    )

    empresa_id: int = Field(index=True)
    fecha_periodo: date = Field(index=True)
    mayor_vigente: bool = Field(default=False)
    ejecucion_id: int = Field(foreign_key="erp_actualizaciones.id")

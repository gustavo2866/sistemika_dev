"""Archivos recibidos y ejecución durable de Sincronización ERP."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Column, DateTime, Index, JSON, LargeBinary, text
from sqlmodel import Field

from app.models.base import Base


class ErpSyncArchivo(Base, table=True):
    """Recepciones históricas; las nuevas cargas se guardan únicamente en GCS."""
    __tablename__ = "erp_sync_archivos"

    empresa_id: int = Field(index=True)
    usuario_id: int
    actualizar_pendientes: bool = False
    nombre_diario: str
    diario: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    nombre_pendientes: Optional[str] = None
    pendientes: Optional[bytes] = Field(default=None, sa_column=Column(LargeBinary))


class ErpSincronizacion(Base, table=True):
    __tablename__ = "erp_sincronizaciones"
    __table_args__ = (
        Index("uq_erp_sync_en_curso", "exclusividad", unique=True,
              postgresql_where=text("estado IN ('PENDIENTE','EJECUTANDO','ERROR')"),
              sqlite_where=text("estado IN ('PENDIENTE','EJECUTANDO','ERROR')")),
    )

    exclusividad: int = Field(default=1)
    usuario_id: int
    periodo_desde: date
    periodo_hasta: date
    estado: str = Field(default="PENDIENTE", max_length=20)
    etapa: str = Field(default="preparar", max_length=80)
    configuracion: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    resultado: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    error: Optional[str] = None
    worker_token: Optional[str] = None
    lease_hasta: Optional[datetime] = Field(default=None, sa_column=Column(DateTime(timezone=True)))

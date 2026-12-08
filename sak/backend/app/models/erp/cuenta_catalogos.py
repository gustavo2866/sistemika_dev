"""Clasificaciones contables locales; independientes de los rubros de obra."""
from typing import ClassVar

from sqlalchemy import UniqueConstraint
from sqlmodel import Field

from app.models.base import Base


class CatalogoContable(Base):
    __searchable_fields__: ClassVar[list[str]] = ["nombre"]
    nombre: str = Field(max_length=100)
    activo: bool = Field(default=True)


class ErpRubroContable(CatalogoContable, table=True):
    __tablename__ = "erp_rubros_contables"
    __table_args__ = (UniqueConstraint("nombre", name="uq_rubro_contable_nombre"),)


class ErpSubrubroContable(CatalogoContable, table=True):
    __tablename__ = "erp_subrubros_contables"
    __table_args__ = (
        UniqueConstraint("rubro_contable_id", "nombre", name="uq_subrubro_contable_nombre"),
        UniqueConstraint("id", "rubro_contable_id", name="uq_subrubro_contable_padre"),
    )
    rubro_contable_id: int = Field(foreign_key="erp_rubros_contables.id", index=True)


class ErpFaseContable(CatalogoContable, table=True):
    __tablename__ = "erp_fases_contables"
    __table_args__ = (UniqueConstraint("nombre", name="uq_fase_contable_nombre"),)


class ErpAnalisisContable(CatalogoContable, table=True):
    __tablename__ = "erp_analisis_contables"
    __table_args__ = (UniqueConstraint("nombre", name="uq_analisis_contable_nombre"),)

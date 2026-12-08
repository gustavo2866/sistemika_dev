from typing import ClassVar, List, Optional, TYPE_CHECKING
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKeyConstraint, JSON, UniqueConstraint

from sqlmodel import Field, Relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.erp.rubro import ErpRubro
    from app.models.constructora.proyectos_conceptos import ProyectosConceptos


class ErpCuenta(Base, table=True):
    __tablename__ = "erp_cuentas"
    __table_args__ = (
        UniqueConstraint("nro_cuenta", name="uq_erp_cuentas_nro_cuenta"),
        ForeignKeyConstraint(
            ["subrubro_contable_id", "rubro_contable_id"],
            ["erp_subrubros_contables.id", "erp_subrubros_contables.rubro_contable_id"],
            name="fk_cuenta_subrubro_padre",
        ),
        CheckConstraint("subrubro_contable_id IS NULL OR rubro_contable_id IS NOT NULL", name="ck_cuenta_subrubro_rubro"),
        CheckConstraint("estado_clasificacion IN ('PENDIENTE', 'PENDIENTE_REACTIVADA', 'COMPLETA')", name="ck_cuenta_clasificacion"),
        CheckConstraint("origen_alta IN ('ERP_INICIAL', 'CSV', 'MANUAL', 'LEGADO')", name="ck_cuenta_origen"),
        CheckConstraint("es_resultado IS NULL OR es_resultado IN ('S', 'N')", name="ck_cuenta_resultado"),
        CheckConstraint("prueba_acida_x_y IS NULL OR prueba_acida_x_y IN ('X', 'Y')", name="ck_cuenta_prueba_acida"),
    )

    __searchable_fields__: ClassVar[List[str]] = ["cod_cuenta", "descripcion"]

    rubro_id: Optional[int] = Field(
        default=None,
        foreign_key="erp_rubros.id",
        index=True,
        description="ID del rubro",
    )
    nro_cuenta: int = Field(
        index=True,
        description="Número de cuenta",
    )
    cod_cuenta: Optional[str] = Field(
        default=None,
        max_length=50,
        index=True,
        description="Código de cuenta (ej: 5.01.01.001)",
    )
    descripcion: str = Field(
        max_length=500,
        description="Descripción de la cuenta",
    )
    activo: bool = Field(
        default=True,
        index=True,
        description="Indica si la cuenta está activa",
    )
    proyectos_concepto_id: Optional[int] = Field(
        default=None,
        foreign_key="proyectos_conceptos.id",
        index=True,
        description="ID del concepto de proyectos asociado",
    )

    rubro_contable_id: Optional[int] = Field(default=None, foreign_key="erp_rubros_contables.id", index=True)
    subrubro_contable_id: Optional[int] = Field(default=None, index=True)
    fase_id: Optional[int] = Field(default=None, foreign_key="erp_fases_contables.id", index=True)
    analisis_id: Optional[int] = Field(default=None, foreign_key="erp_analisis_contables.id", index=True)
    tipo: Optional[str] = Field(default=None, max_length=30)
    moneda: Optional[str] = Field(default=None, max_length=5)
    es_resultado: Optional[str] = Field(default=None, max_length=1)
    nivel_1: Optional[int] = None
    nivel_2: Optional[int] = None
    nivel_3: Optional[int] = None
    prueba_acida_x_y: Optional[str] = Field(default=None, max_length=1)
    creado_en_erp: Optional[datetime] = Field(default=None, sa_column=Column(DateTime(timezone=False)))
    estado_clasificacion: str = Field(default="PENDIENTE", max_length=20, index=True)
    origen_alta: str = Field(default="MANUAL", max_length=20)
    ultima_sincronizacion_erp: Optional[datetime] = Field(default=None, sa_column=Column(DateTime(timezone=True)))
    # Copia recibida, no un segundo maestro editable. Datetimes serializados ISO.
    erp_origen: Optional[dict] = Field(default=None, sa_column=Column(JSON))

    # Relationship
    rubro: Optional["ErpRubro"] = Relationship(back_populates="cuentas")
    proyectos_concepto: Optional["ProyectosConceptos"] = Relationship()

    def __repr__(self) -> str:
        return (
            f"ErpCuenta(id={self.id}, rubro_id={self.rubro_id}, "
            f"proyectos_concepto_id={self.proyectos_concepto_id}, "
            f"cod_cuenta='{self.cod_cuenta}', descripcion='{self.descripcion}')"
        )

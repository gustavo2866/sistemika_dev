"use client";

import { ArrowLeft } from "lucide-react";
import { useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import { CreateButton } from "@/components/create-button";
import { ExportButton } from "@/components/export-button";
import { FilterButton } from "@/components/filter-form";
import {
  BooleanListColumn,
  FormOrderListRowActions,
  ListNumber,
  ListPaginator,
  ListText,
  NumberListColumn,
  ResponsiveDataTable,
  TextListColumn,
  buildListFilters,
} from "@/components/forms/form_order";
import { List, LIST_CONTAINER_STANDARD_PLUS } from "@/components/list";
import { ReferenceField } from "@/components/reference-field";
import { ACTIVO_SELECT_CHOICES, ORIGEN_ALTA_CHOICES, TIPO_CONTABLE_CHOICES } from "./model";

const filters = buildListFilters(
  [
    {
      type: "text",
      props: {
        source: "q",
        label: "Buscar",
        placeholder: "Buscar cuentas",
        alwaysOn: true,
        className: "w-[120px] sm:w-[170px]",
      },
    },
    {
      type: "reference",
      referenceProps: {
        source: "rubro_id",
        reference: "erp/rubros",
        label: "Rubro",
      },
      selectProps: {
        optionText: "nombre",
        emptyText: "Todos",
        className: "w-full",
      },
    },
    {
      type: "reference",
      referenceProps: {
        source: "proyectos_concepto_id",
        reference: "constructora/proyectos-conceptos",
        label: "Concepto",
      },
      selectProps: {
        optionText: "nombre",
        emptyText: "Todos",
        className: "w-full",
      },
    },
    {
      type: "text",
      props: {
        source: "cod_cuenta",
        label: "Codigo",
      },
    },
    {
      type: "select",
      props: {
        source: "estado_clasificacion", label: "Clasificación",
        choices: [{ id: "PENDIENTE", name: "Pendientes (todas)" },
          { id: "PENDIENTE_REACTIVADA", name: "Pendiente — reactivada" }, { id: "COMPLETA", name: "Completa" }],
        emptyText: "Todas",
      },
    },
    {
      type: "select",
      props: {
        source: "origen_alta",
        label: "Origen",
        choices: ORIGEN_ALTA_CHOICES,
        emptyText: "Todos",
      },
    },
    {
      type: "select",
      props: {
        source: "activo",
        label: "Activo",
        choices: ACTIVO_SELECT_CHOICES,
        emptyText: "Todos",
      },
    },
    {
      type: "select",
      props: {
        source: "tipo",
        label: "Tipo",
        choices: TIPO_CONTABLE_CHOICES,
        emptyText: "Todos",
      },
    },
    {
      type: "select",
      props: {
        source: "cuenta_nueva",
        label: "Cuenta nueva",
        choices: ACTIVO_SELECT_CHOICES,
        emptyText: "Todas",
      },
    },
  ],
  { keyPrefix: "erp-cuentas" },
);

const actionButtonClass = "h-7 px-2 text-[10px] sm:h-8 sm:px-3 sm:text-xs";

type ErpCuentaListProps = {
  embedded?: boolean;
  rowClick?: any;
  perPage?: number;
  createTo?: string;
};

const ListActions = ({ createTo }: { createTo?: string }) => (
  <div className="flex flex-wrap items-center gap-2">
    <FilterButton filters={filters} size="sm" buttonClassName={actionButtonClass} />
    <CreateButton className={actionButtonClass} label="Crear" to={createTo} />
    <ExportButton className={actionButtonClass} label="Exportar" />
  </div>
);

export const ErpCuentaList = ({
  embedded = false,
  rowClick = "edit",
  perPage = 10,
  createTo,
}: ErpCuentaListProps = {}) => {
  const navigate = useNavigate();
  const handleBack = () => {
    navigate(-1);
  };
  return (
  <List
    resource="erp/cuentas"
    title={<span className="inline-flex flex-wrap items-center gap-3">
      <Button type="button" variant="ghost" className="h-8 px-2 text-sm font-medium text-primary" onClick={handleBack}>
        <ArrowLeft className="size-3.5" />Volver
      </Button>
      <span>Cuentas ERP</span>
    </span>}
    filters={filters}
    actions={<ListActions createTo={createTo} />}
    debounce={300}
    queryOptions={{ refetchOnMount: "always" }}
    perPage={perPage}
    pagination={<ListPaginator />}
    sort={{ field: "nro_cuenta", order: "ASC" }}
    containerClassName={embedded ? "w-full max-w-none" : LIST_CONTAINER_STANDARD_PLUS}
    disableSyncWithLocation={embedded}
    showBreadcrumb={!embedded}
    showHeader={!embedded}
  >
    <ResponsiveDataTable
      rowClick={rowClick}
      mobileConfig={{
        primaryField: "descripcion",
        secondaryFields: ["cod_cuenta", "tipo", "moneda", "rubro_contable_id", "activo"],
      }}
      className="text-[11px] [&_th]:text-[11px] [&_td]:text-[11px]"
    >
      <NumberListColumn source="nro_cuenta" label="Nro." className="w-[70px]">
        <ListNumber source="nro_cuenta" />
      </NumberListColumn>
      <TextListColumn source="cod_cuenta" label="Codigo" className="w-[120px]">
        <ListText source="cod_cuenta" />
      </TextListColumn>
      <TextListColumn source="descripcion" label="Descripcion">
        <ListText source="descripcion" className="whitespace-normal break-words" />
      </TextListColumn>
      <TextListColumn source="tipo" label="Tipo" className="w-[90px]">
        <ListText source="tipo" />
      </TextListColumn>
      <TextListColumn source="moneda" label="Moneda" className="w-[65px]">
        <ListText source="moneda" />
      </TextListColumn>
      <TextListColumn source="rubro_contable_id" label="Rubro contable" className="w-[150px]">
        <ReferenceField source="rubro_contable_id" reference="erp/rubros-contables" link={false}>
          <ListText source="nombre" className="whitespace-normal break-words" />
        </ReferenceField>
      </TextListColumn>
      <BooleanListColumn source="activo" label="Activa" className="w-[70px]" />
      <TextListColumn label="Acciones" className="w-[64px]">
        <FormOrderListRowActions showShow={!embedded} />
      </TextListColumn>
    </ResponsiveDataTable>
  </List>
  );
};

export default ErpCuentaList;

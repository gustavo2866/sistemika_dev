"use client";

import { ExportButton } from "@/components/export-button";
import { FilterButton } from "@/components/filter-form";
import {
  DateListColumn,
  FormOrderListRowActions,
  ListDate,
  ListMoney,
  ListNumber,
  ListPaginator,
  ListText,
  NumberListColumn,
  ResponsiveDataTable,
  TextListColumn,
  buildListFilters,
  type SetupListComponentProps,
} from "@/components/forms/form_order";
import { List, LIST_CONTAINER_WIDE } from "@/components/list";
import { ReferenceField } from "@/components/reference-field";
import { CASH_CHOICES } from "./model";

const filters = buildListFilters(
  [
    { type: "text", props: { source: "q", label: "Buscar", placeholder: "Buscar movimientos", alwaysOn: true } },
    { type: "text", props: { source: "periodo_anio", label: "Año", alwaysOn: true } },
    { type: "text", props: { source: "periodo_mes", label: "Mes", alwaysOn: true } },
    { type: "select", props: { source: "cash", label: "Cash", choices: CASH_CHOICES, emptyText: "Todos" } },
  ],
  { keyPrefix: "erp-cash-diario" },
);

const actionButtonClass = "h-7 px-2 text-[10px] sm:h-8 sm:px-3 sm:text-xs";
const ListActions = () => (
  <div className="flex flex-wrap items-center gap-2">
    <FilterButton filters={filters} size="sm" buttonClassName={actionButtonClass} />
    <ExportButton className={actionButtonClass} label="Exportar" />
  </div>
);

export const ErpCashDiarioList = ({ rowClick = "edit" }: SetupListComponentProps = {}) => (
  <List
    resource="erp/cash/diario"
    title="Diario Cash"
    filters={filters}
    actions={<ListActions />}
    debounce={300}
    perPage={10}
    pagination={<ListPaginator />}
    sort={{ field: "fecha", order: "DESC" }}
    containerClassName={LIST_CONTAINER_WIDE}
  >
    <ResponsiveDataTable
      rowClick={rowClick}
      mobileConfig={{ primaryField: "descripcion", secondaryFields: ["fecha", "cuenta_codigo", "cash"] }}
      className="text-[11px] [&_th]:text-[11px] [&_td]:text-[11px]"
    >
      <DateListColumn source="fecha" label="Fecha" className="w-[95px]"><ListDate source="fecha" /></DateListColumn>
      <NumberListColumn source="empresa_id" label="Empresa" className="w-[70px]"><ListNumber source="empresa_id" /></NumberListColumn>
      <TextListColumn source="nro_asiento" label="Asiento" className="w-[90px]"><ListText source="nro_asiento" /></TextListColumn>
      <NumberListColumn source="cuenta_codigo" label="Cuenta" className="w-[90px]"><ListNumber source="cuenta_codigo" /></NumberListColumn>
      <TextListColumn source="descripcion" label="Descripción"><ListText source="descripcion" className="whitespace-normal break-words" /></TextListColumn>
      <TextListColumn source="rubro" label="Rubro" className="w-[150px]"><ListText source="rubro" /></TextListColumn>
      <NumberListColumn source="debe" label="Debe" className="w-[105px]"><ListMoney source="debe" showCurrency={false} /></NumberListColumn>
      <NumberListColumn source="haber" label="Haber" className="w-[105px]"><ListMoney source="haber" showCurrency={false} /></NumberListColumn>
      <TextListColumn source="cash" label="Cash" className="w-[60px]"><ListText source="cash" /></TextListColumn>
      <TextListColumn source="cuenta_cash_id" label="Cuenta Cash" className="w-[160px]">
        <ReferenceField source="cuenta_cash_id" reference="erp/cash/cuentas" link={false}><ListText source="descripcion" /></ReferenceField>
      </TextListColumn>
      <TextListColumn label="Acciones" className="w-[64px]"><FormOrderListRowActions showShow={false} /></TextListColumn>
    </ResponsiveDataTable>
  </List>
);

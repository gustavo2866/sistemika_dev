"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { required } from "ra-core";
import { Create } from "@/components/create";
import { Edit } from "@/components/edit";
import { CreateButton } from "@/components/create-button";
import { ExportButton } from "@/components/export-button";
import { FilterButton } from "@/components/filter-form";
import { List, LIST_CONTAINER_STANDARD } from "@/components/list";
import { ReferenceField } from "@/components/reference-field";
import { SimpleForm } from "@/components/simple-form";
import {
  BooleanListColumn, buildListFilters, FormBoolean, FormOrderListRowActions,
  FormOrderToolbar, FormReferenceAutocomplete, FormText, HiddenInput, ListPaginator,
  ListText, ResponsiveDataTable, SectionBaseTemplate, TextListColumn,
  type SetupListComponentProps, type SetupCreateComponentProps, type SetupEditComponentProps,
} from "@/components/forms/form_order";
import {
  ACTIVO_CHOICES, CATALOGO_DEFAULTS, catalogoContableSchema, subrubroContableSchema,
  normalizeCatalogoPayload, type CatalogoContableConfig, type CatalogoContableValues,
} from "./model";

type Config = { config: CatalogoContableConfig };
const actionClass = "h-7 px-2 text-[10px] sm:h-8 sm:px-3 sm:text-xs";

export const CatalogoContableList = ({ config, embedded = false, rowClick = "edit", createTo,
  perPage = 10 }: Config & SetupListComponentProps & { perPage?: number }) => {
  const filters = buildListFilters([
    { type: "text", props: { source: "q", label: "Buscar", placeholder: "Buscar por nombre",
      alwaysOn: true, className: "w-[170px]" } },
    ...(config.subrubro ? [{ type: "reference" as const, referenceProps: {
      source: "rubro_contable_id", reference: "erp/rubros-contables", label: "Rubro contable",
    }, selectProps: { optionText: "nombre", emptyText: "Todos" } }] : []),
    { type: "select", props: { source: "activo", label: "Activo", choices: ACTIVO_CHOICES, emptyText: "Todos" } },
  ], { keyPrefix: config.resource });
  return <List resource={config.resource} title={config.title} filters={filters}
    actions={<div className="flex items-center gap-2">
      <FilterButton filters={filters} size="sm" buttonClassName={actionClass} />
      <CreateButton to={createTo} label="Crear" className={actionClass} />
      <ExportButton label="Exportar" className={actionClass} />
    </div>} debounce={300} perPage={perPage} pagination={<ListPaginator />}
    sort={{ field: "nombre", order: "ASC" }} containerClassName={embedded ? "w-full max-w-none" : LIST_CONTAINER_STANDARD}
    showBreadcrumb={!embedded} showHeader={!embedded}>
    <ResponsiveDataTable rowClick={rowClick} mobileConfig={{ primaryField: "nombre", secondaryFields: ["activo"] }}
      className="text-[11px] [&_th]:text-[11px] [&_td]:text-[11px]">
      <TextListColumn source="nombre" label="Nombre"><ListText source="nombre" /></TextListColumn>
      {config.subrubro && <TextListColumn source="rubro_contable_id" label="Rubro contable">
        <ReferenceField source="rubro_contable_id" reference="erp/rubros-contables" link={false}>
          <ListText source="nombre" />
        </ReferenceField>
      </TextListColumn>}
      <BooleanListColumn source="activo" label="Activo" className="w-[90px]" />
      <TextListColumn label="Acciones" className="w-[88px]">
        <FormOrderListRowActions showShow={false} getEditPath={typeof rowClick === "function"
          ? (record) => rowClick(record.id, config.resource, record) : undefined} />
      </TextListColumn>
    </ResponsiveDataTable>
  </List>;
};

const CatalogoContableForm = ({ config }: Config) => <SimpleForm<CatalogoContableValues>
  className="w-full max-w-2xl" defaultValues={CATALOGO_DEFAULTS}
  resolver={zodResolver(config.subrubro ? subrubroContableSchema : catalogoContableSchema) as any}
  toolbar={<FormOrderToolbar />}>
  <SectionBaseTemplate title={`Datos de ${config.singular}`} defaultOpen main={
    <div className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
      {config.subrubro && <div className="sm:col-span-2">
        <FormReferenceAutocomplete referenceProps={{ source: "rubro_contable_id", reference: "erp/rubros-contables" }}
          inputProps={{ optionText: "nombre", label: "Rubro contable", validate: required() }} widthClass="w-full" />
      </div>}
      <FormText source="nombre" label="Nombre" validate={required()} maxLength={100} widthClass="w-full" />
      <FormBoolean source="activo" label="Activo" />
      <HiddenInput source="version" />
    </div>
  } />
</SimpleForm>;

const useCatalogoMutationOptions = (resource: string) => {
  const queryClient = useQueryClient();
  return { onSettled: (_data: unknown, error: unknown) => {
    if (!error) {
      void queryClient.invalidateQueries({ queryKey: [resource] });
      void queryClient.invalidateQueries({ queryKey: ["erp-mayor-contable-panel"] });
      void queryClient.invalidateQueries({ queryKey: ["erp-patrimonial-panel"] });
      void queryClient.invalidateQueries({ queryKey: ["erp-resultados-panel"] });
      void queryClient.invalidateQueries({ queryKey: ["erp-balance-panel"] });
    }
  } };
};

export const CatalogoContableCreate = ({ config, embedded = false, redirect = "list" }: Config & SetupCreateComponentProps) => {
  const mutationOptions = useCatalogoMutationOptions(config.resource);
  return <Create resource={config.resource} title={`Crear ${config.singular}`} redirect={redirect}
    transform={normalizeCatalogoPayload} mutationOptions={mutationOptions}
    showBreadcrumb={!embedded} showHeader={!embedded}>
    <CatalogoContableForm config={config} />
  </Create>;
};

export const CatalogoContableEdit = ({ config, embedded = false, id, redirect = "list" }: Config & SetupEditComponentProps) => {
  const mutationOptions = useCatalogoMutationOptions(config.resource);
  return <Edit resource={config.resource} id={id} title={`Editar ${config.singular}`} redirect={redirect}
    transform={normalizeCatalogoPayload} mutationMode="pessimistic" mutationOptions={mutationOptions}
    showBreadcrumb={!embedded} showHeader={!embedded}>
    <CatalogoContableForm config={config} />
  </Edit>;
};

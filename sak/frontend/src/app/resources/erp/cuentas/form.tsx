"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect } from "react";
import { required, useRecordContext } from "ra-core";
import { useFormContext, useWatch } from "react-hook-form";

import { FormOrderToolbar } from "@/components/forms";
import {
  FormBoolean,
  FormNumber,
  FormReferenceAutocomplete,
  FormSelect,
  FormText,
  HiddenInput,
  SectionBaseTemplate,
} from "@/components/forms/form_order";
import { SimpleForm } from "@/components/simple-form";
import {
  ERP_CUENTA_DEFAULT,
  ERP_CUENTA_RULES,
  CLASIFICACION_CHOICES,
  MONEDA_CHOICES,
  PRUEBA_ACIDA_CHOICES,
  TIPO_CONTABLE_CHOICES,
  erpCuentaSchema,
  getEsResultado,
  getEstadoClasificacion,
  type ErpCuenta,
  type ErpCuentaFormValues,
} from "./model";

const ErpCuentaEstado = () => {
  const record = useRecordContext<ErpCuenta>();
  const { setValue } = useFormContext();
  const [descripcion, cod_cuenta, tipo, moneda, rubro_contable_id] = useWatch({
    name: ["descripcion", "cod_cuenta", "tipo", "moneda", "rubro_contable_id"],
  });
  const estado = getEstadoClasificacion({ descripcion, cod_cuenta, tipo, moneda, rubro_contable_id }, record?.estado_clasificacion);
  useEffect(() => { setValue("estado_clasificacion", estado); }, [estado, setValue]);
  return <FormText source="estado_clasificacion" label="Estado de clasificación" readOnly widthClass="w-full"
    format={() => CLASIFICACION_CHOICES.find((choice) => choice.id === estado)?.name ?? estado} />;
};

const ErpCuentaMainFields = () => {
  const record = useRecordContext<ErpCuenta>();
  return (
  <div className="flex flex-col gap-2">
    <div className="grid items-end gap-2 md:grid-cols-[80px_minmax(0,1fr)_140px_70px]">
      <FormNumber
        key="nro_cuenta"
        source="nro_cuenta"
        label="Nro. cuenta"
        readOnly={record?.id != null}
        validate={required()}
        min={0}
        step={1}
        widthClass="w-full"
      />
      <FormText
        key="descripcion"
        source="descripcion"
        name="descripcion"
        id="erp-cuenta-descripcion"
        autoComplete="off"
        label="Descripción"
        validate={required()}
        widthClass="w-full"
        maxLength={ERP_CUENTA_RULES.DESCRIPCION.MAX_LENGTH}
      />
      <FormText
        key="cod_cuenta"
        source="cod_cuenta"
        name="cod_cuenta"
        id="erp-cuenta-codigo"
        autoComplete="off"
        label="Código"
        validate={required()}
        widthClass="w-full"
        maxLength={ERP_CUENTA_RULES.COD_CUENTA.MAX_LENGTH}
      />
      <FormBoolean key="activo" source="activo" label="Activo" defaultValue className="pb-1" />
    </div>
    <div className="grid gap-2 md:grid-cols-3">
      <FormSelect key="tipo" source="tipo" label="Tipo contable" choices={TIPO_CONTABLE_CHOICES} validate={required()} emptyText="Seleccionar" widthClass="w-full" />
      <FormSelect key="moneda" source="moneda" label="Moneda" choices={MONEDA_CHOICES} validate={required()} emptyText="Seleccionar" widthClass="w-full" />
      <ErpCuentaEstado />
    </div>
  </div>
);
};

const ErpCuentaErpFields = () => {
  const { setValue } = useFormContext();
  const rubroContableId = useWatch({ name: "rubro_contable_id" });
  const tipo = useWatch({ name: "tipo" });
  useEffect(() => {
    setValue("es_resultado", getEsResultado(tipo));
  }, [tipo, setValue]);
  return (
  <div className="flex flex-col gap-2">
    <div className="grid gap-2 md:grid-cols-3">
      <FormReferenceAutocomplete
        key="rubro_contable_id"
        referenceProps={{ source: "rubro_contable_id", reference: "erp/rubros-contables", filter: { activo: true } }}
        inputProps={{ optionText: "nombre", label: "Rubro contable", validate: required(),
          onSelectionChange: () => setValue("subrubro_contable_id", null, { shouldDirty: true, shouldValidate: true }),
        }}
        widthClass="w-full"
      />
      <FormReferenceAutocomplete
        key={`subrubro_contable_id:${rubroContableId ?? "sin-rubro"}`}
        referenceProps={{ source: "subrubro_contable_id", reference: "erp/subrubros-contables",
          filter: { activo: true, rubro_contable_id: rubroContableId || -1 } }}
        inputProps={{ optionText: "nombre", label: "Subrubro contable", disabled: !rubroContableId }}
        widthClass="w-full"
      />
      <FormReferenceAutocomplete
        key="analisis_id"
        referenceProps={{ source: "analisis_id", reference: "erp/analisis-contables", filter: { activo: true } }}
        inputProps={{ optionText: "nombre", label: "Análisis" }}
        widthClass="w-full"
      />
    </div>
    <div className="grid gap-2 md:grid-cols-[1fr_1fr_2fr]">
      <FormText key="es_resultado" source="es_resultado" label="Es resultado" readOnly
        format={() => tipo ? (getEsResultado(tipo) === "S" ? "Sí" : "No") : "Sin definir"} widthClass="w-full" />
      <FormSelect key="prueba_acida_x_y" source="prueba_acida_x_y" label="Prueba ácida" choices={PRUEBA_ACIDA_CHOICES} emptyText="Sin definir" widthClass="w-full" />
      <FormText key="creado_en_erp" source="creado_en_erp" label="Creación en ERP" readOnly
      format={(value) => value ? String(value).replace("T", " ").slice(0, 19) : ""} widthClass="w-full" />
    </div>
  </div>
  );
};

const ErpCuentaCashPresupuestoFields = () => (
  <div className="grid gap-2 md:grid-cols-2">
    <FormReferenceAutocomplete
      referenceProps={{
        source: "rubro_id",
        reference: "erp/rubros",
        filter: { activo: true },
      }}
      inputProps={{
        optionText: "nombre",
        label: "Rubro operativo",
      }}
      widthClass="w-full"
    />
    <FormReferenceAutocomplete
      referenceProps={{
        source: "proyectos_concepto_id",
        reference: "constructora/proyectos-conceptos",
        filter: { activo: true },
      }}
      inputProps={{
        optionText: "nombre",
        label: "Concepto de proyecto",
        placeholder: "Selecciona un concepto (opcional)",
      }}
      widthClass="w-full"
    />
  </div>
);

export const ErpCuentaForm = () => {
  const record = useRecordContext<ErpCuenta>();
  return (
  <SimpleForm<ErpCuentaFormValues>
    key={record ? `${record.id}:${record.version ?? 0}` : "nueva-cuenta"}
    record={record}
    className="w-full max-w-2xl"
    resolver={zodResolver(erpCuentaSchema) as any}
    toolbar={<FormOrderToolbar />}
    defaultValues={ERP_CUENTA_DEFAULT}
  >
    <SectionBaseTemplate
      title="Datos de la cuenta"
      main={<ErpCuentaMainFields />}
      defaultOpen
    />
    <SectionBaseTemplate
      title="Datos incorporados del ERP"
      main={<ErpCuentaErpFields />}
      defaultOpen
    />
    <SectionBaseTemplate
      title="Parámetros Cash y presupuesto"
      main={<ErpCuentaCashPresupuestoFields />}
      defaultOpen
    />
    <HiddenInput source="version" />
  </SimpleForm>
  );
};

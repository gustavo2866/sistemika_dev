"use client";

import { BadgeField } from "@/components/badge-field";
import { DateField } from "@/components/date-field";
import { FormOrderEditButton } from "@/components/forms/form_order";
import { NumberField } from "@/components/number-field";
import { ReferenceField } from "@/components/reference-field";
import { Show } from "@/components/show";
import { SimpleShowLayout } from "@/components/simple-show-layout";
import { TextField } from "@/components/text-field";
import { SelectField } from "@/components/select-field";
import { CLASIFICACION_CHOICES } from "./model";

export const ErpCuentaShow = () => (
  <Show title="Cuenta ERP" actions={<FormOrderEditButton />}>
    <SimpleShowLayout>
      <TextField source="id" label="ID" />
      <ReferenceField source="rubro_id" reference="erp/rubros" label="Rubro operativo">
        <TextField source="nombre" />
      </ReferenceField>
      <NumberField source="nro_cuenta" label="Nro. cuenta" />
      <TextField source="cod_cuenta" label="Codigo" />
      <TextField source="descripcion" label="Descripcion" />
      <TextField source="tipo" label="Tipo contable" />
      <TextField source="moneda" label="Moneda" />
      <ReferenceField source="rubro_contable_id" reference="erp/rubros-contables" label="Rubro contable">
        <TextField source="nombre" />
      </ReferenceField>
      <ReferenceField source="subrubro_contable_id" reference="erp/subrubros-contables" label="Subrubro contable">
        <TextField source="nombre" />
      </ReferenceField>
      <ReferenceField source="fase_id" reference="erp/fases-contables" label="Fase">
        <TextField source="nombre" />
      </ReferenceField>
      <ReferenceField source="analisis_id" reference="erp/analisis-contables" label="Análisis">
        <TextField source="nombre" />
      </ReferenceField>
      <SelectField source="estado_clasificacion" choices={CLASIFICACION_CHOICES} />
      <TextField source="origen_alta" label="Origen" />
      <TextField source="es_resultado" label="Es resultado (S/N)" />
      <NumberField source="nivel_1" label="Nivel 1" />
      <NumberField source="nivel_2" label="Nivel 2" />
      <NumberField source="nivel_3" label="Nivel 3" />
      <TextField source="prueba_acida_x_y" label="Prueba ácida (X/Y)" />
      <DateField source="creado_en_erp" />
      <DateField source="ultima_sincronizacion_erp" />
      <ReferenceField
        source="proyectos_concepto_id"
        reference="constructora/proyectos-conceptos"
        label="Concepto"
      >
        <TextField source="nombre" />
      </ReferenceField>
      <BadgeField source="activo" label="Activo" />
      <DateField source="created_at" />
      <DateField source="updated_at" />
    </SimpleShowLayout>
  </Show>
);

export default ErpCuentaShow;

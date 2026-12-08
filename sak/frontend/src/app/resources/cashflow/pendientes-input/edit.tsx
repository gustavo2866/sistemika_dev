"use client";

import { Edit, type EditProps } from "@/components/edit";
import { FormOrderDeleteButton } from "@/components/forms";
import { ErpCashPendientesInputForm } from "./form";
import { normalizeErpCashPendientesInputPayload } from "./model";

export const ErpCashPendientesInputEdit = ({ id, redirect = "list" }: { id?: EditProps["id"]; redirect?: EditProps["redirect"] } = {}) => (
  <Edit
    id={id}
    redirect={redirect}
    title="Editar pendiente Cash"
    className="w-full max-w-5xl"
    mutationMode="pessimistic"
    transform={normalizeErpCashPendientesInputPayload}
    actions={
      <div className="flex justify-end">
        <FormOrderDeleteButton />
      </div>
    }
  >
    <ErpCashPendientesInputForm />
  </Edit>
);

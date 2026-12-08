"use client";

import { Edit, type EditProps } from "@/components/edit";
import { FormOrderDeleteButton } from "@/components/forms";
import { ErpLibroMayorForm } from "./form";
import { normalizeErpLibroMayorPayload } from "./model";


export const ErpLibroMayorEdit = ({ id, redirect = "list" }: { id?: EditProps["id"]; redirect?: EditProps["redirect"] } = {}) => (
  <Edit
    id={id}
    redirect={redirect}
    title="Editar registro de Libro Mayor"
    className="max-w-5xl w-full"
    mutationMode="pessimistic"
    transform={normalizeErpLibroMayorPayload}
    actions={<div className="flex justify-end"><FormOrderDeleteButton /></div>}
  >
    <ErpLibroMayorForm />
  </Edit>
);

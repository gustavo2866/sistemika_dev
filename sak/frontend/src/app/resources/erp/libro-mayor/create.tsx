"use client";

import { Create, type CreateProps } from "@/components/create";
import { ErpLibroMayorForm } from "./form";
import { normalizeErpLibroMayorPayload } from "./model";


export const ErpLibroMayorCreate = ({ redirect = "list" }: { redirect?: CreateProps["redirect"] } = {}) => (
  <Create
    redirect={redirect}
    title="Crear registro de Libro Mayor"
    className="max-w-5xl w-full"
    transform={normalizeErpLibroMayorPayload}
  >
    <ErpLibroMayorForm />
  </Create>
);

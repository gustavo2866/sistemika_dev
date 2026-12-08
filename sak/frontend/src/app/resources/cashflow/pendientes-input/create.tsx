"use client";

import { Create, type CreateProps } from "@/components/create";
import { ErpCashPendientesInputForm } from "./form";
import { normalizeErpCashPendientesInputPayload } from "./model";

export const ErpCashPendientesInputCreate = ({ redirect = "list" }: { redirect?: CreateProps["redirect"] } = {}) => (
  <Create
    redirect={redirect}
    title="Crear pendiente Cash"
    className="w-full max-w-5xl"
    transform={normalizeErpCashPendientesInputPayload}
  >
    <ErpCashPendientesInputForm />
  </Create>
);

"use client";

import { z } from "zod";

const optionalVersion = z.preprocess(
  (value) => (value === "" || value === null || value === undefined ? undefined : value),
  z.coerce.number().int().positive().optional(),
);

const optionalMetodoProyeccionId = z.preprocess(
  (value) => (value === "" || value === null || value === undefined ? undefined : value),
  z.coerce.number().int().positive().optional(),
);

export type ErpCashCuenta = {
  id: number | string;
  descripcion: string;
  tipo?: ErpCashCuentaTipo | null;
  id_metodo_proyeccion?: number | string | null;
  cuenta_cash_referencia_id?: number | string | null;
  cuentas_cash_referencia_ids?: number[];
  porcentaje?: number | string | null;
  version?: number | string | null;
};

export type ErpCashCuentaTipo = "Ingreso" | "Egreso" | "Fondo";

export const ERP_CASH_CUENTA_TIPO_CHOICES: Array<{
  id: ErpCashCuentaTipo;
  name: string;
}> = [
  { id: "Ingreso", name: "Ingreso" },
  { id: "Egreso", name: "Egreso" },
  { id: "Fondo", name: "Fondo" },
];

export const normalizeErpCashCuentaTipo = (value: unknown) => {
  if (value === null || value === undefined) return "";
  return String(value).trim();
};

const optionalTipo = z.preprocess(
  (value) => normalizeErpCashCuentaTipo(value) || undefined,
  z.enum(["Ingreso", "Egreso", "Fondo"]).optional(),
);

export const erpCashCuentaSchema = z.object({
  descripcion: z.string().trim().min(1).max(255),
  tipo: optionalTipo,
  id_metodo_proyeccion: optionalMetodoProyeccionId,
  cuentas_cash_referencia_ids: z.array(z.coerce.number().int().positive()).default([]),
  porcentaje: z.preprocess((value) => value === "" || value == null ? undefined : value, z.coerce.number().finite().optional()),
  tipo_calculo_metodo: z.string().optional(),
  version: optionalVersion,
}).superRefine((values, ctx) => {
  if (values.tipo_calculo_metodo === "RELACIONAL") {
    if (!values.cuentas_cash_referencia_ids.length) ctx.addIssue({ code: "custom", message: "Seleccioná al menos una cuenta de referencia", path: ["cuentas_cash_referencia_ids"] });
    if (new Set(values.cuentas_cash_referencia_ids).size !== values.cuentas_cash_referencia_ids.length) ctx.addIssue({ code: "custom", message: "Las cuentas no pueden repetirse", path: ["cuentas_cash_referencia_ids"] });
    if (values.porcentaje == null) ctx.addIssue({ code: "custom", message: "El porcentaje es obligatorio", path: ["porcentaje"] });
  }
});

export type ErpCashCuentaFormValues = z.infer<typeof erpCashCuentaSchema>;

export const ERP_CASH_CUENTA_DEFAULT: Partial<ErpCashCuentaFormValues> = {
  descripcion: "",
  tipo: undefined,
  id_metodo_proyeccion: undefined,
};

export const normalizeErpCashCuentaPayload = (data: Partial<ErpCashCuentaFormValues>) => {
  const payload: Record<string, unknown> = {
    descripcion: String(data.descripcion ?? "").trim(),
    tipo: normalizeErpCashCuentaTipo(data.tipo) || null,
    id_metodo_proyeccion:
      data.id_metodo_proyeccion == null || String(data.id_metodo_proyeccion).trim() === ""
        ? null
        : Number(data.id_metodo_proyeccion),
    cuentas_cash_referencia_ids: data.tipo_calculo_metodo === "RELACIONAL" ? data.cuentas_cash_referencia_ids ?? [] : [],
    porcentaje: data.tipo_calculo_metodo === "RELACIONAL" ? data.porcentaje ?? null : null,
  };
  if (data.version != null) payload.version = Number(data.version);
  return payload;
};

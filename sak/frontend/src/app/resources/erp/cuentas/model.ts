"use client";

import { z } from "zod";

export const ERP_CUENTA_RULES = {
  COD_CUENTA: {
    MAX_LENGTH: 50,
  },
  DESCRIPCION: {
    MAX_LENGTH: 500,
  },
} as const;

const optionalId = z.preprocess(
  (value) => (value === "" || value === null || value === undefined ? undefined : value),
  z.coerce.number().int().positive().optional(),
);

const optionalVersion = z.preprocess(
  (value) => (value === "" || value === null || value === undefined ? undefined : value),
  z.coerce.number().int().positive().optional(),
);

const optionalChoice = <T extends readonly [string, ...string[]]>(values: T) =>
  z.preprocess((value) => (value === "" || value == null ? undefined : value), z.enum(values).optional());

export const TIPO_CONTABLE_CHOICES = ["Activo", "Pasivo", "Patrimonio", "Resultado"].map((value) => ({ id: value, name: value }));
export const MONEDA_CHOICES = ["ARS", "USD", "EUR"].map((value) => ({ id: value, name: value }));
export const RESULTADO_CHOICES = [{ id: "S", name: "Sí" }, { id: "N", name: "No" }];
export const CLASIFICACION_CHOICES = [
  { id: "PENDIENTE", name: "Pendiente" },
  { id: "PENDIENTE_REACTIVADA", name: "Pendiente — reactivada" },
  { id: "COMPLETA", name: "Completa" },
];
export const PRUEBA_ACIDA_CHOICES = [{ id: "X", name: "X" }, { id: "Y", name: "Y" }];

export const getEsResultado = (tipo?: string | null): "S" | "N" | null =>
  tipo ? (tipo === "Resultado" ? "S" : "N") : null;

export const getEstadoClasificacion = (data: {
  descripcion?: unknown; cod_cuenta?: unknown; tipo?: unknown; moneda?: unknown; rubro_contable_id?: unknown;
}, previousState?: string | null): string => {
  const complete = [data.descripcion, data.cod_cuenta, data.tipo, data.moneda, data.rubro_contable_id]
    .every((value) => Boolean(value) && String(value).trim() !== "");
  return complete ? "COMPLETA" : previousState === "PENDIENTE_REACTIVADA" ? "PENDIENTE_REACTIVADA" : "PENDIENTE";
};

const booleanFromInput = z.preprocess((value) => {
  if (typeof value === "boolean") return value;
  if (value === "true" || value === "1" || value === 1) return true;
  if (value === "false" || value === "0" || value === 0) return false;
  if (value == null || value === "") return true;
  return Boolean(value);
}, z.boolean());

export type ErpCuenta = {
  id: number | string;
  rubro_id?: number | string | null;
  nro_cuenta?: number | string | null;
  cod_cuenta?: string | null;
  descripcion?: string | null;
  activo?: boolean | string | number | null;
  rubro_contable_id?: number | null;
  subrubro_contable_id?: number | null;
  fase_id?: number | null;
  analisis_id?: number | null;
  tipo?: string | null;
  moneda?: string | null;
  es_resultado?: "S" | "N" | null;
  nivel_1?: number | null;
  nivel_2?: number | null;
  nivel_3?: number | null;
  prueba_acida_x_y?: "X" | "Y" | null;
  creado_en_erp?: string | null;
  estado_clasificacion?: "PENDIENTE" | "PENDIENTE_REACTIVADA" | "COMPLETA";
  origen_alta?: "ERP_INICIAL" | "CSV" | "MANUAL" | "LEGADO";
  proyectos_concepto_id?: number | string | null;
  rubro?: {
    id?: number | string;
    nombre?: string | null;
  } | null;
  proyectos_concepto?: {
    id?: number | string;
    nombre?: string | null;
    signo?: number | string | null;
  } | null;
  created_at?: string | null;
  updated_at?: string | null;
  version?: number | string | null;
};

export const erpCuentaSchema = z.object({
  rubro_id: optionalId,
  nro_cuenta: z.coerce.number().int().min(0),
  cod_cuenta: z.preprocess((value) => value ?? "", z.string().trim().min(1, "El código es obligatorio").max(ERP_CUENTA_RULES.COD_CUENTA.MAX_LENGTH)),
  descripcion: z.string().trim().min(1, "La descripción es obligatoria").max(ERP_CUENTA_RULES.DESCRIPCION.MAX_LENGTH),
  activo: booleanFromInput,
  proyectos_concepto_id: optionalId,
  rubro_contable_id: optionalId.refine((value) => value !== undefined, { message: "El rubro contable es obligatorio" }),
  subrubro_contable_id: optionalId,
  analisis_id: optionalId,
  tipo: optionalChoice(["Activo", "Pasivo", "Patrimonio", "Resultado"]).refine((value) => Boolean(value), { message: "El tipo contable es obligatorio" }),
  moneda: optionalChoice(["ARS", "USD", "EUR"]).refine((value) => Boolean(value), { message: "La moneda es obligatoria" }),
  es_resultado: optionalChoice(["S", "N"]),
  prueba_acida_x_y: optionalChoice(["X", "Y"]),
  version: optionalVersion,
});

export type ErpCuentaFormValues = z.infer<typeof erpCuentaSchema>;

export const ERP_CUENTA_DEFAULT: Partial<ErpCuentaFormValues> = {
  rubro_id: undefined,
  nro_cuenta: 0,
  cod_cuenta: "",
  descripcion: "",
  activo: true,
  proyectos_concepto_id: undefined,
};

const toNumber = (value: unknown, fallback = 0) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
};

const toOptionalNumber = (value: unknown) => {
  if (value === "" || value === null || value === undefined) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};

const toBoolean = (value: unknown, fallback = true) => {
  if (typeof value === "boolean") return value;
  if (value === "true" || value === "1" || value === 1) return true;
  if (value === "false" || value === "0" || value === 0) return false;
  return fallback;
};

export const normalizeErpCuentaPayload = (data: Partial<ErpCuentaFormValues>) => {
  const payload: Record<string, unknown> = {
    rubro_id: toOptionalNumber(data.rubro_id),
    nro_cuenta: toNumber(data.nro_cuenta),
    cod_cuenta: String(data.cod_cuenta ?? "").trim() || null,
    descripcion: String(data.descripcion ?? "").trim(),
    activo: toBoolean(data.activo),
    proyectos_concepto_id: toOptionalNumber(data.proyectos_concepto_id),
  };

  const version = toOptionalNumber(data.version);
  if (version != null) payload.version = version;

  for (const field of ["rubro_contable_id", "subrubro_contable_id", "analisis_id"] as const) {
    if (field in data) payload[field] = toOptionalNumber(data[field]);
  }
  for (const field of ["tipo", "moneda", "prueba_acida_x_y"] as const) {
    if (field in data) payload[field] = data[field] || null;
  }
  if ("tipo" in data) payload.es_resultado = getEsResultado(data.tipo);

  return payload;
};

export const ACTIVO_SELECT_CHOICES = [
  { id: "true", name: "Si" },
  { id: "false", name: "No" },
];

export const ORIGEN_ALTA_CHOICES = [
  { id: "ERP_INICIAL", name: "Carga inicial ERP" },
  { id: "CSV", name: "Importación CSV" },
  { id: "MANUAL", name: "Alta manual" },
  { id: "LEGADO", name: "Preexistente" },
];

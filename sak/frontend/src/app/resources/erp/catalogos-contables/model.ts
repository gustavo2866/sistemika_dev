import { z } from "zod";

export type CatalogoContableConfig = {
  resource: string;
  title: string;
  singular: string;
  subrubro?: boolean;
};

const version = z.preprocess((value) => value == null || value === "" ? undefined : value,
  z.coerce.number().int().positive().optional());
const fields = {
  nombre: z.string().trim().min(1, "Ingresá un nombre").max(100),
  activo: z.boolean().default(true),
  version,
};
export const catalogoContableSchema = z.object(fields);
export const subrubroContableSchema = z.object({ ...fields,
  rubro_contable_id: z.coerce.number().int().positive("Seleccioná un rubro contable"),
});
export type CatalogoContableValues = z.infer<typeof catalogoContableSchema> & { rubro_contable_id?: number };
export const CATALOGO_DEFAULTS = { nombre: "", activo: true };
export const ACTIVO_CHOICES = [{ id: "true", name: "Sí" }, { id: "false", name: "No" }];
export const normalizeCatalogoPayload = (data: CatalogoContableValues) => ({
  ...data,
  nombre: String(data.nombre ?? "").trim(),
  ...(data.rubro_contable_id != null ? { rubro_contable_id: Number(data.rubro_contable_id) } : {}),
});

"use client";

export const REQUIRED_COMPANIES = [1, 2, 5] as const;
export type SyncType = "COMPLETA" | "PENDIENTES";
export type ReceivedFiles = { id: number; empresa_id: number; nombre_diario: string | null;
  actualizar_pendientes: boolean; nombre_pendientes: string | null; ubicacion: string;
  diario?: { actualizado_en: string | null } | null; pendientes?: { actualizado_en: string | null } | null };
export type SyncRun = { id: number; estado: "PENDIENTE" | "EJECUTANDO" | "ERROR" | "COMPLETA" | "REEMPLAZADA";
  etapa: string; periodo_desde: string; periodo_hasta: string; error: string | null; reintentable: boolean;
  fuente?: string;
  created_at?: string;
  anterior?: SyncRun | null;
  tipo?: SyncType;
  resultado: { pasos: Record<string, unknown>; hijas: Record<string, number>;
    tiempos?: Record<string, { inicio: string; fin?: string; estado: string }[]> } };

export const syncElapsedTime = (run: SyncRun | null, now: number): string => {
  const attempts = Object.values(run?.resultado.tiempos ?? {}).flat();
  const starts = attempts.map((attempt) => Date.parse(attempt.inicio)).filter(Number.isFinite);
  const ends = attempts.map((attempt) => Date.parse(attempt.fin ?? "")).filter(Number.isFinite);
  const running = run?.estado === "PENDIENTE" || run?.estado === "EJECUTANDO";
  const end = running ? now : ends.length ? Math.max(...ends) : 0;
  const seconds = starts.length ? Math.max(0, Math.floor((end - Math.min(...starts)) / 1000)) : 0;
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((part) => String(part).padStart(2, "0")).join(":");
};
export const newAccountNumbers = (run: SyncRun | null): number[] => {
  const numbers = Object.entries(run?.resultado.pasos ?? {})
    .filter(([key]) => key.startsWith("libros:"))
    .flatMap(([, value]) => {
      const books = value as { meses?: { cuentas_nuevas?: number[] }[] };
      return (books.meses ?? []).flatMap((month) => month.cuentas_nuevas ?? []);
    });
  return [...new Set(numbers)].sort((a, b) => a - b);
};
export const stepLabel = (key: string) => {
  if (key.startsWith("libros:")) return `Actualizar ERP · empresa ${key.split(":")[1]}`;
  if (key.startsWith("presupuesto:")) return `Actualizar presupuesto · ${key.slice(12)}`;
  if (key.startsWith("pendientes:")) return "Actualizar pendientes";
  return ({ lectura: "Leer y validar movimientos", preparar: "Preparar período", clasificar: "Identificar movimientos de obra", "libros-completos": "Verificar libros locales",
    icc: "Actualizar ICC", cash: "Actualizar y conciliar Cash", completa: "Proceso finalizado" } as Record<string, string>)[key] ?? key;
};

export type SyncStageState = "pending" | "running" | "complete" | "omitted" | "error";
export type SyncStage = { key: string; label: string; state: SyncStageState };

export const getSyncStages = (
  run: SyncRun | null,
  budgetPeriods: string[],
  validation: { running?: boolean; complete?: boolean; error?: boolean; starting?: boolean; tipo?: SyncType } = {},
): SyncStage[] => {
  const steps = run?.resultado.pasos ?? {};
  const completed = (key: string) => key === "validar" ? Boolean(run) || validation.complete : key in steps;
  const pendingSteps = Object.entries(steps).filter(([key]) => key.startsWith("pendientes:"));
  const books = ["validar", ...(run?.fuente === "GCS" ? ["lectura"] : []), "preparar", ...REQUIRED_COMPANIES.map((id) => `libros:${id}`),
    "clasificar", "libros-completos", "icc"];
  const groups = [
    { key: "libros", label: "Libros ERP", done: books.every(completed), active: books.includes(run?.etapa ?? "") },
    { key: "presupuesto", label: "Presupuesto", done: budgetPeriods.length > 0 && budgetPeriods.every((month) => completed(`presupuesto:${month}`)), active: run?.etapa.startsWith("presupuesto:") },
    { key: "pendientes", label: "Pendientes", done: pendingSteps.length === REQUIRED_COMPANIES.length, active: run?.etapa.startsWith("pendientes:") },
    { key: "cash", label: "Cash", done: completed("cash"), active: run?.etapa === "cash" },
  ];
  const onlyPending = (run?.tipo ?? validation.tipo) === "PENDIENTES";
  const firstGroup = onlyPending ? "pendientes" : "libros";
  return groups.filter((group) => !onlyPending || ["pendientes", "cash"].includes(group.key)).map((group) => {
    let state: SyncStageState = "pending";
    if (group.key === firstGroup && validation.error) state = "error";
    else if (group.active && run?.estado === "ERROR") state = "error";
    else if (group.done || run?.estado === "COMPLETA") {
      state = group.key === "pendientes" && pendingSteps.length === REQUIRED_COMPANIES.length
        && pendingSteps.every(([, result]) => (result as { omitido?: boolean })?.omitido) ? "omitted" : "complete";
    } else if ((group.active && run?.estado === "EJECUTANDO")
      || (group.key === firstGroup && (validation.running || validation.starting))) state = "running";
    return { key: group.key, label: group.label, state };
  });
};

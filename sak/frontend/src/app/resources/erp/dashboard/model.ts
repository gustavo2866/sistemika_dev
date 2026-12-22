export const ERP_COMPANY_IDS = [1, 2, 5];

export type Comparison = {
  saldo_neto?: number | null;
  saldo_anterior?: number | null;
  variacion_neta?: number | null;
  variacion_porcentual?: number | null;
};

export type AccountingNode = Comparison & {
  id: string;
  label: string;
  level: string;
  children: AccountingNode[];
  cuentas: number[];
  centro_costo?: string | null;
  dimensiones?: { tipo_subcuenta: string | null; nro_subcuenta: string | null; centro_costo: string | null } | null;
};

export type AccountingPanel = {
  periodo: string;
  periodo_anterior?: string;
  hay_mayor_actual?: boolean;
  comparacion_disponible?: boolean;
  empresas_sin_mayor_actual?: number[];
  empresas_sin_mayor_anterior?: number[];
  cuentas_sin_tipo?: number[];
  total: { children: AccountingNode[] };
};

export type CashGroup = {
  key: "INGRESOS" | "EGRESOS" | "SIN_CUENTA" | "FONDOS";
  months: Record<string, number>;
  projected_months: Record<string, number>;
  accounts: { movement_count: number }[];
};
type CashBalances = Record<"saldo_anterior" | "saldo_periodo" | "saldo_final", Record<string, number>>;
export type CashPanel = {
  groups: CashGroup[];
  periods: Record<string, { estado: string; ultima_sincronizacion: string | null }>;
  sincronizacion_pendiente?: { id: number; estado: string };
  balances: CashBalances & {
    record_counts: Record<string, number>;
    real?: CashBalances;
    presup?: CashBalances;
  };
};

export type CashRow = { key: string; label: string; real: number | null; budget: number | null };

const normalize = (label: string) => label.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
export const cleanLabel = (label: string) => label.replace(/^\d+\s*[-–]\s*/, "");
export const valueOf = (node?: AccountingNode | null) => node?.saldo_neto ?? null;

export function accountingSummary(panel?: AccountingPanel) {
  const result = panel?.total.children.find((node) => node.label === "Resultado");
  const operation = result?.children.find((node) => normalize(node.label).includes("resultado actividades"));
  // El maestro vigente también contiene la grafía ESTRUCUTURA.
  const structure = result?.children.find((node) => /gastos.*estruc/.test(normalize(node.label)));
  const operationAmount = valueOf(operation);
  const structureAmount = valueOf(structure);
  return {
    result, operation, structure, activities: operation?.children ?? [],
    structureRatio: operationAmount != null && operationAmount > 0 && structureAmount != null
      ? Math.abs(structureAmount) / operationAmount * 100 : null,
  };
}

export function cashSummary(panel: CashPanel | undefined, period: string): CashRow[] {
  if (!panel) return [];
  // balances de nivel superior mezcla proyección y real en meses ABIERTO.
  // La columna Real siempre usa la copia de saldos efectivamente registrados.
  const real = panel.balances.real;
  const budget = panel.balances.presup;
  const hasReal = Boolean(panel.balances.record_counts[period]);
  const balance = (field: keyof CashBalances) => ({
    real: hasReal ? real?.[field][period] ?? null : null,
    budget: budget?.[field][period] ?? null,
  });
  const group = (key: CashGroup["key"], label: string): CashRow => {
    const item = panel.groups.find((row) => row.key === key);
    return { key, label, real: hasReal ? item?.months[period] ?? 0 : null,
      budget: key === "SIN_CUENTA" ? null : item?.projected_months[period] ?? null };
  };
  return [
    { key: "opening", label: "Saldo anterior", ...balance("saldo_anterior") },
    group("INGRESOS", "Ingresos"), group("EGRESOS", "Egresos"), group("SIN_CUENTA", "Sin cuenta"),
    { key: "movement", label: "Saldo del mes", ...balance("saldo_periodo") },
    { key: "closing", label: "Saldo final", ...balance("saldo_final") },
  ];
}

export function movePeriod(period: string, offset: number) {
  const [year, month] = period.split("-").map(Number);
  const date = new Date(year, month - 1 + offset, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

export function periodLabel(period: string, short = false) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(period)) return "Vigente";
  const [year, month] = period.split("-").map(Number);
  return new Intl.DateTimeFormat("es-AR", { month: "long", ...(short ? {} : { year: "numeric" as const }) })
    .format(new Date(year, month - 1, 1));
}

const numberFormatter = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percentageFormatter = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
export const millions = (value: number | null | undefined, currency = false) => value == null ? "—"
  : `${currency ? "$ " : ""}${numberFormatter.format(value / 1_000_000)}${currency ? " M" : ""}`;
export const percent = (value: number | null | undefined) => value == null ? "—" : `${value > 0 ? "+" : ""}${percentageFormatter.format(value)} %`;

export function dashboardCsv(rows: (string | number | null | undefined)[][]) {
  return "\uFEFF" + rows.map((row) => row.map((value) => {
    const text = typeof value === "number" ? value.toFixed(2).replace(".", ",") : value == null ? "" : value;
    const safe = typeof value === "string" && /^[\s]*[=+@-]/.test(text) ? `'${text}` : text;
    return `"${safe.replaceAll('"', '""')}"`;
  }).join(";")).join("\r\n");
}

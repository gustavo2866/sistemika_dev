import type { AnnualValues, RealProject } from "../../reales/model";

export type HistoricalSeries = Pick<RealProject, "saldo_inicial" | "years" | "months" | "total">;

export const sumHistoricalSeries = (items: HistoricalSeries[], years: number[]): HistoricalSeries => {
  const empty = (): AnnualValues => ({ historico: 0, actual: 0 });
  const result: HistoricalSeries = {
    saldo_inicial: empty(),
    years: Object.fromEntries(years.map((year) => [String(year), empty()])),
    months: {},
    total: empty(),
  };
  const add = (target: AnnualValues, source?: AnnualValues) => {
    target.historico += Number(source?.historico ?? 0);
    target.actual += Number(source?.actual ?? 0);
  };
  for (const item of items) {
    add(result.saldo_inicial, item.saldo_inicial);
    add(result.total, item.total);
    for (const year of years) add(result.years[String(year)], item.years[String(year)]);
    for (const [month, values] of Object.entries(item.months ?? {})) {
      const target = result.months![month] ??= empty();
      add(target, values);
    }
  }
  return result;
};

export type HistoricalTotals = {
  real: { income: number; cost: number };
  adjusted: { income: number; cost: number };
};

export const getHistoricalTotals = (
  project?: RealProject,
  rubroId?: number,
  accountId?: number,
): HistoricalTotals => {
  const totals: HistoricalTotals = {
    real: { income: 0, cost: 0 },
    adjusted: { income: 0, cost: 0 },
  };
  for (const category of project?.rubros ?? []) {
    if (rubroId !== undefined && category.rubro_id !== rubroId) continue;
    const isIncome = category.rubro_nombre.trim().toLowerCase() === "ingresos";
    for (const account of category.cuentas) {
      if (accountId !== undefined && account.cuenta_id !== accountId) continue;
      // El histórico ya invierte el signo contable: ingresos positivos, costos negativos.
      const field = isIncome ? "income" : "cost";
      const sign = isIncome ? 1 : -1;
      totals.real[field] += sign * Number(account.total.historico ?? 0);
      totals.adjusted[field] += sign * Number(account.total.actual ?? 0);
    }
  }
  return totals;
};

export const sumHistoricalTotals = (items: HistoricalTotals[]): HistoricalTotals =>
  items.reduce((sum, item) => ({
    real: { income: sum.real.income + item.real.income, cost: sum.real.cost + item.real.cost },
    adjusted: { income: sum.adjusted.income + item.adjusted.income, cost: sum.adjusted.cost + item.adjusted.cost },
  }), { real: { income: 0, cost: 0 }, adjusted: { income: 0, cost: 0 } });

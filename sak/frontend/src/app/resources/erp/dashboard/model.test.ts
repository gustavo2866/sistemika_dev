import assert from "node:assert/strict";
import { test } from "node:test";
import { accountingSummary, cashSummary, dashboardCsv, millions, movePeriod, type AccountingNode, type AccountingPanel, type CashPanel } from "./model";

const node = (label: string, value: number | null, children: AccountingNode[] = []): AccountingNode => ({
  id: label, label, level: "rubro", saldo_neto: value, children, cuentas: [1],
});
const panel = (children: AccountingNode[]): AccountingPanel => ({ periodo: "2026-11", total: { children } });

test("resultado neto conserva otros rubros y estructura usa la clasificación vigente con su grafía histórica", () => {
  const activities = [node("01 - OBRAS", 100), node("02 - DESARROLLOS", -10)];
  const result = node("Resultado", 65, [
    node("01 - RESULTADO ACTIVIDADES", 90, activities),
    node("02 - GASTOS DE ESTRUCUTURA", -30), node("Otros resultados", 5),
  ]);
  const summary = accountingSummary(panel([result]));
  assert.equal(summary.result?.saldo_neto, 65);
  assert.equal(summary.operation?.saldo_neto, 90);
  assert.equal(summary.structure?.saldo_neto, -30);
  assert.ok(Math.abs(summary.structureRatio! - 100 / 3) < 1e-10);
  assert.deepEqual(summary.activities, activities);
});

test("estructura no calcula un ratio con operación nula, cero o negativa; datos faltantes no se convierten en cero", () => {
  for (const value of [null, 0, -10]) {
    const summary = accountingSummary(panel([node("Resultado", null, [
      node("01 - RESULTADO ACTIVIDADES", value), node("02 - GASTOS DE ESTRUCTURA", -3),
    ])]));
    assert.equal(summary.structureRatio, null);
  }
  assert.equal(accountingSummary().result, undefined);
  assert.equal(millions(null), "—");
  assert.equal(millions(0), "0,00");
  assert.equal(millions(-1_250_000, true), "$ -1,25 M");
});

function cashFixture(): CashPanel {
  const balances = { saldo_anterior: { "2026-11": 10 }, saldo_periodo: { "2026-11": -2 }, saldo_final: { "2026-11": 8 } };
  return {
    periods: { "2026-11": { estado: "ABIERTO", ultima_sincronizacion: null } },
    balances: { ...balances, saldo_final: { "2026-11": 999 }, record_counts: { "2026-11": 3 },
      real: balances, presup: { ...balances, saldo_final: { "2026-11": 12 } } },
    groups: [
      { key: "INGRESOS", months: { "2026-11": 5 }, projected_months: { "2026-11": 6 }, accounts: [] },
      { key: "EGRESOS", months: { "2026-11": -7 }, projected_months: { "2026-11": -4 }, accounts: [] },
    ],
  };
}

test("Cash de un período ABIERTO conserva reales separados de los saldos que mezclan proyecciones", () => {
  const rows = cashSummary(cashFixture(), "2026-11");
  assert.deepEqual(rows.find((row) => row.key === "closing"), { key: "closing", label: "Saldo final", real: 8, budget: 12 });
  assert.equal(rows.find((row) => row.key === "EGRESOS")?.real, -7);
  assert.equal(rows.find((row) => row.key === "SIN_CUENTA")?.budget, null);
});

test("Cash sin saldos registrados muestra reales desconocidos y conserva el presupuesto", () => {
  const data = cashFixture();
  data.balances.record_counts["2026-11"] = 0;
  const rows = cashSummary(data, "2026-11");
  assert.ok(rows.every((row) => row.real === null));
  assert.equal(rows.find((row) => row.key === "closing")?.budget, 12);
  assert.deepEqual(cashSummary(undefined, "2026-11"), []);
});

test("navegación mensual cruza correctamente años", () => {
  assert.equal(movePeriod("2026-01", -1), "2025-12");
  assert.equal(movePeriod("2026-12", 1), "2027-01");
});

test("CSV preserva signos numéricos, nulos y textos con separadores; neutraliza fórmulas", () => {
  const csv = dashboardCsv([["=1+1", "Cuenta; \"B\"", -12.5, null, 0]]);
  assert.equal(csv, '\uFEFF"\'=1+1";"Cuenta; ""B""";"-12,50";"";"0,00"');
});

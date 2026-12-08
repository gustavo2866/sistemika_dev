import assert from "node:assert/strict";
import { test } from "node:test";
import { movementDetailUrl } from "./movement-detail-request";
import type { CashMovementDetailTarget } from "./movement-detail-dialog";

const target: CashMovementDetailTarget = { source: "resultados", month: "2026-11", title: "Ingresos",
  scope: "ledger", side: "neto", balanceMode: "movimientos", accountCodes: [100, 200], companyIds: [1, 2, 5] };

test("resultado mensual usa mes sin heredar el modo movimientos del Mayor", () => {
  const url = new URL(movementDetailUrl(target), "https://example.test");
  assert.equal(url.pathname, "/erp/libro-mayor/panel-resultados/detail");
  assert.equal(url.searchParams.get("modo"), "mes");
  assert.equal(url.searchParams.get("periodo"), "2026-11");
  assert.deepEqual(url.searchParams.getAll("cuentas"), ["100", "200"]);
  assert.deepEqual(url.searchParams.getAll("empresas"), ["1", "2", "5"]);
});

test("variacion y acumulado usan sus parametros propios", () => {
  for (const accumulated of [false, true]) {
    const url = new URL(movementDetailUrl({ ...target, comparePrevious: true, accumulated }), "https://example.test");
    assert.equal(url.searchParams.get("modo"), "variacion");
    assert.equal(url.searchParams.get("acumulado"), accumulated ? "true" : null);
  }
});

test("detalle del Mayor conserva saldo y movimientos", () => {
  for (const balanceMode of ["saldo", "movimientos"] as const) {
    const url = new URL(movementDetailUrl({ ...target, source: "mayor", balanceMode }), "https://example.test");
    assert.equal(url.pathname, "/erp/libro-mayor/panel-contable/detail");
    assert.equal(url.searchParams.get("modo"), balanceMode);
  }
});

test("detalle de subcuenta y Cash conservan sus filtros", () => {
  const dimensions = { tipo_subcuenta: "1", nro_subcuenta: null, centro_costo: "20" };
  const url = new URL(movementDetailUrl({ ...target, dimensions }), "https://example.test");
  assert.deepEqual(JSON.parse(url.searchParams.get("dimensiones")!), dimensions);
  const cash = new URL(movementDetailUrl({ month: "2026-11", title: "Sin cuenta", scope: "account",
    cuentaCashId: null, importeMode: "cash" }), "https://example.test");
  assert.equal(cash.pathname, "/erp/cash/panel/detail");
  assert.equal(cash.searchParams.get("cuenta_cash_id"), "null");
  assert.equal(cash.searchParams.get("importe_mode"), "cash");
  assert.equal(cash.searchParams.has("modo"), false);
});

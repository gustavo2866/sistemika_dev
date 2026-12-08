import assert from "node:assert/strict";
import { test } from "node:test";
import { getSyncStages, observeSyncRun, syncElapsedTime, type SyncRun } from "./model";

const months = ["2026-01", "2026-02"];
const books = Object.fromEntries(["preparar", "libros:1", "libros:2", "libros:5", "clasificar", "libros-completos", "icc"].map((key) => [key, {}]));
const run = (etapa: string, pasos: Record<string, unknown> = {}, estado: SyncRun["estado"] = "EJECUTANDO"): SyncRun => ({
  id: 1, etapa, estado, periodo_desde: months[0], periodo_hasta: months[1],
  error: null, reintentable: false, resultado: { pasos, hijas: {} },
});
const states = (value: SyncRun | null) => getSyncStages(value, months).map((stage) => stage.state);

test("el timer usa tiempos persistidos y se detiene al finalizar o fallar", () => {
  const value = run("cash");
  value.resultado.tiempos = { lectura: [{ inicio: "2026-12-08T10:00:00Z", fin: "2026-12-08T10:00:05Z", estado: "COMPLETA" }],
    cash: [{ inicio: "2026-12-08T10:01:00Z", fin: "2026-12-08T10:02:30Z", estado: "COMPLETA" }] };
  const now = Date.parse("2026-12-08T11:03:05Z");
  assert.equal(syncElapsedTime(value, now), "01:03:05");
  assert.equal(syncElapsedTime({ ...value, estado: "COMPLETA" }, now), "00:02:30");
  assert.equal(syncElapsedTime({ ...value, estado: "ERROR" }, now), "00:02:30");
  assert.equal(syncElapsedTime(null, now), "00:00:00");
});

test("sin ejecutar las cuatro etapas quedan pendientes", () => {
  assert.deepEqual(states(null), ["pending", "pending", "pending", "pending"]);
});

test("el timer sigue el servidor aunque el reloj del navegador este atrasado", () => {
  const value = run("lectura");
  value.servidor_ahora = "2026-12-08T18:00:20Z";
  value.resultado.tiempos = { lectura: [{ inicio: "2026-12-08T18:00:00", estado: "EJECUTANDO" }] };
  const clientNow = Date.parse("2026-12-08T15:00:00Z");
  const observed = observeSyncRun(value, clientNow);
  assert.equal(syncElapsedTime(observed, clientNow), "00:00:20");
  assert.equal(syncElapsedTime(observed, clientNow + 5000), "00:00:25");
  value.estado = "ERROR";
  value.resultado.tiempos.lectura[0].fin = "2026-12-08T18:00:28";
  assert.equal(syncElapsedTime(observeSyncRun(value, clientNow), clientNow + 60000), "00:00:28");
});

test("el timer pendiente usa la creacion antes de la primera etapa", () => {
  const value = { ...run("preparar", {}, "PENDIENTE"), created_at: "2026-12-08T18:00:00Z",
    servidor_ahora: "2026-12-08T18:00:03Z" };
  assert.equal(syncElapsedTime(observeSyncRun(value, 1000), 3000), "00:00:05");
});

test("la lectura de GCP pertenece a Libros y conserva su error visible", () => {
  const value = { ...run('lectura'), fuente: 'GCS' };
  assert.equal(getSyncStages(value, months)[0].state, 'running');
  assert.equal(getSyncStages({ ...value, estado: 'ERROR' }, months)[0].state, 'error');
  assert.equal(getSyncStages({ ...value, etapa: 'presupuesto:2026-01', resultado: { pasos: { ...books, lectura: {} }, hijas: {} } }, months)[0].state, 'complete');
});

test("validacion activa y fallida se reflejan en Libros ERP", () => {
  assert.equal(getSyncStages(null, months, { running: true })[0].state, "running");
  assert.equal(getSyncStages(null, months, { error: true })[0].state, "error");
  assert.equal(getSyncStages(null, months, { complete: true })[0].state, "pending");
});

test("Libros ERP incluye empresas, identificacion de obra e ICC", () => {
  const { icc: _icc, ...beforeIcc } = books;
  assert.deepEqual(states(run("icc", beforeIcc)), ["running", "pending", "pending", "pending"]);
  assert.equal(getSyncStages(run("presupuesto:2026-01", books), months)[0].state, "complete");
});

test("un mes presupuestario completo no completa los dos meses", () => {
  assert.deepEqual(states(run("presupuesto:2026-02", { ...books, "presupuesto:2026-01": {} })),
    ["complete", "running", "pending", "pending"]);
});

test("el error queda en la etapa afectada y conserva las anteriores", () => {
  assert.deepEqual(states(run("presupuesto:2026-02", books, "ERROR")),
    ["complete", "error", "pending", "pending"]);
  assert.equal(getSyncStages(run("libros:2", {}, "ERROR"), months)[0].state, "error");
});

test("pendientes OFF para las tres empresas se presenta omitido", () => {
  const skipped = { "pendientes:10": { omitido: true }, "pendientes:20": { omitido: true }, "pendientes:30": { omitido: true } };
  assert.equal(getSyncStages(run("cash", skipped), months)[2].state, "omitted");
  assert.equal(getSyncStages(run("completa", skipped, "COMPLETA"), months)[2].state, "omitted");
});

test("configuracion mixta de pendientes se completa al resolver las tres empresas", () => {
  const partial = { "pendientes:10": { omitido: true }, "pendientes:20": { filas: 5 } };
  assert.equal(getSyncStages(run("pendientes:30", partial), months)[2].state, "running");
  assert.equal(getSyncStages(run("cash", { ...partial, "pendientes:30": { omitido: true } }), months)[2].state, "complete");
});

test("Cash en error no se presenta completo y una ejecucion completa termina las etapas", () => {
  assert.equal(getSyncStages(run("cash", {}, "ERROR"), months)[3].state, "error");
  assert.deepEqual(states(run("completa", {}, "COMPLETA")), ["complete", "complete", "complete", "complete"]);
});

test("solo pendientes presenta dos etapas y mantiene su validacion visible", () => {
  const stages = getSyncStages(null, months, { tipo: "PENDIENTES", running: true });
  assert.deepEqual(stages.map((stage) => stage.key), ["pendientes", "cash"]);
  assert.deepEqual(stages.map((stage) => stage.state), ["running", "pending"]);
  assert.equal(getSyncStages(null, months, { tipo: "PENDIENTES", error: true })[0].state, "error");
});

test("solo pendientes conserva progreso y errores sin mostrar libros procesados", () => {
  const partial = { ...run("pendientes:2", { "pendientes:1": {} }), tipo: "PENDIENTES" as const };
  assert.deepEqual(getSyncStages(partial, months).map((stage) => stage.state), ["running", "pending"]);
  const steps = { "pendientes:1": {}, "pendientes:2": { omitido: true }, "pendientes:5": { omitido: true } };
  const cashError = { ...partial, etapa: "cash", estado: "ERROR" as const, resultado: { pasos: steps, hijas: {} } };
  assert.deepEqual(getSyncStages(cashError, months).map((stage) => stage.state), ["complete", "error"]);
  assert.deepEqual(getSyncStages({ ...cashError, estado: "COMPLETA" }, months).map((stage) => stage.state), ["complete", "complete"]);
});

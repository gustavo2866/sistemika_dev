import assert from "node:assert/strict";
import { test } from "node:test";
import { healthReading, healthValue, parseHealthTarget, sparklineSegments, type HealthIndicator, type HealthPanel } from "./health-model";

const indicator = (id: string, actual: number | null, target: number | null): HealthIndicator => ({
  id, nombre: id === "margen_final" ? "Margen final" : "Prueba ácida", grupo: "rentabilidad",
  unidad: id === "margen_final" ? "percent" : "ratio", actual, objetivo: target, direccion: "min",
  estado: actual == null ? "sin_datos" : target == null ? "sin_objetivo" : actual >= target ? "en_objetivo" : "revisar",
  motivo: actual == null ? "Mayor incompleto" : null, error_objetivo: null, setting_clave: "ERP_SALUD_OBJ_X",
  objetivo_origen: "settings", serie: [], bases: [],
});
const panel = (...indicadores: HealthIndicator[]): HealthPanel => ({ periodo: "2026-11", empresas: [1, 2, 5],
  estado_periodo: "EN_CIERRE", provisional: true, indicadores, fuente: "", criterio_caja: "", cobertura: "" });

test("objetivos aceptan cero y decimales locales sin confundir miles ni valores inválidos", () => {
  assert.equal(parseHealthTarget("0"), 0);
  assert.equal(parseHealthTarget(" 1,20 "), 1.2);
  assert.equal(parseHealthTarget("100.5"), 100.5);
  assert.equal(parseHealthTarget("1000000"), 1000000);
  for (const raw of ["", " ", "-1", "NaN", "Infinity", "1.000,50", "1,000.50", "abc", "1e309"]) {
    assert.throws(() => parseHealthTarget(raw));
  }
});

test("lectura del mes usa metas reales, no texto ilustrativo ni diagnóstico inventado", () => {
  const reading = healthReading(panel(indicator("margen_final", 8.6, 8), indicator("prueba_acida", .98, 1.2)));
  assert.equal(reading.title, "Margen final en objetivo; liquidez a revisar");
  assert.match(reading.detail, /8,6 % frente a ≥ 8,0 %/);
  assert.match(reading.detail, /0,98 frente a ≥ 1,20/);
});

test("datos u objetivos faltantes no producen un mensaje de buena salud", () => {
  const reading = healthReading(panel(indicator("margen_final", null, 8), indicator("prueba_acida", .98, null)));
  assert.match(reading.title, /Margen final sin datos suficientes/);
  assert.match(reading.title, /liquidez sin objetivo válido/);
  assert.match(reading.detail, /Mayor incompleto/);
  assert.doesNotMatch(reading.title, /en objetivo/);
});

test("tendencia mantiene posición y huecos de meses desconocidos y distingue cero real", () => {
  const series = [null, 0, 5, null, -5].map((valor, index) => ({ periodo: `2026-0${index + 1}`, valor, provisional: false }));
  const segments = sparklineSegments(series);
  assert.equal(segments.length, 2);
  assert.equal(segments[0], "27.50,15.00 50.00,5.00");
  assert.equal(segments[1], "95.00,25.00");
  assert.deepEqual(sparklineSegments([{ periodo: "2026-01", valor: null, provisional: false }]), []);
});

test("series constantes y un único punto no generan coordenadas indefinidas", () => {
  assert.deepEqual(sparklineSegments([{ periodo: "2026-01", valor: 0, provisional: false }]), ["5.00,15.00"]);
  assert.equal(healthValue(0, "percent"), "0,0 %");
  assert.equal(healthValue(null, "ratio"), "—");
  assert.equal(healthValue(-2_500_000, "money"), "$ -2,50 M");
});

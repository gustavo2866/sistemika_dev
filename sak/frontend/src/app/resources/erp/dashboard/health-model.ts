export type HealthBase = { clave: string; nombre: string; valor: number | null; periodo: string };

export type HealthAccountDetail = HealthBase & {
  empresas: number[];
  periodo_consulta: string;
  disponible: boolean;
  criterio: string;
  cuentas: {
    empresa_id: number;
    cuenta_codigo: number;
    descripcion: string;
    periodo: string;
    origen: "Mayor" | "Cash";
    tipo: string;
    concepto_cash?: string;
    importe_original: number;
    divisor: number;
    importe: number;
  }[];
};

export type HealthIndicator = {
  id: string;
  nombre: string;
  grupo: "rentabilidad" | "eficiencia" | "solvencia" | "caja";
  unidad: "percent" | "ratio" | "money" | "months";
  actual: number | null;
  objetivo: number | null;
  direccion: "min" | "max" | null;
  estado: "en_objetivo" | "revisar" | "sin_datos" | "sin_objetivo";
  motivo: string | null;
  error_objetivo: string | null;
  setting_clave: string | null;
  objetivo_origen: "settings" | "inicial";
  bases: HealthBase[];
  serie: { periodo: string; valor: number | null; provisional: boolean }[];
};

export const indicatorExplanations: Record<string, { meaning: string; interpretation: string; formula: string }> = {
  margen_bruto: {
    meaning: "Muestra cuánto queda de los ingresos de actividades después de cubrir sus costos directos, antes de gastos de estructura.",
    interpretation: "Un 25 % significa que quedan $ 25 por cada $ 100 de ingresos para cubrir estructura y generar resultado. Se compara con el mínimo configurado; un valor negativo indica que los costos directos superan los ingresos.",
    formula: "Resultado bruto / Ingresos × 100. Resultado bruto = Ingresos − Costos directos.",
  },
  margen_operativo: {
    meaning: "Mide el resultado que queda de la operación después de los costos directos y los gastos comerciales y administrativos, antes de financieros e impuestos.",
    interpretation: "Indica cuánto conserva la operación por cada $ 100 de ingresos. Cuanto mayor sea respecto del objetivo, mayor es la capacidad de la operación para absorber financieros e impuestos.",
    formula: "Resultado operativo / Ingresos × 100. Operativo = Bruto − Comerciales − Administrativos.",
  },
  margen_final: {
    meaning: "Relaciona el resultado contable completo del mes con los ingresos de actividades, incluyendo gastos financieros, impuestos y otros resultados.",
    interpretation: "Un 8 % significa un resultado final de $ 8 por cada $ 100 de ingresos. Puede ser negativo si hubo pérdida. Es rentabilidad contable: no equivale al efectivo cobrado.",
    formula: "Resultado final / Ingresos × 100. Final = Operativo − Financieros − Impuestos + Otros resultados.",
  },
  costos_ingresos: {
    meaning: "Expresa qué proporción de los ingresos se consume en costos directos de las actividades.",
    interpretation: "Un 75 % significa $ 75 de costos directos por cada $ 100 de ingresos. Se compara con un máximo. Si supera el 100 %, las actividades tienen resultado bruto negativo.",
    formula: "Costos directos / Ingresos × 100.",
  },
  estructura_ingresos: {
    meaning: "Mide el peso de los gastos comerciales y administrativos sobre los ingresos. En esta solapa estructura no incluye financieros ni impuestos.",
    interpretation: "Un 13 % significa $ 13 de estructura operativa por cada $ 100 de ingresos. Una proporción menor reduce la carga sobre la actividad, siempre considerando las necesidades del negocio.",
    formula: "Estructura operativa / Ingresos × 100. Estructura = Comerciales + Administrativos.",
  },
  estructura_bruto: {
    meaning: "Muestra cuánto del resultado bruto de las actividades se utiliza para cubrir gastos comerciales y administrativos.",
    interpretation: "Un 55 % significa que la estructura absorbe $ 55 de cada $ 100 de resultado bruto. Más del 100 % implica que el bruto no alcanza para cubrirla. No se calcula con resultado bruto cero o negativo.",
    formula: "Estructura operativa / Resultado bruto positivo × 100.",
  },
  endeudamiento: {
    meaning: "Relaciona las obligaciones totales con los activos al cierre del mes. Incluye todo el Pasivo, no solo préstamos bancarios.",
    interpretation: "Un 45 % significa $ 45 de obligaciones por cada $ 100 de activos contables. Una proporción menor representa menor dependencia de terceros. No describe por sí sola el calendario de vencimientos.",
    formula: "Pasivo / Activo × 100, con saldos de cierre y signo económico.",
  },
  autonomia: {
    meaning: "Mide qué proporción de los activos está respaldada por patrimonio económico, incluyendo resultados acumulados pendientes de cierre.",
    interpretation: "Un 55 % significa $ 55 de recursos propios por cada $ 100 de activos. Un valor negativo indica patrimonio económico negativo. Se exige conciliación con Activo menos Pasivo antes de publicar el indicador.",
    formula: "Patrimonio económico / Activo × 100. Patrimonio económico = Patrimonio contable + Resultados acumulados, con signo económico.",
  },
  pasivo_patrimonio: {
    meaning: "Compara las obligaciones totales con los recursos propios del negocio, incluyendo resultados pendientes de cierre.",
    interpretation: "Un 80 % significa $ 80 de Pasivo por cada $ 100 de patrimonio económico. Se compara con un máximo. Con patrimonio cero, negativo o sin conciliar, el cociente se muestra como no disponible.",
    formula: "Pasivo / Patrimonio económico positivo × 100.",
  },
  prueba_acida: {
    meaning: "Compara los activos seleccionados con las obligaciones seleccionadas mediante las marcas X e Y del BI. Solo participan las cuentas marcadas.",
    interpretation: "Un valor de 1,20 significa $ 1,20 de activos X por cada $ 1 de obligaciones Y. Menos de 1 indica que los saldos X no cubren los Y. La selección del BI determina el alcance; el indicador no garantiza disponibilidad inmediata.",
    formula: "Suma de saldos X / Suma de obligaciones Y, con signo económico.",
  },
  flujo_operativo: {
    meaning: "Muestra el efectivo generado o consumido por los conceptos Cash definidos como operativos para las empresas seleccionadas.",
    interpretation: "Un valor positivo indica que los cobros operativos superaron los pagos; uno negativo indica consumo de caja. Se excluyen inversión, financiación, terceros y diferencias de cambio según el criterio acordado. Para estos indicadores, los conceptos pendientes de clasificar se incluyen como Varios operativos, respetando sus cobros y pagos.",
    formula: "Cobros operativos − Pagos operativos del mes.",
  },
  conversion_caja: {
    meaning: "Relaciona el flujo operativo de caja con el resultado contable final del mismo mes y de las mismas empresas.",
    interpretation: "Un 100 % indica que el flujo operativo igualó el resultado final; más del 100 % indica mayor caja que resultado y un valor negativo indica consumo de caja pese a un resultado positivo. Los desfasajes entre devengamiento y cobro afectan el cociente. No se calcula con resultado final cero o negativo.",
    formula: "Flujo operativo / Resultado final positivo × 100.",
  },
  cobertura_caja: {
    meaning: "Estima cuántos meses de pagos operativos históricos representa el saldo Cash real al cierre.",
    interpretation: "Un valor de 2 significa un saldo equivalente a dos meses de pagos al ritmo promedio de los tres meses anteriores cerrados. Es una referencia histórica, no una proyección ni una garantía de fondos libres de restricciones. Requiere tres meses completos y cerrados; sus pagos incluyen los conceptos pendientes de clasificar como Varios operativos.",
    formula: "Saldo Cash real / [(Pagos mes −1 + Pagos mes −2 + Pagos mes −3) / 3].",
  },
};
export type HealthPanel = {
  periodo: string;
  empresas: number[];
  estado_periodo: string;
  provisional: boolean;
  indicadores: HealthIndicator[];
  fuente: string;
  criterio_caja: string;
  cobertura: string;
};

export const healthStatus = {
  en_objetivo: "En objetivo", revisar: "A revisar", sin_datos: "Sin datos", sin_objetivo: "Sin objetivo",
};

export function parseHealthTarget(raw: string): number {
  const value = raw.trim().replace(",", ".");
  if (!/^\d+(?:\.\d+)?$/.test(value) || !Number.isFinite(Number(value))) {
    throw new Error("Ingresá un número mayor o igual a cero, sin separadores de miles.");
  }
  return Number(value);
}

const decimal = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percentage = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
export function healthValue(value: number | null, unit: HealthIndicator["unidad"]) {
  if (value == null) return "—";
  if (unit === "percent") return `${percentage.format(value)} %`;
  if (unit === "money") return `$ ${decimal.format(value / 1_000_000)} M`;
  return `${decimal.format(value)}${unit === "months" ? " meses" : ""}`;
}

export function healthReading(panel: HealthPanel) {
  const margin = panel.indicadores.find((item) => item.id === "margen_final");
  const acid = panel.indicadores.find((item) => item.id === "prueba_acida");
  const describe = (item: HealthIndicator | undefined, name: string) => !item || item.actual == null
    ? `${name} sin datos suficientes` : item.objetivo == null ? `${name} sin objetivo válido`
      : `${name} ${item.estado === "en_objetivo" ? "en objetivo" : "a revisar"}`;
  const detail = [margin, acid].filter((item): item is HealthIndicator => Boolean(item)).map((item) => {
    if (item.actual == null) return `${item.nombre}: ${item.motivo ?? "sin datos suficientes"}`;
    return `${item.nombre}: ${healthValue(item.actual, item.unidad)}${item.objetivo != null ? ` frente a ${item.direccion === "min" ? "≥" : "≤"} ${healthValue(item.objetivo, item.unidad)}` : "; sin objetivo válido"}.`;
  }).join(" ");
  return { title: `${describe(margin, "Margen final")}; ${describe(acid, "liquidez")}`, detail };
}

// Se conservan huecos: una línea no atraviesa meses sin datos ni se rellena con cero.
export function sparklineSegments(series: HealthIndicator["serie"]) {
  const values = series.map((item) => item.valor).filter((value): value is number => value != null);
  if (!values.length) return [];
  const min = Math.min(...values), max = Math.max(...values);
  const range = max - min;
  const segments: string[] = [];
  let segment: string[] = [];
  series.forEach((item, index) => {
    if (item.valor == null) {
      if (segment.length) segments.push(segment.join(" "));
      segment = [];
    } else {
      const x = 5 + index / Math.max(1, series.length - 1) * 90;
      const y = range ? 25 - (item.valor - min) / range * 20 : 15;
      segment.push(`${x.toFixed(2)},${y.toFixed(2)}`);
    }
  });
  if (segment.length) segments.push(segment.join(" "));
  return segments;
}

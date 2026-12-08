"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { CollapsibleSection } from "@/components/forms/collapsible-section";
import { CompactRadixSelect } from "@/components/forms/compact/compact-radix-select";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { stepLabel, syncTimestamp, type SyncRun } from "./model";

type HistoryRun = Pick<SyncRun, "id" | "estado" | "periodo_desde" | "periodo_hasta" | "created_at">;
const controls: Record<string, string> = {
  continuidad_saldos: "Apertura del mes vs. cierre del mes anterior",
  saldo_anterior_mas_movimiento: "Saldo final vs. apertura más movimientos",
  movimiento_mayor: "Movimiento del Mayor vs. Debe más Haber",
  movimiento_diario: "Movimientos del Diario vs. Mayor",
  asiento_balanceado: "Balance del asiento (debe sumar cero)",
  renglones_origen_faltantes: "Renglones del Diario que faltan en Cash",
};
const amount = (value: string) => Number.isFinite(Number(value))
  ? new Intl.NumberFormat("es-AR", { maximumFractionDigits: 6 }).format(Number(value)) : value;
const dateLabel = (value?: string) => {
  const stamp = syncTimestamp(value);
  return Number.isFinite(stamp) ? new Date(stamp).toLocaleString("es-AR") : "Sin fecha";
};

export const SyncValidationLog = ({ run, load, companyName }: {
  run: SyncRun | null; load: <T>(path: string) => Promise<T>; companyName: (id: number) => string;
}) => {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState("actual");
  const history = useQuery({ queryKey: ["erp-sync-validation-history", run?.id, run?.estado],
    queryFn: () => load<HistoryRun[]>("/historial"), enabled: open });
  const previous = useQuery({ queryKey: ["erp-sync-validation-log", selected],
    queryFn: () => load<SyncRun>(`/${selected}`), enabled: open && selected !== "actual" });
  const shown = selected === "actual" ? run : previous.data;
  const entries = shown?.resultado.validaciones ?? [];
  const download = () => {
    if (!shown) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify({ ejecucion: shown.id,
      periodo_desde: shown.periodo_desde, periodo_hasta: shown.periodo_hasta, validaciones: entries }, null, 2)],
    { type: "application/json;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url; link.download = `validaciones_sincronizacion_${shown.id}.json`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <CollapsibleSection title="Registro de validaciones" variant="ghost" contentPadding="none"
    className="gap-2 py-0 [&_h3]:text-xs" open={open} onToggle={setOpen}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <CompactRadixSelect label={false} className="w-full sm:w-80" value={selected} onChange={setSelected}
        choices={[{ id: "actual", name: run ? `Ejecución actual #${run.id}` : "Ejecución actual" },
          ...(history.data ?? []).filter((item) => item.id !== run?.id).map((item) => ({ id: String(item.id),
            name: `#${item.id} · ${item.periodo_desde} · ${item.estado} · ${dateLabel(item.created_at)}` }))]} />
      <Button size="sm" variant="outline" className="h-7 gap-1 text-xs" disabled={!entries.length} onClick={download}>
        <Download className="size-3.5" />Descargar registro
      </Button>
    </div>
    {(history.isError || (selected !== "actual" && previous.isError)) &&
      <p role="alert" className="text-xs text-destructive">No se pudo consultar el registro. Volvé a abrirlo para reintentar.</p>}
    {selected !== "actual" && previous.isPending ? <p role="status" className="text-xs">Consultando registro…</p>
      : !entries.length ? <p className="text-xs text-muted-foreground">Esta ejecución todavía no tiene validaciones registradas.
        {shown?.error && <span className="block text-destructive">{shown.error}</span>}</p>
      : <div className="max-h-[50dvh] space-y-2 overflow-auto [scrollbar-width:thin]">
        {entries.map((entry, index) => <div key={index} className="space-y-2 rounded-md border p-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={entry.estado === "ERROR" ? "destructive" : "outline"}>{entry.estado === "CORRECTO" ? "Correcto" : entry.estado}</Badge>
            <span className="font-medium">{entry.etapa === "validar" ? "Validar configuración y archivos" : stepLabel(entry.etapa)}</span>
            <time className="text-[10px] text-muted-foreground">{dateLabel(entry.fecha)}</time>
          </div>
          <p>{entry.mensaje}</p>
          {entry.detalle?.controles != null && <p className="text-muted-foreground">{entry.detalle.controles} controles · {entry.detalle.diferencias ?? 0} diferencias</p>}
          {Boolean(entry.detalle?.detalle?.length) && <div className="overflow-x-auto rounded border">
            <table className="w-full min-w-[850px] text-[11px]">
              <thead className="bg-muted/50"><tr>{["Control", "Empresa", "Período", "Cuenta ERP / Asiento", "Calculado", "Esperado", "Diferencia"].map((label, i) =>
                <th key={label} className={`px-2 py-1.5 font-medium ${i > 3 ? "text-right" : "text-left"}`}>{label}</th>)}</tr></thead>
              <tbody>{entry.detalle!.detalle!.map((row, i) => <tr key={i} className="border-t align-top">
                <td className="px-2 py-1.5">{controls[row.control] ?? row.control}
                  {Boolean(row.libro_diario_ids?.length) && <span className="block text-muted-foreground">Renglones locales: {row.libro_diario_ids!.join(", ")}</span>}
                  {Boolean(row.source_ids?.length) && <span className="block text-muted-foreground">Renglones ERP: {row.source_ids!.join(", ")}</span>}
                </td>
                <td className="px-2 py-1.5">{row.empresa_id} · {companyName(row.empresa_id)}</td>
                <td className="whitespace-nowrap px-2 py-1.5">{row.periodo}</td>
                <td className="px-2 py-1.5">{row.cuenta_codigo != null ? `${row.cuenta_codigo}${row.cuenta_descripcion ? ` · ${row.cuenta_descripcion}` : ""}`
                  : row.nro_asiento != null ? `${row.fecha} · ${row.tipo_asiento} · ${row.nro_asiento}` : "—"}</td>
                <td className="whitespace-nowrap px-2 py-1.5 text-right tabular-nums">{amount(row.actual)}</td>
                <td className="whitespace-nowrap px-2 py-1.5 text-right tabular-nums">{amount(row.esperado)}</td>
                <td className="whitespace-nowrap px-2 py-1.5 text-right tabular-nums text-destructive">{amount(row.diferencia)}</td>
              </tr>)}</tbody>
            </table>
          </div>}
          {(entry.detalle?.diferencias ?? 0) > (entry.detalle?.detalle?.length ?? 0) &&
            <p className="text-muted-foreground">Se muestran las primeras {entry.detalle?.detalle?.length ?? 0} diferencias de {entry.detalle?.diferencias}.</p>}
        </div>)}
      </div>}
  </CollapsibleSection>;
};

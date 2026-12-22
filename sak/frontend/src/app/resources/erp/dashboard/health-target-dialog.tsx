"use client";

import { useId, useState } from "react";
import { useDataProvider } from "ra-core";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { parseHealthTarget, type HealthIndicator } from "./health-model";
import styles from "./health.module.css";

export function HealthTargetDialog({ indicator, onClose, onReturnFocus }: {
  indicator: HealthIndicator; onClose: () => void; onReturnFocus: () => void;
}) {
  const provider = useDataProvider();
  const queryClient = useQueryClient();
  const inputId = useId();
  const [value, setValue] = useState(indicator.objetivo == null ? "" : String(indicator.objetivo).replace(".", ","));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unit = { percent: "%", ratio: "veces", money: "ARS", months: "meses" }[indicator.unidad];
  const direction = indicator.direccion === "max" ? "Máximo" : "Mínimo";

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setError(null);
    let target: number;
    try { target = parseHealthTarget(value); }
    catch (cause) { setError((cause as Error).message); return; }
    if (!indicator.setting_clave) { setError("No se recibió la clave del objetivo. Actualizá el dashboard."); return; }
    setSaving(true);
    try {
      const { data } = await provider.getList("settings", {
        pagination: { page: 1, perPage: 2 }, sort: { field: "id", order: "ASC" },
        filter: { clave: { eq: indicator.setting_clave } },
      });
      const existing = data.find((row) => row.clave === indicator.setting_clave);
      if (existing) {
        await provider.update("settings", { id: existing.id, previousData: existing,
          data: { valor: String(target), version: existing.version } });
      } else {
        await provider.create("settings", { data: { clave: indicator.setting_clave, valor: String(target),
          descripcion: `Salud del negocio: ${indicator.nombre}. ${direction} en ${unit}.` } });
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudo guardar el objetivo.");
      setSaving(false);
      return;
    }
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["erp-dashboard-health"] }),
      queryClient.invalidateQueries({ queryKey: ["settings"] }),
    ]);
    setSaving(false);
    onClose();
  }

  return <Dialog open onOpenChange={(open) => { if (!open && !saving) onClose(); }}>
    <DialogContent className={styles.indicatorDialog} onCloseAutoFocus={(event) => { event.preventDefault(); onReturnFocus(); }}>
      <DialogHeader><DialogTitle>Editar objetivo · {indicator.nombre}</DialogTitle>
        <DialogDescription>Meta general para todas las empresas y períodos. Se guarda en Setup general.</DialogDescription>
      </DialogHeader>
      <form onSubmit={save} className={styles.targetForm} aria-busy={saving}>
        <label htmlFor={inputId}>{direction} ({unit})</label>
        <Input id={inputId} autoFocus inputMode="decimal" value={value} disabled={saving}
          onChange={(event) => setValue(event.target.value)} aria-invalid={Boolean(error)}
          aria-describedby={`${inputId}-help${error ? ` ${inputId}-error` : ""}`} />
        <p id={`${inputId}-help`} className={styles.dialogNote}>{indicator.unidad === "money"
          ? "Ingresá el importe en pesos ARS, sin expresarlo en millones ni usar separadores de miles."
          : "Podés usar coma o punto decimal. No uses separadores de miles."}</p>
        {error && <p id={`${inputId}-error`} role="alert" className={styles.dialogWarning}>{error}</p>}
        <div className={styles.targetActions}><Button type="button" variant="outline" disabled={saving} onClick={onClose}>Cancelar</Button>
          <Button type="submit" disabled={saving}>{saving ? "Guardando…" : "Guardar objetivo"}</Button></div>
      </form>
    </DialogContent>
  </Dialog>;
}

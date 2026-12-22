"use client";

import { Button } from "@/components/ui/button";
import { useRef, useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { healthStatus, healthValue, indicatorExplanations, type HealthBase, type HealthIndicator, type HealthPanel } from "./health-model";
import { HealthAccountsDialog } from "./health-accounts-dialog";
import { periodLabel } from "./model";
import styles from "./health.module.css";

const exactMoney = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS", minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function HealthIndicatorDialog({ indicator, data, onClose, onReturnFocus }: {
  indicator: HealthIndicator | null; data: HealthPanel; onClose: () => void; onReturnFocus: () => void;
}) {
  const explanation = indicator ? indicatorExplanations[indicator.id] : undefined;
  const [selectedBase, setSelectedBase] = useState<HealthBase | null>(null);
  const baseTrigger = useRef<HTMLButtonElement | null>(null);
  return <Dialog open={indicator !== null} onOpenChange={(open) => { if (!open) { setSelectedBase(null); onClose(); } }}>
    <DialogContent className={styles.indicatorDialog} onCloseAutoFocus={(event) => { event.preventDefault(); onReturnFocus(); }}>
      {indicator && <>
        <DialogHeader>
          <DialogTitle>{indicator.nombre}</DialogTitle>
          <DialogDescription>{periodLabel(data.periodo)} · Empresas {data.empresas.join(", ")}{data.provisional ? " · Datos provisionales" : ""}</DialogDescription>
        </DialogHeader>
        <div className={styles.dialogMetrics}>
          <div><span>Valor actual</span><strong>{healthValue(indicator.actual, indicator.unidad)}</strong><small>{healthStatus[indicator.estado]}</small></div>
          <div><span>Objetivo</span><strong>{indicator.objetivo == null ? "Sin objetivo" : `${indicator.direccion === "min" ? "≥" : "≤"} ${healthValue(indicator.objetivo, indicator.unidad)}`}</strong>
            <small>{indicator.objetivo == null ? "No hay una meta válida definida" : "Meta de gestión editable en Setup general"}</small></div>
        </div>
        {explanation && <>
          <section className={styles.dialogSection}><h3>Qué representa</h3><p>{explanation.meaning}</p></section>
          <section className={styles.dialogSection}><h3>Cómo se interpreta</h3><p>{explanation.interpretation}</p></section>
          <section className={styles.dialogSection}><h3>Fórmula</h3><p className={styles.formulaBox}>{explanation.formula}</p></section>
        </>}
        {(indicator.motivo || indicator.error_objetivo) && <div role="status" className={styles.dialogWarning}>
          {indicator.motivo && <p>{indicator.motivo}</p>}{indicator.error_objetivo && <p>{indicator.error_objetivo}</p>}
        </div>}
        <section className={styles.dialogSection}><h3>Valores utilizados en el cálculo</h3>
          <p className={styles.dialogNote}>Importes nominales en ARS, sin expresarlos en millones. — indica un valor no disponible; no se reemplaza por cero.</p>
          {indicator.bases?.length ? <table className={styles.basesTable}>
            <thead><tr><th scope="col">Componente</th><th scope="col">Importe</th></tr></thead>
            <tbody>{indicator.bases.map((base) => <tr key={base.clave}>
              <th scope="row">{base.valor == null ? base.nombre : <button type="button" className={styles.indicatorLink}
                aria-haspopup="dialog" aria-label={`${base.nombre}: ver cuentas que componen el importe`}
                onClick={(event) => { baseTrigger.current = event.currentTarget; setSelectedBase(base); }}>{base.nombre}</button>}
                <small>{periodLabel(base.periodo)}</small></th>
              <td>{base.valor == null ? "—" : exactMoney.format(base.valor)}</td>
            </tr>)}</tbody>
          </table> : <p>No se recibieron los componentes del cálculo. Actualizá el dashboard para volver a consultarlos.</p>}
        </section>
        {indicator.grupo === "caja" && <p className={styles.dialogNote}>{data.criterio_caja}{indicator.id === "cobertura_caja" ? ` ${data.cobertura}` : ""}</p>}
        <footer className={styles.dialogFooter}><span>{data.fuente}</span><Button variant="outline" onClick={() => { setSelectedBase(null); onClose(); }}>Cerrar</Button></footer>
        {selectedBase && <HealthAccountsDialog base={selectedBase} panel={data} onClose={() => setSelectedBase(null)}
          onReturnFocus={() => baseTrigger.current?.focus()} />}
      </>}
    </DialogContent>
  </Dialog>;
}

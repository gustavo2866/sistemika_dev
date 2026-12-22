"use client";

import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import type { HealthAccountDetail, HealthBase, HealthPanel } from "./health-model";
import { periodLabel } from "./model";
import { fetchPanel } from "./use-erp-dashboard";
import styles from "./health.module.css";

const money = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS", minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function HealthAccountsDialog({ base, panel, onClose, onReturnFocus }: {
  base: HealthBase; panel: HealthPanel; onClose: () => void; onReturnFocus: () => void;
}) {
  const query = useQuery({
    queryKey: ["erp-dashboard-health-accounts", panel.periodo, base.clave, panel.empresas],
    staleTime: 0,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ periodo: panel.periodo, concepto: base.clave });
      panel.empresas.forEach((company) => params.append("empresas", String(company)));
      return fetchPanel<HealthAccountDetail>(`/erp/libro-mayor/salud-negocio/detalle?${params}`, signal);
    },
  });
  const detail = query.data;
  const changed = detail?.valor != null && base.valor != null && Math.abs(detail.valor - base.valor) > .01;

  return <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
    <DialogContent className={`${styles.indicatorDialog} ${styles.accountsDialog}`}
      onCloseAutoFocus={(event) => { event.preventDefault(); onReturnFocus(); }}>
      <DialogHeader><DialogTitle>{base.nombre} · Detalle de cuentas</DialogTitle>
        <DialogDescription>{periodLabel(base.periodo)} · Empresas {panel.empresas.join(", ")} · Importes en ARS</DialogDescription>
      </DialogHeader>
      {query.isPending && <p role="status">Consultando las cuentas que componen el importe…</p>}
      {query.isError && <div role="alert" className={styles.dialogWarning}>
        <p>{query.error instanceof Error ? query.error.message : "No se pudo consultar el detalle."}</p>
        <Button variant="outline" onClick={() => void query.refetch()}>Reintentar</Button>
      </div>}
      {detail && <>
        {changed && <p role="status" className={styles.dialogWarning}>Los datos cambiaron desde que abriste el indicador. Este detalle muestra el importe actualizado; actualizá el dashboard para ver el mismo valor.</p>}
        <p className={styles.dialogNote}>{detail.criterio}</p>
        {!detail.disponible ? <p role="status">El importe ya no está disponible. Actualizá el dashboard para revisar el estado de los datos.</p>
          : <>
            <div className={styles.accountsScroll} role="region" aria-label="Cuentas que componen el concepto" tabIndex={0}>
              <table className={`${styles.basesTable} ${styles.accountsTable}`}>
                <thead><tr><th scope="col">Cuenta</th><th scope="col">Empresa</th><th scope="col">Período</th><th scope="col">Aporte al cálculo</th></tr></thead>
                <tbody>{detail.cuentas.map((account, index) => <tr key={`${account.empresa_id}-${account.cuenta_codigo}-${account.periodo}-${index}`}>
                  <th scope="row"><span>{account.cuenta_codigo} · {account.descripcion}</span>
                    <small>{account.origen} · {account.tipo}{account.concepto_cash ? ` · ${account.concepto_cash}` : ""}</small>
                    {account.divisor !== 1 && <small>{money.format(account.importe_original)} ÷ {account.divisor}</small>}
                  </th>
                  <td>{account.empresa_id}</td><td>{periodLabel(account.periodo)}</td><td>{money.format(account.importe)}</td>
                </tr>)}</tbody>
                <tfoot><tr><th scope="row" colSpan={3}>Total del concepto</th><td>{detail.valor == null ? "—" : money.format(detail.valor)}</td></tr></tfoot>
              </table>
            </div>
            {!detail.cuentas.length && <p>No hay cuentas con aporte distinto de cero para este concepto.</p>}
            <p className={styles.dialogNote}>{detail.cuentas.length} aportes por cuenta, empresa y período. Se omiten los aportes nulos; en los promedios puede haber diferencias de centavos por redondeo de cada fila.</p>
          </>}
      </>}
      <footer className={styles.dialogFooter}><span>Mayor y Cash locales</span><Button variant="outline" onClick={onClose}>Volver al indicador</Button></footer>
    </DialogContent>
  </Dialog>;
}

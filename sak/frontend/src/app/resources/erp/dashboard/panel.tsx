"use client";

import { Fragment, useState, type ReactNode } from "react";
import { downloadCSV } from "ra-core";
import { Link } from "react-router";
import { BarChart3, ChevronDown, ChevronLeft, ChevronRight, Download, Landmark, Layers3, RefreshCw, Scale, TrendingDown, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DashboardSectionCard, ResourceTitle } from "@/components/forms/form_order/dashboard";
import { cn } from "@/lib/utils";
import { CashMovementDetailDialog, type CashMovementDetailTarget } from "../../cashflow/diario/movement-detail-dialog";
import { accountingSummary, cashSummary, cleanLabel, dashboardCsv, millions, movePeriod, percent, periodLabel, valueOf, type AccountingNode, type CashRow } from "./model";
import { useErpDashboard } from "./use-erp-dashboard";
import { BusinessHealth } from "./health";
import styles from "./dashboard.module.css";

function Variation({ value, inverse = false, badge = false }: { value: number | null | undefined; inverse?: boolean; badge?: boolean }) {
  const positive = value != null && (inverse ? value < 0 : value > 0);
  const Icon = value != null && value < 0 ? TrendingDown : TrendingUp;
  return <span className={cn(styles.variation, badge && styles.badge,
    value == null || value === 0 ? styles.neutral : positive ? styles.positive : styles.negative)}>
    {value != null && value !== 0 && <Icon size={14} aria-hidden="true" />}{percent(value)}
  </span>;
}

function Section({ title, actions, description, children, className }: {
  title: string; actions?: ReactNode; description?: ReactNode; children: ReactNode; className?: string;
}) {
  return <DashboardSectionCard title={<h2>{title}</h2>} description={description} actions={actions}
    className={cn(styles.section, className)} headerClassName={styles.sectionHeader} contentClassName={styles.sectionContent}>
    {children}
  </DashboardSectionCard>;
}

function DetailRows({ nodes, depth = 0, expanded, toggle, open }: {
  nodes: AccountingNode[]; depth?: number; expanded: Set<string>; toggle: (id: string) => void;
  open: (node: AccountingNode, previous?: boolean) => void;
}) {
  return nodes.map((node) => <Fragment key={node.id}>
    <tr className={depth === 0 ? styles.detailGroup : undefined}>
      <th scope="row"><div className={styles.nodeLabel} style={{ paddingLeft: `${depth * 16}px` }}>
        {node.children.length > 0 ? <button className={styles.expandButton} aria-expanded={expanded.has(node.id)}
          aria-label={`${expanded.has(node.id) ? "Contraer" : "Expandir"} ${node.label}`} onClick={() => toggle(node.id)}>
          {expanded.has(node.id) ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        </button> : <span className={styles.expandSpacer} />}
        <span>{cleanLabel(node.label)}</span>
      </div></th>
      <td><button className={styles.amountButton} onClick={() => open(node, true)} disabled={node.saldo_anterior == null || !node.cuentas.length}>{millions(node.saldo_anterior)}</button></td>
      <td><button className={styles.amountButton} onClick={() => open(node)} disabled={node.saldo_neto == null || !node.cuentas.length}>{millions(node.saldo_neto)}</button></td>
      <td className={node.variacion_neta != null && node.variacion_neta < 0 ? styles.negative : undefined}>{millions(node.variacion_neta)}</td>
      <td>{percent(node.variacion_porcentual)}</td>
    </tr>
    {expanded.has(node.id) && <DetailRows nodes={node.children} depth={depth + 1} expanded={expanded} toggle={toggle} open={open} />}
  </Fragment>);
}

export function ErpDashboard() {
  const [tab, setTab] = useState<"summary" | "health" | "detail">("summary");
  const { period, setPeriod, company, setCompany, companies, companiesQuery, companyLabel, companyIds, selectedPeriod, accounting, cash, health } = useErpDashboard(tab === "health");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [detail, setDetail] = useState<CashMovementDetailTarget | null>(null);
  const { result, operation, structure, activities, structureRatio } = accountingSummary(accounting.data?.results);
  const patrimonialNodes = accounting.data?.patrimonial.total.children ?? [];
  const allNodes = [...patrimonialNodes, ...(result ? [result] : [])];
  const previousPeriod = selectedPeriod ? movePeriod(selectedPeriod, -1) : "";
  const cashRows = cashSummary(cash.data, selectedPeriod);
  const maxActivity = Math.max(1, ...activities.map((node) => Math.abs(valueOf(node) ?? 0)));
  const fetching = accounting.isFetching || cash.isFetching || health.isFetching;
  const unclassified = [...new Set([...(accounting.data?.results.cuentas_sin_tipo ?? []), ...(accounting.data?.patrimonial.cuentas_sin_tipo ?? [])])];
  const incomplete = accounting.data && (!accounting.data.patrimonial.comparacion_disponible || !accounting.data.results.comparacion_disponible);
  const changePeriod = (value: string) => { setPeriod(value); setDetail(null); };
  const toggle = (id: string) => setExpanded((current) => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const open = (node: AccountingNode, previous = false) => {
    const amount = previous ? node.saldo_anterior : node.saldo_neto;
    if (amount == null || !node.cuentas.length) return;
    const isResult = node.id === result?.id || node.id.startsWith(`${result?.id}/`);
    setDetail({ month: previous ? previousPeriod : selectedPeriod, title: node.label, scope: "ledger",
      source: isResult ? "resultados" : "mayor", side: "neto", expectedAmount: amount,
      balanceMode: isResult ? "movimientos" : "saldo", accountCodes: node.cuentas, companyIds,
      dimensions: node.dimensiones ?? undefined,
      ...(node.centro_costo !== undefined ? { costCenter: node.centro_costo } : {}),
    });
  };
  const exportDashboard = () => {
    if (!accounting.data) return;
    if (tab === "health") {
      const data = health.data;
      if (!data || health.isError) return;
      const rows: (string | number | null | undefined)[][] = [
        ["Indicador", "Período", "Empresas", "Unidad", "Actual", "Objetivo", "Criterio", "Estado", "Provisional", "Motivo",
          ...data.indicadores[0].serie.map((point) => point.periodo)],
        ...data.indicadores.map((item) => [item.nombre, data.periodo, companyLabel, item.unidad,
          item.actual, item.objetivo, item.direccion, item.estado, data.provisional ? "Sí" : "No", item.motivo,
          ...item.serie.map((point) => point.valor)]),
      ];
      downloadCSV(dashboardCsv(rows), `erp_salud_negocio_${selectedPeriod}_${company}`);
      return;
    }
    const rows: (string | number | null | undefined)[][] = [
      ["Sección", "Concepto", "Período", "Empresas", "Anterior ARS", "Actual ARS", "Variación ARS", "Variación %", "Presupuesto ARS"],
    ];
    const add = (section: string, node: AccountingNode, path = "") => {
      const label = path ? `${path} > ${node.label}` : node.label;
      rows.push([section, label, selectedPeriod, companyLabel, node.saldo_anterior, node.saldo_neto, node.variacion_neta, node.variacion_porcentual, null]);
      node.children.forEach((child) => add(section, child, label));
    };
    allNodes.forEach((node) => add(node.label === "Resultado" ? "Resultado mensual" : "Patrimonio", node));
    if (!cash.isError) cashRows.forEach((row) => rows.push(["Cash consolidado", row.label, selectedPeriod, "Todas las empresas (Cash)", null, row.real, null, null, row.budget]));
    downloadCSV(dashboardCsv(rows), `erp_dashboard_${selectedPeriod}_${company}`);
  };
  const showDetail = () => { setTab("detail"); setExpanded(new Set(allNodes.map((node) => node.id))); };
  const refresh = () => { void accounting.refetch(); if (cash.isEnabled) void cash.refetch(); if (tab === "health") void health.refetch(); };
  const tabs = [
    { id: "summary" as const, label: "Resumen ejecutivo" },
    { id: "health" as const, label: "Salud del negocio" },
    { id: "detail" as const, label: "Detalle contable" },
  ];

  return <main className={styles.dashboard} aria-label="ERP Dashboard">
    <header className={styles.header}>
      <div className={styles.heading}>
        <ResourceTitle icon={BarChart3} text="Resumen económico y financiero" className={styles.title}
          iconWrapperClassName={styles.titleIcon} iconClassName="size-5" />
        <p>ERP Dashboard <span>·</span> {companyLabel}</p>
      </div>
      <div className={styles.toolbar}>
        <div className={styles.companySelect}>
          <select aria-label="Empresa para resultados y patrimonio" value={company} onChange={(event) => { setCompany(event.target.value); setDetail(null); }}>
            <option value="all">Todas las empresas</option>
            {(companies.length ? companies : [1, 2, 5].map((id) => ({ id, empresa_id: id, empresa_nombre: `Empresa ${id}` })))
              .map((row) => <option key={row.id} value={row.empresa_id}>{row.empresa_nombre}</option>)}
          </select><ChevronDown size={15} aria-hidden="true" />
        </div>
        <div className={styles.periodControl}>
          <Button variant="ghost" size="icon" aria-label="Mes anterior" disabled={!selectedPeriod || accounting.isPending}
            onClick={() => changePeriod(movePeriod(selectedPeriod, -1))}><ChevronLeft /></Button>
          <div className={styles.periodInput}>
            <label htmlFor="erp-dashboard-month">{periodLabel(selectedPeriod)}</label>
            <input id="erp-dashboard-month" type="month" aria-label="Período del dashboard" value={selectedPeriod}
              onChange={(event) => { if (event.target.value) changePeriod(event.target.value); }} />
          </div>
          <Button variant="ghost" size="icon" aria-label="Mes siguiente" disabled={!selectedPeriod || accounting.isPending}
            onClick={() => changePeriod(movePeriod(selectedPeriod, 1))}><ChevronRight /></Button>
        </div>
        {period && <Button variant="ghost" onClick={() => changePeriod("")}>Vigente</Button>}
        <Button variant="outline" size="icon" aria-label="Actualizar dashboard" title="Actualizar dashboard" disabled={fetching} onClick={refresh}>
          <RefreshCw className={fetching ? "animate-spin" : ""} />
        </Button>
        <Button variant="outline" onClick={exportDashboard} disabled={!accounting.data || accounting.isError || fetching || (tab === "health" && (!health.data || health.isError))}><Download /> Exportar</Button>
      </div>
    </header>

    <div className={styles.tabBar}>
      <div className={styles.tabs} role="tablist" aria-label="Vista del dashboard">
        {tabs.map((item, index) => <button key={item.id} id={`erp-${item.id}-tab`} role="tab" aria-selected={tab === item.id}
          aria-controls="erp-dashboard-content" tabIndex={tab === item.id ? 0 : -1}
          onClick={() => item.id === "detail" ? showDetail() : setTab(item.id)} onKeyDown={(event) => {
            if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const target = tabs[event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
            if (target.id === "detail") showDetail(); else setTab(target.id);
            document.getElementById(`erp-${target.id}-tab`)?.focus();
          }}>{item.label}</button>)}
      </div>
      <span className={styles.units}>{tab === "health" ? "Indicadores mensuales y objetivos de gestión" : "Importes nominales en millones de ARS"}</span>
    </div>

    {companiesQuery.isError && <div role="status" className={styles.notice}>No se pudieron cargar los nombres de las empresas. Se muestran sus códigos.</div>}
    {accounting.isError ? <div role="alert" className={styles.error}><strong>No se pudo cargar el dashboard.</strong><p>{accounting.error.message}</p><Button variant="outline" onClick={refresh}>Reintentar</Button></div>
      : accounting.isPending ? <div role="status" aria-live="polite" className={styles.loading}><RefreshCw className="animate-spin" /> Cargando información del ERP…</div>
      : <>
        {incomplete && <div role="status" className={styles.notice}>Hay meses o empresas sin Mayor completo. Los importes o comparaciones no disponibles se muestran como —.
          {accounting.data && <span> Actual: empresas {[...new Set([...(accounting.data.patrimonial.empresas_sin_mayor_actual ?? []), ...(accounting.data.results.empresas_sin_mayor_actual ?? [])])].join(", ") || "completas"}; anterior: empresas {[...new Set([...(accounting.data.patrimonial.empresas_sin_mayor_anterior ?? []), ...(accounting.data.results.empresas_sin_mayor_anterior ?? [])])].join(", ") || "completas"}.</span>}
        </div>}
        {unclassified.length > 0 && <div role="status" className={styles.notice}>{unclassified.length} cuentas sin tipo contable quedan fuera de los indicadores. <Link to="/erp/balance">Revisar Balance</Link></div>}
        <div id="erp-dashboard-content" role="tabpanel" aria-labelledby={`erp-${tab}-tab`}>
          {tab === "summary" ? <div className={styles.summary}>
            <div className={styles.kpiGrid}>
              {[
                { title: "Resultado neto", node: result, featured: true, isStructure: false },
                { title: "Resultado de actividades", node: operation, featured: false, isStructure: false },
                { title: "Estructura total", node: structure, featured: false, isStructure: true },
              ].map((item) => <DashboardSectionCard key={item.title} className={cn(styles.kpi, item.featured && styles.featuredKpi)} contentClassName={styles.kpiContent}>
                <h2>{item.title}</h2>
                <button className={styles.kpiValue} onClick={() => item.node && open(item.node)} disabled={valueOf(item.node) == null || !item.node?.cuentas.length}>
                  {millions(item.isStructure && valueOf(item.node) != null ? Math.abs(valueOf(item.node)!) : valueOf(item.node), true)}
                </button>
                {item.isStructure ? <p className={styles.kpiCaption}>{structureRatio == null ? "—" : `${percent(structureRatio).replace(/^\+/, "")}`} del resultado de actividades</p>
                  : <div className={styles.kpiComparison}><Variation value={item.node?.variacion_porcentual} badge /><span>vs. {periodLabel(previousPeriod, true)}</span></div>}
              </DashboardSectionCard>)}
            </div>

            <Section title="Resultado por actividad" actions={<Button variant="ghost" className={styles.detailLink} onClick={showDetail}>Ver detalle <ChevronRight /></Button>}>
              {activities.length === 0 ? <p className={styles.empty}>No hay actividades clasificadas para este período.</p> : <>
                <div className={styles.desktopActivities}>
                  <table className={styles.table}>
                    <thead><tr><th scope="col">Actividad</th><th scope="col">{periodLabel(previousPeriod, true)}</th><th scope="col">{periodLabel(selectedPeriod, true)}</th><th scope="col">Variación $</th><th scope="col">Variación %</th></tr></thead>
                    <tbody>{activities.map((node) => <tr key={node.id}>
                      <th scope="row"><div className={styles.activityLabel}><span>{cleanLabel(node.label)}</span><span className={styles.barTrack} aria-hidden="true"><span className={cn(styles.barFill, (valueOf(node) ?? 0) < 0 && styles.barNegative)} style={{ width: `${Math.abs(valueOf(node) ?? 0) / maxActivity * 100}%` }} /></span></div></th>
                      <td><button className={styles.amountButton} onClick={() => open(node, true)} disabled={node.saldo_anterior == null}>{millions(node.saldo_anterior)}</button></td>
                      <td className={styles.currentAmount}><button className={styles.amountButton} onClick={() => open(node)} disabled={node.saldo_neto == null}>{millions(node.saldo_neto)}</button></td>
                      <td className={node.variacion_neta == null ? undefined : node.variacion_neta >= 0 ? styles.positive : styles.negative}>{node.variacion_neta != null && node.variacion_neta > 0 ? "+" : ""}{millions(node.variacion_neta)}</td>
                      <td><Variation value={node.variacion_porcentual} /></td>
                    </tr>)}</tbody>
                    <tfoot><tr><th scope="row">Total actividades</th><td>{millions(operation?.saldo_anterior)}</td><td>{millions(operation?.saldo_neto)}</td><td>{millions(operation?.variacion_neta)}</td><td><Variation value={operation?.variacion_porcentual} /></td></tr></tfoot>
                  </table>
                </div>
                <div className={styles.mobileActivities}>{activities.map((node) => <article key={node.id} className={styles.activityCard}>
                  <div className={styles.activityCardHeader}><h3>{cleanLabel(node.label)}</h3><Variation value={node.variacion_porcentual} badge /></div>
                  <div className={styles.mobileAmounts}><div><span>{periodLabel(previousPeriod, true)}</span><button className={styles.amountButton} onClick={() => open(node, true)} disabled={node.saldo_anterior == null}>{millions(node.saldo_anterior)}</button></div>
                    <div><span>{periodLabel(selectedPeriod, true)}</span><button className={styles.amountButton} onClick={() => open(node)} disabled={node.saldo_neto == null}>{millions(node.saldo_neto)}</button></div>
                    <div><span>Variación $</span><strong className={node.variacion_neta != null && node.variacion_neta < 0 ? styles.negative : styles.positive}>{millions(node.variacion_neta)}</strong></div></div>
                  <div className={styles.barTrack} aria-hidden="true"><span className={cn(styles.barFill, (valueOf(node) ?? 0) < 0 && styles.barNegative)} style={{ width: `${Math.abs(valueOf(node) ?? 0) / maxActivity * 100}%` }} /></div>
                </article>)}<div className={styles.mobileActivityTotal}><span>Total actividades</span><strong>{millions(operation?.saldo_neto, true)}</strong></div></div>
              </>}
            </Section>

            <div className={styles.bottomGrid}>
              <Section title="Situación patrimonial" actions={<span className={styles.sectionMeta}>Var. vs. {periodLabel(previousPeriod, true)}</span>}>
                <div className={styles.assets}>{[
                  { label: "Activo", Icon: Layers3 }, { label: "Pasivo", Icon: Scale }, { label: "Patrimonio", Icon: Landmark },
                ].map(({ label, Icon }) => {
                  const node = patrimonialNodes.find((item) => item.label === label);
                  const current = valueOf(node);
                  const previous = node?.saldo_anterior;
                  const magnitudeChange = current != null && previous != null && previous !== 0 ? (Math.abs(current) - Math.abs(previous)) / Math.abs(previous) * 100 : null;
                  return <div key={label} className={styles.assetRow}>
                    <span className={styles.assetIcon}><Icon size={22} aria-hidden="true" /></span><span className={styles.assetLabel}>{label}</span>
                    <div className={styles.assetValue}><button className={styles.amountButton} onClick={() => node && open(node)} disabled={current == null}>{millions(current, true)}</button>
                      <Variation value={magnitudeChange} inverse={label === "Pasivo"} /></div>
                  </div>;
                })}</div>
                <p className={styles.footnote}>Saldos contables de cierre. Patrimonio no incorpora resultados sin cierre. Variación sobre la magnitud del saldo.</p>
              </Section>

              <Section title="Flujo de caja" actions={<Link className={styles.detailLink} to="/erp/cash/panel">Ver Cash <ChevronRight size={16} /></Link>}
                description={company === "all" ? "Cash consolidado · todas las empresas" : "Cash consolidado · independiente del filtro de empresa"}>
                {cash.isPending ? <p role="status" className={styles.empty}>Cargando Cash…</p>
                  : cash.isError ? <div role="alert" className={styles.cashError}><p>{cash.error.message}</p><Button variant="outline" onClick={() => void cash.refetch()}>Reintentar Cash</Button></div>
                  : <>
                    {cash.data?.sincronizacion_pendiente && <p className={styles.notice}>Cash tiene una sincronización pendiente ({cash.data.sincronizacion_pendiente.estado}).</p>}
                    {!cash.data?.balances.record_counts[selectedPeriod] && <p className={styles.footnote}>No hay saldos reales registrados para este mes.</p>}
                    <table className={cn(styles.table, styles.cashTable)}><thead><tr><th scope="col">Concepto</th><th scope="col">Real</th><th scope="col">Presupuesto</th></tr></thead>
                      <tbody>{cashRows.map((row: CashRow) => <tr key={row.key} className={row.key === "closing" ? styles.cashClosing : row.key === "movement" ? styles.cashMovement : undefined}>
                        <th scope="row">{row.label}</th><td>{millions(row.real)}</td><td>{millions(row.budget)}</td>
                      </tr>)}</tbody></table>
                    <p className={styles.footnote}>{cash.data?.periods[selectedPeriod]?.estado ?? "Sin estado de período"}{cash.data?.periods[selectedPeriod]?.ultima_sincronizacion
                      ? ` · Última sincronización: ${new Intl.DateTimeFormat("es-AR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Argentina/Buenos_Aires" }).format(new Date(cash.data.periods[selectedPeriod].ultima_sincronizacion!))}` : ""}</p>
                  </>}
              </Section>
            </div>
          </div> : tab === "health" ? health.isPending ? <p role="status" className={styles.loading}>Calculando Salud del negocio…</p>
            : health.isError ? <div role="alert" className={styles.error}><p>{health.error.message}</p><Button variant="outline" onClick={() => void health.refetch()}>Reintentar Salud del negocio</Button></div>
              : <BusinessHealth data={health.data} />
          : <Section title="Detalle contable" description="Saldos patrimoniales y resultado mensual. Seleccioná un importe para consultar sus movimientos."
            actions={<Button variant="outline" onClick={() => setExpanded(new Set())}>Contraer todo</Button>}>
            <div className={styles.tableScroll} tabIndex={0} role="region" aria-label="Detalle contable con desplazamiento horizontal">
              <table className={cn(styles.table, styles.detailTable)}>
                <thead><tr><th scope="col">Clasificación / Cuenta</th><th scope="col">{periodLabel(previousPeriod)}</th><th scope="col">{periodLabel(selectedPeriod)}</th><th scope="col">Variación $</th><th scope="col">Variación %</th></tr></thead>
                <tbody><DetailRows nodes={allNodes} expanded={expanded} toggle={toggle} open={open} /></tbody>
              </table>
            </div>
            <div className={styles.detailFooter}><Link to="/erp/balance">Abrir ERP Balance</Link><Link to="/erp/presupuestos/panel">Abrir presupuesto</Link><Link to="/erp/reales/panel">Ver históricos reales</Link></div>
          </Section>}
        </div>
        <footer className={styles.footer}><span>Fuente: Mayor local del ERP · Resultado mensual · Empresas 1, 2 y 5</span><span>Cash se consulta por separado. Diciembre y los períodos abiertos reflejan los datos cargados.</span></footer>
      </>}
    <CashMovementDetailDialog target={detail} onClose={() => setDetail(null)} />
  </main>;
}

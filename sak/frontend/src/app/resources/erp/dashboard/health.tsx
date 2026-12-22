"use client";

import { BarChart3, CircleHelp, Coins, Settings2, Scale } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router";
import { DashboardSectionCard } from "@/components/forms/form_order/dashboard";
import { cn } from "@/lib/utils";
import { periodLabel } from "./model";
import { healthReading, healthStatus, healthValue, sparklineSegments, type HealthPanel, type HealthIndicator } from "./health-model";
import styles from "./health.module.css";
import { HealthIndicatorDialog } from "./health-indicator-dialog";
import { HealthTargetDialog } from "./health-target-dialog";

function Sparkline({ indicator }: { indicator: HealthIndicator }) {
  const segments = sparklineSegments(indicator.serie);
  if (!segments.length) return <span className={styles.noTrend}>—</span>;
  const label = indicator.serie.map((point) => `${periodLabel(point.periodo)}: ${healthValue(point.valor, indicator.unidad)}${point.provisional ? " (provisional)" : ""}`).join("; ");
  return <div className={styles.trend}>
    <svg viewBox="0 0 100 30" role="img" aria-label={`${indicator.nombre}, últimos 12 meses. ${label}`}>
      <title>{label}</title>
      {segments.map((points, index) => <g key={index}>
        <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        {points.split(" ").length === 1 && <circle cx={points.split(",")[0]} cy={points.split(",")[1]} r="2" fill="currentColor" />}
      </g>)}
      {indicator.serie.at(-1)?.valor != null && (() => {
        const last = segments.at(-1)!.split(" ").at(-1)!.split(",");
        return <circle cx={last[0]} cy={last[1]} r="2.7" fill="currentColor" />;
      })()}
    </svg>
    {indicator.serie.some((item) => item.valor == null) && <span className={styles.trendCount}>{indicator.serie.filter((item) => item.valor != null).length}/12 meses</span>}
  </div>;
}

const groups = [
  { id: "rentabilidad", title: "Rentabilidad", Icon: BarChart3 },
  { id: "eficiencia", title: "Eficiencia operativa", Icon: Settings2 },
  { id: "solvencia", title: "Solvencia y liquidez", Icon: Scale },
  { id: "caja", title: "Generación de caja", Icon: Coins },
];

function HealthIssues({ id, indicators }: { id: string; indicators: HealthIndicator[] }) {
  const issues = new Map<string, string[]>();
  indicators.forEach((item) => {
    [item.actual == null ? item.motivo : null, item.error_objetivo].forEach((message) => {
      if (!message) return;
      issues.set(message, [...(issues.get(message) ?? []), item.nombre]);
    });
  });
  if (!issues.size) return null;
  return <details id={`health-issues-${id}`} className={styles.issues}>
    <summary><CircleHelp size={14} aria-hidden="true" />{indicators.some((item) => item.actual == null) ? "Datos pendientes" : "Revisar objetivos"} · Ver detalle</summary>
    {Array.from(issues, ([message, names]) => <div key={message} className={styles.issueItem}>
      <p>{message}</p><small>Afecta a: {Array.from(new Set(names)).join(", ")}.</small>
    </div>)}
  </details>;
}

export function BusinessHealth({ data }: { data: HealthPanel }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [targetIndicator, setTargetIndicator] = useState<HealthIndicator | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const reading = healthReading(data);
  return <div className={styles.health}>
    <div className={styles.reading}>
      <div className={styles.readingHeading}><span>LECTURA DEL MES</span>{data.provisional && <span className={styles.provisional}>{data.estado_periodo.replaceAll("_", " ")} · Provisional</span>}</div>
      <h2>{reading.title}</h2><p>{reading.detail}</p>
    </div>
    <div className={styles.grid}>{groups.map(({ id, title, Icon }) => <DashboardSectionCard key={id}
      title={<h3 className={styles.groupTitle}><span><Icon aria-hidden="true" size={21} /></span>{title}</h3>}
      className={styles.card} headerClassName={styles.cardHeader} contentClassName={styles.cardContent}>
      <table className={styles.indicators}>
        <thead><tr><th scope="col">Indicador</th><th scope="col">Actual</th><th scope="col">Objetivo</th><th scope="col">12 meses</th></tr></thead>
        <tbody>{data.indicadores.filter((item) => item.grupo === id).map((item) => <tr key={item.id}>
          <th scope="row"><div className={styles.name}>
            <span className={cn(styles.status, item.estado === "en_objetivo" ? styles.good : item.estado === "revisar" ? styles.review : styles.unknown)} aria-label={healthStatus[item.estado]} title={healthStatus[item.estado]} />
            <button type="button" className={styles.indicatorLink} aria-haspopup="dialog"
              aria-label={`${item.nombre}: ver explicación y cálculo`}
              onClick={(event) => { triggerRef.current = event.currentTarget; setSelectedId(item.id); }}>{item.nombre}</button>
          </div></th>
          <td className={styles.actual}>{healthValue(item.actual, item.unidad)}</td>
          <td className={styles.target}>
            <button type="button" className={styles.targetLink} aria-haspopup="dialog"
              aria-label={`${item.nombre}: editar objetivo`} title="Editar objetivo general"
              onClick={(event) => { triggerRef.current = event.currentTarget; setTargetIndicator(item); }}>
              {item.objetivo == null ? "Definir objetivo" : `${item.direccion === "min" ? "≥" : "≤"} ${healthValue(item.objetivo, item.unidad)}`}
            </button>
            {item.error_objetivo && <span className={styles.targetError}>Revisar Setup</span>}
          </td>
          <td><Sparkline indicator={item} /></td>
        </tr>)}</tbody>
      </table>
      <HealthIssues id={id} indicators={data.indicadores.filter((item) => item.grupo === id)} />
      <details className={styles.mobileHistory}><summary>Consultar los 12 meses</summary>
        {data.indicadores.filter((item) => item.grupo === id).map((item) => <div key={item.id}>
          <strong>{item.nombre}</strong><dl>{item.serie.map((point) => <div key={point.periodo}>
            <dt>{periodLabel(point.periodo)}{point.provisional ? " *" : ""}</dt><dd>{healthValue(point.valor, item.unidad)}</dd>
          </div>)}</dl>
        </div>)}<p>* Período provisional.</p>
      </details>
      {id === "caja" && <Link className={styles.cashLink} to="/erp/cash/panel">Ver flujo de caja consolidado</Link>}
    </DashboardSectionCard>)}</div>
    <div className={styles.legend}><span><i className={styles.good} /> En objetivo</span><span><i className={styles.review} /> A revisar</span><span><i className={styles.unknown} /> Sin datos u objetivo</span></div>
    <HealthIndicatorDialog indicator={data.indicadores.find((item) => item.id === selectedId) ?? null} data={data}
      onClose={() => setSelectedId(null)} onReturnFocus={() => triggerRef.current?.focus()} />
    {targetIndicator && <HealthTargetDialog indicator={targetIndicator} onClose={() => setTargetIndicator(null)}
      onReturnFocus={() => triggerRef.current?.focus()} />}
  </div>;
}

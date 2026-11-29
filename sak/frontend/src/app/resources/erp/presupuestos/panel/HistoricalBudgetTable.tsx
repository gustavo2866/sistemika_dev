"use client";

import { Fragment, useMemo } from "react";
import { ArrowLeft, BarChart3, ChevronDown, ChevronRight, History } from "lucide-react";

import { FinancialKpiCards } from "@/components/financial-kpi-cards";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import type { AnnualValues, RealProject } from "../../reales/model";
import { sumHistoricalSeries, type HistoricalSeries } from "./history";
import { formatCuentaLabel, formatCurrency, getNegativeOnlyColorClass } from "./utils";
import annualStyles from "./annual-panel.module.css";
import styles from "./historical-panel.module.css";

const money = new Intl.NumberFormat("es-AR", { maximumFractionDigits: 2 });
const monthLabel = new Intl.DateTimeFormat("es-AR", { month: "short" });
const zero = { historico: 0, actual: 0 };

type HistoricalColumn = { key: string; year: number; kind: "year" | "month"; label: string };

const HistoricalValue = ({ values = zero, className }: { values?: AnnualValues; className?: string }) => (
  <td className={cn(annualStyles.monthCell, className)} title={`Real: ${formatCurrency(values.historico)} · Ajustado: ${formatCurrency(values.actual)}`}>
    <span className={cn(annualStyles.primaryValue, getNegativeOnlyColorClass(values.historico))} aria-label={`Real: ${formatCurrency(values.historico)}`}>
      {money.format(values.historico / 1_000_000)} M
    </span>
    <span className={annualStyles.adjustedValue} aria-label={`Ajustado por ICC: ${formatCurrency(values.actual)}`}>
      {money.format(values.actual / 1_000_000)} M
    </span>
  </td>
);

export const HistoricalBudgetSummary = ({ rows, years, isLoading, isError }: {
  rows: RealProject[];
  years: number[];
  isLoading: boolean;
  isError: boolean;
}) => {
  const totals = useMemo(() => sumHistoricalSeries(rows, years), [rows, years]);
  if (isLoading) return (
    <div role="status" aria-label="Cargando resumen histórico" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {[0, 1, 2].map((key) => <Skeleton key={key} className="h-24 rounded-xl" />)}
    </div>
  );
  if (isError) return null;
  const movement = Object.values(totals.years).reduce((sum, values) => ({
    historico: sum.historico + values.historico,
    actual: sum.actual + values.actual,
  }), { ...zero });
  return <FinancialKpiCards presentation="comfortable" className="lg:grid-cols-3 xl:grid-cols-3" items={[
    { key: "opening", title: "Saldo inicial", value: totals.saldo_inicial.historico, secondaryMetric: { title: "Ajustado ICC", value: totals.saldo_inicial.actual }, icon: ArrowLeft, iconClassName: "bg-slate-500" },
    { key: "movement", title: "Movimientos del período", value: movement.historico, secondaryMetric: { title: "Ajustado ICC", value: movement.actual }, icon: BarChart3, iconClassName: "bg-slate-500" },
    { key: "accumulated", title: "Resultado acumulado", value: totals.total.historico, secondaryMetric: { title: "Ajustado ICC", value: totals.total.actual }, icon: History, iconClassName: "bg-slate-500" },
  ]} />;
};

const HistoricalRow = ({ label, level, values, columns, expanded, expandable, onToggle }: {
  label: string;
  level: 0 | 1 | 2;
  values: HistoricalSeries;
  columns: HistoricalColumn[];
  expanded?: boolean;
  expandable?: boolean;
  onToggle?: () => void;
}) => (
  <tr data-level={level} data-expanded={Boolean(expanded)}>
    <th scope="row" className={annualStyles.entityCell}>
      <div className="flex min-w-0 items-center" style={{ paddingLeft: level * 16 }}>
        {expandable ? <button type="button" className={annualStyles.expandButton} onClick={onToggle} aria-expanded={expanded} aria-label={`${expanded ? "Contraer" : "Expandir"} ${label}`}>
          {expanded ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        </button> : <span className={annualStyles.expandSpacer} />}
        <span className={annualStyles.entityLabel}>{label}</span>
      </div>
    </th>
    <HistoricalValue values={values.saldo_inicial} className={styles.openingCell} />
    {columns.map((column) => <HistoricalValue key={column.key} values={column.kind === "year" ? values.years[String(column.year)] : values.months?.[column.key]} className={column.kind === "year" ? styles.yearCell : undefined} />)}
    <HistoricalValue values={values.total} className={annualStyles.totalCell} />
  </tr>
);

export const HistoricalBudgetTable = ({ rows, years, expandedProjects, expandedRubros, expandedYears, onToggleProject, onToggleRubro, onToggleYear, isLoading, isError, onRetry }: {
  rows: RealProject[];
  years: number[];
  expandedProjects: ReadonlySet<number>;
  expandedRubros: ReadonlySet<string>;
  expandedYears: ReadonlySet<number>;
  onToggleProject: (id: number) => void;
  onToggleRubro: (key: string) => void;
  onToggleYear: (year: number) => void;
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
}) => {
  const totals = useMemo(() => sumHistoricalSeries(rows, years), [rows, years]);
  const columns = years.flatMap<HistoricalColumn>((year) => [
    ...(expandedYears.has(year) ? Array.from({ length: 12 }, (_, index): HistoricalColumn => ({ key: `${year}-${String(index + 1).padStart(2, "0")}`, year, kind: "month", label: monthLabel.format(new Date(year, index, 1)).replace(".", "") })) : []),
    { key: String(year), year, kind: "year", label: String(year) },
  ]);
  const expandedColumns = columns.filter((column) => expandedYears.has(column.year));
  const span = columns.length + 3;
  return (
    <table className={cn(annualStyles.table, styles.table)} style={{ minWidth: 200 + 140 + columns.length * 116 + 160 }} aria-describedby="historical-table-description">
      <caption className="sr-only">Saldo inicial de ERP Histórico, movimientos anuales y acumulado. Primera línea real, segunda ajustado por ICC. Importes en millones de pesos.</caption>
      <colgroup>
        <col className={annualStyles.entityColumn} />
        <col className={styles.openingColumn} />
        {columns.map((column) => <col key={column.key} className={styles.valueColumn} />)}
        <col className={styles.totalColumn} />
      </colgroup>
      <thead>
        <tr className={annualStyles.quarterRow}>
          <th scope="col" rowSpan={2} className={annualStyles.entityHeading}>Proyecto / rubro / cuenta</th>
          <th scope="col" rowSpan={2} className={styles.openingHeading}>Saldo inicial<span>Al iniciar {years[0]}</span></th>
          {years.map((year) => <th key={year} scope={expandedYears.has(year) ? "colgroup" : "col"} colSpan={expandedYears.has(year) ? 13 : 1} rowSpan={expandedYears.has(year) ? 1 : 2}>
            <button type="button" className={styles.yearButton} onClick={() => onToggleYear(year)} aria-expanded={expandedYears.has(year)} aria-label={`${expandedYears.has(year) ? "Resumir" : "Ver meses de"} ${year}`}>
              {expandedYears.has(year) ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}{year}
            </button>
          </th>)}
          <th scope="col" rowSpan={2} className={annualStyles.totalHeading}>Acumulado<span>Saldo inicial + movimientos</span></th>
        </tr>
        <tr className={annualStyles.monthRow}>
          {expandedColumns.map((column) => <th key={column.key} scope="col" className={column.kind === "year" ? styles.yearHeading : undefined}>
            {column.kind === "year" ? `Total ${column.year}` : column.label}
          </th>)}
        </tr>
      </thead>
      <tbody>
        {isLoading ? <tr><td colSpan={span} className="px-4 py-8 text-center text-sm text-muted-foreground">Cargando histórico...</td></tr>
          : isError ? <tr><td colSpan={span} className="px-4 py-8 text-center text-sm text-muted-foreground">No se pudo cargar el histórico.<Button type="button" variant="ghost" size="sm" className="ml-2" onClick={onRetry}>Reintentar</Button></td></tr>
          : rows.length === 0 ? <tr><td colSpan={span} className="px-4 py-8 text-center text-sm text-muted-foreground">Sin movimientos históricos para los filtros seleccionados.</td></tr>
          : rows.map((project) => <Fragment key={project.proyecto_id}>
            <HistoricalRow label={project.proyecto_nombre} level={0} values={project} columns={columns} expanded={expandedProjects.has(project.proyecto_id)} expandable={project.rubros.length > 0} onToggle={() => onToggleProject(project.proyecto_id)} />
            {expandedProjects.has(project.proyecto_id) && project.rubros.map((rubro) => {
              const key = `${project.proyecto_id}-${rubro.rubro_id}`;
              return <Fragment key={key}>
                <HistoricalRow label={rubro.rubro_nombre} level={1} values={rubro} columns={columns} expanded={expandedRubros.has(key)} expandable={rubro.cuentas.length > 0} onToggle={() => onToggleRubro(key)} />
                {expandedRubros.has(key) && rubro.cuentas.map((account) => <HistoricalRow key={account.cuenta_id} label={formatCuentaLabel(account)} level={2} values={account} columns={columns} />)}
              </Fragment>;
            })}
          </Fragment>)}
      </tbody>
      {!isLoading && !isError && rows.length > 0 && <tfoot>
        <tr>
          <th scope="row" className={annualStyles.entityCell}>Total</th>
          <HistoricalValue values={totals.saldo_inicial} className={styles.openingCell} />
          {columns.map((column) => <HistoricalValue key={column.key} values={column.kind === "year" ? totals.years[String(column.year)] : totals.months?.[column.key]} className={column.kind === "year" ? styles.yearCell : undefined} />)}
          <HistoricalValue values={totals.total} className={annualStyles.totalCell} />
        </tr>
      </tfoot>}
    </table>
  );
};

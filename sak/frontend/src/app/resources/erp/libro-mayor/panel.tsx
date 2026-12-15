"use client";

import { Fragment, useCallback, useEffect, useMemo, useState, useTransition, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { downloadCSV, useGetList, useStore } from "ra-core";
import { Link } from "react-router";
import { ChevronDown, ChevronLeft, ChevronRight, Download, FileText, Layers, RefreshCw, Search, X } from "lucide-react";
import { ResourceTitle } from "@/components/resource-title";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuCheckboxItem, DropdownMenuSeparator } from "@/components/ui/dropdown-menu";
import { apiUrl } from "@/lib/dataProvider";
import { cn } from "@/lib/utils";
import { CashMovementDetailDialog, type CashMovementDetailTarget } from "../../cashflow/diario/movement-detail-dialog";
import type { ErpEmpresa } from "../../cashflow/empresas/model";

type Amount = "saldo_inicial" | "debe" | "haber" | "saldo_final";
type ComparisonAmount = "saldo_neto" | "saldo_anterior" | "variacion_neta" | "variacion_porcentual";
type PeriodComparison = { periodo: string; periodo_anterior: string; actual: boolean;
  comparacion_disponible: boolean; hay_mayor_actual: boolean; hay_mayor_anterior: boolean;
  empresas_sin_mayor_actual: number[]; empresas_sin_mayor_anterior: number[] };
type DisplayColumn = { key: Amount | ComparisonAmount; label: string; period?: string; current?: boolean; groupStart?: boolean };
type MayorNode = Record<Amount, number> & {
  id: string; label: string; level: string; codigo?: string | null; cuentas: number[]; children: MayorNode[];
  dimensiones?: CashMovementDetailTarget["dimensions"] | null;
  centro_costo?: string | null;
  cuenta_id?: number | null;
  saldo_neto?: number | null; saldo_anterior?: number | null;
  variacion_neta?: number | null; variacion_porcentual?: number | null;
  periodos?: Record<string, Partial<Record<ComparisonAmount, number | null>>>;
};
type MayorPanel = { periodo: string; total: MayorNode; signo_haber: string; periodo_anterior?: string;
  comparacion_disponible?: boolean; empresas_sin_mayor_actual?: number[]; empresas_sin_mayor_anterior?: number[];
  cuentas_sin_tipo?: number[]; hay_mayor_actual?: boolean; hay_mayor_anterior?: boolean; periodos?: PeriodComparison[] };
const columns: { key: Amount; label: string }[] = [
  { key: "saldo_inicial", label: "Saldo inicial" }, { key: "debe", label: "Debe" },
  { key: "haber", label: "Haber" }, { key: "saldo_final", label: "Saldo final" },
];
const moneyFormatter = new Intl.NumberFormat("es-AR", {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});
const money = (value: number) => moneyFormatter.format(value);
const PANEL_COMPANY_IDS = [1, 2, 5];
const tableColumns = <colgroup><col style={{ width: "36%" }} />{columns.map(({ key }) => <col key={key} style={{ width: "16%" }} />)}</colgroup>;
const movePeriod = (period: string, offset: number) => {
  const [year, month] = period.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1 + offset, 1)).toISOString().slice(0, 7);
};
const normalizeSearch = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase().trim();

const filterNodes = (nodes: MayorNode[], term: string): MayorNode[] => nodes.flatMap((node) => {
  const values = node.level === "centro_costo" ? [node.label, node.centro_costo ?? ""]
    : node.level === "cuenta" ? [node.label, node.codigo ?? ""]
    : node.level === "subcuenta" ? [node.dimensiones?.nro_subcuenta ?? "", node.dimensiones?.centro_costo ?? ""] : [];
  if (values.some((value) => normalizeSearch(value).includes(term))) return [node];
  const children = filterNodes(node.children, term);
  return children.length ? [{ ...node, children }] : [];
});

// Keep keystrokes local so typing does not render the accounting tree.
const MayorSearch = ({ initialValue, onSearch, compact = false }: { initialValue: string; onSearch: (value: string) => void; compact?: boolean }) => {
  const [draft, setDraft] = useState(initialValue);
  const [isPending, startTransition] = useTransition();
  useEffect(() => {
    const timer = window.setTimeout(() => startTransition(() => onSearch(draft)), draft ? 250 : 0);
    return () => window.clearTimeout(timer);
  }, [draft, onSearch]);
  return <div className={cn("relative w-full", compact ? "sm:max-w-[260px]" : "sm:max-w-[390px]")} aria-busy={isPending}>
    <Search className={cn("pointer-events-none absolute text-muted-foreground", compact ? "left-2 top-2 size-3" : "left-2.5 top-2.5 size-3.5")} />
    <Input value={draft} onChange={(event) => setDraft(event.target.value)}
      placeholder={compact ? "Buscar…" : "Descripción, cuenta, subcuenta o centro de costo"} aria-label="Buscar en el Mayor"
      title="Buscar por descripción, cuenta, subcuenta o centro de costo"
      className={cn("text-xs md:text-xs", compact ? "h-7 rounded-md border-border/60 bg-muted/20 pl-7 pr-6 text-[11px] shadow-none md:text-[11px]" : "h-9 pl-8 pr-8")} />
    {draft && <Button variant="ghost" size="icon" className={cn("absolute right-1 top-1", compact ? "size-5" : "size-7")}
      aria-label="Limpiar búsqueda" onClick={() => setDraft("")}><X className="size-3.5" /></Button>}
  </div>;
};

export const ErpLibroMayorPanel = ({ variant = "mayor" }: { variant?: "mayor" | "patrimonial" | "resultados" | "balance" }) => {
  const isStatement = variant !== "mayor";
  const isResultados = variant === "resultados";
  const isBalance = variant === "balance";
  const hasResultados = isResultados || isBalance;
  const title = isBalance ? "ERP Balance" : isResultados ? "Estado Resultado" : isStatement ? "Estado patrimonial" : "Libro Mayor";
  const storeKey = isBalance ? "erp.balancePanel" : isResultados ? "erp.resultadosPanel" : isStatement ? "erp.patrimonialPanel" : "erp.mayorPanel";
  const panelPath = isBalance ? "/erp/balance" : isResultados ? "/erp/estado-resultados" : isStatement ? "/erp/estado-patrimonial" : "/erp/libro-mayor/panel";
  const [period, setPeriod] = useStore(`${storeKey}.period`, "");
  const [resultMode, setResultMode] = useStore<"mensual" | "acumulado">(`${storeKey}.mode`, "mensual");
  const accumulated = hasResultados && resultMode === "acumulado";
  const yearOverYear = isBalance && accumulated;
  const shortComparison = isResultados || yearOverYear;
  const [search, setSearch] = useStore(`${storeKey}.search`, "");
  const searchTerm = normalizeSearch(search);
  const [storedCompanyIds, setCompanyIds] = useStore<number[] | null>(`${storeKey}.companies`, null);
  const companyIds = useMemo(() => {
    if (storedCompanyIds === null) return null;
    const selected = storedCompanyIds.filter((id) => PANEL_COMPANY_IDS.includes(id));
    return storedCompanyIds.length && !selected.length ? null : selected;
  }, [storedCompanyIds]);
  const effectiveCompanyIds = companyIds ?? PANEL_COMPANY_IDS;
  const { data: allCompanies = [], isPending: companiesPending } = useGetList<ErpEmpresa>("erp/empresas", {
    pagination: { page: 1, perPage: 200 }, sort: { field: "empresa_id", order: "ASC" }, filter: {},
  });
  const companies = allCompanies.filter((company) => PANEL_COMPANY_IDS.includes(Number(company.empresa_id)));
  const changeCompanies = (ids: number[] | null) => { setCompanyIds(ids?.sort((a, b) => a - b) ?? null); setDetail(null); };
  const companyLabel = companyIds === null ? "Todas las empresas" : companyIds.length === 1
    ? companies.find((company) => Number(company.empresa_id) === companyIds[0])?.empresa_nombre ?? "1 empresa"
    : `${companyIds.length} empresas`;
  const [expandedIds, setExpandedIds] = useStore<string[] | null>(
    isResultados ? `${storeKey}.expandedSummary` : isStatement ? `${storeKey}.expandedTypes` : `${storeKey}.expanded`, isStatement ? null : []);
  const [detail, setDetail] = useState<CashMovementDetailTarget | null>(null);
  const applySearch = useCallback((value: string) => { setSearch(value); setDetail(null); }, [setSearch]);
  const query = useQuery<MayorPanel>({
    queryKey: [isBalance ? "erp-balance-panel" : isResultados ? "erp-resultados-panel" : isStatement ? "erp-patrimonial-panel" : "erp-mayor-contable-panel", period, effectiveCompanyIds, accumulated],
    enabled: companyIds === null || companyIds.length > 0,
    queryFn: async () => {
      const token = localStorage.getItem("auth_token");
      const params = new URLSearchParams();
      if (period) params.set("periodo", period);
      if (yearOverYear) params.set("interanual", "true");
      for (const company of effectiveCompanyIds) params.append("empresas", String(company));
      const fetchPanel = async (endpoint: string, queryParams: URLSearchParams): Promise<MayorPanel> => {
        const response = await fetch(`${apiUrl}/erp/libro-mayor/${endpoint}?${queryParams}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "No se pudo consultar el Mayor");
        return result;
      };
      if (isBalance) {
        const patrimonial = await fetchPanel("panel-patrimonial", params);
        // Resolver Vigente una sola vez: ambos estados deben usar el mismo mes.
        params.set("periodo", patrimonial.periodo);
        if (accumulated) params.set("acumulado", "true");
        const resultados = await fetchPanel("panel-resultados", params);
        return {
          ...patrimonial,
          total: { ...patrimonial.total, children: [...patrimonial.total.children, ...resultados.total.children] },
          cuentas_sin_tipo: [...new Set([...(patrimonial.cuentas_sin_tipo ?? []), ...(resultados.cuentas_sin_tipo ?? [])])],
          periodos: patrimonial.periodos?.map((item) => {
            const resultPeriod = resultados.periodos?.find((other) => other.periodo === item.periodo);
            return { ...item, comparacion_disponible: item.comparacion_disponible && Boolean(resultPeriod?.comparacion_disponible) };
          }),
          signo_haber: `Importes en millones (M). ${yearOverYear ? "Comparación con el mismo período del año anterior. " : ""}Patrimonial: saldos contables al cierre del mes. Resultado: ${accumulated ? "movimientos acumulados desde enero" : "movimientos del mes"}, con ingresos positivos y egresos negativos.`,
        };
      }
      if (accumulated) params.set("acumulado", "true");
      return fetchPanel(isResultados ? "panel-resultados" : isStatement ? "panel-patrimonial" : "panel-contable", params);
    },
  });
  const selectedPeriod = period || query.data?.periodo || "";
  const resultNode = hasResultados ? query.data?.total.children.find((node) => node.level === "tipo" && node.label === "Resultado") : undefined;
  const isResultNode = (node: MayorNode) => isResultados || Boolean(isBalance && resultNode &&
    (node.id === resultNode.id || node.id.startsWith(`${resultNode.id}/`)));
  const baseNodes = useMemo(() => isResultados
    ? query.data?.total.children.flatMap((node) => node.children) ?? []
    : query.data?.total.children ?? [], [isResultados, query.data]);
  const defaultExpandedIds = useMemo(() => baseNodes.map((node) => node.id), [baseNodes]);
  const expanded = useMemo(() => new Set(expandedIds ?? defaultExpandedIds), [expandedIds, defaultExpandedIds]);
  const resultIndicators = resultNode
    ? [{ node: resultNode, label: "Resultado neto", primary: true, variation: false },
      ...resultNode.children.slice(0, 2).map((node) => ({ node,
        label: isBalance && normalizeSearch(node.label).includes("resultado activ") ? "Operación"
          // El maestro contiene tambien la variante escrita "ESTRUCUTURA".
          : normalizeSearch(node.label).includes("estruc") ? "Estructura" : node.label,
        primary: false, variation: false })),
      ...(!isBalance ? [{ node: resultNode, label: accumulated ? "Variación acumulada" : "Variación mensual", primary: false, variation: true }] : [])] : [];
  const patrimonialIndicators = [...baseNodes].filter((node) => node.label !== "Resultado")
    .sort((a, b) => Number(b.label === "Patrimonio") - Number(a.label === "Patrimonio"))
    .map((node) => ({ node, label: node.label, primary: node.label === "Patrimonio", variation: false }));
  const operationValue = resultIndicators.find((item) => item.label === "Operación")?.node.saldo_neto;
  const indicators = isBalance ? [...resultIndicators, ...patrimonialIndicators.filter((item) => item.node.label !== "Patrimonio")]
    : isResultados ? resultIndicators : isStatement ? patrimonialIndicators : [];
  const visiblePeriods = query.data?.periodos?.slice(-2) ?? [];
  const displayColumns: DisplayColumn[] = isStatement ? visiblePeriods.flatMap((item) => [
    { key: "saldo_neto" as const, label: `${item.periodo} ${isBalance ? accumulated ? "Saldo Acc" : "Saldo" : isResultados ? "Resultado" : "Saldo"} (M)`, period: item.periodo, current: item.actual, groupStart: true },
    ...(item.actual ? [{ key: "variacion_neta" as const, label: `${item.periodo} Var. (M)`, period: item.periodo, current: true }] : []),
    ...(!shortComparison || item.actual ? [{ key: "variacion_porcentual" as const, label: `${item.periodo} %`, period: item.periodo, current: item.actual }] : []),
  ]) : columns;
  const panelTableColumns = isStatement ? <colgroup>
    {(shortComparison ? [46, 16, 16, 13, 9] : [42, 12, 8, 15, 13, 10]).map((width, index) => <col key={index} style={{ width: `${width}%` }} />)}
  </colgroup> : tableColumns;
  const columnValue = (node: MayorNode, column: DisplayColumn) => column.period
    ? node.periodos?.[column.period]?.[column.key as ComparisonAmount] : node[column.key];
  const displayValue = (node: MayorNode, column: DisplayColumn, csv = false) => {
    const { key } = column;
    const value = columnValue(node, column);
    if (value == null) return csv ? "" : "—";
    const scaled = isStatement && key !== "variacion_porcentual" ? value / 1_000_000 : value;
    return csv ? scaled.toFixed(2).replace(".", ",") : `${isResultNode(node) && key !== "saldo_neto" && scaled > 0 ? "+" : ""}${money(scaled)}${(isBalance || isResultNode(node)) && key === "variacion_porcentual" ? " %" : ""}`;
  };
  const visibleNodes = useMemo(() => searchTerm
    ? filterNodes(baseNodes, searchTerm)
    : baseNodes, [baseNodes, searchTerm]);
  // Search only hides rows: parent balances and their detail retain the full accounting scope.
  const isExpanded = (id: string) => Boolean(searchTerm) || expanded.has(id);
  const exportPanel = () => {
    if (!query.data || companyIds?.length === 0) return;
    const rows: string[][] = [["Período", "Empresas", "Nivel", "Clasificación / Cuenta", "Código",
      ...displayColumns.map(({ label }) => label)]];
    const visit = (node: MayorNode, path: string[]) => {
      const labels = [...path, node.label];
      rows.push([query.data!.periodo, companyLabel, node.level, labels.join(" > "), node.codigo ?? "",
        ...displayColumns.map((column) => displayValue(node, column, true))]);
      node.children.forEach((child) => visit(child, labels));
    };
    visibleNodes.forEach((node) => visit(node, []));
    if (isResultados && resultNode) rows.push([query.data.periodo, companyLabel, "total", "Resultado del período", "",
      ...displayColumns.map((column) => displayValue(resultNode, column, true))]);
    if (!isStatement) rows.push([query.data.periodo, companyLabel, "total", "Total general", "",
      ...columns.map(({ key }) => query.data!.total[key].toFixed(2).replace(".", ","))]);
    const csv = rows.map((row) => row.map((value, index) => {
      // Keep descriptions and codes as text when opening the CSV in a spreadsheet.
      const text = index < 5 && /^[\s]*[=+@-]/.test(value) ? `'${value}` : value;
      return `"${text.replaceAll('"', '""')}"`;
    }).join(";")).join("\r\n");
    downloadCSV(`\uFEFF${csv}`, `${isBalance ? "erp_balance" : isResultados ? "estado_resultados" : isStatement ? "estado_patrimonial" : "libro_mayor"}_${accumulated ? "acumulado_" : ""}${query.data.periodo}_${companyIds?.join("-") ?? "todas"}`);
  };
  const selectPeriod = (value: string) => { setPeriod(value); setDetail(null); };
  const toggle = (id: string) => setExpandedIds((current: string[] | null) => {
    const next = new Set(current ?? expanded);
    if (next.has(id)) next.delete(id); else next.add(id);
    return [...next];
  });
  const openDetail = (node: MayorNode, side: "debe" | "haber") => setDetail({
    month: selectedPeriod, title: `${node.label} · ${side === "debe" ? "Debe" : "Haber"}`,
    scope: node.level === "cuenta" ? "ledger" : "total", source: "mayor",
    accountCodes: node.cuentas, companyIds: effectiveCompanyIds, side, expectedAmount: node[side],
    dimensions: node.dimensiones ?? undefined,
  });
  const openPatrimonialDetail = (node: MayorNode, column: DisplayColumn) => setDetail({
    month: column.period!, title: `${node.label} · ${column.key === "saldo_neto" ? isResultNode(node) ? accumulated ? "Resultado acumulado anual" : "Resultado mensual" : "Saldo" : "Variación"}`,
    scope: "ledger", source: isResultNode(node) ? "resultados" : "mayor", side: "neto",
    comparePrevious: isResultNode(node) && column.key === "variacion_neta",
    accumulated: isResultNode(node) && accumulated,
    yearOverYear: yearOverYear && Boolean(column.current) && column.key === "variacion_neta",
    balanceMode: !isResultNode(node) && column.key === "saldo_neto" ? "saldo" : "movimientos",
    accountCodes: node.cuentas, companyIds: effectiveCompanyIds,
    ...(Object.prototype.hasOwnProperty.call(node, "centro_costo") ? { costCenter: node.centro_costo } : {}),
    dimensions: node.dimensiones ?? undefined, expectedAmount: columnValue(node, column) ?? undefined,
  });
  const amountCells = (node: MayorNode) => displayColumns.map((column) => {
    const { key } = column;
    return <td key={`${column.period ?? ""}:${key}`}
    className={cn("whitespace-nowrap border-b border-border/50 px-2.5 py-2 text-right tabular-nums",
      (node.level === "cuenta" || node.level === "subcuenta") && "py-1.5",
      isStatement && "px-1.5",
      column.groupStart && "border-l border-border/70",
      isStatement && !column.current && "text-[10px] font-normal text-muted-foreground",
      column.current && "bg-stone-100/80 text-[11px] font-semibold dark:bg-stone-800/50",
      isStatement && column.current && "bg-teal-950/5 dark:bg-teal-100/5",
      isResultNode(node) && key !== "saldo_neto" && (columnValue(node, column) ?? 0) > 0 && "text-emerald-700 dark:text-emerald-400",
      (key === "saldo_final" || (!isStatement && key === "saldo_neto")) && "font-semibold",
      (columnValue(node, column) ?? 0) < 0 && (isStatement && !column.current
        ? "text-rose-600/70 dark:text-rose-400/70" : "text-rose-700 dark:text-rose-400"),
      isBalance && "px-3 py-2.5 text-xs leading-5",
      isBalance && !column.current && "text-slate-600 dark:text-slate-400",
      isBalance && column.current && "bg-transparent font-medium",
      isBalance && column.current && key === "saldo_neto" && "bg-teal-950/[0.04] text-sm font-semibold dark:bg-teal-100/[0.04]",
      isBalance && column.current && key === "saldo_neto" && node.level === "tipo" && "text-[15px] font-bold",
      isBalance && (columnValue(node, column) == null || columnValue(node, column) === 0) && "text-muted-foreground font-normal")}>
    {key === "debe" || key === "haber"
      ? <button type="button" className="rounded decoration-current/35 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2"
          disabled={!node.cuentas.length} title={`Ver asientos del ${key}`} onClick={() => openDetail(node, key)}>{money(node[key])}</button>
      : isStatement && key !== "variacion_porcentual" && columnValue(node, column) != null && node.cuentas.length
        ? <button type="button" className="rounded decoration-current/35 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2"
            title={isResultNode(node) ? key === "saldo_neto" ? accumulated ? "Ver imputaciones desde enero" : "Ver imputaciones del resultado mensual" : "Ver imputaciones de los períodos comparados"
              : key === "saldo_neto" ? "Ver saldo anterior e imputaciones del mes" : "Ver imputaciones del mes"}
            onClick={() => openPatrimonialDetail(node, column)}>{displayValue(node, column)}</button>
        : displayValue(node, column)}
  </td>;
  });
  const renderNode = (node: MayorNode, depth = 0): ReactNode => <Fragment key={node.id}>
    <tr className={cn("group transition-colors",
      node.level === "tipo" ? "bg-stone-200/70 font-semibold text-foreground dark:bg-stone-800"
        : node.level === "rubro" ? "bg-stone-100 font-semibold dark:bg-muted"
        : node.level === "subrubro" || node.level === "centro_costo" ? "bg-muted/35 font-medium"
        : node.level === "analisis" ? "bg-muted/15 font-medium" : "bg-background hover:bg-primary/5",
      isBalance && "hover:bg-teal-950/[0.04] dark:hover:bg-teal-100/[0.04]",
      isBalance && node.level === "tipo" && "bg-slate-100/80 dark:bg-slate-900/70",
      isBalance && node.level === "rubro" && "bg-slate-50 dark:bg-muted/50")}>
      <td className={cn("border-b border-border/50 py-2 pr-2", (node.level === "cuenta" || node.level === "subcuenta") && "py-1.5", isBalance && "py-2.5 text-xs")}
        style={{ paddingLeft: 12 + depth * 16 }}>
        {node.level === "cuenta" ? <div className="flex min-w-0 items-center gap-2">
          <button type="button" className="flex size-5 shrink-0 items-center justify-center rounded border bg-background/70"
            aria-label={`Abrir subcuentas de ${node.label}`} aria-expanded={isExpanded(node.id)}
            onClick={() => toggle(node.id)} disabled={Boolean(searchTerm)}>
            {isExpanded(node.id) ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          </button>
          {node.cuenta_id != null ? <Link to={`/erp/cuentas/${node.cuenta_id}`}
            state={{ returnTo: panelPath }} className="min-w-0 truncate underline-offset-2 hover:underline"
            title={`Editar ${node.label}`}>{node.label}</Link> : <span className="min-w-0 truncate" title={node.label}>{node.label}</span>}
          {node.codigo && <span className="shrink-0 text-[10px] text-muted-foreground">{node.codigo}</span>}
        </div> : node.children.length ? <button type="button" className="flex w-full items-center gap-2 text-left"
          aria-expanded={isExpanded(node.id)} onClick={() => toggle(node.id)} disabled={Boolean(searchTerm)}>
          <span className="flex size-5 shrink-0 items-center justify-center rounded border bg-background/70">
            {isExpanded(node.id) ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          </span>
          <span className={cn("min-w-0 truncate", node.level === "tipo" && "text-[11px] uppercase tracking-wider", isBalance && node.level === "tipo" && "text-xs tracking-wide")} title={node.label}>{node.label}</span>
          {node.codigo && <span className="shrink-0 text-[10px] font-normal text-muted-foreground">{node.codigo}</span>}
        </button> : <div className="flex min-w-0 items-center gap-2 border-l-2 border-border pl-3" title={`${node.label}${node.codigo ? ` · ${node.codigo}` : ""}`}>
          <span className="min-w-0 flex-1 truncate">{node.label}</span>
          {node.codigo && <span className="shrink-0 text-[10px] text-muted-foreground">{node.codigo}</span>}
        </div>}
      </td>
      {amountCells(node)}
    </tr>
    {isExpanded(node.id) && (node.level === "subrubro"
      ? <tr><td colSpan={1 + displayColumns.length} className="p-0">
          <div className="max-h-[min(224px,28dvh)] overflow-y-auto overscroll-contain border-b [scrollbar-width:thin]"
            role="region" aria-label={`Cuentas de ${node.label}`} tabIndex={0}>
            <table className="w-full table-fixed border-collapse text-[11px]">{panelTableColumns}
              <tbody>{node.children.map((child) => renderNode(child, depth + 1))}</tbody>
            </table>
          </div>
        </td></tr>
      : node.children.map((child) => renderNode(child, depth + 1)))}
  </Fragment>;
  const expandAll = () => {
    const ids = new Set<string>();
    const visit = (node: MayorNode) => { if (node.children.length) { ids.add(node.id); node.children.forEach(visit); } };
    baseNodes.forEach(visit);
    setExpandedIds([...ids]);
  };
  const periodControls = <>
        <DropdownMenu><DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" className={cn("h-9 max-w-[210px] gap-2 text-xs", isStatement && "h-8 max-w-[180px] text-[11px]")} disabled={companiesPending}>
            <span className="truncate">{companyLabel}</span><ChevronDown className="size-3.5 shrink-0" />
          </Button>
        </DropdownMenuTrigger><DropdownMenuContent align="end" className="max-h-72 w-64 overflow-y-auto" aria-label="Empresas del Mayor">
          <DropdownMenuCheckboxItem checked={companyIds === null} onSelect={(event) => event.preventDefault()}
            onCheckedChange={(checked) => changeCompanies(checked ? null : [])}>Todas las empresas</DropdownMenuCheckboxItem>
          <DropdownMenuSeparator />
          {companies.map((company) => {
            const id = Number(company.empresa_id);
            return <DropdownMenuCheckboxItem key={id} checked={companyIds === null || companyIds.includes(id)}
              onSelect={(event) => event.preventDefault()} onCheckedChange={(checked) => {
                const current = companyIds ?? companies.map((item) => Number(item.empresa_id));
                const next = checked ? [...new Set([...current, id])] : current.filter((value) => value !== id);
                changeCompanies(next.length === companies.length ? null : next);
              }}>{company.empresa_id} · {company.empresa_nombre}</DropdownMenuCheckboxItem>;
          })}
        </DropdownMenuContent></DropdownMenu>
        <div className={cn("flex h-9 items-center gap-0.5 rounded-md border bg-background px-1 shadow-sm", isStatement && "h-8")}>
          <Button size="icon" variant="ghost" className="size-7" aria-label="Mes anterior" disabled={!selectedPeriod}
            onClick={() => selectPeriod(movePeriod(selectedPeriod, -1))}><ChevronLeft className="size-4" /></Button>
          <label className="px-1">
            <Input type="month" value={selectedPeriod} className="h-7 w-[155px] border-0 bg-transparent px-0 text-xs shadow-none focus-visible:ring-0 md:text-xs"
              aria-label="Período del Mayor" onChange={(event) => { if (event.target.value) selectPeriod(event.target.value); }} />
          </label>
          <Button size="icon" variant="ghost" className="size-7" aria-label="Mes siguiente" disabled={!selectedPeriod}
            onClick={() => selectPeriod(movePeriod(selectedPeriod, 1))}><ChevronRight className="size-4" /></Button>
        </div>
        <Button size="sm" variant="ghost" className="h-8 px-2 text-xs" onClick={() => selectPeriod("")} disabled={!period}>Vigente</Button>
  </>;
  return <div className={cn("flex h-[calc(100dvh-88px)] min-h-0 w-full flex-col gap-3 p-3 sm:px-5 sm:py-4",
    isStatement && "gap-3 rounded-xl border bg-background shadow-sm",
    "mr-auto max-w-[1220px]")}>
    <header className="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-3">
      <div className="space-y-1"><ResourceTitle icon={FileText} text={title} className="gap-2 text-lg" iconWrapperClassName="size-9 rounded-xl" iconClassName="size-5" />
        {!isStatement && <p className="text-[11px] text-muted-foreground">{companyLabel} · {isStatement ? "Importes históricos en millones (M)" : "Importes históricos"}</p>}</div>
      <div className="flex flex-wrap items-center gap-2">
        {periodControls}
        <Button size="icon" variant="outline" className="size-8" aria-label="Actualizar Mayor" title="Actualizar Mayor" onClick={() => void query.refetch()} disabled={query.isFetching}>
          <RefreshCw className={`size-3.5 ${query.isFetching ? "animate-spin" : ""}`} />
        </Button>
        <Button size="sm" variant="outline" className={cn("h-9 gap-1.5 text-xs", isStatement && "h-8 px-2 text-[11px]")} onClick={exportPanel}
          disabled={!visibleNodes.length || query.isFetching || query.isError || companyIds?.length === 0}
          title="Exportar las filas filtradas con los saldos completos del período">
          <Download className="size-3.5" /> Exportar
        </Button>
      </div>
    </header>
    {isStatement && visiblePeriods.some((item) => !item.comparacion_disponible) && <Alert>
      <AlertTitle>Referencias históricas incompletas</AlertTitle><AlertDescription>
        {visiblePeriods.filter((item) => !item.comparacion_disponible).map((item) => <span className="block" key={item.periodo}>
          {item.periodo}: {isBalance ? `referencias incompletas en el estado patrimonial o en el resultado${accumulated ? " acumulado anual" : " mensual"}` : accumulated ? "faltan Mayores de una o más empresas en el tramo anual comparado" : !item.hay_mayor_actual ? "sin Mayor del mes" : !item.hay_mayor_anterior
            ? `sin Mayor de ${item.periodo_anterior} para calcular la variación` : "faltan empresas en los libros comparados"}.
        </span>)}
        Los valores sin información suficiente se muestran como —.
      </AlertDescription></Alert>}
    {isStatement && Boolean(query.data?.cuentas_sin_tipo?.length) && <p className="text-xs text-amber-700 dark:text-amber-400">
      {query.data!.cuentas_sin_tipo!.length} cuenta(s) sin tipo definido; sus importes no están incluidos en estos grupos.
    </p>}
    <div className={cn("flex shrink-0 flex-wrap items-center gap-3", isStatement && "justify-between")}>
      {isStatement && indicators.length > 0 && !query.isError && companyIds?.length !== 0 && <div className={cn("grid w-full gap-2", isBalance ? "grid-cols-2 xl:grid-cols-[1.3fr_1fr_1fr_1fr_1fr]" : "grid-cols-1 sm:grid-cols-2", !isBalance && (isResultados ? "lg:grid-cols-4" : "lg:grid-cols-3"))}>
        {indicators.map((item) => {
          const variation = item.variation;
          const value = variation ? item.node.variacion_neta : item.node.saldo_neto;
          const delta = item.node.variacion_neta;
          const percent = item.node.variacion_porcentual;
          const isLiability = isBalance && item.label === "Pasivo";
          const magnitudeDelta = isLiability && value != null && delta != null ? Math.abs(value) - Math.abs(value - delta) : null;
          const favorable = isLiability ? magnitudeDelta != null && magnitudeDelta <= 0 : delta != null && delta >= 0;
          const rising = isLiability ? magnitudeDelta != null && magnitudeDelta >= 0 : delta != null && delta >= 0;
          const structureRatio = isBalance && item.label === "Estructura" && value != null && operationValue != null && operationValue > 0
            ? Math.abs(value) / operationValue * 100 : null;
          return <Card key={item.label} className={cn("gap-0 rounded-lg py-0 shadow-none",
            isBalance && "rounded-xl",
            isBalance && item.primary && "col-span-2 xl:col-span-1",
            isBalance && (item.label === "Activo" || isLiability) && "bg-muted/30",
            item.primary && "border-teal-950 bg-teal-950 text-white")}>
            <CardContent className={cn("space-y-1 px-3 py-2.5", isBalance && "flex h-full flex-col items-start gap-1.5 space-y-0 px-3 py-3")}>
              <div className={cn("truncate text-[11px] font-medium leading-4", isBalance && !item.primary && "text-muted-foreground")} title={item.label}>{item.label}</div>
              <button type="button" disabled={value == null || !item.node.cuentas.length}
                className={cn("whitespace-nowrap text-xl font-semibold leading-6 tracking-tight tabular-nums underline-offset-4 hover:underline", isBalance && "text-lg leading-6", isBalance && item.primary && "text-2xl leading-7")}
                onClick={() => openPatrimonialDetail(item.node, { key: variation ? "variacion_neta" : "saldo_neto", label: item.label, period: selectedPeriod, current: true })}>
                {value == null ? "—" : `${variation && value > 0 ? "+" : value < 0 ? "−" : ""}$ ${money(Math.abs(value) / 1_000_000)} M`}
              </button>
              <div className={cn("text-[10px] leading-4", isBalance && "mt-auto", variation ? "text-muted-foreground" : delta == null ? "text-muted-foreground"
                : favorable ? item.primary ? "text-green-300" : "text-emerald-700 dark:text-emerald-400" : item.primary ? "text-rose-300" : "text-rose-700 dark:text-rose-400")}>
                {variation ? `Respecto de ${query.data?.periodo_anterior}`
                  : `${isLiability ? "Pasivo " : ""}${delta == null ? "" : rising ? "↑ " : "↓ "}${percent == null ? "—" : money(Math.abs(percent)) + " %"} vs. ${query.data?.periodo_anterior}`}
              </div>
              {isBalance && item.label === "Estructura" && <div className="text-[10px] leading-4 text-muted-foreground"
                title="Importe absoluto de Estructura dividido por el resultado de Operación. Requiere una Operación positiva.">
                {structureRatio == null ? "— %" : `${money(structureRatio)} %`} de Operación
              </div>}
            </CardContent>
          </Card>;
        })}
      </div>}
      {!isStatement && <MayorSearch initialValue={search} onSearch={applySearch} />}
      {!isStatement && searchTerm && <span className="text-[10px] text-muted-foreground">Filtra filas; saldos y totales completos del período.</span>}
    </div>
    <div className={cn("flex shrink-0 items-center justify-between gap-2 text-[10px] text-muted-foreground", isStatement && !isBalance ? "flex-nowrap" : "flex-wrap")}>
      {isStatement ? <div className="flex min-w-0 max-w-[410px] flex-1 items-center gap-2">
          <MayorSearch initialValue={search} onSearch={applySearch} compact />
          <Button size="sm" variant="outline" className="h-8 shrink-0 gap-1.5 px-2.5 text-[11px]" disabled={Boolean(searchTerm)}
            onClick={() => setExpandedIds(defaultExpandedIds)}><Layers className="size-3.5" />Contraer todo</Button>
        </div>
        : <span>Tipo <ChevronRight className="mx-1 inline size-3" /> Rubro <ChevronRight className="mx-1 inline size-3" /> Subrubro
          <ChevronRight className="mx-1 inline size-3" /> Cuenta <ChevronRight className="mx-1 inline size-3" /> Subcuenta (tipo · número · centro de costo)</span>}
      {hasResultados ? <div className="ml-auto flex shrink-0 items-center gap-0.5 rounded-md border p-0.5" role="group" aria-label="Modo del resultado">
          {isBalance && <span className="px-1.5 text-[10px]">Resultado</span>}
          {(["mensual", "acumulado"] as const).map((mode) => <Button key={mode} size="sm" variant="ghost"
            aria-pressed={resultMode === mode} className={cn("h-7 px-3 text-xs", resultMode === mode && "bg-teal-950 text-white hover:bg-teal-900 hover:text-white")}
            onClick={() => { setResultMode(mode); setDetail(null); }}>{mode === "mensual" ? "Mensual" : "Acumulado"}</Button>)}
        </div>
        : !isStatement && <div className="flex gap-1"><Button size="sm" variant="ghost" className="h-6 px-2 text-[10px]" onClick={expandAll} disabled={Boolean(searchTerm)}>Expandir todo</Button>
        <Button size="sm" variant="ghost" className="h-6 px-2 text-[10px]" onClick={() => setExpandedIds([])} disabled={Boolean(searchTerm)}>Contraer todo</Button></div>}
    </div>
    {companyIds?.length === 0 ? <p className="rounded-md border p-6 text-sm text-muted-foreground">Seleccioná al menos una empresa.</p>
      : query.error ? <Alert variant="destructive"><AlertTitle>No se pudo consultar el Mayor</AlertTitle><AlertDescription>{query.error.message}</AlertDescription></Alert>
      : query.isPending ? <p role="status" className="p-6 text-sm text-muted-foreground">Cargando Mayor…</p>
      : !query.data?.total.children.length ? <p className="rounded-md border p-6 text-sm text-muted-foreground">No hay registros del Mayor para este período.</p>
      : !visibleNodes.length ? <p className="rounded-md border p-6 text-sm text-muted-foreground">{searchTerm
        ? "No hay coincidencias para la búsqueda." : "No hay cuentas para mostrar en este período."}</p>
      : <div className="min-h-0 flex-1 overflow-auto rounded-xl border bg-background shadow-sm [scrollbar-width:thin]">
        <table className={cn("w-full table-fixed border-collapse text-[11px]", isStatement ? "min-w-[800px]" : "min-w-[1000px]")}>
          {panelTableColumns}
          <thead className="sticky top-0 z-20 bg-slate-50 text-[10px] font-semibold text-slate-600 shadow-[0_1px_0_var(--border)] dark:bg-muted dark:text-muted-foreground">
            {shortComparison ? <>
              <tr>
                <th rowSpan={2} scope="col" className="px-3 py-2 text-left align-middle">Clasificación / Cuenta</th>
                {visiblePeriods.map((item) => <th key={item.periodo} colSpan={item.actual ? 3 : 1} scope="colgroup"
                  className={cn("border-l border-b border-border/60 px-2 py-1.5 text-center text-xs",
                    item.actual ? "bg-teal-950/10 font-bold text-foreground dark:bg-teal-100/10" : "font-medium text-muted-foreground")}>
                  {item.periodo}{!isBalance && accumulated && <span className="ml-1.5 text-[9px] font-normal">Acum. anual</span>}
                </th>)}
              </tr>
              <tr>{displayColumns.map((column) => <th key={`${column.period}:${column.key}`} scope="col"
                className={cn("px-1.5 py-1 text-right text-[10px] font-medium", isBalance && "px-3 py-1.5 text-[11px]",
                  column.groupStart && "border-l border-border/60",
                  column.current && "bg-teal-950/5 text-foreground dark:bg-teal-100/5")}>
                {column.key === "saldo_neto" ? isBalance ? accumulated ? "Saldo Acc" : "Saldo" : "Resultado" : column.key === "variacion_neta" ? "Var." : "%"}
              </th>)}</tr>
            </> : isStatement ? <>
              <tr>
                <th rowSpan={2} scope="col" className="px-3 py-2 text-left align-middle">Clasificación / Cuenta</th>
                {visiblePeriods.map((item) => <th key={item.periodo} colSpan={item.actual ? 3 : 2} scope="colgroup"
                  className={cn("border-b border-l border-border/70 px-1.5 py-1.5 text-center",
                    item.actual ? "bg-teal-950/10 text-xs font-bold text-foreground dark:bg-teal-100/10"
                      : "text-[10px] font-medium text-muted-foreground")}>{item.periodo}</th>)}
              </tr>
              <tr>
                {displayColumns.map((column) => <th key={`${column.period}:${column.key}`} scope="col"
                  title={column.key !== "saldo_neto" ? "Variación respecto del mes anterior; base cero: —" : isResultados ? "Resultado mensual en millones" : "Saldo neto en millones"}
                  className={cn("px-1.5 py-1 text-right", column.groupStart && "border-l border-border/70",
                    column.current ? "bg-teal-950/5 text-[10px] font-semibold text-foreground dark:bg-teal-100/5"
                      : "text-[9px] font-normal text-muted-foreground", isBalance && "px-3 py-1.5 text-[11px]")}>
                  {column.key === "saldo_neto" ? isBalance ? accumulated ? "Saldo Acc" : "Saldo" : isResultados ? "Resultado" : "Saldo" : column.key === "variacion_neta" ? "Var." : "%"}
                </th>)}
              </tr>
            </> : <tr><th className="px-3 py-3 text-left">Clasificación / Cuenta</th>
            {displayColumns.map(({ key, label }) => <th key={key} className="px-2.5 py-3 text-right"
              title={key === "variacion_porcentual" ? "(Saldo actual − saldo anterior) / |saldo anterior| × 100. Base cero: —." : undefined}>{label}</th>)}
          </tr>}</thead>
          <tbody>{visibleNodes.map((node) => renderNode(node))}</tbody>
          {isResultados && resultNode && <tfoot className={cn("sticky bottom-0 z-20 bg-teal-950 font-bold text-white [&_td]:border-0 [&_td]:bg-transparent [&_td]:py-3 [&_td]:text-sm [&_td]:font-bold [&_td]:text-white", (resultNode.variacion_neta ?? 0) >= 0 ? "[&_td:nth-child(n+4)]:text-green-300" : "[&_td:nth-child(n+4)]:text-rose-300")}>
            <tr><td className="px-3">Resultado neto</td>{amountCells(resultNode)}</tr>
          </tfoot>}
          {!isStatement && <tfoot className="sticky bottom-0 z-20 bg-slate-100 font-semibold shadow-[0_-1px_0_var(--border)] dark:bg-muted"><tr><td className="px-3 py-3">Total general</td>{amountCells(query.data.total)}</tr></tfoot>}
        </table>
      </div>}
    {query.data && <p className="shrink-0 text-[10px] text-muted-foreground">{query.data.signo_haber}</p>}
    <CashMovementDetailDialog target={detail} onClose={() => setDetail(null)} />
  </div>;
};

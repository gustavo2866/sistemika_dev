"use client";

import { useQuery } from "@tanstack/react-query";
import { useGetList, useStore } from "ra-core";
import { apiUrl } from "@/lib/dataProvider";
import type { ErpEmpresa } from "../../cashflow/empresas/model";
import { ERP_COMPANY_IDS, type AccountingPanel, type CashPanel } from "./model";
import type { HealthPanel } from "./health-model";

export async function fetchPanel<T>(path: string, signal: AbortSignal): Promise<T> {
  const token = localStorage.getItem("auth_token");
  const response = await fetch(`${apiUrl}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    signal: AbortSignal.any([signal, AbortSignal.timeout(45_000)]),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "No se pudo consultar el ERP");
  return result;
}

export function useErpDashboard(showHealth = false) {
  const [period, setPeriod] = useStore<string>("erp.dashboard.period", "");
  const [company, setCompany] = useStore<string>("erp.dashboard.company", "all");
  const effectiveCompany = ERP_COMPANY_IDS.includes(Number(company)) ? company : "all";
  const companyIds = effectiveCompany === "all" ? ERP_COMPANY_IDS : [Number(effectiveCompany)];
  const companiesQuery = useGetList<ErpEmpresa>("erp/empresas", {
    pagination: { page: 1, perPage: 200 }, sort: { field: "empresa_id", order: "ASC" }, filter: {},
  });
  const companies = (companiesQuery.data ?? []).filter((row) => ERP_COMPANY_IDS.includes(Number(row.empresa_id)));
  const accounting = useQuery({
    queryKey: ["erp-dashboard-accounting", period, effectiveCompany],
    staleTime: 60_000,
    queryFn: async ({ signal }) => {
      const params = new URLSearchParams();
      if (period) params.set("periodo", period);
      companyIds.forEach((id) => params.append("empresas", String(id)));
      const patrimonial = await fetchPanel<AccountingPanel>(`/erp/libro-mayor/panel-patrimonial?${params}`, signal);
      // Vigente se resuelve una sola vez para que los dos estados coincidan.
      params.set("periodo", patrimonial.periodo);
      const results = await fetchPanel<AccountingPanel>(`/erp/libro-mayor/panel-resultados?${params}`, signal);
      return { patrimonial, results };
    },
  });
  const selectedPeriod = accounting.data?.patrimonial.periodo ?? period;
  const cash = useQuery({
    queryKey: ["erp-dashboard-cash", selectedPeriod],
    enabled: Boolean(selectedPeriod) && Boolean(accounting.data),
    staleTime: 60_000,
    queryFn: ({ signal }) => fetchPanel<CashPanel>(`/erp/cash/panel?periodo=${encodeURIComponent(selectedPeriod)}`, signal),
  });
  const health = useQuery({
    queryKey: ["erp-dashboard-health", selectedPeriod, effectiveCompany],
    enabled: showHealth && Boolean(selectedPeriod) && Boolean(accounting.data),
    staleTime: 0,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ periodo: selectedPeriod });
      companyIds.forEach((id) => params.append("empresas", String(id)));
      return fetchPanel<HealthPanel>(`/erp/libro-mayor/salud-negocio?${params}`, signal);
    },
  });
  return {
    period, setPeriod, company: effectiveCompany, setCompany, companies, companiesQuery,
    companyIds, selectedPeriod, accounting, cash, health,
    companyLabel: effectiveCompany === "all" ? "Todas las empresas" : companies.find((row) => String(row.empresa_id) === effectiveCompany)?.empresa_nombre ?? `Empresa ${effectiveCompany}`,
  };
}

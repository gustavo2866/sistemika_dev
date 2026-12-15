import type { CashMovementDetailTarget } from "./movement-detail-dialog";

export const movementDetailUrl = (target: CashMovementDetailTarget): string => {
  const params = new URLSearchParams({ periodo: target.month });
  if (target.groupKey) params.set("group_key", target.groupKey);
  if ((target.scope === "account" || target.scope === "ledger")
    && Object.prototype.hasOwnProperty.call(target, "cuentaCashId")) {
    params.set("cuenta_cash_id", target.cuentaCashId == null ? "null" : String(target.cuentaCashId));
  }
  if (target.cuentaCodigo != null) params.set("cuenta_codigo", String(target.cuentaCodigo));
  if (target.importeMode) params.set("importe_mode", target.importeMode);
  if (target.source === "mayor" || target.source === "resultados") {
    if (target.yearOverYear) params.set("interanual", "true");
    if (target.dimensions) params.set("dimensiones", JSON.stringify(target.dimensions));
    params.set("columna", target.side ?? "debe");
    if (target.source === "resultados") {
      if (Object.prototype.hasOwnProperty.call(target, "costCenter")) params.set("centro_costo", target.costCenter ?? "");
      params.set("modo", target.comparePrevious ? "variacion" : "mes");
      if (target.accumulated) params.set("acumulado", "true");
    } else if (target.balanceMode) params.set("modo", target.balanceMode);
    for (const account of target.accountCodes ?? []) params.append("cuentas", String(account));
    for (const company of target.companyIds ?? []) params.append("empresas", String(company));
  }
  const endpoint = target.source === "resultados" ? "/erp/libro-mayor/panel-resultados/detail"
    : target.source === "mayor" ? "/erp/libro-mayor/panel-contable/detail" : "/erp/cash/panel/detail";
  return `${endpoint}?${params}`;
};

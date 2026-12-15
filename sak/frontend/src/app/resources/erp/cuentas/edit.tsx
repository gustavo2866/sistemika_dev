"use client";

import { useEditContext } from "ra-core";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useLocation } from "react-router";
import { ArrowLeft } from "lucide-react";

import { Edit, type EditProps as BaseEditProps } from "@/components/edit";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErpCuentaForm } from "./form";
import { normalizeErpCuentaPayload, type ErpCuenta } from "./model";

type ErpCuentaEditProps = {
  embedded?: boolean;
  id?: BaseEditProps["id"];
  redirect?: BaseEditProps["redirect"];
};

const ErpCuentaEditTitle = () => {
  const { record } = useEditContext<ErpCuenta>();
  if (!record) return "Editar cuenta ERP";

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span>Editar cuenta ERP</span>
      <Badge variant="outline" className="text-[11px]">
        {record.cod_cuenta}
      </Badge>
      <Badge variant="secondary" className="text-[11px]">
        {record.activo ? "Activa" : "Inactiva"}
      </Badge>
    </div>
  );
};

export const ErpCuentaEdit = ({
  embedded = false,
  id,
  redirect,
}: ErpCuentaEditProps) => {
  const queryClient = useQueryClient();
  const location = useLocation();
  const returnTo = ["/erp/libro-mayor/panel", "/erp/estado-patrimonial", "/erp/estado-resultados", "/erp/balance"].includes(location.state?.returnTo)
    ? location.state.returnTo as string : null;
  return (
  <>
  {returnTo && <Button asChild variant="ghost" size="sm" className="mb-2 gap-2">
    <Link to={returnTo}><ArrowLeft className="size-4" /> {returnTo === "/erp/balance" ? "Volver a ERP Balance" : returnTo === "/erp/estado-resultados" ? "Volver al estado de resultados"
      : returnTo === "/erp/estado-patrimonial" ? "Volver al estado patrimonial" : "Volver al Mayor"}</Link>
  </Button>}
  <Edit
    id={id}
    redirect={redirect ?? returnTo ?? (embedded ? false : "list")}
    title={<ErpCuentaEditTitle />}
    className="max-w-2xl w-full"
    mutationMode="pessimistic"
    mutationOptions={{ onSettled: (_data, error) => {
      if (!error) {
        void queryClient.invalidateQueries({ queryKey: ["erp/cuentas", "getList"] });
        void queryClient.invalidateQueries({ queryKey: ["erp-mayor-contable-panel"] });
        void queryClient.invalidateQueries({ queryKey: ["erp-patrimonial-panel"] });
        void queryClient.invalidateQueries({ queryKey: ["erp-resultados-panel"] });
        void queryClient.invalidateQueries({ queryKey: ["erp-balance-panel"] });
      }
    } }}
    transform={normalizeErpCuentaPayload}
    actions={false}
    showBreadcrumb={!embedded}
    showHeader={!embedded}
  >
    <ErpCuentaForm />
  </Edit>
  </>
  );
};

"use client";

import type { SetupItem } from "@/components/forms/form_order";
import { ErpEmpresaCreate, ErpEmpresaEdit, ErpEmpresaList } from "../../cashflow/empresas";
import { ErpRubroCreate, ErpRubroEdit, ErpRubroList } from "../rubros";
import { ErpCuentaCreate, ErpCuentaEdit, ErpCuentaList } from "../cuentas";
import { ErpRubroContableCreate, ErpRubroContableEdit, ErpRubroContableList } from "../rubros-contables";
import { ErpSubrubroContableCreate, ErpSubrubroContableEdit, ErpSubrubroContableList } from "../subrubros-contables";
import { ErpAnalisisContableCreate, ErpAnalisisContableEdit, ErpAnalisisContableList } from "../analisis-contables";


export const ERP_SETUP_ITEMS: SetupItem[] = [
  {
    key: "empresas",
    label: "Empresas ERP",
    description: "Administrar el catálogo de empresas del ERP.",
    resource: "erp/empresas",
    listComponent: ErpEmpresaList,
    createComponent: ErpEmpresaCreate,
    editComponent: ErpEmpresaEdit,
  },
  {
    key: "rubros",
    label: "Macro Rubro",
    description: "Administrar los rubros utilizados para clasificar cuentas ERP.",
    resource: "erp/rubros",
    listComponent: ErpRubroList,
    createComponent: ErpRubroCreate,
    editComponent: ErpRubroEdit,
  },
  {
    key: "cuentas",
    label: "Cuentas",
    description: "Administrar el plan de cuentas ERP.",
    resource: "erp/cuentas",
    listComponent: ErpCuentaList,
    createComponent: ErpCuentaCreate,
    editComponent: ErpCuentaEdit,
  },
  {
    key: "rubros-contables", label: "Rubros contables", resource: "erp/rubros-contables",
    listComponent: ErpRubroContableList, createComponent: ErpRubroContableCreate, editComponent: ErpRubroContableEdit,
  },
  {
    key: "subrubros-contables", label: "Subrubros contables", resource: "erp/subrubros-contables",
    listComponent: ErpSubrubroContableList, createComponent: ErpSubrubroContableCreate, editComponent: ErpSubrubroContableEdit,
  },
  {
    key: "analisis-contables", label: "Análisis", resource: "erp/analisis-contables",
    listComponent: ErpAnalisisContableList, createComponent: ErpAnalisisContableCreate, editComponent: ErpAnalisisContableEdit,
  },
];

export const getErpSetupItem = (key?: string | null) =>
  ERP_SETUP_ITEMS.find((item) => item.key === key);

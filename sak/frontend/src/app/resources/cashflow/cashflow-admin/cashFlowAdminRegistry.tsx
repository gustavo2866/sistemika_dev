"use client";

import type { SetupItem } from "@/components/forms/form_order";
import { ErpCashDiarioEdit, ErpCashDiarioList } from "../diario";
import { ErpCashProyectadoCreate, ErpCashProyectadoEdit, ErpCashProyectadoList } from "../proyectado";
import { ErpCashPendientesInputCreate, ErpCashPendientesInputEdit, ErpCashPendientesInputList } from "../pendientes-input";

export const CASHFLOW_ADMIN_ITEMS: SetupItem[] = [
  {
    key: "diario",
    label: "Diario Cash",
    resource: "erp/cash/diario",
    listComponent: ErpCashDiarioList,
    editComponent: ErpCashDiarioEdit,
  },
  {
    key: "pendientes",
    label: "Pendientes Cash",
    resource: "erp/cash/pendientes-input",
    listComponent: ErpCashPendientesInputList,
    createComponent: ErpCashPendientesInputCreate,
    editComponent: ErpCashPendientesInputEdit,
  },
  {
    key: "proyectado",
    label: "Proyectado Cash",
    description: "Administrar Proyectado, Pendiente, Comprometido y su total por cuenta y período.",
    resource: "erp/cash/proyectado",
    listComponent: ErpCashProyectadoList,
    createComponent: ErpCashProyectadoCreate,
    editComponent: ErpCashProyectadoEdit,
  },
];

export const getCashFlowAdminItem = (key?: string | null) => CASHFLOW_ADMIN_ITEMS.find((item) => item.key === key);

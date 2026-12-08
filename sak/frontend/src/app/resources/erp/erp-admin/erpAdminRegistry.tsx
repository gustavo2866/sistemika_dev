"use client";

import type { SetupItem } from "@/components/forms/form_order";
import { ErpLibroDiarioList } from "../libro-diario";
import { ErpIndiceCreate, ErpIndiceEdit, ErpIndiceList } from "../indices";
import { ErpLibroMayorCreate, ErpLibroMayorEdit, ErpLibroMayorList } from "../libro-mayor";
import { ErpCashPeriodoCreate, ErpCashPeriodoEdit, ErpCashPeriodoList } from "../../cashflow/periodos";

export const ERP_ADMIN_ITEMS: SetupItem[] = [
  {
    key: "libro-diario", label: "Libro diario", resource: "erp/libro-diario",
    listComponent: ErpLibroDiarioList,
  },
  {
    key: "libro-mayor", label: "Libro mayor", resource: "erp/libro-mayor",
    listComponent: ErpLibroMayorList, createComponent: ErpLibroMayorCreate, editComponent: ErpLibroMayorEdit,
  },
  {
    key: "periodos", label: "Períodos", resource: "erp/cash/periodos",
    listComponent: ErpCashPeriodoList, createComponent: ErpCashPeriodoCreate, editComponent: ErpCashPeriodoEdit,
  },
  {
    key: "indices", label: "Índices ERP", resource: "erp/indices",
    listComponent: ErpIndiceList, createComponent: ErpIndiceCreate, editComponent: ErpIndiceEdit,
  },
];

export const getErpAdminItem = (key?: string | null) => ERP_ADMIN_ITEMS.find((item) => item.key === key);

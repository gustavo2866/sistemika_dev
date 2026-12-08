"use client";

import type { SetupListComponentProps, SetupCreateComponentProps, SetupEditComponentProps } from "@/components/forms/form_order";
import { CatalogoContableList, CatalogoContableCreate, CatalogoContableEdit } from "../catalogos-contables/crud";

const config = { resource: "erp/analisis-contables", title: "Análisis contables", singular: "análisis contable" };
export const ErpAnalisisContableList = (props: SetupListComponentProps = {}) => <CatalogoContableList config={config} {...props} />;
export const ErpAnalisisContableCreate = (props: SetupCreateComponentProps) => <CatalogoContableCreate config={config} {...props} />;
export const ErpAnalisisContableEdit = (props: SetupEditComponentProps) => <CatalogoContableEdit config={config} {...props} />;

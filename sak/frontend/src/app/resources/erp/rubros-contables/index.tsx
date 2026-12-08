"use client";

import type { SetupListComponentProps, SetupCreateComponentProps, SetupEditComponentProps } from "@/components/forms/form_order";
import { CatalogoContableList, CatalogoContableCreate, CatalogoContableEdit } from "../catalogos-contables/crud";

const config = { resource: "erp/rubros-contables", title: "Rubros contables", singular: "rubro contable" };
export const ErpRubroContableList = (props: SetupListComponentProps = {}) => <CatalogoContableList config={config} {...props} />;
export const ErpRubroContableCreate = (props: SetupCreateComponentProps) => <CatalogoContableCreate config={config} {...props} />;
export const ErpRubroContableEdit = (props: SetupEditComponentProps) => <CatalogoContableEdit config={config} {...props} />;

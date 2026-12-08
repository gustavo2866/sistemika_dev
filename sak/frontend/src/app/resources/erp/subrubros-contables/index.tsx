"use client";

import type { SetupListComponentProps, SetupCreateComponentProps, SetupEditComponentProps } from "@/components/forms/form_order";
import { CatalogoContableList, CatalogoContableCreate, CatalogoContableEdit } from "../catalogos-contables/crud";

const config = { resource: "erp/subrubros-contables", title: "Subrubros contables", singular: "subrubro contable", subrubro: true };
export const ErpSubrubroContableList = (props: SetupListComponentProps = {}) => <CatalogoContableList config={config} {...props} />;
export const ErpSubrubroContableCreate = (props: SetupCreateComponentProps) => <CatalogoContableCreate config={config} {...props} />;
export const ErpSubrubroContableEdit = (props: SetupEditComponentProps) => <CatalogoContableEdit config={config} {...props} />;

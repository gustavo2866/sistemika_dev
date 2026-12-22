"use client";
import { Admin } from "@/components/admin";
import type { DataProvider } from "ra-core";
import { Resource, CustomRoutes } from "ra-core";
import { Navigate, Route } from "react-router-dom";
import {
  Users,
  FileText,
  Building2,
  Workflow,
  CreditCard,
  Receipt,
  Home,
  Package,
  Kanban,
  Truck,
  ShoppingCart,
  ClipboardCheck,
  Wallet,
  NotebookPen,
  FileStack,
  UserRound,
  Factory,
  HandCoins,
  Coins,
  CalendarDays,
  LineChart,
  TrendingUp,
  ListChecks,
  CalendarCheck,
  Building,
  GitBranch,
  AlertTriangle,
  Target,
  Mail,
  MessageCircle,
  Phone,
  Settings,
  ClipboardList,
  Bot,
  RefreshCw,
} from "lucide-react";
import { dataProvider } from "@/lib/dataProvider";
import { authProvider } from "@/lib/authProvider";
import { UserList, UserCreate, UserEdit, UserShow } from "@/app/resources/configuracion/users";
import { TipoComprobanteList, TipoComprobanteCreate, TipoComprobanteEdit, TipoComprobanteShow } from "@/app/resources/po/tipos-comprobante";
import { MetodoPagoList, MetodoPagoCreate, MetodoPagoEdit, MetodoPagoShow } from "@/app/resources/configuracion/metodos-pago";
import { ArticuloList, ArticuloCreate, ArticuloEdit, ArticuloShow } from "@/app/resources/po/articulos";
import {
  TipoArticuloList,
  TipoArticuloCreate,
  TipoArticuloEdit,
} from "@/app/resources/po/tipos-articulo";
import {
  AdmConceptoList,
  AdmConceptoCreate,
  AdmConceptoEdit,
  AdmConceptoShow,
} from "@/app/resources/administracion/adm-conceptos";
import {
  ErpRubroList,
  ErpRubroCreate,
  ErpRubroEdit,
  ErpRubroShow,
} from "@/app/resources/erp/rubros";
import {
  ErpCuentaList,
  ErpCuentaCreate,
  ErpCuentaEdit,
  ErpCuentaShow,
} from "@/app/resources/erp/cuentas";
import { ErpRubroContableList, ErpRubroContableCreate, ErpRubroContableEdit } from "@/app/resources/erp/rubros-contables";
import { ErpSubrubroContableList, ErpSubrubroContableCreate, ErpSubrubroContableEdit } from "@/app/resources/erp/subrubros-contables";
import { ErpAnalisisContableList, ErpAnalisisContableCreate, ErpAnalisisContableEdit } from "@/app/resources/erp/analisis-contables";
import {
  ErpIndiceList,
  ErpIndiceCreate,
  ErpIndiceEdit,
} from "@/app/resources/erp/indices";
import {
  ErpLibroMayorList,
  ErpLibroMayorCreate,
  ErpLibroMayorEdit,
} from "@/app/resources/erp/libro-mayor";
import { ErpLibroDiarioList } from "@/app/resources/erp/libro-diario";
import { ErpLibroMayorPanel } from "@/app/resources/erp/libro-mayor/panel";
import { ErpDashboard } from "@/app/resources/erp/dashboard/panel";
import { ErpSincronizarPage } from "@/app/resources/erp/sincronizar";
import { ErpRealesPanel } from "@/app/resources/erp/reales";
import {
  ErpCuentaTipoList,
  ErpCuentaTipoCreate,
  ErpCuentaTipoEdit,
} from "@/app/resources/erp/cuenta-tipos";
import { ErpSetupPage } from "@/app/resources/erp/erp-setup/ErpSetupPage";
import { ErpAdminPage } from "@/app/resources/erp/erp-admin/ErpAdminPage";
import {
  ErpCashCuentaList,
  ErpCashCuentaCreate,
  ErpCashCuentaEdit,
} from "@/app/resources/cashflow/cuentas";
import {
  ErpEmpresaList,
  ErpEmpresaCreate,
  ErpEmpresaEdit,
} from "@/app/resources/cashflow/empresas";
import {
  ErpCashSubctaList,
  ErpCashSubctaCreate,
  ErpCashSubctaEdit,
} from "@/app/resources/cashflow/subctas";
import {
  ErpCashProyectadoList,
  ErpCashProyectadoCreate,
  ErpCashProyectadoEdit,
} from "@/app/resources/cashflow/proyectado";
import {
  ErpCashPeriodoList,
  ErpCashPeriodoCreate,
  ErpCashPeriodoEdit,
} from "@/app/resources/cashflow/periodos";
import {
  ErpCashMapList,
  ErpCashMapCreate,
  ErpCashMapEdit,
} from "@/app/resources/cashflow/maps";
import {
  MetodoProyeccionList,
  MetodoProyeccionCreate,
  MetodoProyeccionEdit,
} from "@/app/resources/cashflow/metodos-proyeccion";
import {
  ErpCashDiarioList,
  ErpCashDiarioCreate,
  ErpCashDiarioEdit,
  ErpCashPanel,
} from "@/app/resources/cashflow/diario";
import {
  ErpCashPendientesInputList,
  ErpCashPendientesInputCreate,
  ErpCashPendientesInputEdit,
} from "@/app/resources/cashflow/pendientes-input";
import {
  ErpPresupuestoList,
  ErpPresupuestoCreate,
  ErpPresupuestoEdit,
  ErpPresupuestoPanel,
} from "@/app/resources/erp/presupuestos";
import {
  TaxProfileList,
  TaxProfileCreate,
  TaxProfileEdit,
  TaxProfileShow,
} from "@/app/resources/configuracion/tax-profiles";
import {
  PropiedadesStatusList,
  PropiedadesStatusCreate,
  PropiedadesStatusEdit,
} from "@/app/resources/inmobiliaria/propiedades-status";
import {
  PropiedadCreate,
  PropiedadEdit,
  PropiedadShow,
  PropiedadesPanel,
} from "@/app/resources/inmobiliaria/propiedades";
import { PropiedadesDashboardList } from "@/app/resources/inmobiliaria/propiedades-dashboard";
import {
  PropietarioList,
  PropietarioCreate,
  PropietarioEdit,
  PropietarioShow,
} from "@/app/resources/inmobiliaria/propietarios";
import {
  TipoActualizacionList,
  TipoActualizacionCreate,
  TipoActualizacionEdit,
  TipoActualizacionShow,
} from "@/app/resources/inmobiliaria/tipos-actualizacion";
import { PropiedadesLogStatusList } from "@/app/resources/inmobiliaria/propiedades_log_status";
import {
  ContratoList,
  ContratoCreate,
  ContratoEdit,
  ContratoShow,
} from "@/app/resources/inmobiliaria/contratos";
import {
  TipoContratoList,
  TipoContratoCreate,
  TipoContratoEdit,
  TipoContratoShow,
} from "@/app/resources/inmobiliaria/tipos-contrato";
import {
  TipoPropiedadList,
  TipoPropiedadCreate,
  TipoPropiedadEdit,
  TipoPropiedadShow,
} from "@/app/resources/inmobiliaria/tipos-propiedad";
import {
  ServicioTipoList,
  ServicioTipoCreate,
  ServicioTipoEdit,
} from "@/app/resources/inmobiliaria/servicios-tipo";
import {
  PropiedadServicioList,
  PropiedadServicioCreate,
  PropiedadServicioEdit,
} from "@/app/resources/inmobiliaria/propiedades-servicios";
import {
  FacturaList,
  FacturaCreate,
  FacturaEdit,
  FacturaShow,
} from "@/app/resources/administracion/facturas";
import {
  ProveedorList,
  ProveedorCreate,
  ProveedorEdit,
  ProveedorShow,
} from "@/app/resources/po/proveedores";
import {
  TipoOperacionList,
  TipoOperacionCreate,
  TipoOperacionEdit,
  TipoOperacionShow,
} from "@/app/resources/configuracion/tipos-operacion";
import {
  ProyectoList,
  ProyectoCreate,
  ProyectoEdit,
  ProyectoShow,
} from "@/app/resources/constructora/proyectos";
import {
  ProyectoEncargadoList,
  ProyectoEncargadoCreate,
  ProyectoEncargadoEdit,
} from "@/app/resources/constructora/proyecto-encargados";
import {
  ProyectoConceptoList,
  ProyectoConceptoCreate,
  ProyectoConceptoEdit,
} from "@/app/resources/constructora/proyectos-conceptos";
import {
  ProyPresupuestoList,
  ProyPresupuestoCreate,
  ProyPresupuestoEdit,
  ProyPresupuestoShow,
} from "@/app/resources/constructora/proy-presupuesto";
import {
  ProyectoAvanceList,
  ProyectoAvanceCreate,
  ProyectoAvanceEdit,
  ProyectoAvanceShow,
} from "@/app/resources/constructora/proyecto-avance";
import { ProyDashboardList } from "@/app/resources/constructora/proy-dashboard";
import { ProyFinancialDashboardList } from "@/app/resources/constructora/proy-financial-dashboard";
import {
  PoOrderList,
  PoOrderCreate,
  PoOrderEdit,
  PoOrderShow,
} from "@/app/resources/po/po-orders";
import { PoDashboardList } from "@/app/resources/po/po-dashboard";
import { PoOrdersApprovalList } from "@/app/resources/po/po-orders-approval";
import {
  PoInvoiceList,
  PoInvoiceAgendaList,
  PoInvoiceCreate,
  PoInvoiceEdit,
  PoInvoiceShow,
} from "@/app/resources/po/po-invoices";
import {
  PoOrderStatusList,
  PoOrderStatusCreate,
  PoOrderStatusEdit,
} from "@/app/resources/po/po-order-status";
import {
  PoInvoiceStatusList,
  PoInvoiceStatusCreate,
  PoInvoiceStatusEdit,
} from "@/app/resources/po/po-invoice-status";
import {
  PoInvoiceStatusFinList,
  PoInvoiceStatusFinCreate,
  PoInvoiceStatusFinEdit,
} from "@/app/resources/po/po-invoice-status-fin";
import {
  DepartamentoList,
  DepartamentoCreate,
  DepartamentoEdit,
} from "@/app/resources/po/departamentos";
import {
  CentroCostoList,
  CentroCostoCreate,
  CentroCostoEdit,
  CentroCostoShow,
} from "@/app/resources/administracion/centros-costo";
import {
  TipoSolicitudList,
  TipoSolicitudCreate,
  TipoSolicitudEdit,
} from "@/app/resources/configuracion/tipos-solicitud";
import RecepcionesList from "@/app/resources/constructora/recepciones/list";
import DashboardCrmList from "@/app/resources/crm/crm-dashboard/list";
import {
  TarjaList,
  TarjaPanel,
  TarjaCreate,
  TarjaEdit,
  TarjaShow,
} from "@/app/resources/constructora/tarjas";
import { TarjaDetalleList } from "@/app/resources/constructora/tarja-detalle/list";
import {
  TarjaNominaList,
  TarjaNominaCreate,
  TarjaNominaEdit,
  TarjaNominaShow,
  TarjaNominaTraslado,
} from "@/app/resources/constructora/tarja-nomina";
import {
  NominaList,
  NominaCreate,
  NominaEdit,
  NominaShow,
} from "@/app/resources/administracion/nomina";
import {
  NominaLicenciaList,
  NominaLicenciaCreate,
  NominaLicenciaEdit,
  NominaLicenciaShow,
} from "@/app/resources/administracion/nomina-licencias";
import {
  NominaCategoriaList,
  NominaCategoriaCreate,
  NominaCategoriaEdit,
  NominaCategoriaShow,
} from "@/app/resources/administracion/nomina-categorias";
import {
  NominaTareaList,
  NominaTareaCreate,
  NominaTareaEdit,
  NominaTareaShow,
} from "@/app/resources/administracion/nomina-tareas";
import {
  ParteDiarioList,
  ParteDiarioCreate,
  ParteDiarioEdit,
  ParteDiarioShow,
} from "@/app/resources/constructora/parte-diario";
import {
  ParteDiarioEstadoList,
  ParteDiarioEstadoCreate,
  ParteDiarioEstadoEdit,
  ParteDiarioEstadoShow,
} from "@/app/resources/constructora/parte-diario-estados";
import {
  PedidoList,
  PedidoCreate,
  PedidoEdit,
  PedidoShow,
} from "@/app/resources/constructora/pedidos";
import {
  CRMTipoOperacionList,
  CRMTipoOperacionCreate,
  CRMTipoOperacionEdit,
  CRMTipoOperacionShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-tipos-operacion";
import {
  CRMTipoContactoList,
  CRMTipoContactoCreate,
  CRMTipoContactoEdit,
  CRMTipoContactoShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-tipos-contacto";
import {
  CRMMotivoPerdidaList,
  CRMMotivoPerdidaCreate,
  CRMMotivoPerdidaEdit,
  CRMMotivoPerdidaShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-motivos-perdida";
import {
  CRMCondicionPagoList,
  CRMCondicionPagoCreate,
  CRMCondicionPagoEdit,
  CRMCondicionPagoShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-condiciones-pago";
import {
  CRMTipoEventoList,
  CRMTipoEventoCreate,
  CRMTipoEventoEdit,
  CRMTipoEventoShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-tipos-evento";
import {
  CRMMotivoEventoList,
  CRMMotivoEventoCreate,
  CRMMotivoEventoEdit,
  CRMMotivoEventoShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-motivos-evento";
import {
  CRMCatalogoRespuestaList,
  CRMCatalogoRespuestaCreate,
  CRMCatalogoRespuestaEdit,
  CRMCatalogoRespuestaShow,
} from "@/app/resources/crm/crm-catalogos/crm-catalogos-respuestas";
import { CalculadoraFinanciera } from "@/app/resources/inmobiliaria/calculadora-financiera";
import HomeDashboard from "@/app/resources/home/HomeDashboard";
import {
  MonedaList,
  MonedaCreate,
  MonedaEdit,
  MonedaShow,
} from "@/app/resources/configuracion/monedas";
import {
  SettingList,
  SettingCreate,
  SettingEdit,
  SettingShow,
} from "@/app/resources/configuracion/settings";
import {
  CRMContactoList,
  CRMContactoCreate,
  CRMContactoEdit,
  CRMContactoShow,
} from "@/app/resources/crm/crm-contactos";
import {
  CRMOportunidadList,
  CRMOportunidadCreate,
  CRMOportunidadEdit,
  CRMOportunidadShow,
} from "@/app/resources/crm/crm-oportunidades";
import { CRMOportunidadPanelPage } from "@/app/resources/crm/crm-panel/list-panel";
import { CRMOportunidadAccionCotizar } from "@/app/resources/crm/crm-oportunidades/accion_cotizar";
import { CRMOportunidadAccionReservar } from "@/app/resources/crm/crm-oportunidades/accion_reservar";
import { CRMOportunidadAccionAgendar } from "@/app/resources/crm/crm-oportunidades/accion_agendar";
import { CRMOportunidadAccionCerrar } from "@/app/resources/crm/crm-oportunidades/accion_cerrar";
import { CRMOportunidadAccionDescartar } from "@/app/resources/crm/crm-oportunidades/accion_descartar";
import { CRMOportunidadAccionAceptar } from "@/app/resources/crm/crm-oportunidades/accion_aceptar";
import {
  CRMEventoList,
  CRMEventoCreate,
  CRMEventoEdit,
  CRMEventoShow,
} from "@/app/resources/crm/crm-eventos";
import {
  CRMCelularList,
  CRMCelularCreate,
  CRMCelularEdit,
  CRMCelularShow,
} from "@/app/resources/crm/crm-celulares";
import { CRMChatList, CRMChatShow } from "@/app/resources/crm/crm-chat";
import { AgentChatList } from "@/app/resources/agente-chat";
import {
  CRMMensajeList,
  CRMMensajeCreate,
  CRMMensajeEdit,
  CRMMensajeShow,
} from "@/app/resources/crm/crm-mensajes";
import { CRMMensajeReply } from "@/app/resources/crm/crm-mensajes/form_responder";
import { CRMAdminPage } from "@/app/resources/crm/crm-admin/CRMAdminPage";
import {
  EmprendimientoList,
  EmprendimientoCreate,
  EmprendimientoEdit,
  EmprendimientoShow,
} from "@/app/resources/inmobiliaria/emprendimientos";
import { CRMSetupPage } from "@/app/resources/crm/crm-setup/CRMSetupPage";
import { PoSetupPage } from "@/app/resources/po/po-setup/PoSetupPage";
import { ConstructoraAdminPage } from "@/app/resources/constructora/constructora-admin/ConstructoraAdminPage";
import { ConstructoraSetupPage } from "@/app/resources/constructora/constructora-setup/ConstructoraSetupPage";
import { InmobiliariaSetupPage } from "@/app/resources/inmobiliaria/inmobiliaria-setup-page";
import { PropiedadesConfigPage } from "@/app/resources/inmobiliaria/propiedades-config/PropiedadesConfigPage";
import { PowerBiReportPage } from "@/app/resources/administracion/powerbi-report/page";
import { CashFlowSetupPage } from "@/app/resources/cashflow";
import { CashFlowAdminPage } from "@/app/resources/cashflow/cashflow-admin/CashFlowAdminPage";

declare const window: Window | undefined;

const AgendaPagosIcon = (props: { className?: string }) => (
  <CalendarDays className={`h-4 w-4 text-rose-600 ${props.className ?? ""}`} />
);

const AdminApp = () => {
  if (typeof window === "undefined") {
    return null;
  }

  return (
    <Admin
      requireAuth
      dataProvider={dataProvider as DataProvider}
      authProvider={authProvider}
      dashboard={HomeDashboard}
      title="WCL"
    >
      <Resource
        name="users"
        list={UserList}
        create={UserCreate}
        edit={UserEdit}
        show={UserShow}
        recordRepresentation="nombre"
        icon={Users}
      />
      <Resource
        name="tipos-comprobante"
        list={TipoComprobanteList}
        create={TipoComprobanteCreate}
        edit={TipoComprobanteEdit}
        show={TipoComprobanteShow}
        recordRepresentation="name"
        icon={Receipt}
      />
      <Resource
        name="facturas"
        list={FacturaList}
        create={FacturaCreate}
        edit={FacturaEdit}
        show={FacturaShow}
        recordRepresentation="numero"
        icon={FileText}
      />
      <Resource
        name="proveedores"
        list={ProveedorList}
        create={ProveedorCreate}
        edit={ProveedorEdit}
        show={ProveedorShow}
        recordRepresentation="nombre"
        icon={Building2}
      />
      <Resource
        name="metodos-pago"
        list={MetodoPagoList}
        create={MetodoPagoCreate}
        edit={MetodoPagoEdit}
        show={MetodoPagoShow}
        recordRepresentation="nombre"
        icon={CreditCard}
      />
      <Resource
        name="api/v1/adm/conceptos"
        list={AdmConceptoList}
        create={AdmConceptoCreate}
        edit={AdmConceptoEdit}
        show={AdmConceptoShow}
        recordRepresentation="nombre"
        icon={FileText}
        options={{ label: "Conceptos" }}
      />
      <Resource
        name="api/v1/tax-profiles"
        list={TaxProfileList}
        create={TaxProfileCreate}
        edit={TaxProfileEdit}
        show={TaxProfileShow}
        recordRepresentation="nombre"
        icon={Coins}
        options={{ label: "Perfiles de Impuestos" }}
      />
      <Resource
        name="proy-dashboard"
        list={ProyDashboardList}
        recordRepresentation="id"
        icon={LineChart}
        options={{ label: "Dashboard Proyectos" }}
      />
      <Resource
        name="proy-financial-dashboard"
        list={ProyFinancialDashboardList}
        recordRepresentation="id"
        icon={TrendingUp}
        options={{ label: "Dashboard Financiero" }}
      />
      <Resource
        name="proyectos"
        list={ProyectoList}
        create={ProyectoCreate}
        edit={ProyectoEdit}
        show={ProyectoShow}
        recordRepresentation="nombre"
        icon={Kanban}
        options={{ label: "Proyectos" }}
      />
      <Resource
        name="constructora/proyectos-conceptos"
        list={ProyectoConceptoList}
        create={ProyectoConceptoCreate}
        edit={ProyectoConceptoEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Conceptos de Proyecto" }}
      />
      <Resource
        name="proy-presupuestos"
        list={ProyPresupuestoList}
        create={ProyPresupuestoCreate}
        edit={ProyPresupuestoEdit}
        show={ProyPresupuestoShow}
        recordRepresentation="fecha"
        icon={Wallet}
        options={{ label: "Presupuestos" }}
      />
      <Resource
        name="proyecto-avance"
        list={ProyectoAvanceList}
        create={ProyectoAvanceCreate}
        edit={ProyectoAvanceEdit}
        show={ProyectoAvanceShow}
        recordRepresentation="fecha_registracion"
        icon={CalendarCheck}
        options={{ label: "Certificados" }}
      />
      <Resource
        name="articulos"
        list={ArticuloList}
        create={ArticuloCreate}
        edit={ArticuloEdit}
        show={ArticuloShow}
        recordRepresentation="nombre"
        icon={Package}
      />
      <Resource
        name="tipos-articulo"
        list={TipoArticuloList}
        create={TipoArticuloCreate}
        edit={TipoArticuloEdit}
        recordRepresentation="nombre"
        icon={Package}
        options={{ label: "Tipos de Articulo" }}
      />
      <Resource
        name="propiedades-status"
        list={PropiedadesStatusList}
        create={PropiedadesStatusCreate}
        edit={PropiedadesStatusEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Estados de Propiedad" }}
      />
      <Resource
        name="propiedades-dashboard"
        list={PropiedadesDashboardList}
        recordRepresentation="id"
        icon={LineChart}
        options={{ label: "Dashboard" }}
      />
      <Resource
        name="propiedades"
        list={PropiedadesPanel}
        create={PropiedadCreate}
        edit={PropiedadEdit}
        show={PropiedadShow}
        recordRepresentation="nombre"
        icon={Home}
        options={{ label: "Propiedades" }}
      />
      <Resource
        name="propiedades-log-status"
        list={PropiedadesLogStatusList}
        recordRepresentation="id"
        icon={ListChecks}
        options={{ label: "Log Estados Propiedad" }}
      />
      <Resource
        name="propietarios"
        list={PropietarioList}
        create={PropietarioCreate}
        edit={PropietarioEdit}
        show={PropietarioShow}
        recordRepresentation="nombre"
        icon={UserRound}
        options={{ label: "Propietarios" }}
      />
      <Resource
        name="tipos-actualizacion"
        list={TipoActualizacionList}
        create={TipoActualizacionCreate}
        edit={TipoActualizacionEdit}
        show={TipoActualizacionShow}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Tipos de actualizacion" }}
      />
      <Resource
        name="contratos"
        list={ContratoList}
        create={ContratoCreate}
        edit={ContratoEdit}
        show={ContratoShow}
        recordRepresentation="id"
        icon={FileText}
        options={{ label: "Contratos" }}
      />
      <Resource
        name="tipos-contrato"
        list={TipoContratoList}
        create={TipoContratoCreate}
        edit={TipoContratoEdit}
        show={TipoContratoShow}
        recordRepresentation="nombre"
        icon={FileText}
        options={{ label: "Tipos de contrato" }}
      />
      <Resource
        name="tipos-propiedad"
        list={TipoPropiedadList}
        create={TipoPropiedadCreate}
        edit={TipoPropiedadEdit}
        show={TipoPropiedadShow}
        recordRepresentation="nombre"
        icon={Building}
        options={{ label: "Tipos de Propiedad" }}
      />
      <Resource
        name="servicios-tipo"
        list={ServicioTipoList}
        create={ServicioTipoCreate}
        edit={ServicioTipoEdit}
        recordRepresentation="nombre"
        options={{ label: "Tipos de Servicio" }}
      />
      <Resource
        name="propiedades-servicios"
        list={PropiedadServicioList}
        create={PropiedadServicioCreate}
        edit={PropiedadServicioEdit}
        options={{ label: "Servicios de Propiedad" }}
      />
      <Resource
        name="tipos-operacion"
        list={TipoOperacionList}
        create={TipoOperacionCreate}
        edit={TipoOperacionEdit}
        show={TipoOperacionShow}
        recordRepresentation="descripcion"
        icon={Workflow}
      />
      <Resource
        name="departamentos"
        list={DepartamentoList}
        create={DepartamentoCreate}
        edit={DepartamentoEdit}
        recordRepresentation="nombre"
        icon={Building}
        options={{ label: "Departamentos" }}
      />
      <Resource
        name="centros-costo"
        list={CentroCostoList}
        create={CentroCostoCreate}
        edit={CentroCostoEdit}
        show={CentroCostoShow}
        recordRepresentation="nombre"
        icon={Coins}
        options={{ label: "Centros de Costo" }}
      />
      <Resource
        name="erp/rubros"
        list={ErpRubroList}
        create={ErpRubroCreate}
        edit={ErpRubroEdit}
        show={ErpRubroShow}
        recordRepresentation="nombre"
        icon={GitBranch}
        options={{ label: "Macro Rubro" }}
      />
      <Resource
        name="erp/cuentas"
        list={ErpCuentaList}
        create={ErpCuentaCreate}
        edit={ErpCuentaEdit}
        show={ErpCuentaShow}
        recordRepresentation="descripcion"
        icon={FileText}
        options={{ label: "Cuentas ERP" }}
      />
      <Resource name="erp/rubros-contables" list={ErpRubroContableList} create={ErpRubroContableCreate}
        edit={ErpRubroContableEdit} recordRepresentation="nombre" options={{ label: "Rubros contables" }} />
      <Resource name="erp/subrubros-contables" list={ErpSubrubroContableList} create={ErpSubrubroContableCreate}
        edit={ErpSubrubroContableEdit} recordRepresentation="nombre" options={{ label: "Subrubros contables" }} />
      <Resource name="erp/analisis-contables" list={ErpAnalisisContableList} create={ErpAnalisisContableCreate}
        edit={ErpAnalisisContableEdit} recordRepresentation="nombre" options={{ label: "Análisis contables" }} />
      <Resource
        name="erp/cuenta-tipos"
        list={ErpCuentaTipoList}
        create={ErpCuentaTipoCreate}
        edit={ErpCuentaTipoEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Tipos de cuenta ERP" }}
      />
      <Resource
        name="erp/indices"
        list={ErpIndiceList}
        create={ErpIndiceCreate}
        edit={ErpIndiceEdit}
        recordRepresentation="codigo"
        icon={TrendingUp}
        options={{ label: "Índices ERP" }}
      />
      <Resource
        name="erp/libro-mayor"
        list={ErpLibroMayorList}
        create={ErpLibroMayorCreate}
        edit={ErpLibroMayorEdit}
        recordRepresentation="source_id"
        icon={FileText}
        options={{ label: "Libro Mayor" }}
      />
      <Resource
        name="erp/libro-diario"
        list={ErpLibroDiarioList}
        recordRepresentation="source_id"
        icon={FileText}
        options={{ label: "Libro Diario" }}
      />
      <Resource
        name="erp-sincronizar"
        list={ErpSincronizarPage}
        icon={RefreshCw}
        options={{ label: "ERP Sincro" }}
      />
      <Resource
        name="erp/cash/cuentas"
        list={ErpCashCuentaList}
        create={ErpCashCuentaCreate}
        edit={ErpCashCuentaEdit}
        recordRepresentation="descripcion"
        icon={Wallet}
        options={{ label: "Cuentas Cash" }}
      />
      <Resource
        name="erp/empresas"
        list={ErpEmpresaList}
        create={ErpEmpresaCreate}
        edit={ErpEmpresaEdit}
        recordRepresentation="empresa_nombre"
        icon={Factory}
        options={{ label: "Empresas ERP" }}
      />
      <Resource
        name="erp/cash/subctas"
        list={ErpCashSubctaList}
        create={ErpCashSubctaCreate}
        edit={ErpCashSubctaEdit}
        recordRepresentation="descripcion"
        icon={Wallet}
        options={{ label: "Subcuentas Cash" }}
      />
      <Resource
        name="erp/cash/proyectado"
        list={ErpCashProyectadoList}
        create={ErpCashProyectadoCreate}
        edit={ErpCashProyectadoEdit}
        recordRepresentation="id"
        icon={Wallet}
        options={{ label: "Proyectado Cash" }}
      />
      <Resource
        name="erp/cash/periodos"
        list={ErpCashPeriodoList}
        create={ErpCashPeriodoCreate}
        edit={ErpCashPeriodoEdit}
        recordRepresentation="fecha_periodo"
        icon={CalendarDays}
        options={{ label: "Períodos" }}
      />
      <Resource
        name="erp/cash/maps"
        list={ErpCashMapList}
        create={ErpCashMapCreate}
        edit={ErpCashMapEdit}
        recordRepresentation="nro_cta"
        icon={GitBranch}
        options={{ label: "Mapeo Cash" }}
      />
      <Resource
        name="metodos-proyeccion"
        list={MetodoProyeccionList}
        create={MetodoProyeccionCreate}
        edit={MetodoProyeccionEdit}
        recordRepresentation="nombre"
        icon={TrendingUp}
        options={{ label: "Métodos de proyección" }}
      />
      <Resource
        name="erp/cash/diario"
        list={ErpCashDiarioList}
        create={ErpCashDiarioCreate}
        edit={ErpCashDiarioEdit}
        recordRepresentation="descripcion"
        icon={FileText}
        options={{ label: "Diario Cash" }}
      />
      <Resource
        name="erp/cash/pendientes-input"
        list={ErpCashPendientesInputList}
        create={ErpCashPendientesInputCreate}
        edit={ErpCashPendientesInputEdit}
        recordRepresentation="file_name"
        icon={Mail}
        options={{ label: "Pendientes Cash" }}
      />
      <Resource
        name="erp/presupuestos"
        list={ErpPresupuestoList}
        create={ErpPresupuestoCreate}
        edit={ErpPresupuestoEdit}
        recordRepresentation="fecha"
        icon={Wallet}
        options={{ label: "Presupuesto" }}
      />
      <Resource
        name="tipos-solicitud"
        list={TipoSolicitudList}
        create={TipoSolicitudCreate}
        edit={TipoSolicitudEdit}
        recordRepresentation="nombre"
        icon={FileStack}
        options={{ label: "Tipos de Solicitud" }}
      />
      <Resource
        name="po-order-status"
        list={PoOrderStatusList}
        create={PoOrderStatusCreate}
        edit={PoOrderStatusEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Estados de Orden" }}
      />
      <Resource
        name="po-invoice-status"
        list={PoInvoiceStatusList}
        create={PoInvoiceStatusCreate}
        edit={PoInvoiceStatusEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Estados de Factura OC" }}
      />
      <Resource
        name="po-invoice-status-fin"
        list={PoInvoiceStatusFinList}
        create={PoInvoiceStatusFinCreate}
        edit={PoInvoiceStatusFinEdit}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Estados Financieros Factura OC" }}
      />
      <Resource
        name="po-dashboard"
        list={PoDashboardList}
        recordRepresentation="id"
        icon={ShoppingCart}
        options={{ label: "Dashboard OC" }}
      />
      <Resource
        name="po-orders-approval"
        list={PoOrdersApprovalList}
        recordRepresentation="titulo"
        icon={ClipboardCheck}
        options={{ label: "Aprobacion OC" }}
      />
      <Resource
        name="po-orders"
        list={PoOrderList}
        create={PoOrderCreate}
        edit={PoOrderEdit}
        show={PoOrderShow}
        recordRepresentation="titulo"
        icon={ClipboardList}
        options={{ label: "Ordenes" }}
      />
      <Resource
        name="po-invoices"
        list={PoInvoiceList}
        create={PoInvoiceCreate}
        edit={PoInvoiceEdit}
        show={PoInvoiceShow}
        recordRepresentation="numero"
        icon={Receipt}
        options={{ label: "Facturas OC" }}
      />
      <Resource
        name="po-invoices-agenda"
        list={PoInvoiceAgendaList}
        recordRepresentation="numero"
        icon={AgendaPagosIcon}
        options={{ label: "Agenda de pagos" }}
      />
      <Resource
        name="constructora-admin"
        list={ConstructoraAdminPage}
        recordRepresentation="id"
        icon={Users}
        options={{ label: "Admin" }}
      />
      <Resource
        name="po-setup"
        list={PoSetupPage}
        recordRepresentation="id"
        icon={Settings}
        options={{ label: "Setup" }}
      />
      <Resource
        name="inmobiliaria-setup"
        list={InmobiliariaSetupPage}
        recordRepresentation="id"
        icon={Settings}
        options={{ label: "Setup" }}
      />
      <Resource
        name="propiedades-config"
        list={PropiedadesConfigPage}
        recordRepresentation="id"
        icon={Users}
        options={{ label: "Admin" }}
      />
      <Resource
        name="recepciones"
        list={RecepcionesList}
        recordRepresentation="id"
        icon={Truck}
        options={{ label: "Recepciones" }}
      />
      <Resource
        name="dashboard-crm"
        list={DashboardCrmList}
        recordRepresentation="id"
        icon={LineChart}
        options={{ label: "CRM Dashboard" }}
      />
      <Resource
        name="tarjas"
        list={TarjaList}
        create={TarjaCreate}
        edit={TarjaEdit}
        show={TarjaShow}
        recordRepresentation="descripcion"
        icon={ClipboardCheck}
        options={{ label: "Tarjas" }}
      />
      <Resource
        name="tarja-detalle"
        list={TarjaDetalleList}
        recordRepresentation="empleado"
        icon={ClipboardCheck}
        options={{ label: "Tarja Detalle" }}
      />
      <Resource
        name="tarja-nomina"
        list={TarjaNominaList}
        create={TarjaNominaCreate}
        edit={TarjaNominaEdit}
        show={TarjaNominaShow}
        recordRepresentation="id"
        icon={ClipboardCheck}
        options={{ label: "Tarja Nomina" }}
      />
      <Resource
        name="parte-diario"
        list={ParteDiarioList}
        create={ParteDiarioCreate}
        edit={ParteDiarioEdit}
        show={ParteDiarioShow}
        recordRepresentation="descripcion"
        icon={NotebookPen}
        options={{ label: "Parte Diario" }}
      />
      <Resource
        name="agente-chat"
        list={AgentChatList}
        recordRepresentation="id"
        icon={Bot}
        options={{ label: "Chat agente" }}
      />
      <Resource
        name="parte-diario-estados"
        list={ParteDiarioEstadoList}
        create={ParteDiarioEstadoCreate}
        edit={ParteDiarioEstadoEdit}
        show={ParteDiarioEstadoShow}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "Estados Parte Diario" }}
      />
      <Resource
        name="proyecto-encargados"
        list={ProyectoEncargadoList}
        create={ProyectoEncargadoCreate}
        edit={ProyectoEncargadoEdit}
        recordRepresentation="id"
        icon={UserRound}
        options={{ label: "Encargados de Proyecto" }}
      />
      <Resource
        name="constructora/pedidos"
        list={PedidoList}
        create={PedidoCreate}
        edit={PedidoEdit}
        show={PedidoShow}
        recordRepresentation="titulo"
        icon={ClipboardList}
        options={{ label: "Pedidos" }}
      />
      <Resource
        name="nominas"
        list={NominaList}
        create={NominaCreate}
        edit={NominaEdit}
        show={NominaShow}
        recordRepresentation="nombre"
        icon={Wallet}
        options={{ label: "Nómina" }}
      />
      <Resource
        name="nomina-licencias"
        list={NominaLicenciaList}
        create={NominaLicenciaCreate}
        edit={NominaLicenciaEdit}
        show={NominaLicenciaShow}
        recordRepresentation="id"
        icon={CalendarDays}
        options={{ label: "Licencias de nómina" }}
      />
      <Resource
        name="nomina-categorias"
        list={NominaCategoriaList}
        create={NominaCategoriaCreate}
        edit={NominaCategoriaEdit}
        show={NominaCategoriaShow}
        recordRepresentation="descripcion"
        icon={ListChecks}
        options={{ label: "Categorias de nomina" }}
      />
      <Resource
        name="nomina-tareas"
        list={NominaTareaList}
        create={NominaTareaCreate}
        edit={NominaTareaEdit}
        show={NominaTareaShow}
        recordRepresentation="descripcion"
        icon={ClipboardList}
        options={{ label: "Tareas de nomina" }}
      />
      <Resource
        name="crm/catalogos/tipos-operacion"
        list={CRMTipoOperacionList}
        create={CRMTipoOperacionCreate}
        edit={CRMTipoOperacionEdit}
        show={CRMTipoOperacionShow}
        recordRepresentation="nombre"
        icon={GitBranch}
        options={{ label: "CRM · Tipos de Operación" }}
      />
      <Resource
        name="crm/catalogos/tipos-contacto"
        list={CRMTipoContactoList}
        create={CRMTipoContactoCreate}
        edit={CRMTipoContactoEdit}
        show={CRMTipoContactoShow}
        recordRepresentation="nombre"
        icon={GitBranch}
        options={{ label: "CRM · Tipos de Contacto" }}
      />
      <Resource
        name="crm/catalogos/motivos-perdida"
        list={CRMMotivoPerdidaList}
        create={CRMMotivoPerdidaCreate}
        edit={CRMMotivoPerdidaEdit}
        show={CRMMotivoPerdidaShow}
        recordRepresentation="nombre"
        icon={AlertTriangle}
        options={{ label: "CRM · Motivos de Pérdida" }}
      />
      <Resource
        name="crm/catalogos/condiciones-pago"
        list={CRMCondicionPagoList}
        create={CRMCondicionPagoCreate}
        edit={CRMCondicionPagoEdit}
        show={CRMCondicionPagoShow}
        recordRepresentation="nombre"
        icon={HandCoins}
        options={{ label: "CRM · Condiciones de Pago" }}
      />
      <Resource
        name="crm/catalogos/tipos-evento"
        list={CRMTipoEventoList}
        create={CRMTipoEventoCreate}
        edit={CRMTipoEventoEdit}
        show={CRMTipoEventoShow}
        recordRepresentation="nombre"
        icon={CalendarDays}
        options={{ label: "CRM · Tipos de Evento" }}
      />
      <Resource
        name="crm/catalogos/motivos-evento"
        list={CRMMotivoEventoList}
        create={CRMMotivoEventoCreate}
        edit={CRMMotivoEventoEdit}
        show={CRMMotivoEventoShow}
        recordRepresentation="nombre"
        icon={ListChecks}
        options={{ label: "CRM ?? Motivos de Evento" }}
      />
      <Resource
        name="crm/catalogos/respuestas"
        list={CRMCatalogoRespuestaList}
        create={CRMCatalogoRespuestaCreate}
        edit={CRMCatalogoRespuestaEdit}
        show={CRMCatalogoRespuestaShow}
        recordRepresentation="titulo"
        icon={MessageCircle}
        options={{ label: "CRM - Respuestas" }}
      />
      <Resource
        name="monedas"
        list={MonedaList}
        create={MonedaCreate}
        edit={MonedaEdit}
        show={MonedaShow}
        recordRepresentation="nombre"
        icon={Coins}
        options={{ label: "CRM ?? Monedas" }}
      />
      <Resource
        name="settings"
        list={SettingList}
        create={SettingCreate}
        edit={SettingEdit}
        show={SettingShow}
        recordRepresentation="clave"
        icon={Settings}
        options={{ label: "Settings" }}
      />
      <Resource
        name="crm/contactos"
        list={CRMContactoList}
        create={CRMContactoCreate}
        edit={CRMContactoEdit}
        show={CRMContactoShow}
        recordRepresentation="nombre_completo"
        icon={UserRound}
        options={{ label: "CRM · Contactos" }}
      />
      <Resource
        name="crm/celulares"
        list={CRMCelularList}
        create={CRMCelularCreate}
        edit={CRMCelularEdit}
        show={CRMCelularShow}
        recordRepresentation="numero_celular"
        icon={Phone}
        options={{ label: "CRM · Celulares" }}
      />
      <Resource
        name="crm/oportunidades"
        list={CRMOportunidadList}
        create={CRMOportunidadCreate}
        edit={CRMOportunidadEdit}
        show={CRMOportunidadShow}
        recordRepresentation="id"
        icon={Target}
        options={{ label: "CRM · Oportunidades" }}
      />
      <Resource
        name="crm/crm-eventos"
        list={CRMEventoList}
        create={CRMEventoCreate}
        edit={CRMEventoEdit}
        show={CRMEventoShow}
        recordRepresentation="id"
        icon={CalendarCheck}
        options={{ label: "CRM · Eventos" }}
      />

      <Resource
        name="crm/chat"
        list={CRMChatList}
        show={CRMChatShow}
        recordRepresentation="id"
        icon={MessageCircle}
        options={{ label: "CRM - Chat" }}
      />
      <Resource
        name="crm/mensajes"
        list={CRMMensajeList}
        create={CRMMensajeCreate}
        edit={CRMMensajeEdit}
        show={CRMMensajeShow}
        recordRepresentation="asunto"
        icon={Mail}
        options={{ label: "CRM - Mensajes" }}
      />
      <Resource
        name="emprendimientos"
        list={EmprendimientoList}
        create={EmprendimientoCreate}
        edit={EmprendimientoEdit}
        show={EmprendimientoShow}
        recordRepresentation="nombre"
        icon={Factory}
        options={{ label: "Emprendimientos" }}
      />
      <CustomRoutes>
        <Route path="/po/setup/*" element={<PoSetupPage />} />
        <Route path="/constructora/setup/*" element={<ConstructoraSetupPage />} />
        <Route path="/cashflow/setup/*" element={<CashFlowSetupPage />} />
        <Route path="/cashflow/admin/*" element={<CashFlowAdminPage />} />
        <Route path="/erp/setup/*" element={<ErpSetupPage />} />
        <Route path="/erp/admin/*" element={<ErpAdminPage />} />
        <Route path="/erp/dashboard" element={<ErpDashboard />} />
        <Route path="/erp/libro-mayor/panel" element={<ErpLibroMayorPanel key="mayor" />} />
        <Route path="/erp/estado-patrimonial" element={<ErpLibroMayorPanel key="patrimonial" variant="patrimonial" />} />
        <Route path="/erp/estado-resultados" element={<ErpLibroMayorPanel key="resultados" variant="resultados" />} />
        <Route path="/erp/balance" element={<ErpLibroMayorPanel key="balance" variant="balance" />} />
        <Route path="/erp/cash/panel" element={<ErpCashPanel />} />
        <Route path="/erp/cash/diario/panel" element={<Navigate to="/erp/cash/panel" replace />} />
        <Route path="/erp/presupuestos/panel" element={<ErpPresupuestoPanel />} />
        <Route path="/erp/reales/panel" element={<ErpRealesPanel />} />
        <Route path="/crm/setup/*" element={<CRMSetupPage />} />
        <Route path="/propiedades-config/*" element={<PropiedadesConfigPage />} />
        <Route path="/crm/admin/*" element={<CRMAdminPage />} />
        <Route path="/crm/panel" element={<CRMOportunidadPanelPage />} />
        <Route path="/tarjas/panel" element={<TarjaPanel />} />
        <Route path="/tarjas/:id/detalle" element={<TarjaDetalleList />} />
        <Route path="/tarja-nomina/:id/trasladar" element={<TarjaNominaTraslado />} />
        <Route path="/administracion/reporte-powerbi" element={<PowerBiReportPage />} />
        <Route path="/crm/oportunidades/:id/accion_cotizar" element={<CRMOportunidadAccionCotizar />} />
        <Route path="/crm/oportunidades/:id/accion_reservar" element={<CRMOportunidadAccionReservar />} />
        <Route path="/crm/oportunidades/:id/accion_agendar" element={<CRMOportunidadAccionAgendar />} />
        <Route path="/crm/oportunidades/:id/accion_cerrar" element={<CRMOportunidadAccionCerrar />} />
        <Route path="/crm/oportunidades/:id/accion_descartar" element={<CRMOportunidadAccionDescartar />} />
        <Route path="/crm/oportunidades/:id/accion_aceptar" element={<CRMOportunidadAccionAceptar />} />
        <Route path="/crm/mensajes/:id/responder" element={<CRMMensajeReply />} />
        <Route path="/calculadora-financiera" element={<CalculadoraFinanciera />} />
      </CustomRoutes>
    </Admin>
  );
};

export default AdminApp;

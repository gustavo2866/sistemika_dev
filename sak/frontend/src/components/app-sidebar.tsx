import { createElement, useMemo, useState, type ComponentType } from "react";
import {
  useCanAccess,
  useCreatePath,
  useGetResourceLabel,
  useHasDashboard,
  useResourceDefinitions,
} from "ra-core";
import { Link, useMatch } from "react-router";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  useSidebar,
} from "@/components/ui/sidebar";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import {
  House,
  List,
  ListChecks,
  Shell,
  FileText,
  Settings,
  Users,
  Building2,
  Building,
  Workflow,
  ChevronDown,
  Home,
  Package,
  ClipboardList,
  Kanban,
  Truck,
  ShoppingCart,
  ClipboardCheck,
  Wallet,
  NotebookPen,
  FileStack,
  Handshake,
  LayoutGrid,
  MessageCircle,
  Calculator,
  Database,
  GitBranch,
  TrendingUp,
} from "lucide-react";

const CONSTRUCTORA_RESOURCES = [
  "proy-financial-dashboard",
  "proy-presupuestos",
  "solicitudes",
  "tarjas",
  "constructora/pedidos",
  "constructora-admin",
] as const;
const COMPRAS_RESOURCES = ["po-dashboard", "po-orders-approval", "po-orders", "po-invoices", "proveedores"] as const;
const CASHFLOW_RESOURCES = [
  "erp/cash/diario",
  "erp/cash/pendientes-input",
  "erp/cash/cuentas",
  "erp/cash/subctas",
  "erp/cash/proyectado",
  "erp/cash/maps",
] as const;
const ERP_RESOURCES = [
  "erp-sincronizar",
] as const;
const ERP_ADMIN_RESOURCES = [
  "erp/indices",
  "erp/libro-diario",
  "erp/libro-mayor",
  "erp/cash/periodos",
] as const;
const ERP_SETUP_RESOURCES = [
  "erp/empresas",
  "erp/rubros",
  "erp/cuentas",
  "erp/cuenta-tipos",
  "erp/rubros-contables",
  "erp/subrubros-contables",
  "erp/analisis-contables",
] as const;
const OPERATIONS_RESOURCES = ["solicitudes"] as const;
const INMOBILIARIA_RESOURCES = [
  "propiedades-dashboard",
  "propiedades",
  "propiedades-config",
  "inmobiliaria-setup",
] as const;
const ADMIN_RESOURCES = [
  "po-invoices-agenda",
  "facturas",
  "orden-compra",
  "centros-costo",
] as const;
const CONFIG_RESOURCES = [
  "users",
  "settings",
  "monedas",
  "tipos-operacion",
  "metodos-pago",
  "tipos-comprobante",
  "tipos-articulo",
  "api/v1/adm/conceptos",
  "api/v1/tax-profiles",
] as const;
const CRM_RESOURCES = [
  "crm/crm-eventos",
  "crm/contactos",
  "dashboard-crm",
  "crm/oportunidades",
] as const;
const CRM_SETUP_RESOURCES: readonly string[] = [];
const CRM_CUSTOM_LINKS: Array<{
  label: string;
  to: string;
  icon: ComponentType;
  position: "top" | "bottom";
}> = [
  { label: "CRM Chat", to: "/crm/chat", icon: MessageCircle, position: "top" },
  { label: "CRM Panel", to: "/crm/panel", icon: LayoutGrid, position: "top" },
] as const;
const CRM_BOTTOM_CUSTOM_LINKS = CRM_CUSTOM_LINKS.filter((link) => link.position === "bottom");
const CRM_CATALOG_RESOURCES = [
  "crm/catalogos/tipos-operacion",
  "crm/catalogos/motivos-perdida",
  "crm/catalogos/condiciones-pago",
  "crm/catalogos/tipos-evento",
  "crm/catalogos/motivos-evento",
  "crm/catalogos/monedas",
] as const;
const HIDDEN_RESOURCES = [
  "po-setup",
  "contratos",
  "tipos-contrato",
  "emprendimientos",
  "servicios-tipo",
  "propiedades-servicios",
  "settings",
  "crm/catalogos/respuestas",
  "crm/catalogos/tipos-contacto",
  "crm/chat",
  "crm/celulares",
  "crm/contactos",
  "crm/mensajes",
  "departamentos",
  "articulos",
  "tipos-solicitud",
  "erp/presupuestos",
  "po-order-status",
  "po-invoice-status",
  "po-invoice-status-fin",
  "proyectos",
  "constructora/proyectos-conceptos",
  "nominas",
  "nomina-licencias",
  "nomina-categorias",
  "nomina-tareas",
  "parte-diario",
  "tarja-detalle",
  "tarja-nomina",
  "parte-diario-estados",
  "proyecto-encargados",
  "proyecto-avance",
  "proy-dashboard",
  "recepciones",
  "tipos-propiedad",
  "propiedades-log-status",
  "propiedades-status",
  "propietarios",
  "tipos-actualizacion",
  "metodos-proyeccion",
];

type ResourceName = string;

const SIDEBAR_ROOT_CLASSNAME = "p-1.5 2xl:p-2";
const SIDEBAR_MENU_CLASSNAME = "gap-0.5 2xl:gap-1";
const SIDEBAR_MENU_BUTTON_CLASSNAME =
  "h-7 gap-2 px-2 text-[12px] [&_svg]:size-3.5 2xl:h-8 2xl:px-2.5 2xl:text-sm 2xl:[&_svg]:size-4";
const SIDEBAR_SUBMENU_CLASSNAME = "mx-2.5 px-2 py-0";
const SIDEBAR_SUBMENU_BUTTON_CLASSNAME =
  "h-6 gap-1.5 px-2 text-[11px] [&_svg]:size-3 2xl:h-7 2xl:gap-2 2xl:text-xs 2xl:[&_svg]:size-3.5";

const toISODate = (date: Date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
};

const getCurrentTarjaPanelUrl = () => {
  const today = new Date();
  const year = today.getFullYear();
  const month = today.getMonth();
  const day = today.getDate();
  const start =
    day <= 10
      ? new Date(year, month - 1, 26)
      : day <= 25
        ? new Date(year, month, 11)
        : new Date(year, month, 26);
  return `/tarjas/panel?fecha=${toISODate(start)}`;
};

export function AppSidebar() {
  const hasDashboard = useHasDashboard();
  const resources = useResourceDefinitions();
  const { openMobile, setOpenMobile } = useSidebar();

  const handleItemClick = () => {
    if (openMobile) {
      setOpenMobile(false);
    }
  };

  const constructoraResources = useMemo(
    () => CONSTRUCTORA_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );
  const comprasResources = useMemo(
    () => COMPRAS_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );
  const cashFlowResources = useMemo(
    () => CASHFLOW_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );
  const erpResources = useMemo(
    () => ERP_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );

  const operationsResources = useMemo(
    () => OPERATIONS_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );

  const adminResources = useMemo(
    () => ADMIN_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );

  const configResources = useMemo(
    () => CONFIG_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );

  const crmResources = useMemo(
    () => CRM_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );
  const inmobiliariaResources = useMemo(
    () => INMOBILIARIA_RESOURCES.filter((name) => resources[name]?.hasList),
    [resources],
  );

  const groupedNames = useMemo(
    () =>
      new Set<ResourceName>([
        ...constructoraResources,
        ...comprasResources,
        ...cashFlowResources,
        ...erpResources,
        ...ERP_SETUP_RESOURCES,
        ...ERP_ADMIN_RESOURCES,
        ...operationsResources,
        ...inmobiliariaResources,
        ...adminResources,
        ...configResources,
        ...crmResources,
        ...CRM_SETUP_RESOURCES,
        ...CRM_CATALOG_RESOURCES,
      ]),
    [
      constructoraResources,
      comprasResources,
      cashFlowResources,
      erpResources,
      operationsResources,
      inmobiliariaResources,
      adminResources,
      configResources,
      crmResources,
    ],
  );
  const otherResources = useMemo(
    () =>
      Object.keys(resources)
        .filter((name) => resources[name].hasList)
        .filter((name) => !groupedNames.has(name))
        .filter((name) => !HIDDEN_RESOURCES.includes(name)),
    [resources, groupedNames],
  );

  const [constructoraOpen, setConstructoraOpen] = useState(false);
  const [comprasOpen, setComprasOpen] = useState(false);
  const [cashFlowOpen, setCashFlowOpen] = useState(false);
  const [erpOpen, setErpOpen] = useState(false);
  const [operationsOpen, setOperationsOpen] = useState(false);
  const [inmobiliariaOpen, setInmobiliariaOpen] = useState(false);
  const [crmOpen, setCrmOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [configOpen, setConfigOpen] = useState(false);

  return (
    <Sidebar
      variant="floating"
      collapsible="icon"
      className="p-1.5 2xl:p-2 group-data-[collapsible=icon]:w-[calc(var(--sidebar-width-icon)+(--spacing(3))+2px)] 2xl:group-data-[collapsible=icon]:w-[calc(var(--sidebar-width-icon)+(--spacing(4))+2px)]"
    >
      <SidebarHeader className={SIDEBAR_ROOT_CLASSNAME}>
        <SidebarMenu className={SIDEBAR_MENU_CLASSNAME}>
          <SidebarMenuItem>
            <SidebarMenuButton
              asChild
              className="data-[slot=sidebar-menu-button]:!h-8 data-[slot=sidebar-menu-button]:!gap-2 data-[slot=sidebar-menu-button]:!px-2 data-[slot=sidebar-menu-button]:!py-1.5 2xl:data-[slot=sidebar-menu-button]:!h-9 2xl:data-[slot=sidebar-menu-button]:!px-2.5"
            >
              <Link to="/">
                <Shell className="!size-4 2xl:!size-5" />
                <span className="text-sm font-semibold 2xl:text-base">WCL</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent className="gap-1.5 2xl:gap-2">
        <SidebarGroup className={SIDEBAR_ROOT_CLASSNAME}>
          <SidebarGroupContent>
            <SidebarMenu className={SIDEBAR_MENU_CLASSNAME}>
              {hasDashboard ? (
                <DashboardMenuItem onClick={handleItemClick} />
              ) : null}

              {constructoraResources.length > 0 ? (
                <GroupMenuItem
                  label="Constructora"
                  icon={Building2}
                  isOpen={constructoraOpen}
                  onToggle={() => setConstructoraOpen((open) => !open)}
                >
                  {constructoraResources
                    .filter((name) => name === "proy-financial-dashboard")
                    .map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                    ))}
                  <SidebarCustomMenuItem
                    label="Presupuesto"
                    to="/erp/presupuestos/panel"
                    icon={Wallet}
                    onClick={handleItemClick}
                  />
                  {constructoraResources.includes("tarjas") ? (
                    <SidebarCustomMenuItem
                      label="Tarjas"
                      to={getCurrentTarjaPanelUrl()}
                      icon={ClipboardCheck}
                      onClick={handleItemClick}
                    />
                  ) : null}
                  {constructoraResources
                    .filter(
                      (name) =>
                        name !== "proy-financial-dashboard" &&
                        name !== "tarjas",
                    )
                    .map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                    ))}
                  <SidebarCustomMenuItem
                    label="Setup"
                    to="/constructora/setup"
                    icon={Settings}
                    onClick={handleItemClick}
                  />
                </GroupMenuItem>
              ) : null}

              {operationsResources.length > 0 ? (
                <GroupMenuItem
                  label="Operaciones"
                  icon={FileText}
                  isOpen={operationsOpen}
                  onToggle={() => setOperationsOpen((open) => !open)}
                >
                  {operationsResources.map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                  ))}
                </GroupMenuItem>
              ) : null}

              {inmobiliariaResources.length > 0 ? (
                <GroupMenuItem
                  label="Inmobiliaria"
                  icon={Home}
                  isOpen={inmobiliariaOpen}
                  onToggle={() => setInmobiliariaOpen((open) => !open)}
                >
                  {inmobiliariaResources.includes("propiedades-dashboard") ? (
                    <ResourceSubMenuItem
                      key="propiedades-dashboard"
                      name="propiedades-dashboard"
                      onClick={handleItemClick}
                    />
                  ) : null}
                  {inmobiliariaResources.includes("propiedades") ? (
                    <ResourceSubMenuItem
                      key="propiedades"
                      name="propiedades"
                      onClick={handleItemClick}
                    />
                  ) : null}
                  <SidebarCustomMenuItem
                    label="Calculadora"
                    to="/calculadora-financiera"
                    icon={Calculator}
                    onClick={handleItemClick}
                  />
                  {inmobiliariaResources.includes("propiedades-config") ? (
                    <ResourceSubMenuItem
                      key="propiedades-config"
                      name="propiedades-config"
                      onClick={handleItemClick}
                    />
                  ) : null}
                  {inmobiliariaResources.includes("inmobiliaria-setup") ? (
                    <ResourceSubMenuItem
                      key="inmobiliaria-setup"
                      name="inmobiliaria-setup"
                      onClick={handleItemClick}
                    />
                  ) : null}
                </GroupMenuItem>
              ) : null}

              {crmResources.length > 0 || CRM_CUSTOM_LINKS.length > 0 ? (
                <GroupMenuItem
                  label="CRM"
                  icon={Handshake}
                  isOpen={crmOpen}
                  onToggle={() => setCrmOpen((open) => !open)}
                >
                  {crmResources.includes("dashboard-crm") ? (
                    <ResourceSubMenuItem
                      key="dashboard-crm"
                      name="dashboard-crm"
                      onClick={handleItemClick}
                    />
                  ) : null}
                  <SidebarCustomMenuItem
                    key="/crm/chat"
                    label="CRM Chat"
                    to="/crm/chat"
                    icon={MessageCircle}
                    onClick={handleItemClick}
                  />
                  {crmResources.includes("crm/oportunidades") ? (
                    <ResourceSubMenuItem
                      key="crm/oportunidades"
                      name="crm/oportunidades"
                      onClick={handleItemClick}
                    />
                  ) : null}
                  <SidebarCustomMenuItem
                    key="/crm/panel"
                    label="CRM Panel"
                    to="/crm/panel"
                    icon={LayoutGrid}
                    onClick={handleItemClick}
                  />
                  {crmResources
                    .filter((name) => name !== "crm/oportunidades" && name !== "dashboard-crm")
                    .map((name) => (
                      <ResourceSubMenuItem key={name} name={name} onClick={handleItemClick} />
                    ))}
                  <SidebarCustomMenuItem
                    label="Setup"
                    to="/crm/setup"
                    icon={Settings}
                    onClick={handleItemClick}
                  />
                  <SidebarCustomMenuItem
                    label="Admin"
                    to="/crm/admin"
                    icon={Users}
                    onClick={handleItemClick}
                  />
                  {CRM_BOTTOM_CUSTOM_LINKS.filter((link) => link.to !== "/calculadora-financiera").map((link) => (
                    <SidebarCustomMenuItem
                      key={link.to}
                      label={link.label}
                      to={link.to}
                      icon={link.icon}
                      onClick={handleItemClick}
                    />
                  ))}
                </GroupMenuItem>
              ) : null}
              {comprasResources.length > 0 ? (
                <GroupMenuItem
                  label="Compras"
                  icon={ShoppingCart}
                  isOpen={comprasOpen}
                  onToggle={() => setComprasOpen((open) => !open)}
                >
                  {comprasResources.map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                  ))}
                  <SidebarCustomMenuItem
                    label="Setup"
                    to="/po/setup"
                    icon={Settings}
                    onClick={handleItemClick}
                  />
                </GroupMenuItem>
              ) : null}
              {cashFlowResources.length > 0 ? (
                <GroupMenuItem
                  label="CashFlow"
                  icon={Wallet}
                  isOpen={cashFlowOpen}
                  onToggle={() => setCashFlowOpen((open) => !open)}
                >
                  <SidebarCustomMenuItem
                    label="Panel"
                    to="/erp/cash/panel"
                    icon={LayoutGrid}
                    onClick={handleItemClick}
                  />
                  <SidebarCustomMenuItem
                    label="Admin"
                    to="/cashflow/admin"
                    icon={ListChecks}
                    onClick={handleItemClick}
                  />
                  <SidebarCustomMenuItem
                    label="Setup"
                    to="/cashflow/setup"
                    icon={Settings}
                    onClick={handleItemClick}
                  />
                </GroupMenuItem>
              ) : null}
              {erpResources.length > 0 ? (
                <GroupMenuItem
                  label="ERP"
                  icon={Database}
                  isOpen={erpOpen}
                  onToggle={() => setErpOpen((open) => !open)}
                >
                  {erpResources.map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                  ))}
                  <SidebarCustomMenuItem label="Panel Mayor" to="/erp/libro-mayor/panel" icon={LayoutGrid} onClick={handleItemClick} />
                  <SidebarCustomMenuItem label="Estado patrimonial" to="/erp/estado-patrimonial" icon={LayoutGrid} onClick={handleItemClick} />
                  <SidebarCustomMenuItem label="Estado Resultado" to="/erp/estado-resultados" icon={LayoutGrid} onClick={handleItemClick} />
                  <SidebarCustomMenuItem
                    label="Admin"
                    to="/erp/admin"
                    icon={ListChecks}
                    onClick={handleItemClick}
                  />
                  <SidebarCustomMenuItem
                    label="Setup"
                    to="/erp/setup"
                    icon={Settings}
                    onClick={handleItemClick}
                  />
                </GroupMenuItem>
              ) : null}
              {adminResources.length > 0 ? (
                <GroupMenuItem
                  label="Administración"
                  icon={Building2}
                  isOpen={adminOpen}
                  onToggle={() => setAdminOpen((open) => !open)}
                >
                  {adminResources.map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                  ))}
                  <SidebarCustomMenuItem
                    label="Reporte Power BI"
                    to="/administracion/reporte-powerbi"
                    icon={LayoutGrid}
                    onClick={handleItemClick}
                  />
                </GroupMenuItem>
              ) : null}

              {configResources.length > 0 ? (
                <GroupMenuItem
                  label="Configuración"
                  icon={Settings}
                  isOpen={configOpen}
                  onToggle={() => setConfigOpen((open) => !open)}
                >
                  {configResources.map((name) => (
                    <ResourceSubMenuItem
                      key={name}
                      name={name}
                      onClick={handleItemClick}
                    />
                  ))}
                </GroupMenuItem>
              ) : null}

              {otherResources.map((name) => (
                <ResourceMenuItem
                  key={name}
                  name={name}
                  onClick={handleItemClick}
                />
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter />
    </Sidebar>
  );
}

export const DashboardMenuItem = ({ onClick }: { onClick?: () => void }) => {
  const label = "Home";
  const match = useMatch({ path: "/", end: true });
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        asChild
        isActive={!!match}
        className={SIDEBAR_MENU_BUTTON_CLASSNAME}
      >
        <Link to="/" onClick={onClick}>
          <House />
          {label}
        </Link>
      </SidebarMenuButton>
    </SidebarMenuItem>
  );
};

const GROUP_ICONS: Record<string, React.ComponentType> = {
  users: Users,
  departamentos: Building,
  "tipos-solicitud": FileStack,
  proveedores: Building2,
  "tipos-propiedad": Building,
  "tipos-operacion": Workflow,
  "proy-dashboard": LayoutGrid,
  "proy-financial-dashboard": TrendingUp,
  "proy-presupuestos": Wallet,
  "metodos-pago": FileText,
  proyectos: Kanban,
  articulos: Package,
  facturas: FileText,
  solicitudes: ClipboardList,
  recepciones: Truck,
  "orden-compra": ShoppingCart,
  tarjas: ClipboardCheck,
  "parte-diario": NotebookPen,
  "parte-diario-estados": ListChecks,
  "constructora/pedidos": ClipboardList,
  "erp/rubros": GitBranch,
  "erp/presupuestos": Wallet,
  nominas: Wallet,
};

export const ResourceMenuItem = ({
  name,
  onClick,
}: {
  name: string;
  onClick?: () => void;
}) => {
  const { canAccess, isPending } = useCanAccess({
    resource: name,
    action: "list",
  });
  const resources = useResourceDefinitions();
  const getResourceLabel = useGetResourceLabel();
  const createPath = useCreatePath();
  const to = createPath({
    resource: name,
    type: "list",
  });
  const match = useMatch({ path: to, end: false });

  if (isPending) {
    return <Skeleton className="h-8 w-full" />;
  }

  if (!resources || !resources[name] || !canAccess) return null;

  const Icon = resources[name].icon ?? GROUP_ICONS[name] ?? List;

  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        asChild
        isActive={!!match}
        className={SIDEBAR_MENU_BUTTON_CLASSNAME}
      >
        <Link to={to} state={{ _scrollToTop: true }} onClick={onClick}>
          {createElement(Icon)}
          {getResourceLabel(name, 2)}
        </Link>
      </SidebarMenuButton>
    </SidebarMenuItem>
  );
};

const GroupMenuItem = ({
  label,
  icon: Icon,
  isOpen,
  onToggle,
  children,
}: {
  label: string;
  icon: React.ComponentType;
  isOpen: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) => (
  <SidebarMenuItem>
    <SidebarMenuButton
      type="button"
      onClick={onToggle}
      className={cn(SIDEBAR_MENU_BUTTON_CLASSNAME, "justify-between")}
      isActive={isOpen}
    >
      <span className="flex items-center gap-2">
        {createElement(Icon)}
        {label}
      </span>
      <ChevronDown
        className={cn(
          "size-3.5 transition-transform 2xl:size-4",
          isOpen ? "" : "-rotate-90",
        )}
      />
    </SidebarMenuButton>
  {isOpen ? <SidebarMenuSub className={SIDEBAR_SUBMENU_CLASSNAME}>{children}</SidebarMenuSub> : null}
  </SidebarMenuItem>
);

const ResourceSubMenuItem = ({
  name,
  onClick,
}: {
  name: string;
  onClick?: () => void;
}) => {
  const { canAccess, isPending } = useCanAccess({
    resource: name,
    action: "list",
  });
  const resources = useResourceDefinitions();
  const getResourceLabel = useGetResourceLabel();
  const createPath = useCreatePath();
  const to = createPath({
    resource: name,
    type: "list",
  });
  const match = useMatch({ path: to, end: false });

  if (isPending) {
    return (
      <SidebarMenuSubItem>
        <Skeleton className="h-6 w-full" />
      </SidebarMenuSubItem>
    );
  }

  if (!resources || !resources[name] || !canAccess) return null;

  const Icon = resources[name].icon ?? GROUP_ICONS[name] ?? List;

  return (
    <SidebarMenuSubItem>
      <SidebarMenuSubButton
        asChild
        isActive={!!match}
        size="sm"
        className={SIDEBAR_SUBMENU_BUTTON_CLASSNAME}
      >
        <Link to={to} state={{ _scrollToTop: true }} onClick={onClick}>
          {createElement(Icon)}
          <span>{getResourceLabel(name, 2)}</span>
        </Link>
      </SidebarMenuSubButton>
    </SidebarMenuSubItem>
  );
};

const SidebarCustomMenuItem = ({
  label,
  to,
  icon,
  onClick,
}: {
  label: string;
  to: string;
  icon?: ComponentType;
  onClick?: () => void;
}) => {
  const match = useMatch({ path: to.split("?")[0], end: false });
  const IconComponent = icon ?? Settings;
  return (
    <SidebarMenuSubItem>
      <SidebarMenuSubButton
        asChild
        isActive={!!match}
        size="sm"
        className={SIDEBAR_SUBMENU_BUTTON_CLASSNAME}
      >
        <Link to={to} state={{ _scrollToTop: true }} onClick={onClick}>
          {createElement(IconComponent)}
          <span>{label}</span>
        </Link>
      </SidebarMenuSubButton>
    </SidebarMenuSubItem>
  );
};







"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { useGetList, useNotify } from "ra-core";
import { CheckCircle2, Circle, Database, LoaderCircle, MinusCircle, RefreshCw, Upload, XCircle } from "lucide-react";
import type { ErpEmpresa } from "@/app/resources/cashflow/empresas/model";
import type { ErpCashPeriodo } from "@/app/resources/cashflow/periodos/model";
import { CollapsibleSection } from "@/components/forms/collapsible-section";
import { CompactRadixSelect } from "@/components/forms/compact/compact-radix-select";
import { Confirm } from "@/components/confirm";
import { ResourceTitle } from "@/components/resource-title";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { apiUrl } from "@/lib/dataProvider";
import { REQUIRED_COMPANIES, getSyncStages, newAccountNumbers, observeSyncRun, stepLabel, syncElapsedTime, syncTimestamp, type ReceivedFiles, type SyncRun, type SyncStageState, type SyncType } from "./model";
import { SyncValidationLog } from "./validation-log";

const headers = (json = false) => ({ ...(json ? { "Content-Type": "application/json" } : {}),
  Authorization: `Bearer ${localStorage.getItem("auth_token") ?? ""}` });
class SyncRequestError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${apiUrl}/erp/sincronizaciones${path}`, {
    method: body ? "POST" : "GET", headers: headers(Boolean(body)),
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new SyncRequestError(typeof result?.detail === "string" ? result.detail : "No se pudo completar la operación", response.status);
  return (result?.resultado && result?.estado ? observeSyncRun(result as SyncRun) : result) as T;
}

const stageStateLabel: Record<SyncStageState, string> = {
  pending: "Pendiente", running: "En curso", complete: "Completado", omitted: "Omitido", error: "Error",
};
type ReopenScope = { periodo_desde: string; periodo_hasta: string; periodos: string[] };
type ReopenResult = ReopenScope & { estado: "COMPLETA" | "ERROR"; completados: { periodo: string }[]; pendientes: string[]; error: string | null };
type SyncParameters = { tipo: string; periodo: string; archivos: number[]; cotizacion_dolar: string; cerrar_periodo: boolean };
type SyncConfirmation = { periodo_desde: string; periodo_hasta: string; parametros: SyncParameters; estado_periodo: string };
const stageIcon = (state: SyncStageState) => {
  if (state === "complete") return <CheckCircle2 aria-hidden="true" className="size-4 shrink-0 text-emerald-600" />;
  if (state === "running") return <LoaderCircle aria-hidden="true" className="size-4 shrink-0 animate-spin text-primary" />;
  if (state === "error") return <XCircle aria-hidden="true" className="size-4 shrink-0 text-destructive" />;
  if (state === "omitted") return <MinusCircle aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />;
  return <Circle aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />;
};

export const ErpSincronizarPage = () => {
  const notify = useNotify();
  const queryClient = useQueryClient();
  const { data: companies = [] } = useGetList<ErpEmpresa>("erp/empresas", {
    pagination: { page: 1, perPage: 200 }, sort: { field: "empresa_nombre", order: "ASC" }, filter: {},
  });
  const { data: periods = [], isPending: periodsPending, refetch: refreshPeriods } = useGetList<ErpCashPeriodo>("erp/cash/periodos", {
    pagination: { page: 1, perPage: 200 }, sort: { field: "fecha_periodo", order: "ASC" }, filter: {},
  });
  const selected = periods.find((p) => p.estado === "EN_CIERRE") ?? periods.find((p) => p.estado === "ABIERTO");
  const period = selected?.fecha_periodo?.slice(0, 7) ?? "";
  const [periodToReopen, setPeriodToReopen] = useState<string | null>(null);
  const [reopening, setReopening] = useState(false);
  const [reopenScope, setReopenScope] = useState<ReopenScope | null>(null);
  const [reopenUntil, setReopenUntil] = useState<string | null>(null);
  const [reopenError, setReopenError] = useState<string | null>(null);
  const [reopenResult, setReopenResult] = useState<ReopenResult | null>(null);
  const reopenValidation = useRef(0);
  const [rate, setRate] = useState("");
  const [files, setFiles] = useState<Record<number, ReceivedFiles>>({});
  const [uploadingFile, setUploadingFile] = useState<string | null>(null);
  const uploadLock = useRef(false);
  const executionLock = useRef(false);
  const uploading = uploadingFile !== null;
  const [actionType, setActionType] = useState<SyncType | "CERRAR">("COMPLETA");
  const closePeriod = actionType === "CERRAR";
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadStage, setUploadStage] = useState<"preparing" | "uploading" | "saving">("preparing");
  const [pendingAction, setPendingAction] = useState<"validating" | "starting" | "resuming" | null>(null);
  const preparing = pendingAction !== null;
  const [previewTracking, setPreviewTracking] = useState(false);
  const [validationState, setValidationState] = useState<"pending" | "complete" | "error">("pending");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [confirmScope, setConfirmScope] = useState<SyncConfirmation | null>(null);
  const [job, setJob] = useState<SyncRun | null>(null);
  const [previousJob, setPreviousJob] = useState<SyncRun | null>(null);
  const [timerNow, setTimerNow] = useState(() => Date.now());
  const [loadError, setLoadError] = useState<string | null>(null);
  const [filesError, setFilesError] = useState<string | null>(null);
  const previousState = useRef<string | null>(null);
  const refreshedCompletedJob = useRef<number | null>(null);
  const busy = Boolean(job && ["PENDIENTE", "EJECUTANDO", "ERROR"].includes(job.estado));
  const editingDisabled = preparing || Boolean(confirmScope) || Boolean(periodToReopen) || reopening || job?.estado === 'EJECUTANDO' || job?.estado === 'PENDIENTE';
  const currentMonth = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Argentina/Buenos_Aires",
    year: "numeric", month: "2-digit" }).formatToParts(new Date());
  const todayMonth = `${currentMonth.find((p) => p.type === "year")?.value}-${currentMonth.find((p) => p.type === "month")?.value}`;
  const canClose = Boolean(period && period < todayMonth);
  const defaultRate = [...periods].filter((p) => p.fecha_periodo.slice(0, 7) <= period && Number(p.cotizacion_dolar) > 0)
    .sort((a, b) => b.fecha_periodo.localeCompare(a.fecha_periodo))[0]?.cotizacion_dolar;
  const validRate = rate.trim() !== "" && Number.isFinite(Number(rate)) && Number(rate) > 0;

  useEffect(() => {
    setRate(String(defaultRate ?? ""));
  }, [period, defaultRate]);
  useEffect(() => {
    let disposed = false;
    void request<ReceivedFiles[]>("/archivos").then((received) => {
      if (!disposed) setFiles(Object.fromEntries(received.map((file) => [file.empresa_id, file])));
    }).catch((error) => { if (!disposed) setFilesError(String(error)); });
    return () => { disposed = true; };
  }, []);
  useEffect(() => {
    let disposed = false;
    const refresh = async () => {
      try { const result = await request<SyncRun | null>("/ultima"); if (!disposed) { setJob(result); setLoadError(null); } }
      catch (error) { if (!disposed) setLoadError(error instanceof Error ? error.message : "No se pudo consultar la ejecución"); }
    };
    void refresh(); const timer = setInterval(() => void refresh(), 3000);
    return () => { disposed = true; clearInterval(timer); };
  }, []);
  useEffect(() => {
    if (job?.estado === "COMPLETA" && previousState.current === "EJECUTANDO") {
      notify("Sincronización ERP completada. Cash actualizado.", { type: "success" });
    }
    if (job?.estado === "COMPLETA" && refreshedCompletedJob.current !== job.id) {
      refreshedCompletedJob.current = job.id;
      for (const key of ["erp/cash/periodos", "erp-cash-panel", "cash-projection-horizon"]) void queryClient.invalidateQueries({ queryKey: [key] });
    }
    previousState.current = job?.estado ?? null;
  }, [job, notify, queryClient]);
  useEffect(() => {
    if (job?.estado !== "PENDIENTE" && job?.estado !== "EJECUTANDO") return;
    setTimerNow(Date.now());
    const timer = setInterval(() => setTimerNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [job?.id, job?.estado]);
  const activeJobId = job?.estado === "PENDIENTE" || job?.estado === "EJECUTANDO" ? job.id : null;
  useEffect(() => {
    if (job?.estado === "COMPLETA" || job?.estado === "ERROR") setPreviousJob(job);
  }, [job]);
  const lastExecution = activeJobId !== null ? job?.anterior ?? previousJob : job;
  const lastStarts = Object.values(lastExecution?.resultado.tiempos ?? {}).flat()
    .map((attempt) => syncTimestamp(attempt.inicio)).filter(Number.isFinite);
  const lastStartedAt = lastStarts.length ? Math.min(...lastStarts) : syncTimestamp(lastExecution?.created_at);
  const lastExecutionDate = Number.isFinite(lastStartedAt) ? new Intl.DateTimeFormat("es-AR", {
    timeZone: "America/Argentina/Buenos_Aires", day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).format(new Date(lastStartedAt)) : null;

  const companyName = (id: number) => companies.find((c) => Number(c.empresa_id) === id)?.empresa_nombre ?? `Empresa ${id}`;
  const upload = async (company: number, kind: "diario" | "pendientes", file: File) => {
    if (uploadLock.current) return;
    uploadLock.current = true;
    setUploadingFile(`${company}-${kind}`); setUploadStage("preparing"); setUploadProgress(null);
    try {
      const data = new FormData(); data.append("empresa_id", String(company));
      if (file.size > (kind === "diario" ? 80 : 5) * 1024 * 1024) throw new Error(`El archivo supera el máximo de ${kind === "diario" ? 80 : 5} MB`);
      // La compresión de transporte permite recibir los CSV completos en Cloud Run.
      if (kind === "diario") {
        const compressed = await new Response(file.stream().pipeThrough(new CompressionStream("gzip"))).blob();
        if (compressed.size > 24 * 1024 * 1024) throw new Error("El Diario supera el tamaño admitido para la subida");
        data.append("diario", compressed, file.name);
        data.append("diario_comprimido", "true");
      } else data.append("pendientes", file);
      setUploadStage("uploading"); setUploadProgress(0);
      const received = await new Promise<ReceivedFiles>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.upload.onprogress = (progress) => {
          if (progress.lengthComputable) setUploadProgress(Math.round(progress.loaded / progress.total * 100));
        };
        xhr.upload.onload = () => { setUploadStage("saving"); setUploadProgress(null); };
        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300 && xhr.response) resolve(xhr.response as ReceivedFiles);
          else reject(new Error(typeof xhr.response?.detail === "string" ? xhr.response.detail : "No se pudieron subir los archivos"));
        };
        xhr.onerror = () => reject(new Error("Se interrumpió la conexión al subir los archivos. Volvé a intentarlo."));
        xhr.onabort = () => reject(new Error("Se canceló la subida de archivos"));
        xhr.open("POST", `${apiUrl}/erp/sincronizaciones/archivos`);
        xhr.responseType = "json";
        for (const [name, value] of Object.entries(headers())) xhr.setRequestHeader(name, value);
        xhr.send(data);
      });
      setFiles((current) => ({ ...current, [company]: received }));
      setFilesError(null);
      notify("Archivo guardado. Para aplicar sus datos, ejecutá la actualización.", { type: "info" });
    } catch (error) { notify(error instanceof Error ? error.message : "Error al subir archivos", { type: "error" }); }
    finally { uploadLock.current = false; setUploadingFile(null); setUploadProgress(null); }
  };
  const payload = (action = actionType) => ({ tipo: action === "PENDIENTES" ? "PENDIENTES" : "COMPLETA", periodo: period, archivos: [...REQUIRED_COMPANIES], cotizacion_dolar: rate, cerrar_periodo: action === "CERRAR" });
  const prepare = async (tipo: SyncType | "CERRAR") => {
    if (executionLock.current) return;
    executionLock.current = true;
    const parameters = payload(tipo);
    setConfirmScope({ periodo_desde: parameters.periodo, periodo_hasta: parameters.periodo,
      parametros: parameters, estado_periodo: selected?.estado.replaceAll("_", " ") ?? "Sin estado" });
    setActionType(tipo);
    setPendingAction("validating"); setPreviewTracking(true); setValidationState("pending"); setValidationError(null);
    try {
      if (!validRate) throw new Error("Ingresá una cotización USD mayor que cero.");
      const scope = await request<{ periodo_desde: string; periodo_hasta: string }>("/alcance", parameters);
      setConfirmScope((current) => current ? { ...current, ...scope } : null);
      setValidationState("complete");
    }
    catch (error) {
      const message = error instanceof Error ? error.message : "Configuración inválida";
      setValidationState("error"); setValidationError(message);
      void refreshPeriods();
    }
    finally { executionLock.current = false; setPendingAction(null); }
  };
  const start = async () => {
    if (executionLock.current || !confirmScope || validationState !== "complete" || validationError) return;
    executionLock.current = true;
    setPendingAction("starting");
    try {
      setJob(await request(job?.estado === 'ERROR' ? `/${job.id}/reemplazar` : "", confirmScope.parametros));
      setConfirmScope(null); setPreviewTracking(false);
    }
    catch (error) {
      setValidationState("error");
      setValidationError(error instanceof Error ? error.message : "No se pudo iniciar la sincronización");
      void refreshPeriods();
    }
    finally { executionLock.current = false; setPendingAction(null); }
  };
  const retry = async () => {
    if (!job || executionLock.current) return;
    executionLock.current = true;
    setPendingAction("resuming"); setPreviewTracking(false); try { setJob(await request(`/${job.id}/reanudar`, {})); }
    catch (error) { if (!await showActiveSync(error)) notify(error instanceof Error ? error.message : "No se pudo reanudar", { type: "error" }); }
    finally { executionLock.current = false; setPendingAction(null); }
  };
  const showActiveSync = async (error: unknown) => {
    if (!(error instanceof SyncRequestError) || error.status !== 409) return false;
    try {
      const active = await request<SyncRun | null>("/ultima");
      if (!active || !["PENDIENTE", "EJECUTANDO"].includes(active.estado)) return false;
      setJob(active); setPreviewTracking(false); setValidationError(null); setLoadError(null);
      return true;
    } catch { return false; }
  };
  const loadReopenScope = async (from?: string) => {
    const validation = ++reopenValidation.current;
    setReopenScope(null); setReopenError(null);
    try {
      const scope = await request<ReopenScope>(`/reapertura/alcance${from ? `?periodo_desde=${encodeURIComponent(from)}` : ""}`);
      if (validation !== reopenValidation.current) return;
      setPeriodToReopen(scope.periodo_desde); setReopenScope(scope); setReopenUntil(scope.periodo_hasta);
    } catch (error) {
      if (validation === reopenValidation.current) setReopenError(error instanceof Error ? error.message : "No se pudo validar la reapertura");
    }
  };
  const openReopen = () => {
    setPeriodToReopen("2026-01"); setReopenResult(null); setReopenUntil(null);
    void loadReopenScope();
  };
  const reopen = async () => {
    if (!reopenScope || reopening || executionLock.current) return;
    executionLock.current = true;
    setReopening(true);
    try {
      const result = await request<ReopenResult>("/reapertura", { periodo_desde: reopenScope.periodo_desde, periodo_hasta: reopenScope.periodo_hasta });
      setReopenResult(result);
      await refreshPeriods();
      for (const key of ["erp-cash-panel", "cash-projection-horizon"]) void queryClient.invalidateQueries({ queryKey: [key] });
      setPreviewTracking(false); setValidationState("pending"); setValidationError(null);
      if (result.estado === "COMPLETA") notify("Períodos reabiertos. Ya podés sincronizar desde el primero.", { type: "success" });
    } catch (error) {
      setReopenError(error instanceof Error ? error.message : "No se pudieron reabrir los períodos");
      setReopenScope(null);
    } finally { executionLock.current = false; setReopening(false); }
  };
  const trackedJob = previewTracking ? null : job;
  const createdAccountNumbers = newAccountNumbers(trackedJob);
  const newPendingFilter = { nro_cuenta: createdAccountNumbers, estado_clasificacion: "PENDIENTE" };
  const { total: pendingAccountCount = 0 } = useGetList("erp/cuentas", {
    pagination: { page: 1, perPage: 1 }, sort: { field: "nro_cuenta", order: "ASC" }, filter: newPendingFilter,
  }, { enabled: createdAccountNumbers.length > 0, refetchOnMount: "always", refetchOnWindowFocus: true });
  const completeSteps = Object.keys(trackedJob?.resultado.pasos ?? {});
  const scopeFrom = trackedJob?.periodo_desde ?? confirmScope?.periodo_desde ?? period;
  const scopeTo = trackedJob?.periodo_hasta ?? confirmScope?.periodo_hasta ?? period;
  const budgetPeriods = [...new Set([scopeFrom, scopeTo].filter(Boolean))];
  const onlyPending = (trackedJob?.tipo ?? actionType) === "PENDIENTES";
  const visibleSteps = ["validar", ...(!onlyPending ? [...(!trackedJob || trackedJob.fuente === "GCS" ? ["lectura"] : []), "preparar", ...REQUIRED_COMPANIES.map((id) => `libros:${id}`), "clasificar",
    "libros-completos", "icc", ...budgetPeriods.map((month) => `presupuesto:${month}`)] : []), "pendientes", "cash"];
  const stages = getSyncStages(trackedJob, budgetPeriods, {
    running: pendingAction === "validating", complete: validationState === "complete",
    error: previewTracking && validationState === "error", starting: pendingAction === "starting", tipo: actionType === "PENDIENTES" ? "PENDIENTES" : "COMPLETA",
  });
  const stepComplete = (key: string) => key === "validar" ? Boolean(trackedJob) || validationState === "complete"
    : key === "pendientes" ? completeSteps.filter((step) => step.startsWith("pendientes:")).length === REQUIRED_COMPANIES.length
    : completeSteps.includes(key);
  const stepActive = (key: string) => key === "validar" ? pendingAction === "validating"
    : Boolean(trackedJob && (trackedJob.etapa === key || (key === "pendientes" && trackedJob.etapa.startsWith("pendientes:"))));
  const uploadField = (id: number, kind: "diario" | "pendientes") => {
    const name = kind === "diario" ? files[id]?.nombre_diario : files[id]?.nombre_pendientes;
    const date = files[id]?.[kind]?.actualizado_en;
    const active = uploadingFile === `${id}-${kind}`;
    const inputId = `erp-file-${id}-${kind}`;
    const label = kind === "diario" ? "Diario operativo" : "Pendientes";
    const uploadLabel = kind === "pendientes" || name ? "Reemplazar" : "Subir";
    return <div className="min-w-0 space-y-1">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <div className="min-w-0 flex-1 text-xs text-muted-foreground">
          <div className="truncate" title={name ?? undefined}>{name ?? "Sin archivo"}</div>
          {date && <div>{new Date(date).toLocaleString()}</div>}
        </div>
        <input id={inputId} type="file" accept=".csv" className="sr-only" disabled={editingDisabled || uploading}
          aria-label={`${uploadLabel} ${label} de ${companyName(id)}`}
          onChange={(event) => { const file = event.currentTarget.files?.[0]; event.currentTarget.value = ""; if (file) void upload(id, kind, file); }} />
        <Button size="sm" variant="outline" className="!h-6 !gap-1 !px-2 text-[11px] shadow-none" disabled={editingDisabled || uploading}
          onClick={() => document.getElementById(inputId)?.click()} aria-label={`${uploadLabel} ${label} de ${companyName(id)}`}>
          <Upload className="size-3" />{uploadLabel}
        </Button>
      </div>
      {active && <div className="space-y-1" aria-busy="true">
        <p id={`${inputId}-status`} className="text-xs text-muted-foreground" role="status">
          {uploadStage === "preparing" ? (kind === "diario" ? "Comprimiendo CSV…" : "Preparando CSV…") : uploadStage === "saving" ? "Guardando archivo…" : `Subiendo · ${uploadProgress ?? 0}%`}
        </p>
        <progress className="block h-2 w-full accent-primary" max={100} value={uploadProgress ?? undefined} aria-labelledby={`${inputId}-status`} />
      </div>}
    </div>;
  };
  return (
    <div className="@container mx-auto flex w-full max-w-[1200px] flex-col gap-3 p-2 sm:p-3">
      <header className="flex flex-wrap items-center gap-x-5 gap-y-1">
        <ResourceTitle icon={Database} text="Sincronizar ERP" className="gap-2 text-lg" iconWrapperClassName="size-9 rounded-xl" iconClassName="size-5" />
      </header>
      {(loadError || filesError) && <Alert variant="destructive"><AlertTitle>No se pudo consultar la sincronización</AlertTitle><AlertDescription>{filesError ?? loadError}</AlertDescription></Alert>}
      <Card className="gap-2 py-3"><CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2 px-3 sm:px-4">
        <CardTitle className="text-sm">Documentos por empresa</CardTitle>
      </CardHeader><CardContent className="space-y-3 px-3 sm:px-4">
        <div className="hidden grid-cols-[120px_minmax(0,1fr)_minmax(0,1fr)] gap-4 border-b px-2 pb-2 text-sm font-semibold text-foreground @min-[640px]:grid">
          <span>Empresa</span><span>Diario operativo</span><span>Pendientes</span>
        </div>
        <div className="divide-y">
          {REQUIRED_COMPANIES.map((id) => <div key={id} className="grid items-center gap-3 py-2 @min-[640px]:grid-cols-[120px_minmax(0,1fr)_minmax(0,1fr)] @min-[640px]:gap-4">
            <div className="truncate px-2 text-xs font-normal text-muted-foreground" title={companyName(id)}>{id} · {companyName(id)}</div>
            <div className="flex min-w-0 flex-col justify-center rounded-md bg-muted/40 p-2 @min-[640px]:self-stretch">
              <div className="mb-1 text-sm font-semibold @min-[640px]:hidden">Diario operativo</div>
              {uploadField(id, "diario")}
            </div>
            <div className="flex min-w-0 flex-col justify-center rounded-md bg-muted/40 p-2 @min-[640px]:self-stretch">
              <div className="mb-1 text-sm font-semibold @min-[640px]:hidden">Pendientes</div>
              {uploadField(id, "pendientes")}
            </div>
          </div>)}
        </div>
      </CardContent></Card>
      <Card className="gap-2 py-3"><CardHeader className="flex flex-row flex-wrap items-center gap-2 px-3 sm:px-4">
        <CardTitle className="text-sm">Ejecutar</CardTitle>
        <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={openReopen}
          disabled={editingDisabled || busy || uploading || periodsPending}>Reabrir períodos</Button>
        <div className="ml-auto flex flex-col items-end gap-1">
          <div className="flex items-center gap-2">{job && <span className="text-xs text-muted-foreground">#{job.id}</span>}
            <Badge variant="outline">{pendingAction === "validating" ? "VALIDANDO" : job?.estado ?? "SIN EJECUCIÓN"}</Badge></div>
          <div className="text-right text-[11px] text-muted-foreground">
            {lastExecution ? <>Última ejecución · #{lastExecution.id} · {lastExecutionDate ?? "Fecha no registrada"} · <span className="font-mono">{lastStarts.length ? syncElapsedTime(lastExecution, timerNow) : "Duración no registrada"}</span></>
              : job ? "Sin ejecución anterior registrada" : "Consultando última ejecución…"}
          </div>
        </div>
      </CardHeader><CardContent className="space-y-3 px-3 sm:px-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex flex-wrap items-end gap-4 rounded-md border bg-muted/30 px-3 py-2">
          <div className="space-y-1">
            <div className="text-xs text-muted-foreground">Período</div>
            <div className="flex h-8 items-center gap-2">
              <span className="text-xs">{periodsPending ? "Consultando…" : period || "Sin período"}</span>
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-muted-foreground">Estado</div>
            <div className="flex h-8 items-center text-xs">{selected?.estado.replaceAll("_", " ") ?? "—"}</div>
          </div>
          <label className="space-y-1 text-xs text-muted-foreground">Cotización USD *
            <Input className="mt-1 h-8 w-28 text-foreground" value={rate} onChange={(e) => setRate(e.target.value)} inputMode="decimal"
              disabled={editingDisabled} required aria-required="true" aria-invalid={rate !== "" && !validRate} aria-label="Cotización USD" />
          </label>
          <div className="space-y-1">
            <div className="text-xs text-muted-foreground">Tipo de ejecución</div>
            <div className="flex h-8 items-center">
              <CompactRadixSelect label={false} className="w-36" triggerClassName="!h-7 !min-h-7 !px-2 !py-1 !text-xs" value={actionType} disabled={editingDisabled || uploading}
                choices={[{ id: "COMPLETA", name: "Completa" }, { id: "PENDIENTES", name: "Solo pendientes" }, { id: "CERRAR", name: "Cerrar" }]}
                onChange={(value) => setActionType(value as SyncType | "CERRAR")} />
            </div>
          </div>
          </div>
          <div className="flex flex-col items-center gap-1">
          <Button size="sm" onClick={() => void prepare(actionType)}
            disabled={busy || editingDisabled || uploading || Boolean(loadError || filesError) || !period || !validRate
              || (closePeriod && !canClose)
              || (actionType === "PENDIENTES" && !REQUIRED_COMPANIES.some((id) => files[id]?.nombre_pendientes))}>
            <RefreshCw className={`size-4 ${preparing ? "animate-spin" : ""}`} />
            {pendingAction === "validating" ? "Validando…" : pendingAction === "starting" ? "Iniciando…" : pendingAction === "resuming" ? "Reanudando…" : "Sincronizar"}
          </Button>
          <div className="text-xs text-muted-foreground" role="timer" aria-label="Tiempo de ejecución" aria-live="off">
            Tiempo <span className="font-mono tabular-nums">{syncElapsedTime(trackedJob, timerNow)}</span>
          </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t pt-2" role="status">
        {trackedJob && <span className="text-xs text-muted-foreground">{scopeFrom === scopeTo ? scopeFrom : `${scopeFrom} → ${scopeTo}`}</span>}
        {!trackedJob && preparing && <span className="text-xs text-muted-foreground">{pendingAction === "validating" ? "Validando…" : pendingAction === "resuming" ? "Reanudando…" : "Iniciando…"}</span>}
        <ol className="flex flex-wrap items-center gap-x-4 gap-y-2" aria-label="Etapas de sincronización">
          {stages.map((stage) => <li key={stage.key} aria-label={`${stage.label}: ${stageStateLabel[stage.state]}`} aria-current={stage.state === "running" ? "step" : undefined}
            title={`${stage.label}: ${stageStateLabel[stage.state]}`}
            className={`flex items-center gap-1.5 text-xs ${stage.state === "running" ? "font-medium text-primary" : stage.state === "error" ? "text-destructive" : "text-muted-foreground"}`}>
            {stageIcon(stage.state)}
            <span>{stage.label}{stage.state === "omitted" ? " · omitido" : ""}</span>
          </li>)}
        </ol>
        </div>
        <CollapsibleSection title={detailsOpen ? "Ocultar detalle" : "Ver detalle"} variant="ghost" contentPadding="none"
          className="gap-2 py-0 [&_h3]:text-xs" headerContentPosition="inline" open={detailsOpen} onToggle={setDetailsOpen}>
        <div className="grid gap-x-4 gap-y-2 px-1 @min-[480px]:grid-cols-2 @min-[900px]:grid-cols-3">
        {visibleSteps.map((key) => <div key={key} className="flex min-w-0 items-start gap-2 text-xs">
          {stepComplete(key) ? <CheckCircle2 aria-label="Completado" className="size-4 shrink-0 text-emerald-600" />
            : (key === "validar" && previewTracking && validationState === "error") || (stepActive(key) && trackedJob?.estado === "ERROR") ? <XCircle aria-label="Error" className="size-4 shrink-0 text-destructive" />
            : stepActive(key) && (pendingAction === "validating" || trackedJob?.estado === "EJECUTANDO") ? <LoaderCircle aria-label="En curso" className="size-4 shrink-0 animate-spin" />
            : <Circle aria-label="Pendiente" className="size-4 shrink-0 text-muted-foreground" />}
          {key === "validar" ? "Validar configuración y archivos" : key === "pendientes" ? "Actualizar pendientes por empresa" : stepLabel(key)}{key === "pendientes" && stages.find((stage) => stage.key === "pendientes")?.state === "omitted" ? " · omitido" : ""}
        </div>)}
        </div>
        </CollapsibleSection>
        {trackedJob?.error && <Alert variant="destructive"><AlertTitle>El proceso se detuvo</AlertTitle><AlertDescription>{trackedJob.error}</AlertDescription></Alert>}
        <SyncValidationLog run={trackedJob} load={request} companyName={companyName} />
        {createdAccountNumbers.length > 0 && pendingAccountCount > 0 && <Alert><AlertTitle>Cuentas nuevas pendientes de clasificación</AlertTitle>
          <AlertDescription>Esta actualización dio de alta cuentas desde el CSV. Quedan {pendingAccountCount} pendientes de completar rubro, subrubro, análisis y los demás datos que no contiene el archivo, según corresponda.
            <Button size="sm" variant="outline" className="mt-2 w-fit" asChild>
              <Link to={{ pathname: "/erp/cuentas", search: `?${new URLSearchParams({ filter: JSON.stringify(newPendingFilter), page: "1" })}` }}>
                Ver cuentas nuevas pendientes de clasificación ({pendingAccountCount})
              </Link>
            </Button>
          </AlertDescription></Alert>}
        {job?.reintentable && <Button onClick={() => void retry()} disabled={preparing}>Reanudar desde el paso pendiente</Button>}
        {job?.estado === 'ERROR' && <Button variant="outline" onClick={() => void prepare(job.tipo ?? "COMPLETA")}
          disabled={preparing || uploading || !period}>Iniciar con archivos corregidos</Button>}
      </CardContent></Card>
      <Confirm isOpen={Boolean(periodToReopen)} loading={reopening} title="Reabrir períodos"
        confirm={reopening ? "Reabriendo…" : reopenResult ? "Finalizado" : "Confirmar reapertura"}
        cancel={reopenResult ? "Cerrar" : "Cancelar"} confirmColor="warning"
        confirmDisabled={!reopenScope || Boolean(reopenError || reopenResult)}
        onClose={() => { if (!reopening) { ++reopenValidation.current; setPeriodToReopen(null); } }} onConfirm={() => void reopen()}
        content={<div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-3 rounded-md border bg-muted/30 p-3">
            <div className="space-y-1"><div className="text-xs text-muted-foreground">Desde</div>
              <Input type="month" min="2026-01" max={reopenUntil ?? undefined} value={periodToReopen ?? ""}
                aria-label="Período desde" disabled={reopening || Boolean(reopenResult)}
                onChange={(event) => { setPeriodToReopen(event.target.value || "2026-01"); void loadReopenScope(event.target.value || "2026-01"); }} />
            </div>
            <div className="space-y-1"><div className="text-xs text-muted-foreground">Hasta · último procesado</div>
              <div className="flex h-9 items-center font-medium">{reopenUntil ?? "Consultando…"}</div>
            </div>
          </div>
          {!reopenResult && <p>Se eliminarán Diario, Mayor y reales Cash, y se limpiarán los reales contables del presupuesto. Los períodos quedarán ABIERTO y sin procesar. Se conservan presupuestos planificados, maestros y CSV.</p>}
          {reopenScope && !reopenResult && <p className="text-muted-foreground">{reopenScope.periodos.length} período(s). Orden: del último hacia el primero.</p>}
          {reopening && <p role="status" className="flex items-center gap-2"><LoaderCircle className="size-4 animate-spin" />Reabriendo períodos…</p>}
          {reopenError && <p role="alert" className="text-destructive">{reopenError}</p>}
          {reopenResult && <div role="status" className="space-y-2">
            <p>{reopenResult.completados.length ? `Reabiertos: ${reopenResult.completados.map((item) => item.periodo).join(", ")}.` : "No se reabrió ningún período."}</p>
            {reopenResult.estado === "ERROR" && <><p className="text-destructive">{reopenResult.error}</p><p>Pendientes: {reopenResult.pendientes.join(", ")}. Cerrá y volvé a abrir la reapertura para continuar.</p></>}
          </div>}
        </div>} />
      <Confirm isOpen={Boolean(confirmScope)} title="Confirmar sincronización ERP" loading={preparing}
        confirm={pendingAction === "starting" ? "Iniciando…" : "Confirmar sincronización"}
        confirmDisabled={validationState !== "complete" || Boolean(validationError)}
        onClose={() => { if (!preparing) { setConfirmScope(null); setPreviewTracking(false); setValidationError(null); setValidationState("pending"); } }}
        onConfirm={() => void start()}
        content={<div className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-3 rounded-md border bg-muted/30 p-3">
            <div><div className="text-xs text-muted-foreground">Período a procesar</div><div className="font-semibold">{confirmScope?.periodo_desde}</div>
              <div className="text-xs text-muted-foreground">{confirmScope?.estado_periodo}</div></div>
            <div><div className="text-xs text-muted-foreground">Operación</div><div className="font-medium">{confirmScope?.parametros.cerrar_periodo ? "Completa y cerrar" : confirmScope?.parametros.tipo === "PENDIENTES" ? "Solo pendientes" : "Completa"}</div>
              <div className="text-xs text-muted-foreground">Cotización USD: {confirmScope?.parametros.cotizacion_dolar}</div></div>
          </div>
          <div className="space-y-1"><div className="font-medium">Impacto</div>
            {confirmScope?.parametros.tipo === "PENDIENTES"
              ? <p>Se actualizarán los pendientes de las empresas con archivo disponible y Cash de {confirmScope.periodo_desde}{confirmScope.periodo_hasta !== confirmScope.periodo_desde ? ` a ${confirmScope.periodo_hasta}` : ""}. Se conservan Diario, Mayor y presupuesto. No se cerrarán períodos.</p>
              : <><p>Se actualizarán Diario, Mayor, ICC, presupuesto, pendientes disponibles y Cash para las empresas 1, 2 y 5. Si los CSV tienen movimientos del mes abierto siguiente, también se actualizará ese mes.</p>
                <p>{confirmScope?.parametros.cerrar_periodo ? `Al finalizar se cerrará únicamente ${confirmScope.periodo_desde}.` : "No se cerrarán períodos."}</p></>}
          </div>
          {pendingAction === "validating" && <p role="status" className="flex items-center gap-2 text-muted-foreground"><LoaderCircle className="size-4 animate-spin" />Validando período y archivos…</p>}
          {validationError && <Alert variant="destructive"><AlertTitle>No se puede confirmar</AlertTitle><AlertDescription className="space-y-2"><p>{validationError}</p><p>No se inició la sincronización. Cerrá este popup y revisá los parámetros actualizados.</p></AlertDescription></Alert>}
        </div>} />
    </div>
  );
};

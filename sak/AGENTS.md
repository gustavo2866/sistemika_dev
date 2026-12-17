# AGENTS.md

Instrucciones para agentes automatizados que trabajen en este repo.

## Alcance
- Este archivo vive en la raiz del repo y define convenciones generales.
- Actualizalo cuando cambien procesos, estructura o estandares del proyecto.

## Contenido sugerido
- Flujo de trabajo y herramientas preferidas.
- Convenciones de estilo (lint, formato, naming).
- Como ejecutar tests y builds.
- Rutas importantes del proyecto.

## Patrones
- CRUD backend: ver doc/patrones/crud_backend.md
- CRUD frontend: ver doc/patrones/crud_frontend.md
- Migraciones: ver doc/patrones/migraciones.md

## Despliegue Cloud Run
- Configuración de CPU, facturación y mínimos del agente v3 por ambiente: ver `doc/02-deployment/cloud-run-agente-v3.md`.
- El agente procesa mensajes después de responder al webhook; conservar CPU disponible fuera de solicitudes (`--no-cpu-throttling`) en los servicios que ejecutan este flujo.
- Verificar los mínimos del servicio y de la revisión y mantenerlos coherentes en los scripts y workflows de despliegue.

## Tests
- Por defecto, ejecutar tests focalizados segun los archivos modificados, no suites completas.
- Si el cambio afecta un flujo del agente, correr los tests especificos del subproceso y del componente tocado con `pytest ruta -k "caso1 or caso2"`.
- Para cambios en prompts o clientes LLM, correr los tests del prompt/cliente correspondiente y solo los casos funcionales directamente relacionados.
- No correr todo `backend/tests` ni archivos grandes completos salvo que el cambio toque persistencia, modelos compartidos, migraciones, resolucion de contexto, orquestador, o contratos usados por varios procesos.
- Si una suite completa falla por problemas ajenos al cambio, reportar el bloqueo y conservar la verificacion focalizada que si corresponda.

## Archivos de datos
- Los archivos historicos de Cash y nomina se encuentran en `backend/data/cash/`.
- Las exportaciones operativas del ERP se guardan localmente en `backend/data/erp/`; los CSV completos estan excluidos de Git.
- `backend/data/erp/ejemplo_diario_operativo.csv` es una muestra ficticia de formato, no un archivo para cargar en ambientes reales.
- Formato observado del diario operativo: Windows-1252, separador `;`, fechas `dd/mm/aaaa`, importes con coma decimal y signos originales. El archivo no incluye empresa: debe identificarse por separado.
- Conservar el orden de las 22 columnas y la columna final vacia. Hay dos encabezados `descrip`; no usar un diccionario por nombre que pierda una de esas columnas.
- El importador local esta implementado; ver el contrato de Actualizacion ERP indicado abajo.

## Componentes UI
- Priorizar componentes reutilizables de `frontend/src/components`.
- Si aplica, usar componentes del kit `shadcn admin`.
- Solo usar componentes de `shadcn/ui` como ultima instancia.
- Evitar crear componentes nuevos si ya existe uno reutilizable.

## Sincronizacion ERP
- Los reales contables de presupuesto incluyen solo cuentas vigentes de tipo Resultado imputadas al proyecto (empresas 1, 2 y 5), sin limitarse al subrubro Obras. Excluir Activo/Pasivo/Patrimonio y conservar planificados e ingresos manuales de gestion de cuentas Resultado.
- Contrato vigente: `doc/03-devs/sincronizacion_erp_desde_libros_locales.md`.
- Cargar CSV y ejecutar la sincronizacion son acciones independientes. Los nuevos CSV se guardan en el bucket GCP existente con nombres fijos por empresa; no agregar binarios a `erp_sync_archivos`, que conserva solo compatibilidad historica.
- Diario y pendientes se suben por separado desde la fila de cada empresa. Sin checkbox de inclusion: la pantalla importa los pendientes disponibles en GCP; la API conserva compatibilidad con seleccion explicita. Solo pendientes usa libros locales vigentes y reconstruye Cash; no reprocesa libros/ICC/presupuesto ni cierra periodos. La cotizacion es obligatoria: periodo seleccionado o ultimo anterior con valor; se confirma junto con Cash. Mantener seguimiento, exclusion y reintento.
- El preflight no recorre CSV. La lectura de ejecucion selecciona y valida los meses operativos una vez por empresa antes de modificar libros. Conservar el rollback mensual y la reanudacion de pasos confirmados.
- La reapertura de un periodo elimina Diario, Mayor y reales Cash del mes, limpia reales contables de presupuesto e invalida sus marcas de procesamiento en una sola transaccion; siempre deja ABIERTO. Solo la sincronizacion establece EN_CIERRE. Contrato: `doc/03-devs/reapertura_periodo_erp.md`. La validacion de que no existan periodos posteriores procesados, la exclusion y la confirmacion pertenecen al nivel superior. No modificar meses posteriores ni agregar cascadas.
- El popup Reabrir periodos coordina un rango desde enero de 2026 hasta el ultimo procesado calculado por el servidor. Ejecutar en orden descendente, con una transaccion por mes; ante un fallo detener y devolver completados y pendientes. No confundir este coordinador con el servicio individual ni con recalculos en cascada.

## Actualizacion ERP
- Contrato y comandos: `doc/03-devs/actualizacion_erp.md`.
- Sincronizacion desde archivos recibidos: `doc/03-devs/sincronizacion_erp_desde_libros_locales.md`. Coordina empresas 1, 2 y 5 y usa solo los libros locales; no reactivar la copia externa retirada (HTTP 410).
- Su seguimiento y archivos se conservan en la base. Las copias de trabajo en `backend/data/erp/sincronizacion/` no se versionan. Respetar la exclusion compartida y las referencias locales Cash; no usar un ID local como `source_id` del ERP.
- Mantener separadas la actualizacion del Diario CSV y el recalculo local del Mayor; el coordinador confirma ambos por mes y propaga los Mayores posteriores una sola vez al terminar la ventana.
- No consultar el ERP en este proceso ni incorporar incidentalmente integraciones Cash/presupuesto o controles de cierre que corresponden al nivel superior.
- Pruebas focalizadas: `backend/tests/unit/test_erp_actualizacion.py`. Las pruebas PostgreSQL en `backend/tests/scripts/test_erp_actualizacion_postgres.py` requieren `ERP_ACTUALIZACION_TEST_DB_URL` explicito y usan un esquema aislado.

## Parte Diario del Agente v3
- Estructura y contratos: `backend/agente/v3/subprocesses/parte_diario/README.md`.
- Antes de modificar el subproceso, leer ese README y aplicar su guia de cambios. Documenta el patron vigente, las responsabilidades y las particularidades actuales.
- Un cambio funcional no autoriza alterar el patron: cualquier cambio de arquitectura debe acordarse y documentarse explicitamente. No reintroducir capas o caminos alternativos de forma incidental.
- Al finalizar, comprobar las reglas del README y actualizar la documentacion si cambia el contrato o el comportamiento descrito. Criterios de seleccion y procedimiento pytest: `backend/agente/v3/subprocesses/parte_diario/PRUEBAS.md`.
- `flows` conduce las etapas; `domain` agrupa acceso a datos y reglas por entidad; `utils` contiene interpretacion local y presentacion; `adapters` integra servicios externos.
- No agregar SQL a flows ni acceso a datos al renderer. Usar `app.db.engine`, sin dependencias de domain hacia el handler.
- El respaldo `handler_back.py` es referencia historica, no una implementacion ejecutable alternativa.
- Datos de entidades y borrador en `domain/models.py`; contratos de procesamiento en `models.py`; contexto conversacional en `state.py`. `etapa` es el unico selector del procesador del mensaje.
- Comandos comunes en `flows/comandos.py` antes del match; comandos locales por estado. `NO` en carga abre revision sin LLM; las preguntas del interprete usan `carga_aclaracion`, con pregunta y origen conservados. No usar un flag de despacho paralelo.
- Las funciones de domain pueden recibir el estado completo; no agregar una capa para descomponer sus parametros.
- Jornada de partes y tarjas: usar `app.utils.jornada.get_jornada_esperada` con la fecha del parte (lunes a viernes 9h, sabado 6h, domingo 0h), sin defaults horarios fijos ni usar la fecha de la conversacion.

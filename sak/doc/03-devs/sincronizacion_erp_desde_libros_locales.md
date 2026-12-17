# Sincronización ERP desde los libros locales

Estado: implementado en backend y frontend; migración `b873fe921c40` aplicada en desarrollo. El alcance normal incluye el mes operativo y el abierto siguiente cuando tiene movimientos en los CSV, tanto para los libros como para las etapas posteriores. Referencias locales de Cash y ejecución backend con seguimiento persistido confirmadas. Fecha: 7 de diciembre de 2026. No se ejecutó una nueva sincronización sobre libros de negocio ni se desplegó a producción como parte de esta implementación.

## Operación implementada

### Importación manual de presupuesto Excel en períodos cerrados

`POST /erp/presupuestos/panel/import` permite importar el presupuesto planificado
aunque el período esté CERRADO. En ese caso actualiza ingresos, egresos y cantidad
de empleados sin borrar registros ni cambiar el estado del período. Las cuentas
omitidas o con valores vacíos quedan sin presupuesto planificado, conservando sus
reales e identificadores. Las cuentas nuevas con presupuesto se insertan con
reales en cero; las columnas de reales del Excel no reemplazan los reales cerrados.
No ejecuta el recálculo mensual de reales en este caso. Se conserva la exclusión
con sincronizaciones ERP pendientes y el bloqueo del período durante la escritura.
Los períodos ABIERTO y EN_CIERRE mantienen el procesamiento anterior.

Esta excepción no desactiva los triggers de protección ni permite borrar libros o
reales de períodos cerrados. Para esas operaciones sigue correspondiendo reabrir.

### Sincronización y cierre

Al cerrar el mes operativo, el siguiente pasa a EN_CIERRE si ya tiene ambos libros sincronizados y es anterior al mes calendario actual en Argentina. Si es el mes actual o no está sincronizado, conserva ABIERTO. El cambio se confirma junto con Cash y el cierre; un fallo revierte ambos estados. Solo un período queda EN_CIERRE. El detalle por cuenta del panel muestra los saldos reales disponibles incluso en un mes ABIERTO; los meses exclusivamente proyectados conservan el guion.

La pantalla agrupa documentos por empresa y ejecución. El selector **Completa / Solo pendientes / Cerrar** está junto al título «Ejecutar». Período y cotización se presentan dentro de un box, con «Sincronizar» a su lado. Completa es el valor inicial. Cerrar ejecuta una sincronización completa con cierre al finalizar correctamente.

La cotización USD es obligatoria y editable en los tres tipos. Se propone la del período seleccionado o, si falta, la del último anterior con valor. Nunca se utiliza una cotización futura. El backend aplica la misma regla cuando no se envía un valor y rechaza la ejecución si no puede resolverlo. En solo pendientes, la cotización se confirma junto con Cash en su transacción final.

La pantalla muestra el período operativo vigente. **Reabrir períodos** abre un popup con Desde seleccionable (desde enero de 2026) y Hasta fijo, calculado como el último período procesado. Valida el rango y pide confirmación antes de modificar datos. La reapertura recorre los meses desde Hasta hacia Desde; elimina libros y reales Cash, limpia reales contables del presupuesto e invalida marcas de procesamiento, dejando cada mes ABIERTO. Conserva cotizaciones, maestros, CSV y presupuesto planificado/manual. Hay una transacción por mes: si falla, se detiene e informa completados y pendientes. Contrato detallado: [Reapertura de un período ERP](reapertura_periodo_erp.md). Después se conserva el alcance de sincronización existente: nuevo vigente y mes siguiente si hay movimientos en el CSV. **No se agrega recálculo de los meses posteriores.**

**Confirmación de sincronización:** al pulsar Sincronizar se abre el popup antes de validar. Presenta el período solicitado, su estado mostrado, la operación, cotización e impacto. Conserva esos parámetros para el inicio aunque se refresque la pantalla. Mientras valida y ante cualquier inconsistencia, Confirmar permanece deshabilitado. Los errores de validación o inicio aparecen dentro del mismo popup, sin un aviso emergente separado. Si el período solicitado no coincide con el vigente, el mensaje identifica ambos y pide cerrar la confirmación para revisar los datos actualizados; no cambia el período confirmado silenciosamente.

- Pantalla `erp/sincronizar`: empresas fijas 1, 2 y 5. Diario y Pendientes presentan el último CSV y su fecha de carga. Pendientes tiene «Reemplazar» y progreso en línea, sin control «Incluir». Se importan automáticamente los archivos de pendientes disponibles por empresa; donde no hay archivo se conservan los pendientes locales.
- Cargar CSV y ejecutar son acciones independientes. Completa reutiliza los Diarios disponibles y procesa libros, ICC, presupuesto, pendientes disponibles y Cash. Solo pendientes importa los CSV de pendientes disponibles y reconstruye Cash sobre libros locales vigentes; no exige CSV de Diario ni modifica libros, ICC o presupuesto, ni cierra períodos.
- El botón no depende de una nueva subida. El backend comprueba los archivos directamente en GCP. Solo pendientes exige al menos un CSV de pendientes disponible. Una ejecución fallida debe reanudarse o reemplazarse por otra del mismo tipo.
- Inbox en el bucket GCP ya configurado, usando `GCSStorageService`: `erp/inbox/{empresa}/diario_operativo.csv` y `erp/inbox/{empresa}/pendientes.csv`. Cada carga reemplaza el objeto de nombre fijo. No se crean JSON, tablas de movimientos intermedios ni nuevas filas binarias en `erp_sync_archivos`. Esa tabla y su lector se conservan únicamente para reanudar ejecuciones históricas.
- La ejecución guarda en su configuración la generación de los objetos recibidos. Es una referencia para detectar reemplazos, no un pedido de conservar versiones anteriores. Las cargas se bloquean mientras existe una ejecución PENDIENTE o EJECUTANDO; después de un error se permite corregir la entrega. Si cambió un archivo, el reintento exige iniciar con la entrega corregida. No se habilita versionado del bucket.
- El preflight no descarga CSV: verifica archivos, período vigente, apertura anterior y exclusión. El paso `lectura` descarga cada Diario una vez a un directorio temporal, lo recorre secuencialmente, valida los movimientos seleccionados y determina si corresponde el abierto siguiente antes de escribir los libros. Conserva en memoria solo las filas seleccionadas. Las copias temporales se eliminan al finalizar el intento.
- Diario de hasta 80 MB y pendientes de hasta 5 MB. La pantalla comprime el Diario para su transporte; el backend limita y valida la descompresión, y conserva los bytes originales. Se admiten hasta 24 MB comprimidos para mantener acotada la solicitud completa.
- Ejecución después de responder HTTP mediante `BackgroundTasks`, con avance en `erp_sincronizaciones`, latido cada 20 segundos y reserva de trabajador de 180 segundos. Al cerrar la pantalla continúa el backend; si se termina la instancia, la reserva vence y la pantalla ofrece reanudar. No se promete reanudación automática tras la terminación de una instancia.
- La reserva excluye otras sincronizaciones y las escrituras independientes de libros, ICC, presupuesto y reconstrucción Cash. Los trabajadores recuperados se identifican mediante token para impedir confirmaciones del trabajador anterior. Una ejecución en ERROR conserva la exclusión hasta reanudarla o reemplazarla por una entrega corregida validada.
- «Reanudar» conserva las ejecuciones hijas y los pasos confirmados. «Iniciar con archivos corregidos» crea una ejecución nueva y marca la anterior REEMPLAZADA, en una misma transacción; una entrega inválida mantiene el error anterior y su reserva.
- Cash y la confirmación final del coordinador se confirman juntos; una conciliación con diferencias revierte esa etapa e impide cerrar. El panel Cash señala la sincronización pendiente y no permite reconstruir por fuera del coordinador mientras esté incompleta.
- Los endpoints de copia externa `/erp/libro-diario/sync`, `/sync-range`, `/erp/libro-mayor/sync` y `/sync-range` responden HTTP 410. No hay fallback al ERP.

### API

Los CSV de pendientes admiten el formato con `CCOSTO` y el anterior sin esa columna. Las columnas vacías al final de la cabecera (por ejemplo, `DESCRIP;;` en Batia) se ignoran junto con sus campos vacíos al final de cada fila; los puntos y coma internos de `DESCRIP` se conservan.

| Ruta bajo `/erp/sincronizaciones` | Uso |
|---|---|
| `GET /archivos` | Consulta los objetos actuales de las empresas 1, 2 y 5 y sus fechas de carga, sin descargar contenido |
| `POST /archivos` | Multipart: empresa de negocio y `diario` o `pendientes`, ambos opcionales por separado pero al menos uno obligatorio. Conserva compatibilidad con la carga conjunta. Reemplaza solo los objetos enviados y devuelve disponibilidad y ubicación. `id` identifica la empresa, no una fila de recepción |
| `POST /alcance` | Preflight breve, sin leer CSV. Completa: informa el período seleccionado y posible abierto siguiente. Solo pendientes: devuelve el alcance de libros locales vigentes |
| `POST /` (sin barra final) | Recibe `tipo=COMPLETA` (predeterminado) o `PENDIENTES`, período operativo, `archivos=[1,2,5]` y `actualizar_pendientes` (empresas seleccionadas). Cotización obligatoria y cierre opcional solo para completa; en pendientes se admite omitir cotización y se rechaza cierre. Responde 202 |
| `GET /ultima`, `GET /{id}` | Avance persistido, pasos confirmados, error y posibilidad de reintento |
| `POST /{id}/reanudar` | Reintenta ERROR o recupera un trabajador con reserva vencida; responde 202 |
| `POST /{id}/reemplazar` | Nueva configuración para el mismo período de una ejecución en ERROR; valida antes de reemplazar y responde 202 |
| `POST /reabrir-periodo` | Recibe `periodo` y `periodo_vigente`; valida concurrencia y ausencia de períodos posteriores procesados y reinicia únicamente el seleccionado, dejándolo ABIERTO. No sincroniza ni recalcula libros |
| `GET /reapertura/alcance` | Consulta y valida Desde y el último procesado; no modifica datos |
| `POST /reapertura` | Revalida el rango confirmado y reabre desde Hasta hacia Desde, con una transacción por mes; devuelve completados y pendientes |

Estos endpoints requieren autenticación. El inbox es compartido por empresa entre los usuarios autorizados; la ejecución conserva su usuario responsable. Las respuestas no exponen contenido binario ni el token interno del trabajador. El control de pendientes corresponde a cada ejecución; descubrir un archivo de pendientes en GCP no activa automáticamente su importación.

En Cloud Run se requiere CPU fuera de solicitudes, como en el flujo del agente ya documentado en [configuración del backend](../02-deployment/cloud-run-agente-v3.md). La persistencia permite recuperación ante reinicios, pero `BackgroundTasks` no es una cola de entrega garantizada. No se cambiaron mínimos de instancias ni se ejecutó un despliegue.

### Verificación de la implementación

Verificación previa del inbox GCP: 84 pruebas focalizadas de sincronización, Actualización ERP y período Cash aprobadas; un fallo esperado previo (AUD-07). Dos pruebas PostgreSQL en esquema aislado aprobadas, incluida reanudación con el CSV ya leído aunque su ruta temporal anterior haya desaparecido. La conexión de lectura al bucket existente se verificó en DEV. Para utilizar el inbox se necesita una primera carga de los archivos requeridos; después pueden reutilizarse.

El seguimiento se presenta en cuatro etapas: **Libros ERP → Presupuesto → Pendientes → Cash**. Libros agrupa validación, preparación, empresas, identificación de obra, verificación local e ICC; Presupuesto agrupa los meses del alcance. «Ver detalle» despliega los pasos individuales y queda cerrado inicialmente. La etapa activa se resalta; los errores y las cuentas nuevas pendientes de clasificación permanecen visibles sin abrir el detalle. Con pendientes OFF en las tres empresas, la etapa se muestra omitida. Se elimina el paso redundante «Proceso finalizado» porque el encabezado ya informa el estado de la ejecución.

En «Actualizar solo pendientes» se presentan únicamente **Pendientes → Cash** y se identifica el tipo en la cabecera de la ejecución. Se conserva el mismo seguimiento durable, exclusión, reintento y confirmación atómica de Cash y finalización. No se agregan tablas ni migraciones; el tipo se guarda en la configuración existente y las ejecuciones anteriores se interpretan como completas.

Verificación de las acciones separadas: 38 pruebas del coordinador y API aprobadas, un fallo esperado previo AUD-07; once pruebas del resumen frontend, TypeScript y ESLint aprobados. Los casos nuevos comprueban cargas independientes y generaciones conservadas, solo pendientes sin CSV de Diario, libros/presupuesto/ICC preservados, conservación de pendientes no seleccionados, alcance del abierto siguiente, rechazo de libros incompletos/cierre, rollback de Cash y reanudación sin repetir importaciones. No se cargaron archivos ni se ejecutó una actualización sobre datos de negocio para estas pruebas.

Los estados agregados tienen once pruebas en `frontend/src/app/resources/erp/sincronizar/model.test.ts`, ejecutables desde `frontend` con `node --import tsx --test src/app/resources/erp/sincronizar/model.test.ts`. Cubren validación, ICC dentro de Libros, presupuesto de dos meses, errores, pendientes OFF, configuración mixta, finalización y el resumen de dos etapas para solo pendientes.

- 171 pruebas unitarias focalizadas aprobadas: actualización contable, coordinador y API, obras/presupuesto, conciliación, Cash, cierre, ICC y pendientes. El flujo integrado se prueba con la conexión externa ERP prohibida.
- Dos pruebas PostgreSQL en esquema aislado aprobadas: exclusión del trabajador, IDs externos nulos, unicidad de referencias locales, `ON DELETE SET NULL`, rollback mensual y reanudación sin modificar un Mayor fuera del alcance.
- TypeScript y ESLint de la pantalla de sincronización aprobados.
- La migración conserva los históricos contables: 182.437 filas de Diario y 372.115 de Mayor para 2024–2025. No se registraron recepciones ni ejecuciones de negocio al verificar la migración en desarrollo.

Pruebas propias del coordinador: `backend/tests/unit/test_erp_sincronizacion.py`. PostgreSQL: `backend/tests/scripts/test_erp_sincronizacion_postgres.py`, con `ERP_ACTUALIZACION_TEST_DB_URL` explícito; crea y elimina únicamente su esquema aislado.

## 1. Cambio solicitado

**Sincronización ERP debe ejecutar primero Actualización ERP desde los CSV contables. Una vez completos el Diario y el Mayor locales, debe actualizar ICC, presupuesto y Cash usando exclusivamente datos locales.**

Se conserva el nombre de ambos procesos:

- **Actualización ERP:** importa el Diario desde su CSV y recalcula el Mayor local. El servicio general ya implementado admite ventanas y propagación de saldos; esta integración procesa el mes operativo y, cuando corresponde, el abierto siguiente.
- **Sincronización ERP:** coordina las empresas, valida archivos y períodos, llama a Actualización ERP y ejecuta las etapas operativas posteriores. Esta integración es el cambio de esta especificación.

No se consulta ninguna tabla de la base externa ERP durante la sincronización, tampoco para determinar períodos, completar cuentas, clasificar movimientos o comprobar resultados. Los maestros contables, sus catálogos, proyectos, índices y mapeos se consultan localmente. Las cargas iniciales desde ERP son procesos independientes y no se invocan aquí.

La comparación contra el Mayor ERP que se realizó para verificar enero–noviembre de 2026 fue una auditoría independiente; no se incorpora como requisito de ejecución.

## 2. Situación actual y cambios necesarios

La pantalla actual conduce las etapas mediante llamadas sucesivas a distintos endpoints.

| Etapa actual | Comportamiento comprobado | Cambio definido |
|---|---|---|
| Determinar períodos | Consulta Diario y Mayor externos con `dim_cuenta` | Usar el mes operativo e incluir el abierto siguiente si tiene movimientos en los CSV |
| Sincronizar Diario | Lee ERP, crea cuentas faltantes y reemplaza el Diario local del mes | Sustituir por Actualización ERP para los meses incluidos y las empresas 1, 2 y 5 |
| Sincronizar Mayor | Lee ERP y reemplaza el Mayor local del mes | Eliminar esta copia del flujo; el Mayor ya lo calcula Actualización ERP |
| Clasificar obra | La consulta externa calcula `es_obra` | Aplicar la misma regla usando el maestro y los proyectos locales |
| Actualizar ICC | Usa Mayor e índices locales | Conservar, después de completar los libros |
| Actualizar presupuesto | Usa el Diario local, filtrado por `es_obra` | Conservar la regla y garantizar que `es_obra` esté actualizado |
| Importar pendientes | Recibe un CSV específico por empresa | Subirlo directamente en su fila, independientemente del Diario; exigirlo e importarlo solo con «Procesar pendientes» seleccionado |
| Reconstruir Cash y eventualmente cerrar | Usa libros, mapeos y pendientes locales | Adaptar referencias de origen y controles de vigencia/completitud |

**No ejecutar los importadores anteriores de Diario o Mayor después de Actualización ERP:** sobrescribirían los libros completos con el subconjunto operativo que importaban antes.

## 3. Entradas

Contrato funcional confirmado para esta etapa:

| Parámetro | Origen y criterio |
|---|---|
| `periodo_desde` | Único período EN_CIERRE; si no existe, primer ABIERTO. La comprobación inicial confirma que sigue siendo el seleccionado en pantalla. Como mínimo enero de 2026 |
| `periodo_hasta` | Se determina automáticamente: mes operativo o mes abierto inmediatamente siguiente si contiene movimientos en alguno de los tres CSV contables. No hay selector de rango libre |
| `empresas` | Exactamente tres entradas: empresas de negocio `1`, `2` y `5`, identificadas mediante `erp_empresas.empresa_id` |
| `empresas[].archivo_diario_csv` | Objeto fijo `erp/inbox/{empresa}/diario_operativo.csv` en GCP |
| `empresas[].actualizar_pendientes` | Booleano controlado por «Procesar pendientes» en la fila de cada empresa |
| `empresas[].archivo_pendientes_csv` | Objeto fijo `erp/inbox/{empresa}/pendientes.csv`; debe existir si `actualizar_pendientes=true` |
| `cotizacion_dolar` | Se conserva el valor obligatorio y su validación para el período operativo |
| `cerrar_periodo` | Se conserva la opción actual; el cierre solo puede ocurrir al finalizar correctamente las etapas dependientes |

El usuario no envía rutas arbitrarias. El servidor construye las ubicaciones fijas en GCP por empresa. El servicio independiente Actualización ERP conserva su contrato de ruta local; la integración le proporciona una copia temporal y los datos ya leídos. Al reanudar una ejecución integrada, recibe nuevamente los datos desde GCP sin volver a interpretar el CSV dentro del servicio hijo.

**Son dos archivos distintos:** el CSV del Diario operativo tiene el formato contable de 22 columnas. El CSV de pendientes conserva su formato y finalidad actuales. El segundo no sustituye al primero.

No se agrega un modo de vista previa/aplicación. Las validaciones previas son parte de la ejecución.

### Empresas y períodos

**Empresas confirmadas: únicamente 1, 2 y 5.** El backend exige exactamente ese conjunto, sin duplicados ni empresas adicionales. No se deduce del grupo `wcl`. Las empresas 3 y 4 y sus archivos no se solicitan ni se procesan en esta sincronización. Esto no restringe la capacidad del servicio independiente Actualización ERP de recibir otras empresas en otros procesos. En «Actualizar solo pendientes» se importan únicamente las empresas seleccionadas dentro de ese conjunto; Cash sigue utilizando los libros locales de las tres.

En la sincronización completa, cada empresa requerida debe tener exactamente un CSV contable asignado, aunque no tenga movimientos en un mes. Solo pendientes no necesita esos CSV. El identificador interno `erp_empresas.id` utilizado por un selector debe traducirse al identificador de negocio `empresa_id` antes de llamar al servicio de actualización.

**Alcance normal confirmado:** se conserva la selección del período operativo como inicio. Si el mes inmediatamente siguiente está abierto y tiene movimientos en alguno de los CSV contables de las empresas 1, 2 y 5, también se incluye. Ambos meses forman un único alcance de ejecución para Actualización ERP y las etapas posteriores. Si no se cumple esa condición, desde y hasta coinciden con el mes operativo.

Ejemplo: noviembre de 2026 está `EN_CIERRE` y diciembre está `ABIERTO`, con movimientos de diciembre en los CSV. La sincronización procesa noviembre–diciembre para las tres empresas. Para una empresa sin movimientos de diciembre, se procesa igualmente ese mes sin movimientos, tomando la apertura resultante de noviembre. El hecho de que la contabilidad de noviembre termine de registrarse durante diciembre no convierte este caso en una reapertura histórica.

El inicio no se deduce del último movimiento del CSV ni del último Mayor existente. Para decidir si se incluye el abierto siguiente se usa la fecha contable `Fecasi` de los CSV, no su nombre ni su fecha de carga. El sistema valida la asignación, el formato y los períodos, pero no puede demostrar que el origen exportó todos sus movimientos. Los archivos deben ser válidos para el alcance común de las tres empresas; no se define un hasta diferente para cada una. Las filas de otros meses no se importan al Diario en esta sincronización.

La reapertura de un rango requiere la confirmación descrita en Operación implementada. Los rangos de sincronización más amplios y el recálculo de meses posteriores se definirán en otra etapa.

Dentro de una ventana declarada válida, si el CSV de una empresa no contiene movimientos de un mes, Actualización ERP lo procesa como mes sin movimientos: reemplaza su Diario por cero filas y arrastra las aperturas al Mayor. No lo interpreta como una empresa o un archivo faltante.

### Carga directa de archivos por empresa

Cada empresa dispone de una fila con los siguientes controles:

- **Diario operativo:** nombre fijo, fecha de carga y Subir/Reemplazar. Se puede cargar sin pendientes.
- **Pendientes:** nombre fijo, fecha de carga y Reemplazar. Se puede cargar sin Diario. La ejecución importa automáticamente los archivos disponibles, sin checkbox de inclusión.

**Seleccionar un CSV inicia su subida y reemplaza únicamente ese objeto en GCP.** Cada archivo muestra progreso de preparación, envío y guardado. No existe una confirmación conjunta ni un popup. Solo se comprueba el encabezado del Diario en la carga; la validación de movimientos corresponde a la lectura de ejecución. El CSV de pendientes conserva su validador de formato actual.

Se impide ejecutar o iniciar otra carga mientras se sube un archivo. Si falla, se informa el error y se permite repetir esa subida. La sincronización consulta los objetos disponibles en GCP y no depende de los archivos del navegador ni de IDs guardados en `localStorage`.

La pantalla presenta el resumen de las tres configuraciones antes de ejecutar. Subir y registrar los archivos no modifica todavía los libros ni importa pendientes; se valida la configuración completa antes de actualizar la primera empresa. «Repositorio de archivos» se refiere al almacenamiento del sistema, no al repositorio Git: estos CSV no se incorporan al control de versiones.

Compatibilidad para clientes API anteriores que envían explícitamente `actualizar_pendientes`: se conserva su selección manual. Si el campo se omite, como hace la pantalla actual, se descubren automáticamente las empresas con CSV de pendientes. La ejecución guarda esa selección y sus generaciones para reintentos.

| Selección explícita API | ¿Exige CSV de pendientes? | Acción |
|---|---|---|
| ON | Sí | Validar e importar el archivo de esa empresa con las reglas actuales |
| OFF | No | Omitir validación e importación del CSV de pendientes; conservar los datos de pendientes ya almacenados |

OFF no equivale a un archivo vacío y no borra ni reemplaza los pendientes existentes. La reconstrucción posterior de Cash continúa utilizando los pendientes locales disponibles; la opción controla la importación, no desactiva Cash ni su recálculo de proyecciones. Si las tres empresas tienen OFF, la etapa de carga de pendientes se muestra como omitida, no como error.

### Actualizar solo pendientes

1. Exigir al menos un CSV de pendientes disponible en GCP. No exigir, descargar ni interpretar ningún CSV de Diario. Mantener la validación de período operativo y la exclusión compartida.
2. Exigir libros locales completos y vigentes de las empresas 1, 2 y 5 para el período operativo: marcas individuales de Mayor y marcas globales de Diario/Mayor importados. Si faltan, pedir completar primero la sincronización de libros.
3. Conservar también el mes abierto inmediatamente siguiente si ya tiene sus libros locales completos. Si presenta libros parciales o pendientes, detener antes de importar; si no tiene libros ni marcas de carga, no incluirlo. Este alcance se determina desde los datos locales, sin leer CSV de Diario.
4. Importar una sola vez pendientes de las empresas seleccionadas; conservar los de las demás. Reconstruir y conciliar Cash con los libros locales del alcance y los pendientes resultantes. El horizonte de proyección se conserva.
5. No preparar de nuevo el estado del período, actualizar Diario/Mayor, clasificar obras, actualizar ICC o presupuesto, ni cerrar períodos. La cotización obligatoria se aplica al reconstruir Cash y se confirma con su transacción. La reanudación omite las importaciones ya confirmadas.

La comprobación de referencias de archivos de una ejecución de este tipo utiliza solo los pendientes seleccionados: un cambio en el CSV de Diario no afecta su reintento. La exclusión se mantiene hasta completar o reemplazar el error con otra ejecución del mismo tipo; no permite saltarse una sincronización completa fallida.

## 4. Secuencia definida

Las comprobaciones técnicas y la preparación del período preceden a las escrituras contables. **Actualización ERP es la primera etapa que modifica los libros.**

1. Comprobar archivos requeridos, período todavía vigente, apertura local anterior y exclusión. Reservar la ejecución y bloquear el reemplazo de archivos. El paso `lectura` descarga y recorre una sola vez cada Diario; valida los movimientos del período y del siguiente únicamente si está ABIERTO. Si alguna empresa tiene movimientos del siguiente, ambos meses se aplican a las tres empresas; una empresa sin movimientos de ese mes arrastra su apertura. Determinar y registrar el alcance común antes de actualizar la primera empresa. ICC, presupuesto y Cash verifican sus requisitos al comenzar su propia etapa, sin un control general de sus dependencias en el preflight.
2. Comprobar estados de períodos y concurrencia; preparar el período operativo y su cotización con la regla actual de `begin_cash_sync`. No reabrir períodos automáticamente.
3. Ejecutar Actualización ERP para cada empresa, en orden 1, 2 y 5, con el mismo desde/hasta calculado. Dentro de cada empresa, importar Diario y recalcular Mayor de los meses incluidos en orden cronológico: noviembre primero y diciembre después, para que diciembre tome el cierre actualizado de noviembre. Completar los libros del alcance antes de pasar a la empresa siguiente.
4. Comprobar que las tres empresas completaron Actualización ERP y que sus Mayores de todos los meses incluidos están vigentes. No basta comprobar que hay filas.
5. Actualizar la clasificación operativa `es_obra` en los libros locales afectados, usando únicamente maestros y proyectos locales.
6. Publicar las marcas de libros locales completos de los períodos que correspondan, solo después de completar el conjunto requerido de empresas y sus clasificaciones. Las marcas globales no se actualizan al terminar una sola empresa.
7. Ejecutar el ajuste ICC con el servicio local existente.
8. Actualizar los reales del presupuesto desde el Diario local de todos los meses incluidos para las empresas 1, 2 y 5; en el ejemplo, noviembre y diciembre.
9. Importar los CSV de pendientes con las reglas actuales solo para las empresas con `actualizar_pendientes=true`. Para las demás, omitir la importación y conservar sus datos existentes.
10. Reconstruir los reales Cash y conciliar todos los meses incluidos; recalcular las proyecciones locales con el horizonte y las reglas vigentes, utilizando también los datos de diciembre cuando corresponda.
11. Si se solicitó, cerrar únicamente el período operativo al completar correctamente la reconstrucción, la conciliación y el resto de las etapas requeridas para todo el alcance. En el ejemplo, cerrar noviembre; diciembre permanece abierto. Conservar la transacción actual que confirma Cash, cierre y horizonte juntos.

**Todas las etapas posteriores comparten los meses incluidos por Actualización ERP.** Si se actualiza diciembre en los libros, no puede quedar fuera de clasificación de obras, ajuste ICC, actualización de reales del presupuesto, reconstrucción y conciliación Cash. Los procesos que admitan un rango mayor por sus reglas actuales, como ICC o proyecciones, deben cubrir como mínimo esos meses. Ninguna etapa debe usar únicamente `periodo_desde` como límite de los reales.

La importación del CSV de pendientes se ejecuta una sola vez por empresa con el tag en ON, según sus reglas actuales; no se repite la importación del mismo archivo por cada mes. La reconstrucción posterior utiliza los pendientes locales para ambos meses y el resto del horizonte aplicable. OFF sigue omitiendo solo la importación, no el procesamiento posterior de diciembre.

### Alcance del proceso normal — confirmado

Esta especificación describe la actualización normal del período **en cierre o abierto vigente**, determinado por la regla operativa actual. No ofrece seleccionar un período histórico ni reabrirlo.

Se actualizan el Diario y el Mayor de las empresas 1, 2 y 5 para el mes operativo y el abierto siguiente cuando corresponda, y luego sus consumidores locales para ese mismo alcance. El primer Mayor utiliza el saldo anterior local vigente; leerlo como apertura no implica modificar el período anterior. No se incorpora una recuperación automática de meses contables anteriores pendientes.

Se mantienen la validación del estado de cada mes incluido, la disponibilidad de la apertura local necesaria, las protecciones de la base y el cierre opcional del mes operativo al finalizar correctamente todo el alcance. El recálculo habitual de proyecciones Cash conserva su horizonte actual; es distinto de reabrir y actualizar libros históricos en cascada.

**Fuera de esta etapa:** rangos arbitrarios y actualización en cascada fuera del alcance operativo descrito. La selección de un mes anterior y la reapertura explícita de estados están habilitadas; no amplían el alcance del procesamiento a meses posteriores al siguiente. Esto no excluye diciembre del ejemplo: pertenece al funcionamiento normal y se actualiza tanto en los libros como en sus derivados.

**Criterio para implementar:** reutilizar la actualización cronológica de Diario y Mayor para los meses incluidos, conservando sus garantías de transacción, registro y reintento. El coordinador general `actualizar_erp` puede además resolver meses anteriores pendientes y propagar Mayores más allá de la ventana; la integración debe acotar esas operaciones al alcance normal aquí definido. No cambiar silenciosamente a un proceso de recuperación histórica o cascada general. Esto no modifica el contrato independiente de Actualización ERP.

## 5. Adaptaciones de los consumidores

### 5.1. Obras y presupuesto

Actualmente la carga CSV crea Diario con `es_obra=false`; nuevos Mayores también usan falso y las filas reutilizadas conservan su valor anterior. Por eso el presupuesto no puede ejecutarse inmediatamente sin recalcular esa clasificación.

La identificación de obra y la clasificación del maestro de cuentas son reglas separadas. Un movimiento es de obra cuando su centro de costo está informado, es diferente de vacío y `0`, y coincide con el centro de costo de un proyecto local no eliminado. Esta regla se aplica al Diario y al Mayor de las empresas 1, 2 y 5 dentro de los meses incluidos. No exige un prefijo del código de cuenta, un subrubro determinado ni que la clasificación del maestro esté completa.

Conservar todas las filas, incluidas las que no sean de obra. No modificar libros de otras empresas o meses fuera del alcance. `es_obra` se determina por cada imputación; no convierte todos los movimientos de una cuenta en movimientos de obra. El rubro operativo `erp_cuentas.rubro_id` sigue siendo el parámetro que utiliza el presupuesto para identificar ingresos.

Los reales contables de presupuesto incluyen únicamente cuentas vigentes de tipo `Resultado`, empresas 1, 2 y 5 e imputaciones al centro de costo del proyecto. No se restringen al subrubro contable Obras: incluyen también Desarrollos inmobiliarios y los demás rubros de Resultado. Las cuentas de Activo, Pasivo, Patrimonio o sin clasificar no generan reales de presupuesto; al recalcular se limpian sus reales anteriores, conservando los importes planificados y datos de personal. Se conservan los ingresos manuales de gestión de cuentas Resultado que no pertenecen al rubro operativo Ingresos. El detalle de movimientos y la vista histórica aplican el mismo filtro de tipo contable.

Para conciliar con Balance se deben comparar el mismo mes, empresas, importes nominales y modo de ingresos contables, incluyendo honorarios y trabajos de terceros. El resultado completo de un proyecto reúne todas sus cuentas de tipo Resultado; su subtotal dentro de Obras no incluye los gastos clasificados en otros subrubros, como Desarrollos inmobiliarios.

La sincronización identifica las cuentas creadas por sus actualizaciones del Diario y conserva sus números en `cuentas_nuevas`. Toda alta desde CSV queda activa y `PENDIENTE`, para completar rubro, subrubro, análisis y los demás datos que no aporta el CSV, según corresponda. Las cuentas reactivadas conservan el criterio `PENDIENTE_REACTIVADA`. La identificación de obra no completa ni cambia esos estados.

El aviso y su botón muestran las cuentas nuevas de esa ejecución que todavía estén pendientes, sin utilizar los campos opcionales vacíos de cuentas existentes como detector de altas. El listado filtra por los números registrados en la ejecución y por el estado pendiente actual. La advertencia no depende de que tengan movimientos de obra. Completar su clasificación hace que dejen de aparecer entre las pendientes.

Al guardar la cuenta, el CRUD evalúa automáticamente nombre, código, tipo, moneda y rubro contable, y valida las categorías opcionales informadas. Si esos requisitos están completos, pasa a `COMPLETA`; un guardado parcial mantiene el estado pendiente. Al volver del formulario se refresca el listado y el contador de sincronización consulta el estado actual. Se conserva la posibilidad de avanzar en la clasificación en varios guardados, sin casilla de confirmación manual.

### 5.2. Identificación de filas en Cash

Hay una incompatibilidad concreta: los libros reconstruidos tienen `source_id=NULL`, mientras que `erp_cash_diarios.source_id` y `erp_cash_saldos.source_id` son hoy obligatorios y únicos. Los constructores Cash copian actualmente ese valor. Cambiar solo las lecturas produciría errores o referencias ambiguas.

**Confirmado:** agregar referencias locales explícitas, conservando el significado histórico de `source_id`.

| Tabla derivada | Nueva referencia | Valor para una reconstrucción desde datos locales |
|---|---|---|
| `erp_cash_diarios` | `libro_diario_id` | ID real de la fila de `erp_libro_diario` |
| `erp_cash_saldos` | `libro_mayor_id` | ID real de la fila de `erp_libro_mayor` |

Las referencias serán indexadas, únicas cuando estén informadas y FK al libro correspondiente, con `ON DELETE SET NULL`, porque una actualización puede reemplazar filas del libro antes de reconstruir Cash. La desvinculación no elimina silenciosamente el dato Cash anterior; su vigencia debe invalidarse y restaurarse solo al reconstruir.

`source_id` pasa a nullable en las dos tablas Cash y conserva únicamente el ID externo real, si existe. No copiar el ID local en ese campo, no inventar IDs ERP y no usar `source_id` como clave de deduplicación de filas CSV.

Ordenar y relacionar los nuevos derivados por el ID local. Revisar también los remapeos de períodos cerrados, la recuperación de filas y cualquier consumidor que actualmente utilice `source_id` como identificador; no basta cambiar el constructor principal.

Para los registros Cash existentes, conservar su `source_id`. Completar una referencia local solo si existe una correspondencia inequívoca comprobable; en caso contrario dejarla nula hasta una reconstrucción autorizada. La migración enlaza únicamente registros de períodos no cerrados; conserva sin cambios las filas Cash de períodos cerrados. No reconstruir ni reabrir períodos cerrados como efecto de esta migración. El histórico 2024–2025 del Diario y Mayor no se modifica.

La equivalencia subcuenta `0`/vacía se mantiene en la agrupación del Mayor. El Diario conserva su número original. Esta especificación no extiende automáticamente la equivalencia a los catálogos de clasificación de subcuentas Cash.

### 5.3. ICC y Cash

El ajuste ICC sigue utilizando exclusivamente `erp_libro_mayor` y `erp_indices`. Mantener la política actual de índice destino, alternativa al último disponible y alcance temporal del servicio, que hoy empieza en 2024. En esta sincronización debe limitarse a las empresas 1, 2 y 5, sin actualizar otras empresas como efecto de una operación global. Este paso modifica los campos ajustados, no los saldos contables originales; no confundirlo con volver a importar o recalcular el histórico.

Cash sigue seleccionando las empresas y cuentas Fondo según sus reglas y mapeos locales actuales. Su Diario se deriva de los asientos con cuentas Fondo y sus saldos del Mayor local de esas cuentas. La carga contable completa no convierte todos los movimientos en movimientos Cash.

## 6. Completitud, vigencia y errores

`erp_actualizaciones_periodos.mayor_vigente` es la referencia por empresa/período del cálculo local. El estado `COMPLETA` de la ejecución de cada empresa certifica que terminó la actualización de todos los meses incluidos. Las marcas globales `diario_cash_importado` y `mayor_cash_importado` se conservan para compatibilidad y se evalúan para cada mes del alcance y las tres empresas requeridas, incluso cuando un Diario válido tiene cero filas.

Al iniciar una modificación, invalidar la disponibilidad de los derivados afectados. Los indicadores globales no pueden seguir certificando una carga anterior mientras hay una empresa pendiente. Los consumidores deben consultar también la vigencia y el estado de la sincronización; ni la existencia de filas ni una marca antigua autorizan a presentar Cash como actualizado.

Las lecturas fuera del coordinador, incluida la acción independiente «Actualizar Cash», deben rechazar la reconstrucción sobre libros afectados pendientes. Se debe mostrar que existe una actualización incompleta y su alcance, sin dar apariencia de éxito a los derivados anteriores.

| Fallo | Resultado y criterio de parada |
|---|---|
| Validación previa | No iniciar ninguna actualización contable |
| Diario o Mayor de una empresa/mes | Rollback del mes según Actualización ERP; conservar meses confirmados; detener el conjunto sin pasar a otra empresa ni a los derivados |
| Clasificación, ICC o presupuesto | Detener las etapas siguientes; conservar lo confirmado e informar exactamente qué falta |
| Importación de pendientes | No continuar con Cash ni cerrar; las importaciones ya confirmadas se informan |
| Reconstrucción Cash o cierre | Rollback de esa transacción; no declarar sincronización completa; conservar libros y etapas previas ya confirmados |

No existe rollback global de toda la sincronización: Actualización ERP confirma por mes y los demás procesos tienen sus propios commits. El seguimiento debe distinguir «libros completos», «derivados pendientes» y «sincronización completa».

El coordinador registra ejecución, etapa, empresa, período, alcance, ejecuciones hijas y error. Para reintentar una Actualización ERP en `ERROR`, reutiliza `reanudar_actualizacion` y su archivo archivado. Si los libros ya están completos y falla una etapa posterior, reanuda esa etapa sin volver a importar los CSV. Un archivo corregido implica una nueva actualización y vuelve a invalidar los derivados correspondientes. No tomar automáticamente una ejecución que siga marcada `EJECUTANDO` tras una interrupción abrupta.

Se debe excluir la concurrencia entre la sincronización, actualizaciones directas, recálculos y reconstrucciones Cash que afecten el mismo alcance. El control debe residir en el backend y respetar un orden uniforme de bloqueos; deshabilitar un botón no es una protección suficiente. Los bloqueos por mes del servicio actual no cubren por sí solos el intervalo entre empresas y las etapas posteriores.

## 7. Backend y pantalla

**Confirmado:** un coordinador backend conduce la secuencia y guarda su avance, resultados y errores de forma persistente. La pantalla inicia la ejecución y consulta su estado; cerrar o recargar la pantalla no cancela el trabajo ni pierde su seguimiento. La reanudación utiliza los pasos confirmados para evitar repetir una importación ya completada. Así la obligación de completar todas las empresas y sus libros antes de consumirlos no depende de llamadas sucesivas del navegador.

La implementación deberá concretar el mecanismo de ejecución y el contrato HTTP de inicio, consulta y reintento, conservando estas garantías. La elección de infraestructura es un detalle de implementación; no se presupone un sistema de tareas ya disponible en el proyecto.

La pantalla debe mostrar:

- Mes operativo que eventualmente se cierra y meses que se actualizarán, sin selector de rango libre. Mostrar noviembre–diciembre si el abierto siguiente quedó incluido por movimientos en los CSV.
- Las empresas fijas 1, 2 y 5, con carga directa e independiente de Diario y pendientes, fechas de carga, progreso y selección «Procesar pendientes».
- Etapa «Actualizar ERP» con resultado por empresa y mes incluido.
- Etapas «Clasificar obras», «Actualizar ICC», «Actualizar presupuesto», «Cargar pendientes» y «Actualizar Cash».
- Error y alcance pendiente; resultados ya confirmados y opción de reintento según la etapa.

Eliminar del flujo las etapas de copia externa «Sincronizar Libro Diario» y «Sincronizar Libro Mayor». No dejar una alternativa automática que recurra a ERP cuando falte un archivo o saldo local.

La determinación de períodos deja de acceder a ERP. Utiliza el estado local del mes operativo y del siguiente, y los CSV ya almacenados para decidir si se incluye el abierto siguiente. Mostrar el alcance resultante antes de ejecutar. La ausencia de movimientos de una empresa dentro de ese alcance no significa archivo faltante. Actualizar textos que hoy hablan de «importar libros desde ERP».

Los endpoints antiguos de copia de libros no deben seguir expuestos como una ruta que pueda sobrescribir los libros canónicos tras la integración: retirarlos o responder con un error de funcionalidad reemplazada, actualizando sus invocadores y scripts. Las funciones auxiliares locales todavía utilizadas, como `parse_periodo` y `sync_real_presupuestos`, pueden conservarse o reubicarse sin conservar la copia externa.

## 8. Archivos involucrados

| Componente | Trabajo previsto |
|---|---|
| `frontend/src/app/resources/erp/sincronizar/{list.tsx,model.ts}` | Empresas fijas 1, 2 y 5, cargas directas separadas y acciones completa/solo pendientes, alcance operativo, etapas y seguimiento |
| `backend/app/services/erp_actualizacion_service.py` | Reutilizar actualización cronológica dentro del alcance operativo definido, con registro, reintento, exclusión e invalidación |
| `backend/app/services/erp_sync_periods_service.py` | Eliminar consulta externa de períodos |
| `backend/app/routers/erp_libro_diario_router.py`, `erp_libro_mayor_router.py` | Retirar las copias externas del flujo y sus rutas de escritura obsoletas; conservar operaciones locales aplicables |
| `backend/app/models/erp/libro_diario_sync.py`, `libro_mayor_sync.py` | Separar utilidades locales y reglas de obra de los lectores externos que dejan de utilizarse |
| `backend/app/models/erp/{cash_diario.py,cash_saldo.py}` y migración | Referencias locales y `source_id` opcional |
| `backend/app/models/erp/{cash_diario_sync.py,cash_saldo_sync.py}` | Identidad local, orden, deduplicación y recuperación sin depender del ID externo |
| `backend/app/services/erp_cash_sync_period_service.py` | Completitud local y condiciones de cierre |
| `backend/app/services/erp_cash_rebuild_service.py` | Vigencia obligatoria; reales y conciliación hasta el último mes incluido, proyecciones con el horizonte actual y cierre solo del mes operativo |
| `backend/app/services/erp_libro_mayor_index_service.py` | Reutilizar ajuste ICC local y limitar esta llamada a las empresas 1, 2 y 5 |
| `backend/app/services/erp_sync_cleanup_service.py` y scripts relacionados | Mantener fuera del flujo: esta sincronización no elimina libros de otros períodos |

### Medición y optimización de la ejecución

El resultado persistido incorpora `tiempos`: por clave de etapa conserva una lista de intentos con `inicio`, `fin`, `duracion_segundos` y `estado`. La duración usa un reloj monotónico. En el flujo GCP, `lectura` mide la recepción y selección inicial de movimientos; al reintentar un paso de libros pendiente, su nueva lectura se incluye en `libros:<empresa>`. Los pasos ya confirmados conservan sus mediciones al reanudar. Un fallo registra el intento como `ERROR`; si el trabajador desaparece, al retomar se marca su intento anterior como `INTERRUMPIDA`, sin inventar una duración. La medición no incluye la subida ni el preflight. El registro final de Cash conserva la misma transacción que su reconstrucción y cierre.

El Mayor cuenta con el índice compuesto `idx_erp_libro_mayor_empresa_periodo` (`empresa_id`, `periodo_anio`, `periodo_mes`) para el acceso mensual. ICC sigue evaluando el histórico desde enero de 2024 para las empresas seleccionadas: compara ambos importes calculados, redondeados al tipo `NUMERIC(18,6)`, contra los almacenados con comparación que contempla nulos. Solo escribe si alguno cambia; las filas idénticas conservan `updated_at` y `version`. `rows_updated` informa escrituras efectivas y `periodos_actualizados` mantiene el número de períodos evaluados. No se omiten cambios en índices históricos ni en importes base aunque el período destino sea el mismo.

El recálculo del Mayor agrupa importes en PostgreSQL y escribe altas/cambios por lotes; omite la escritura de filas idénticas y conserva sus IDs. La vigencia mensual sigue confirmándose en el marcador del período. Cada resultado `libros:<empresa>.meses[]` incluye `tiempos.diario_segundos` y `tiempos.mayor_segundos` para distinguir ambos costos dentro de la transacción mensual.

La identificación de obras utiliza actualizaciones SQL sobre el conjunto de empresas y meses afectados, sin cargar todos los movimientos y saldos como entidades Python. La regla sigue siendo exclusivamente la pertenencia del centro de costo a un proyecto local no eliminado, con código distinto de cero. Normaliza espacios externos, conserva los ceros iniciales de códigos de texto y escribe solo cuando cambia `es_obra`, actualizando entonces `version` y `updated_at`. El resultado `filas` conserva su significado de filas evaluadas.

Verificación de esta optimización: 60 pruebas unitarias focalizadas aprobadas (un fallo esperado previo AUD-07) y seis contratos PostgreSQL en esquemas aislados. Cubren precisión decimal, normalización, duplicados, conservación de IDs/ajustes ICC/marcas sin cambios, transacción mensual y reanudación. Una comparación entre las funciones anteriores y actuales en copias aisladas de la empresa 1, enero–febrero de 2026, produjo resultados contables idénticos para 27.714 filas del Mayor y evaluó 41.430 filas al identificar obras. La última medición fue: recálculo repetido 16,99 → 2,91 s; creación desde cero 68,58 → 55,34 s; identificación de obras 2,15 → 1,84 s. Los resultados fluctúan por conexión y caché; corresponden a operaciones aisladas, sin los triggers y FK del esquema de negocio, y no estiman el tiempo final de la sincronización. No se ejecutó una sincronización sobre los libros de negocio para realizar esta comparación.

## 9. Criterios de aceptación

- La sincronización completa funciona con la conexión ERP deshabilitada; una prueba impide cualquier apertura de esa conexión y falla ante el intento.
- Ninguna etapa externa sobrescribe los libros cargados por Actualización ERP.
- En la sincronización completa, una empresa o un CSV contable faltante impide iniciar; un mes vacío dentro de una entrega válida conserva aperturas y se considera completo.
- El backend exige exactamente las empresas 1, 2 y 5; rechaza duplicados o empresas adicionales. No modifica libros ni derivados de las empresas 3 y 4.
- Cada empresa permite cargar Diario y pendientes por separado. Subir pendientes no exige Diario; subir Diario no reemplaza pendientes. Seleccionar «Procesar pendientes» sin su archivo disponible bloquea el inicio.
- Seleccionar cada archivo lo sube a su nombre fijo en GCP sin modificar libros ni importar pendientes. La ejecución puede iniciarse sin otra carga. Las nuevas recepciones no guardan binarios en la base; `erp_sync_archivos` solo atiende ejecuciones históricas.
- Solo pendientes exige al menos una empresa seleccionada y libros locales vigentes. Funciona sin archivos de Diario ni nueva cotización, conserva libros/presupuesto/ICC, importa solo las empresas elegidas y actualiza Cash. Rechaza cierre y libros incompletos, incluido el abierto siguiente si tiene carga parcial. Su reintento no repite importaciones confirmadas.
- Una combinación de tags ON/OFF importa pendientes únicamente para las empresas con ON. Si todas tienen OFF, omite la etapa sin impedir la actualización contable ni Cash.
- Sin movimientos en el abierto siguiente, desde y hasta coinciden con el mes operativo. Con noviembre en cierre y diciembre abierto con movimientos en alguno de los tres CSV, se procesa noviembre–diciembre para las tres empresas. Una empresa sin movimientos de diciembre arrastra su apertura de noviembre. Las filas de meses fuera del alcance no se importan.
- Un fallo en la segunda empresa conserva los meses confirmados de la primera, impide las etapas dependientes y no deja marcas globales de completitud válidas.
- Clasificación de obras, ICC, reales del presupuesto, reales Cash y conciliación incluyen diciembre cuando Actualización ERP lo incluye. La etapa Cash recibe diciembre como último mes de reales y no lo trata únicamente como proyección.
- Con pendientes en OFF, diciembre igualmente se actualiza en todos los consumidores contables usando los pendientes locales existentes. Con ON, el archivo se importa una sola vez por empresa.
- Un fallo en la actualización contable o en una etapa posterior de diciembre impide declarar completa la sincronización y cerrar noviembre. El reintento conserva lo ya confirmado según las transacciones de cada etapa.
- La sincronización no reabre períodos ni recupera automáticamente meses anteriores pendientes. Si se solicita cierre en el ejemplo, solo noviembre pasa a cerrado y diciembre sigue abierto. El recálculo normal de proyecciones Cash conserva su horizonte vigente.
- Los registros locales con `source_id=NULL` generan Diario y saldos Cash sin errores, colisiones ni pérdida de filas duplicadas válidas del Diario.
- La migración conserva los IDs externos históricos y los datos Cash cerrados; las referencias locales no se confunden con IDs externos.
- Los mismos registros de obra son seleccionados con maestros locales; presupuesto conserva sus reglas de signos, agrupación y rubro operativo.
- Cuentas sin clasificación se informan y conservan sus movimientos contables.
- Un fallo de Cash revierte su transacción y no cierra el período. El reintento posterior no vuelve a importar libros ya confirmados.
- Cerrar o recargar la pantalla durante la ejecución no pierde el seguimiento ni cancela el proceso backend; al volver se puede consultar el avance persistido. El reintento continúa desde el paso pendiente sin repetir las importaciones confirmadas.
- La acción independiente de reconstrucción Cash no consume Mayores pendientes ni una mezcla de empresas parcialmente actualizadas.
- El Diario conserva el dato original de subcuenta; el Mayor mantiene la equivalencia `0`/vacía y coincide con la verificación contable previa.
- Los saldos contables originales y movimientos históricos 2024–2025 permanecen intactos; el paso ICC conserva su actualización auxiliar explícita.

## 10. Definiciones confirmadas

Además del cambio de origen y el orden Actualización ERP → consumidores locales, quedaron confirmados:

1. **Empresas obligatorias:** únicamente 1, 2 y 5.
2. **Períodos y etapas posteriores:** inicio en el mes operativo en cierre o abierto vigente; incluir el abierto inmediatamente siguiente si contiene movimientos en alguno de los CSV contables. Aplicar el mismo alcance a las tres empresas y a los procesos posteriores. En el ejemplo, noviembre–diciembre se actualizan en libros, clasificación de obras, ICC, presupuesto y Cash; el cierre opcional afecta únicamente noviembre. Los rangos históricos libres y la reapertura con cascada se definen más adelante.
3. **Selección y recepción de archivos:** cada CSV se carga directamente en su fila y reemplaza solo ese archivo de nombre fijo en GCP, sin guardar contenido en la base. Cargar y sincronizar son acciones independientes. Completa exige los tres Diarios e importa pendientes solo para las empresas seleccionadas. Solo pendientes permite actualizar las empresas elegidas y Cash sin reprocesar libros ni presupuesto. El control de importación no condiciona la subida ni activa automáticamente el procesamiento.

4. **Referencias Cash:** FK locales explícitas y `source_id` únicamente como ID ERP opcional, con la transición descrita.
5. **Ejecución y seguimiento:** coordinación backend con avance, resultados y errores persistidos, consulta y reanudación sin depender de mantener abierta la pantalla.

El timer usa `servidor_ahora` de la respuesta y el tiempo transcurrido desde su recepción, evitando que un desfase del reloj del navegador lo deje en cero. Los tiempos UTC antiguos sin zona horaria también se interpretan como UTC y antes de la primera etapa se utiliza `created_at`.

El **Registro de validaciones** de la pantalla consulta `resultado.validaciones` de la ejecución: configuración aceptada, etapas completadas y errores con fecha y contexto. En un fallo de conciliación se conserva su detalle en una transacción posterior al rollback de Cash, sin confirmar reales ni cierres rechazados. Cada diferencia informa control, empresa, período, cuenta ERP o asiento, calculado, esperado y diferencia. Los reintentos agregan entradas sin borrar errores previos. Se conservan hasta los primeros 100 detalles devueltos por la conciliación, indicando el total si es mayor. El usuario puede descargar el registro JSON y consultar las últimas 50 ejecuciones desde `GET /erp/sincronizaciones/historial`; `GET /erp/sincronizaciones/{id}` entrega el registro completo. Los registros de ejecuciones anteriores a esta mejora pueden contener solo el mensaje general original. No requiere tablas ni migraciones nuevas.

Los contratos HTTP, la migración y la integración están implementados. La reapertura de un período es explícita y confirmada; elimina sus reales y lo deja ABIERTO y sin procesar. El procesamiento de los meses posteriores al vigente y siguiente, y los rangos libres, continúan pendientes de definición.

Referencias: [Actualización ERP](actualizacion_erp.md), [ejecución verificada 2026](ejecucion_actualizacion_erp_2026.md), [períodos Cash](cash_periodos.md), [proyecciones Cash](cash_proyecciones.md), [maestro local de cuentas](importacion_local_erp_paso_1_maestros_cuentas.md).

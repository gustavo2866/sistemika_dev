# Actualización ERP — especificación del proceso periódico

Estado: implementado como servicio backend y comandos de ejecución. Migración `9f144e1d4bea` aplicada en desarrollo. Verificado con pruebas unitarias y PostgreSQL aislado; ejecutado enero–noviembre de 2026 en desarrollo para las cinco empresas, con 55 verificaciones contra el Mayor ERP sin diferencias aplicando la equivalencia subcuenta `0`/vacía. Ver [resultado de ejecución](ejecucion_actualizacion_erp_2026.md). Producción no fue modificada. La integración con la sincronización y sus consumidores está implementada y se documenta en [Sincronización ERP desde libros locales](sincronizacion_erp_desde_libros_locales.md), con migración adicional `b873fe921c40` aplicada en desarrollo. La sincronización acota el coordinador al alcance operativo confirmado; los comandos independientes conservan la propagación general descrita aquí.

## Operación implementada

Desde `backend`, para actualizar una empresa y su ventana:

```powershell
python scripts/actualizar_erp.py --env-file .env --empresa 1 --desde 2026-01 --hasta 2026-11 --archivo "data/erp/reporte_diario_operativo batia.CSV" --report tmp/actualizacion_batia.json
```

El comando ejecuta directamente, sin vista previa ni parámetro modo. `--encoding` es opcional; por defecto intenta UTF-8 con BOM y luego Windows-1252. El archivo se conserva íntegro por SHA-256 en `backend/data/erp/actualizaciones/`, excluido de Git. Su copia conserva también los campos sin columna local, incluidos los dos `descrip` y `feccar`.

Para recalcular exclusivamente con datos locales, sin archivo:

```powershell
python scripts/recalcular_erp_mayor.py --env-file .env --empresa 1 --desde 2026-01 --hasta 2026-11 --report tmp/recalculo_batia.json
```

Ambos comandos propagan una sola vez hasta el último Mayor o período local ya registrado de la empresa. Si hay saldos pendientes anteriores a la ventana, los recalculan primero con el Diario local para disponer de una apertura vigente. No controlan cierres: esa validación pertenece al proceso superior.

Si una ejecución termina en `ERROR`, su ID y el primer paso fallido aparecen en el informe. Para reintentar con la misma copia del archivo, sin repetir meses confirmados:

```powershell
python scripts/reanudar_actualizacion_erp.py --env-file .env --ejecucion 123 --report tmp/actualizacion_reanudada.json
```

La reanudación acepta ejecuciones registradas en `ERROR`, comprueba la huella del archivo y que sus meses confirmados no hayan sido reemplazados por otra ejecución. Si es necesario corregir el CSV, iniciar una nueva actualización con el archivo corregido. Una terminación abrupta del proceso que no alcance a registrar el error puede dejar el estado `EJECUTANDO`; no se toma automáticamente esa ejecución, para evitar dos procesos activos sobre la misma empresa. La recuperación operativa de ese caso corresponde al proceso superior.

Los comandos generan informes JSON y devuelven código 0 al completar o 1 ante un error controlado. No actualizan Cash, presupuestos, ICC ni marcas globales de períodos. `es_obra` no se infiere en esta etapa: en nuevos registros se usa `false`; al conservar una fila existente del Mayor, se conserva su valor. Su integración con las reglas operativas se revisará posteriormente.

Entradas reutilizables para el proceso superior:

- `actualizar_erp(engine, empresa_id, periodo_desde, periodo_hasta, archivo_csv)`.
- `recalcular_mayor(engine, empresa_id, periodo_desde, periodo_hasta)`.
- `reanudar_actualizacion(engine, ejecucion_id)`.
- `actualizar_diario_mes(session, ...)` y `recalcular_mayor_mes(session, ...)`: operaciones separadas sin commit propio; el coordinador confirma el mes completo.

Implementación: [servicio](../../backend/app/services/erp_actualizacion_service.py), [lector CSV](../../backend/app/services/erp_actualizacion_csv.py), [registro técnico](../../backend/app/models/erp/actualizacion.py).

Nombre del proceso: **Actualización ERP**. El nombre «sincronización» queda reservado para el proceso existente. Aunque conserva ERP en su nombre, la actualización periódica lee los CSV y trabaja sobre la base local; no consulta ni modifica la base del ERP.

## 1. Objetivo y alcance confirmado

Actualizar el Libro Diario local desde los CSV operativos y calcular el Libro Mayor local a partir de esos movimientos y de los saldos históricos disponibles.

- Recibir un rango inclusivo de períodos, desde/hasta, con año mayor a 2025.
- Extraer de los archivos solamente los movimientos del rango solicitado. Los archivos pueden contener años anteriores: esas filas no se importan.
- Incorporar todos los movimientos de una única empresa por ejecución, sin limitar la carga a Cashflow o gastos de obra. El procesamiento conjunto de empresas corresponde a un proceso superior.
- Trabajar exclusivamente con Mayor de nivel `subcuenta`. No importar ni generar registros de nivel `cuenta`.
- Resolver las cuentas contra el maestro local por `nro_cuenta`, no por código extendido.
- Crear las cuentas faltantes activas, con origen `CSV` y clasificación `PENDIENTE`.
- Conservar la clasificación, nombre, actividad e identificadores de las cuentas existentes.
- El proceso periódico no accede al Mayor del ERP. El recálculo utiliza exclusivamente el Diario y los saldos de base ya disponibles localmente.
- Separar la actualización del Diario del recálculo del Mayor. El recálculo debe incluir los períodos posteriores existentes cuyos saldos dependan de los períodos actualizados.

La actualización inicial del maestro de cuentas y la carga histórica de Diario y Mayor 2024–2025 están implementadas y ejecutadas en desarrollo como procesos separados. La carga histórica copia directamente todos los movimientos de todas las empresas y solo nivel subcuenta del Mayor, sin recalcular ni corregir datos del ERP. Resultado: 182.437 filas de Diario y 372.115 de Mayor, verificadas sin diferencias en los campos copiados. Producción no fue modificada por esta carga. Ver [Carga histórica ERP 2024–2025](carga_historica_erp_2024_2025.md). Actualización ERP utiliza la base histórica local sin consultar nuevamente el Mayor del ERP.

Referencia: [Paso 1 — Maestro local de cuentas](importacion_local_erp_paso_1_maestros_cuentas.md).

### Actualización por ventana — secuencia confirmada

**Actualizar Diario:** recibe una empresa, un rango de períodos y su CSV; actualiza las cuentas faltantes y reemplaza los movimientos del Diario local exclusivamente para esa empresa y ese rango. No recalcula ni reemplaza filas del Mayor.

**Recalcular Mayor:** trabaja exclusivamente con datos locales, sin leer los CSV ni consultar ERP. Calcula movimientos y saldos a partir del Diario local y de la base de saldos anterior al inicio del recálculo. Puede ejecutarse nuevamente sin volver a importar el Diario.

Para una ventana de marzo a mayo, con Mayores existentes hasta noviembre, el orden es:

1. Actualizar el Diario de marzo y recalcular el Mayor de marzo.
2. Actualizar el Diario de abril y recalcular el Mayor de abril, usando el cierre de marzo ya recalculado.
3. Actualizar el Diario de mayo y recalcular el Mayor de mayo, usando el cierre de abril ya recalculado.
4. Al terminar la ventana completa, recalcular el Mayor de junio a noviembre, en orden cronológico, conservando sus Diarios locales.

No recalcular junio a noviembre después de cada mes de la ventana. El recorrido posterior se ejecuta una sola vez, después de completar mayo. Si no hay Mayores posteriores, no se requiere ese recorrido.

Implementado: reutilizar una única operación `recalcular_mayor_mes(session, empresa, periodo)`, que lee el Diario local y el saldo previo local. El coordinador de Actualización ERP la invoca después de actualizar cada mes de la ventana y, al terminar, para cada mes posterior existente. Ambos recorridos comparten fórmulas, agrupaciones y validaciones. La operación también permite reintentar un recálculo sin reimportar CSV.

### Criterio de parada — confirmado

- Si falla la actualización del Diario de un mes, detener la ejecución: no recalcular su Mayor ni procesar los meses siguientes.
- Si falla el recálculo del Mayor de un mes dentro de la ventana, detener la ejecución antes de avanzar al mes siguiente.
- Iniciar el recorrido de Mayores posteriores únicamente después de completar correctamente el Diario y el Mayor de todos los meses de la ventana.
- Si falla un mes durante el recorrido posterior, detener ese recorrido; no calcular los meses siguientes utilizando un cierre anterior desactualizado.
- Informar la empresa, el período, la operación fallida y el motivo. No declarar completa la ejecución ni actualizados los saldos que todavía dependan de cálculos pendientes.

Implementado: registrar por empresa los meses completados y el primer paso fallido para reanudar una ejecución en ERROR sin repetir meses confirmados. La política de rollback por mes está confirmada y se detalla en el apartado 7. Si estas operaciones se incorporan a la sincronización existente, conservar estos criterios de parada y aprovechar sus mecanismos de ejecución.

**Fuera de esta etapa:** el seguimiento visual del avance, errores y pendientes se definirá más adelante, posiblemente dentro de la interfaz de sincronización. Este aplazamiento no modifica los criterios de parada ni la obligación de informar el fallo.

## 2. Estructura comprobada de los archivos

Se revisaron los cinco archivos operativos disponibles en `backend/data/erp`, sin modificarlos. Estos resultados describen los archivos actuales, no garantizan la cobertura de futuras entregas.

| Archivo | Filas de movimientos | Períodos presentes |
|---|---:|---|
| `reporte_diario_operativo batia.CSV` | 120.371 | 2025-01 a 2026-11 |
| `reporte_diario_operativo guare.CSV` | 1.306 | 2025-01 a 2026-11 |
| `reporte_diario_operativo norfork.CSV` | 47.940 | 2025-01 a 2026-11 |
| `reporte_diario_operativo torres.CSV` | 5.518 | 2025-01 a 2026-11 |
| `reporte_diario_operativo wercolich.CSV` | 4.988 | 2025-01 a 2026-11 |

Características observadas:

- Separador `;`, fecha contable `DD/MM/YYYY`, coma decimal.
- Los archivos pudieron leerse con Windows-1252. La implementación debe admitir una codificación explícita y UTF-8 con BOM; no sustituir caracteres inválidos silenciosamente.
- 22 columnas con nombre y una columna final vacía por el separador de cierre.
- El encabezado `descrip` aparece dos veces, en posiciones 12 y 16. No usar un diccionario por nombre sin resolver esta duplicación, porque perdería una columna.
- No contienen empresa, ID de movimiento del ERP, código extendido, moneda de la cuenta, actividad ni clasificación contable.
- No se detectaron filas de ancho incorrecto, fechas inválidas, filas exactamente repetidas ni duplicados de la clave candidata que incluye fecha.
- En cada archivo, la suma de `debe + haber` fue cero para cada mes presente.
- Hay debe negativo y haber positivo en algunos movimientos. Conservarlos: no aplicar valor absoluto ni invertir todo el haber.

El período debe obtenerse de `Fecasi`, no del nombre del archivo ni de `feccar`.

## 3. Parámetros y responsabilidades por nivel

Parámetros confirmados:

| Parámetro | Regla |
|---|---|
| `empresa_id` | Obligatorio, una sola empresa existente en `erp_empresas`, identificada por su campo `empresa_id` |
| `periodo_desde` | Obligatorio, `YYYY-MM`, como mínimo `2026-01` |
| `periodo_hasta` | Obligatorio, `YYYY-MM`, mayor o igual a desde |
| `archivo_csv` | Ruta al CSV ya disponible en el sistema de archivos del backend, correspondiente a la empresa indicada. No es una URL ni el contenido del archivo |

La empresa no se deduce de los movimientos porque no viene en el CSV. El proceso superior asigna el archivo a la empresa y la pasa como parámetro. Actualización ERP valida que esa empresa exista; no usa el ID interno `erp_empresas.id` en lugar de su identificador de negocio `empresa_id`.

**Recepción del archivo — confirmado:** Actualización ERP recibe directamente su ruta y valida que corresponda a un archivo existente y legible. El upload, la descarga y la ubicación previa del CSV pertenecen a otro proceso y no forman parte de esta operación. No se aceptan URLs ni se realizan descargas desde Actualización ERP.

**Ejecución directa — confirmado:** no recibe parámetro `modo` ni requiere una vista previa o aprobación de un plan. Ejecuta las validaciones y, si se cumplen, procesa la actualización aplicando los criterios de parada definidos.

**Actualización ERP:** procesa solo la empresa recibida. Valida formato y límites del rango, contenido del CSV, balance, cuentas y disponibilidad del saldo local anterior necesario para calcular. No exige archivos de otras empresas ni decide si el conjunto de empresas y períodos está completo.

**Proceso superior:** selecciona las empresas, asigna sus archivos, valida los períodos que deben procesarse y comprueba que cada exportación esté completa. Decide si corresponde ejecutar Actualización ERP para cada empresa y consolida los resultados. Puede integrarse con la sincronización existente; ese diseño queda para otro paso.

No se recibe un parámetro de «cobertura» en Actualización ERP. La validación conjunta de empresas y períodos se documentará en el proceso superior. Esto no elimina las validaciones técnicas del rango ni permite calcular con un saldo previo faltante.

### Mes sin movimientos — criterio confirmado

En este nivel se considera que el archivo recibido está completo para la empresa y los períodos indicados. El proceso superior es responsable de garantizar esa integridad antes de invocar la actualización.

Si un mes de la ventana no tiene filas en el CSV:

- Se considera un mes sin movimientos, sin pedir una confirmación adicional ni tratarlo como un período faltante del archivo.
- Se reemplaza el Diario de ese mes por un conjunto vacío para la empresa. Si había movimientos locales, se eliminan como parte del reemplazo mensual.
- Se recalcula el Mayor con movimientos del período iguales a cero, conservando por cada clave los saldos finales del mes anterior como saldo anterior y saldo final del mes actual.
- Se continúa con el siguiente mes de la ventana siguiendo las mismas reglas de cálculo y parada. La cantidad de movimientos informada para el mes es cero.

Ejemplo: si marzo termina con saldo 100 y abril no tiene movimientos, abril tendrá saldo anterior 100, movimiento 0 y saldo final 100. Mayo partirá de ese cierre de abril.

Esto no permite sustituir por cero un saldo previo local faltante: la base necesaria para calcular debe estar disponible. Se mantienen las validaciones técnicas del contenido del CSV, aunque su integridad para la ventana sea responsabilidad del proceso superior.

## 4. Mapeo al Libro Diario local

Las posiciones de esta tabla comienzan en 1.

| Origen | Destino / tratamiento |
|---|---|
| Empresa configurada para el archivo | `empresa_id` |
| `Fecasi` (1) | `fecha`; derivar `periodo_anio` y `periodo_mes` |
| `tipo_asiento` (2) | `tipo_asiento`, identificador conservado como texto |
| `nro_asiento` (3) | `nro_asiento`, texto |
| `Nro_renglon` (4) | `nro_renglon`, texto |
| `referencia` (5) | Conservar en trazabilidad; sin columna equivalente actual |
| `descrip_movs` (6) | `descripcion`; si está vacía, usar `descrip_asis`. Si ambas están vacías, dejar sin descripción y continuar |
| `nro_cta` (7) | `cuenta_codigo`, corresponde a `erp_cuentas.nro_cuenta` |
| `desc_pdc` (8) | Nombre provisional solo para dar de alta una cuenta faltante |
| `subs_descrip` (9) | Conservar en trazabilidad, sin crear automáticamente otro maestro |
| `tipo_subcta` (10) | `tipo_subcuenta` |
| `nro_subcuenta` (11) | `nro_subcuenta`, texto; conservar ceros iniciales |
| Primer `descrip` (12) | Conservar por posición en trazabilidad |
| `tipo_comp`, `sucursal`, `nrocomp` (13–15) | Conservar en trazabilidad |
| Segundo `descrip` (16) | Conservar por posición en trazabilidad |
| `descrip_asis` (17) | Descripción general del asiento; usar como `descripcion` únicamente si `descrip_movs` está vacía |
| `feccar` (18) | Fecha de carga de origen; conservar sin asumir zona horaria |
| `nombre` (19) | Conservar en trazabilidad; no es el nombre del maestro de cuentas |
| `debe`, `haber` (20–21) | Decimales exactos, con su signo original |
| `ccosto` (22) | `centro_costo`, texto |
| Archivo y número de línea | `archivo_origen` y trazabilidad de importación |

**Fecha de carga — criterio confirmado:** el campo existente `cargado_en` registra la fecha y hora de la importación local, generada por el backend en UTC con zona horaria. No copiar `feccar` en ese campo ni usarla para determinar el período contable. Conservar `feccar` como dato original de trazabilidad, sin agregar una columna al Diario ni atribuir una zona horaria desconocida al timestamp del origen.

No truncar identificadores ni descripciones para hacerlos entrar en una columna. Reportar el conflicto y corregir el contrato o el dato antes de aplicar.

**Descripción del Diario — criterio confirmado:** usar `descrip_movs`; si es nula, vacía o solo contiene espacios, usar `descrip_asis`. Si ambas carecen de contenido, guardar la descripción nula sin detener la carga. Esta regla corresponde al texto del movimiento, no al nombre de la cuenta, que procede de `desc_pdc` para altas nuevas.

### Identidad y reprocesamiento — criterio confirmado

Cada fila del CSV seleccionada para la empresa y ventana recibidas se considera un movimiento válido y se importa con un `id` único generado localmente. No se presume que el sistema de origen garantice unicidad de fecha, tipo de asiento, número de asiento y renglón.

No validar unicidad por `empresa_id + fecha + tipo_asiento + nro_asiento + nro_renglon`, ni por otra combinación inferida de esos campos. Si varias filas coinciden en esos datos, o incluso en todo su contenido, importar todas como registros independientes. No bloquearlas, fusionarlas ni descartarlas como duplicados. Esta decisión no elimina las validaciones técnicas necesarias para leer fechas, cuentas e importes y calcular los saldos.

**Identificador de origen — criterio confirmado:** `source_id` conserva su significado de ID externo del ERP. En los registros históricos importados desde ERP, conservar su valor. En los registros del Diario procedentes del CSV y en los nuevos registros del Mayor calculados localmente, guardar `source_id = NULL` y utilizar el `id` local único como identificador del registro. No usar el número de línea ni fabricar un ID del ERP a partir de los datos del asiento.

La implementación requiere una migración que permita `source_id` nulo en ambos libros, conservando la unicidad para los valores externos no nulos y todos los valores históricos existentes. PostgreSQL permite múltiples nulos bajo esa restricción única. El reemplazo mensual debe seleccionar por empresa/período, no por `source_id`. Para conservar una fila existente del Mayor cuyos totales no cambien, resolverla por su agrupación mensual confirmada, sin exigir un `source_id`.

El recálculo periódico no reescribe la base histórica 2024–2025. Si se reutiliza una fila de Mayor de un período procesado por Actualización ERP, el resultado tiene origen local y su `source_id` queda nulo; no conservar un ID externo como si identificara el nuevo cálculo. El análisis y adaptación de los consumidores, especialmente Cash y conciliación, se realizarán después de completar Actualización ERP; no son un requisito previo de esta etapa.

Las correcciones se aplican por reemplazo del período, sin emparejar movimientos mediante una clave de negocio. Si una corrección de fecha mueve un registro a otro mes, deben incluirse ambos meses en el rango solicitado para retirar la fila del mes anterior e importar la del mes correcto.

## 5. Maestro de cuentas durante la actualización

Para una cuenta existente no eliminada, conservar ID, nombre, código, actividad, origen y clasificación local. Una cuenta inactiva con movimientos genera advertencia, sin reactivarla ni excluir sus asientos.

**Cuenta eliminada presente en el CSV — criterio confirmado:** recuperar automáticamente la cuenta existente, conservando su ID, número, nombre, código y asignaciones de clasificación. Limpiar `deleted_at`, asignar `activo = true` y dejarla pendiente de clasificación con la señal definida a continuación, e importar sus movimientos sin detener el mes. No crear otra cuenta ni cambiar `origen_alta`: reactivación y origen de alta son datos diferentes. Esta regla corresponde al proceso periódico CSV; no modifica el mecanismo de recuperación explícita de la carga inicial del maestro ERP.

**Señal de reactivación — campo existente:** reutilizar `estado_clasificacion` con el valor `PENDIENTE_REACTIVADA`, presentado como «Pendiente — reactivada». No agregar `reactivada_en` ni otro campo. Este valor identifica una cuenta pendiente de revisión y debe incluirse en los filtros y reglas de cuentas pendientes junto con `PENDIENTE`. Conservarlo en posteriores importaciones; al completar la revisión, pasar a `COMPLETA`. Mantener `origen_alta` sin cambios y registrar la recuperación en el resultado del mes. La recuperación y su estado pertenecen a la transacción del mes y se revierten si falla su Diario o Mayor. Implementar esta extensión requiere ampliar la restricción de valores permitidos del campo existente y sus opciones de presentación; no crea una columna nueva.

Para una cuenta nueva:

- Buscar por `nro_cta` en todo el maestro, incluidos eliminados.
- Crear una sola cuenta aunque aparezca en varias empresas o archivos.
- Asignar como `descripcion` la primera `desc_pdc` no vacía del número de cuenta, sin espacios externos y respetando el orden de filas del archivo dentro de la ventana recibida. Si todas están vacías, usar `Cuenta <número>`. Determinar ese nombre antes de dar de alta la cuenta, para no usar el nombre de respaldo si existe una descripción no vacía más adelante en la ventana.
- Asignar `activo = true`, `origen_alta = CSV`, `estado_clasificacion = PENDIENTE`.
- Dejar sin completar código, moneda y clasificaciones ausentes. No consultar ERP ni inferirlas por el número de cuenta.
- Mantener vacíos `erp_origen`, `creado_en_erp` y `ultima_sincronizacion_erp` para esta alta.
- **Nombres diferentes — criterio confirmado:** si el mismo número nuevo aparece con distintas descripciones, usar la primera descripción no vacía como nombre provisional y continuar la carga. No bloquear ni cambiar el nombre por las siguientes apariciones. La cuenta permanece `PENDIENTE` para su revisión. Una cuenta que ya existía conserva siempre su nombre local.

Una cuenta pendiente recibe movimientos y saldos. Su falta de clasificación no bloquea la contabilidad ni la elimina de los totales. Su uso operativo en Cash y obra se evalúa por las reglas de esos consumidores.

Reglas ya acordadas para atributos derivados:

- `nivel_1`, `nivel_2`, `nivel_3`: tres primeros segmentos numéricos de `cod_cuenta`; `1.01.02.002` produce `1`, `1`, `2`. Recalcular para las cuentas utilizadas en el rango. Sin código válido, informar y no inventar ceros; para una cuenta nueva permanecen nulos.
- `es_resultado`: `S` si `tipo = Resultado`, `N` para los demás tipos definidos y nulo si falta tipo. No es editable manualmente.

La actualización no confirma clasificaciones ni cambia automáticamente una cuenta de pendiente a completa. La recuperación de una cuenta eliminada sí la devuelve a pendiente, conservando sus asignaciones para que puedan revisarse.

## 6. Construcción del Mayor local

**Agrupación del Mayor — criterio confirmado:** generar una fila por empresa, período, cuenta, tipo de subcuenta, número de subcuenta y centro de costo.

`empresa_id + cuenta_codigo + tipo_subcuenta + nro_subcuenta + centro_costo`.

Se agrega año/mes y se fija `nivel = subcuenta`. Sumar los movimientos que coincidan en todas esas dimensiones; si cambia la subcuenta o el centro de costo, generar filas separadas. Una cuenta sin subcuenta informada se agrupa con subcuenta nula; no se descarta ni se transforma en nivel `cuenta`. El Mayor no incluye número de asiento ni renglón en su agrupación.

Normalizar espacios externos y vacíos como nulos en las dimensiones opcionales, conservando el original en trazabilidad. Para el número de subcuenta del Mayor, la cadena exacta `0` (tras quitar espacios externos) equivale a vacío y se representa como nulo. Aplicar esta regla a las aperturas del mes anterior, los movimientos y las filas existentes al recalcular: agrupar y sumar, sin descartar importes. El Diario conserva el valor original y el histórico 2024–2025 no se modifica. No extender esta equivalencia al tipo de subcuenta ni al centro de costo; otros códigos con ceros iniciales, como `001`, conservan su identidad. La comparación contra el Mayor ERP utiliza la misma equivalencia. La unicidad debe considerar iguales dos dimensiones nulas; una restricción SQL ordinaria con nulos puede no garantizarlo.

Para cada clave y mes:

```text
total_debe      = suma(debe del Diario)
total_haber     = suma(haber del Diario)
saldo_periodo   = total_debe + total_haber
saldo_anterior  = saldo_acumulado del mes inmediatamente anterior
saldo_acumulado = saldo_anterior + saldo_periodo
```

Estos cálculos usan los signos del archivo. Ejemplo: saldo anterior 100, debe 30 y haber -20 producen movimiento 10 y saldo final 110. **Unidad monetaria — criterio confirmado:** utilizar los importes tal como vienen en el CSV, sin cotizaciones ni conversiones monetarias, independientemente de la moneda indicada en el maestro de cuentas. El CSV no identifica la moneda de los importes; no inferirla ni modificar los valores por ese motivo. Las fórmulas operan directamente con los valores recibidos y la base de saldos local.

### Implementación del recálculo y medición

En PostgreSQL, aperturas y movimientos se agrupan con `SUM(NUMERIC)` en la base. La normalización de dimensiones contempla los mismos espacios que `str.strip()` y mantiene la equivalencia exclusiva de subcuenta `0`/vacía. SQLite utiliza sumas `Decimal` en las pruebas para no introducir la imprecisión de su suma en punto flotante.

Se conservan los IDs existentes por clave, se retiran duplicados y filas obsoletas y se aplican altas/modificaciones en lotes de hasta 1.000 registros, dentro de la transacción mensual original. Las filas cuyos datos contables, dimensiones y referencias ya coinciden no se reescriben: conservan `version`, `updated_at`, `recalculado_en`, clasificación de obra y ajuste ICC. La certificación de que el mes fue recalculado en la nueva ejecución se registra siempre en `erp_actualizaciones_periodos`, incluso si no cambia ninguna fila del Mayor. Cuando una fila cambia, actualiza sus marcas; los ajustes ICC solo se invalidan según el criterio definido abajo.

Cada mes confirmado incorpora `tiempos.diario_segundos` cuando importa Diario y `tiempos.mayor_segundos` para el recálculo. Miden cada operación dentro de la transacción, incluida su escritura; la confirmación de la transacción y la coordinación externa quedan comprendidas en el tiempo general de la etapa.

### Base y continuidad

- Enero de 2026 parte de diciembre de 2025 importado desde ERP, exclusivamente nivel subcuenta, una vez validada su cobertura.
- Cualquier mes posterior necesita el mes anterior completo en la base local. Si falta, bloquear indicando empresa y período; no saltar al último mes disponible.
- La ausencia de una clave anterior permite saldo cero únicamente cuando se verificó la cobertura completa del mes anterior y de la base histórica. Ausencia de datos y saldo cero no son equivalentes.
- Considerar la unión de claves con saldo previo y claves con movimientos actuales. Una clave sin movimientos conserva su saldo, aunque no aparezca en el CSV actual.
- Un mes sin movimientos arrastra los saldos del período anterior. Propuesta de almacenamiento: materializar filas de arrastre al menos para claves con saldo previo distinto de cero. Registrar igualmente el mes procesado cuando la empresa tenga cero movimientos y cero saldos.
- No sumar registros de nivel `cuenta` a los de nivel `subcuenta` ni utilizarlos para completar faltantes.

**Cambio de año — criterio confirmado:** enero toma el saldo final de diciembre como saldo anterior y aplica todos los movimientos del CSV con sus signos e importes originales. No reiniciar saldos de cuentas de resultado ni de otras cuentas por el solo cambio de año. No generar asientos de cierre o apertura ni excluir o compensar los que traiga el archivo. Se mantiene la misma fórmula de continuidad mensual, también entre diciembre de 2025 y enero de 2026.

**Importes ajustados por ICC — criterio confirmado:** los campos existentes `total_debe_actualizado` y `total_haber_actualizado` representan importes ajustados por ICC, no una fecha o estado de sincronización. Actualización ERP no calcula ese ajuste: al crear una fila del Mayor, ambos quedan nulos; al modificar `total_debe` o `total_haber` de una fila existente, invalidar ambos asignándoles nulo. Si ambos totales originales permanecen iguales, conservar los ajustes existentes. No sustituir nulo por cero ni copiar un ajuste anterior a totales modificados. El proceso existente de actualización por ICC podrá calcularlos posteriormente; no se lo invoca automáticamente en esta etapa. El análisis de impacto sobre sus consumidores queda para después de completar Actualización ERP.

### Correcciones de períodos anteriores

Modificar marzo cambia potencialmente la apertura de abril y los saldos siguientes, aunque solo se solicite importar marzo.

Regla confirmada: dentro de la ventana solicitada, actualizar Diario y recalcular Mayor mes a mes, en orden cronológico. Al completar la ventana, recorrer una sola vez desde el mes siguiente a su fin hasta el último período con Mayor existente de cada empresa, recalculando únicamente el Mayor sobre los Diarios locales conservados. El resultado distingue **ventana de actualización del Diario y Mayor** y **períodos posteriores de recálculo exclusivo del Mayor**.

Propuesta: si existe un recálculo pendiente anterior al comienzo de la ventana, resolver primero esa apertura utilizando los Diarios locales. No comenzar la ventana con un saldo previo desactualizado.

**Control de cierres — confirmado:** el proceso superior controla la afectación de períodos cerrados para todo el alcance, incluidos los meses posteriores. Actualización ERP no decide si un período cerrado o en cierre puede modificarse ni vuelve a bloquear por su estado; ejecuta el alcance que el proceso superior haya autorizado. No modifica los estados de cierre.

**Diario local sin filas en meses posteriores — criterio confirmado:** al recalcular, considerar cero movimientos y arrastrar los saldos del mes anterior. No bloquear por la sola ausencia de filas del Diario ni crear una declaración adicional de cobertura en este nivel. El proceso superior debe garantizar que el Diario local utilizado esté completo para el alcance solicitado. La comprobación de disponer del saldo previo necesario para calcular se mantiene: ausencia de movimientos no equivale a ausencia de base de saldos.

Los saldos posteriores afectados todavía no recalculados no se consideran actualizados. Su seguimiento visual queda para una etapa posterior.

## 7. Validaciones y aplicación propuestas

1. Validar la empresa recibida, existencia y legibilidad de su archivo, formato del rango y años mayores a 2025. La validación conjunta de empresas y períodos y la integridad de la exportación corresponden al proceso superior.
2. Leer encabezado por posición, respetar comillas y separadores del formato CSV, validar fechas y seleccionar el rango. Las filas fuera de rango se cuentan como excluidas; no se actualizan.
3. Validar números de cuenta, fechas, decimales y longitudes necesarias para procesar; informar archivo y línea. Una fecha ilegible bloquea porque no permite determinar si la fila pertenece al rango. Los datos de asiento y renglón se conservan sin exigirles unicidad.
4. Resolver las cuentas por número, incluidas las eliminadas: recuperar estas últimas con estado pendiente y señal de reactivación, sin bloquear la carga por ese motivo. Las filas coincidentes del CSV se aceptan como movimientos independientes.
5. **Control de balance — confirmado:** sumar `debe + haber` por mes con Decimal. Si el resultado es distinto de cero, informar una advertencia con empresa, período e importe de la diferencia y continuar la actualización. Conservar todos los movimientos y sus signos e importes, sin corregir ni compensar el desbalance. No bloquear por diferencias de balance ni exigir un control por asiento basado en una clave de origen cuya integridad no se garantiza. Esto no elimina los errores técnicos que impidan interpretar un importe o calcular los saldos.
6. Para la empresa recibida, determinar altas de cuentas, reemplazos de movimientos y alcance posterior del recálculo, y comprobar base histórica y continuidad local necesarias para calcular. No requiere una instancia de vista previa ni aprobación de un plan.
7. Recorrer la ventana en orden cronológico: para cada mes, actualizar Diario y luego recalcular su Mayor. Utilizar el contenido del archivo validado y proteger el estado local frente a cambios concurrentes. No avanzar al siguiente mes si falla el actual.
8. Solo después de completar la ventana, recorrer una vez los meses posteriores hasta el último Mayor existente por empresa, recalculando el Mayor sin actualizar sus Diarios ni leer CSV.
9. En cada recálculo mensual, validar `saldo_anterior + saldo_periodo = saldo_acumulado`, apertura igual al cierre anterior y correspondencia entre totales del Diario y del Mayor. Reutilizar estas comprobaciones en ambos recorridos.
10. **Rollback por mes — confirmado:** dentro de la ventana, las altas de cuentas y los cambios del Diario y Mayor del mes se confirman en una misma transacción, manteniendo separadas las operaciones de actualización y cálculo. Si falla cualquiera, revertir todo ese mes y detener la ejecución; conservar los meses anteriores confirmados. En el recorrido posterior, confirmar cada mes del Mayor en su propia transacción; si falla, revertir ese mes y detener el recorrido. No se revierte toda la ventana. Los registros de resultado y progreso del mes, si se incorporan, deben confirmarse junto con sus datos. Marcar la ejecución completa solo al finalizar ambos recorridos y comprobar que no hubo cambios concurrentes del Diario.

Propuesta: bloquear actualizaciones concurrentes que se solapen, incluyendo recálculos posteriores y escrituras del proceso de sincronización existente. El control de períodos cerrados corresponde al proceso superior y debe coordinarse con esos bloqueos para mantener válida su autorización durante la ejecución.

El reemplazo es completo por empresa/período, no una suma de las filas recibidas a las existentes. Un archivo parcial no sirve como reemplazo. Repetir la misma entrada debe producir las mismas cantidades, movimientos e importes, conservando todas las repeticiones que traiga el CSV y sin acumular otra copia del lote anterior. No exige conservar los IDs de las filas reemplazadas ni modifica innecesariamente el maestro.

## 8. Análisis de impacto — etapa posterior

Por decisión del usuario, el análisis del impacto sobre lo existente se realizará una vez concluido el proceso Actualización ERP. No condiciona el desarrollo actual ni incorpora adaptaciones de otros procesos a esta etapa.

Temas para esa revisión posterior:

- Selección y clasificación de movimientos de obra y presupuestos, incluido `es_obra`.
- Mapeos, movimientos, saldos derivados y conciliación de Cash.
- Uso de identificadores de los libros por otros consumidores y tratamiento de sus referencias después de un reemplazo.
- Integración con la sincronización existente y consolidación de resultados por empresa/período.

La postergación no cambia el flujo ya acordado: actualizar Diario y Mayor mes a mes dentro de la ventana y recalcular una sola vez los Mayores posteriores existentes. Tampoco cambia la responsabilidad del proceso superior sobre períodos cerrados. En esta etapa no se modifican los estados de cierre ni se marca como completo un período global por actualizar una sola empresa.

## 9. Persistencia y trazabilidad implementadas

`erp_actualizaciones` registra empresa, rango, tipo de operación, estado, archivo original, copia conservada, SHA-256 y resultado JSON. Este último contiene meses confirmados, advertencias, filas excluidas y errores. Cada mes del Diario incluye la relación entre ID local y línea del CSV; el archivo íntegro permite consultar los valores originales de esa fila.

`erp_actualizaciones_periodos` identifica empresa/período, ejecución y vigencia del Mayor. Se marca pendiente el tramo afectado en la misma transacción del primer mes corregido y vigente cada mes al confirmar su recálculo. Una fila de vigencia permite representar también un mes procesado con cero movimientos y cero saldos, sin confundirlo con una base inexistente.

La restricción parcial de ejecución activa impide dos Actualizaciones ERP simultáneas para la misma empresa. Cada mes bloquea escrituras concurrentes en cuentas, Diario, Mayor y marcas técnicas mientras calcula y confirma; no bloquea las lecturas. No consulta ni modifica los estados de cierre.

Correspondencia con los datos de trazabilidad definidos:

- Ejecución: ID local, tipo de proceso (actualización del Diario o recálculo del Mayor), parámetros, ambiente destino, usuario, inicio/fin, estado, versión de reglas y resumen de errores. La actualización registra además las huellas de archivos; el recálculo registra las versiones del Diario y de los saldos base utilizados.
- Archivo: empresa asignada, nombre, codificación, hash, cantidad leída, seleccionada y excluida. Conservar una copia identificable por hash para reproducir el lote, con almacenamiento por definir.
- Resultado por período de la empresa recibida: ejecución, totales, cantidad de filas y estado del cálculo. El proceso superior usa estos resultados para su validación conjunta y seguimiento; no convertirlos en una certificación automática de integridad de la exportación.
- Fila importada: ID local, archivo, línea y valores originales, incluidas las dos columnas `descrip` diferenciadas por posición. La línea sirve para trazabilidad del lote, no como ID permanente ni clave de deduplicación.
- Mayor: clave de agrupación, período y saldo previo usado en el libro; la ejecución que certifica el mes se registra en `erp_actualizaciones_periodos`.
- Pendiente de recálculo por empresa: primer período afectado, alcance posterior y ejecuciones de actualización que lo originaron. Distinguir cobertura del Diario de vigencia del Mayor.

Una ejecución interrumpida conserva los meses confirmados y el primer paso pendiente; no certifica como completa la ventana ni su propagación posterior. Los Mayores posteriores a un mes corregido pueden quedar pendientes hasta terminar su recorrido, estado que debe quedar explícito. El registro de auditoría es distinto de la confirmación transaccional de datos contables.

## 10. Definiciones cerradas y alcance posterior

| Tema | Propuesta / dato necesario |
|---|---|
| Proceso superior — fuera de este alcance | Definir selección de empresas, relación archivo/empresa y validación conjunta de períodos e integridad de las exportaciones y Diarios locales. Allí se controla también la afectación de períodos cerrados. Actualización ERP recibe una sola empresa y no pide un parámetro de cobertura |
| Unidad monetaria — resuelto | Utilizar directamente los importes recibidos, sin cotizaciones ni conversiones según la moneda del maestro de cuentas |
| Ejecución del recálculo — resuelto | Secuencia, parada ante fallos, rollback por mes y tratamiento de un Diario local sin filas como cero movimientos implementados con un cálculo mensual reutilizable. El seguimiento visual queda para una etapa posterior |
| Análisis de impacto — etapa posterior | Revisar integración con sincronización, Cash, presupuestos y demás consumidores una vez concluido Actualización ERP; no bloquea el desarrollo actual |
| Balance — resuelto | Una diferencia mensual de debe + haber genera advertencia y no detiene la actualización; se conservan los importes recibidos |

La identidad y su migración están implementadas: `id` local único; `source_id` nulo para registros CSV y cálculos locales, conservado en los históricos ERP. También está implementado el registro técnico de resultados y trazabilidad. Los ajustes ICC se invalidan en altas o cambios de totales originales y se conservan si estos no cambian. No quedan decisiones funcionales pendientes dentro de este alcance. La integración y revisión de impacto en otros consumidores quedan para después de completar este proceso.

## 11. Seguimiento y criterios de aceptación

- [x] Nombre acordado: Actualización ERP.
- [x] Postergar el análisis de impacto sobre lo existente hasta concluir Actualización ERP; mantener el recálculo de Mayores posteriores ya acordado.
- [x] Una sola empresa por ejecución; procesamiento conjunto y validación de períodos requeridos a cargo de un proceso superior.
- [x] Recibir `archivo_csv` como ruta al archivo disponible en el backend; upload y descarga a cargo de otro proceso.
- [x] Ejecución directa con validaciones, sin parámetro `modo`, vista previa ni aprobación de plan.
- [x] Archivo considerado completo para la empresa y ventana recibidas; un mes sin filas se procesa sin movimientos y arrastra los saldos anteriores, sin confirmación adicional.
- [x] Control de afectación de períodos cerrados a cargo del proceso superior, incluido el alcance posterior del recálculo.
- [x] Diario local sin filas en meses posteriores: cero movimientos y arrastre de saldos anteriores; el proceso superior garantiza la integridad del Diario. Detener si falta la base de saldos necesaria, no por ausencia de movimientos.
- [x] Aceptar todas las filas recibidas, incluidas las coincidentes, con ID local único por registro y sin validar una clave de negocio inferida del asiento/renglón.
- [x] Sin acceso al Mayor ERP durante el proceso periódico; usar exclusivamente datos locales para recalcular.
- [x] Separar actualización del Diario y recálculo del Mayor; incluir los Mayores posteriores existentes en el recálculo.
- [x] Procesar Diario y Mayor por mes dentro de la ventana; recorrer los Mayores posteriores una sola vez al terminarla.
- [x] Detener la ejecución si falla el Diario o el Mayor de un mes; no avanzar ni iniciar el recorrido posterior con la ventana incompleta.
- [x] Rollback por mes: Diario y Mayor juntos dentro de la ventana; solo Mayor en el recorrido posterior. Conservar los meses anteriores confirmados y detener ante un fallo.
- [x] Desbalance mensual del CSV: informar advertencia y continuar sin corregir ni compensar los importes recibidos.
- [x] Cambio de año: enero parte del cierre de diciembre y aplica todos los movimientos del CSV, sin reiniciar saldos ni generar, excluir o compensar asientos de cierre/apertura.
- [x] Utilizar los importes del CSV directamente, sin cotizaciones ni conversiones monetarias según el maestro de cuentas.
- [x] Agrupar Mayor por empresa, período, cuenta, tipo de subcuenta, número de subcuenta y centro de costo; siempre nivel subcuenta, también cuando esta no venga informada.
- [x] Ajustes ICC: `total_debe_actualizado` y `total_haber_actualizado` nulos al crear el Mayor o cambiar sus totales originales; conservarlos si estos no cambian. Su recálculo queda a cargo del proceso ICC existente.
- [x] `cargado_en`: fecha y hora de importación local generadas por el backend en UTC; no copiar `feccar` del CSV en ese campo.
- [x] Identidad: `id` local único; `source_id` nulo en Diario CSV y Mayor calculado localmente, conservando los identificadores externos históricos. Permitir nulos mediante migración sin quitar la unicidad de valores ERP no nulos.
- [x] Cuenta nueva con nombres diferentes: primera descripción no vacía como nombre provisional, sin bloquear la carga; si todas faltan, `Cuenta <número>`. Mantener clasificación pendiente.
- [x] Descripción del Diario: `descrip_movs`, luego `descrip_asis` si falta la primera; si ambas faltan, descripción nula sin detener la carga.
- [x] Cuenta eliminada detectada en CSV: recuperar automáticamente con el mismo ID, activa y pendiente, sin cambiar su origen ni bloquear el mes; registrar una señal de reactivación.
- [x] Reutilizar el campo existente `estado_clasificacion` para la señal de reactivación: `PENDIENTE_REACTIVADA`; no agregar un campo de fecha de reactivación.
- [x] Analizar encabezados, cobertura observada, signos y unicidad candidata de los cinco CSV actuales.
- [x] Cerrar las definiciones funcionales del proceso; separar el trabajo posterior del apartado 10.
- [x] Actualización inicial del maestro de cuentas implementada y ejecutada en desarrollo; no carga saldos.
- [x] Carga directa de Diario y Mayor 2024–2025 implementada y ejecutada en desarrollo: todas las empresas, Mayor solo subcuenta, sin recálculos ni correcciones; rollback conjunto ante fallos.
- [x] Incorporar al recálculo la comprobación de base anterior local y vigencia, exclusivamente de nivel subcuenta.
- [x] Implementar identidad local y migración, conservando los datos históricos; revisar consumidores en la etapa posterior.
- [x] Implementar `source_id` nullable en ambos libros conservando la unicidad de valores externos y admitiendo varios registros locales con nulo.
- [x] Implementar validaciones y aplicación transaccional de las operaciones separadas de actualización del Diario y recálculo del Mayor.
- [x] Verificar rango inválido, empresa inexistente y archivo faltante o inválido en la ejecución individual. La detección de exportaciones parciales corresponde al proceso superior.
- [x] Verificar un mes sin filas: reemplazo del Diario por vacío, arrastre de saldos anteriores y continuación de la ventana sin pedir confirmación adicional.
- [x] Verificar apertura faltante bloqueada, sin reemplazarla por cero.
- [x] Verificar que un mes posterior sin filas en el Diario arrastre saldos y permita continuar el recálculo sin controles adicionales de integridad en este nivel.
- [x] Verificar que filas coincidentes, incluso idénticas, se importen por separado y se incluyan todas en los totales; comprobar signos inversos, diferencias de balance, códigos con ceros iniciales y columnas de nombre repetido.
- [x] Verificar cuenta nueva CSV activa/pendiente y conservación de cuentas existentes, incluidas inactivas.
- [x] Implementar y verificar recuperación automática de cuentas eliminadas, señal de reactivación, conservación de ID/origen/asignaciones y rollback conjunto con el mes.
- [x] Verificar que repetir la entrada no duplique movimientos ni saldos.
- [x] Verificar corrección y eliminación de movimientos, incluyendo el recálculo de meses posteriores.
- [x] Verificar que recalcular el Mayor no lea CSV ni ERP y pueda reintentarse sin reimportar el Diario.
- [x] Verificar que el Diario actualizado marque el Mayor afectado como pendiente hasta completar el recálculo.
- [x] Verificar coordinación con el control de cierres del proceso superior, concurrencia y rollback por mes confirmado; reanudar desde el primer mes fallido sin repetir meses confirmados.
- [x] Verificar parada ante fallos del Diario, del Mayor dentro de la ventana y del Mayor en el recorrido posterior, con identificación de empresa, período y operación.
- [ ] Definir en una etapa posterior el seguimiento visual y su eventual integración con la interfaz de sincronización.
- [x] Verificar que una ventana de varios meses no repita el recorrido de Mayores posteriores después de cada mes.
- [ ] Analizar después de concluir Actualización ERP el impacto sobre Cash, obra, presupuestos y sincronización, y definir allí adaptaciones y pruebas.
- [x] Verificar correspondencia entre Diario y Mayor de la empresa recibida y ausencia de consultas a ERP; la conciliación con derivados se revisará en la etapa posterior.
- [x] Verificar que una ejecución no modifique los libros de otras empresas ni marque como completo un período global.

## 12. Referencias técnicas actuales

- [Libro Diario](../../backend/app/models/erp/libro_diario.py).
- [Libro Mayor](../../backend/app/models/erp/libro_mayor.py).
- [Sincronización actual del Diario y reales de presupuestos](../../backend/app/models/erp/libro_diario_sync.py).
- [Sincronización actual del Mayor](../../backend/app/models/erp/libro_mayor_sync.py).
- [Generación local de Cash](../../backend/app/models/erp/cash_diario_sync.py).
- [Conciliación Cash](../../backend/app/services/erp_cash_reconciliation_service.py).
- [Ejemplo ficticio de CSV operativo](../../backend/data/erp/ejemplo_diario_operativo.csv).

## 13. Verificación realizada

- 23 casos del nuevo proceso en [pruebas unitarias](../../backend/tests/unit/test_erp_actualizacion.py): flujo mensual, filas repetidas, vacíos, arrastre, agrupación, ICC, cuentas nuevas/reactivadas/inactivas, errores, rollback, reanudación, cierres a cargo del llamador y filtros de pendientes.
- 65 pruebas focalizadas existentes aprobadas de importación inicial, sincronización Diario/Mayor y paneles Mayor/Cash. Mantienen avisos previos de dependencias y del borrado de tablas cíclicas en SQLite, sin fallas.
- 2 pruebas [PostgreSQL en esquema aislado](../../backend/tests/scripts/test_erp_actualizacion_postgres.py): transacciones reales, reactivación, varios `source_id` nulos, fallo después del flush del Mayor, reanudación y rechazo de ejecuciones activas simultáneas por empresa.
- Validación técnica de los cinco CSV operativos: 86.419 filas seleccionadas de enero a noviembre de 2026, y 93.704 filas de 2025 excluidas. Se admite el formato decimal sin cero inicial, como `-,07`.
- TypeScript del frontend aprobado; se muestra «Pendiente — reactivada» y el filtro de pendientes incluye ese estado.
- Verificación posterior a la migración: los históricos siguen con 182.437 filas del Diario y 372.115 del Mayor. No se ejecutó una actualización periódica sobre los libros reales de desarrollo ni sobre producción.

Comando focalizado desde `backend`:

```powershell
python -m pytest tests/unit/test_erp_actualizacion.py tests/unit/test_erp_cuenta_initial_import.py tests/unit/test_erp_libro_mayor_sync.py tests/unit/test_erp_libro_diario_sync.py tests/unit/test_erp_libro_mayor_panel_service.py tests/unit/test_erp_cash_diario_panel.py tests/unit/test_erp_cash_diario_sync.py -q -p no:cacheprovider
```

# Paso 1 — Maestro local de cuentas

Estado: carga inicial del maestro implementada y ejecutada en desarrollo. Producción solo consultada para vista previa del maestro, sin migración ni carga en esa intervención. La carga directa histórica de Diario y Mayor 2024–2025 también fue implementada y ejecutada en desarrollo mediante un proceso separado: todas las empresas, Mayor solo subcuenta, sin recálculos ni correcciones. Ver [Carga histórica ERP 2024–2025](carga_historica_erp_2024_2025.md). El proceso CSV y la edición de clasificación completa quedan para pasos posteriores.

## Operación implementada de la carga inicial

La migración `9a1b11e7147f` amplía `erp_cuentas`, crea los cuatro catálogos contables, permite códigos repetidos y marca las cuentas preexistentes como `COMPLETA` y de origen `LEGADO`. Las altas desde ERP quedan `COMPLETA`, con origen `ERP_INICIAL`, según el criterio confirmado para la carga inicial. No se generan fechas ni usuarios de revisión manual para registros existentes.

El estado de actividad de cuentas existentes se conserva, como se acordó. Para altas ERP se respeta el valor informado y, si es nulo, se usa activo. Nombre y demás atributos contables se actualizan desde el maestro origen después de revisar las diferencias. Se conserva una copia JSON de los 16 atributos recibidos en `erp_origen`.

Desde `backend`, con el archivo de entorno del destino elegido y verificado:

```powershell
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini heads
python -m alembic -c alembic.ini upgrade head
python scripts/import_erp_cuenta_master.py --env-file .env --report tmp/cuentas_preview.json
```

El script genera una vista previa por defecto y no escribe en la base. Incluye altas, cambios por campo, conflictos y una huella del plan. La vista previa también funciona antes de migrar; para aplicar se debe generar de nuevo después de la migración.

Después de revisar el informe, usar su huella exacta:

```powershell
python scripts/import_erp_cuenta_master.py --env-file .env --report tmp/cuentas_aplicadas.json --apply --expected-fingerprint <huella_del_informe>
```

La aplicación vuelve a comprobar datos de origen, destino y catálogos. Si cambiaron o existen conflictos, se detiene. Ejecuta el maestro completo en una transacción. La conexión al ERP es de solo lectura, incluso durante la aplicación.

Una cuenta eliminada bloquea la carga hasta resolver su recuperación. Solo después de esa resolución se puede incluir su número en `--recover <numero>`, tanto al generar la vista previa como al aplicarla. No se crea otra cuenta ni se cambia su ID.

Antes de insertar, el proceso avanza las secuencias de cuentas y catálogos si quedaron atrasadas respecto de IDs históricos. No renumera registros ni retrocede secuencias. Las secuencias de PostgreSQL pueden dejar huecos si una transacción se revierte.

El script no modifica Diario, Mayor, saldos, Cash ni presupuestos. El frontend muestra origen, estado de clasificación y los atributos contables en el detalle de la cuenta. Los catálogos se exponen para consulta; su mantenimiento no está implementado en este paso. La edición local calcula automáticamente el estado de clasificación al guardar, según la decisión posterior del 7 de diciembre de 2026.

Resultado de la prueba en desarrollo:

- 413 cuentas: 263 existentes completas y 150 altas iniciales. Estas altas se marcaron inicialmente como pendientes por una implementación incorrecta; se corrigieron a `COMPLETA` en DEV el 7 de diciembre de 2026, según el criterio confirmado. Las 413 cuentas quedan completas, sin inventar fechas de revisión manual ni completar parámetros locales que no correspondan.
- Catálogos: 17 rubros contables, 60 subrubros, 13 fases y 11 análisis.
- Conservados IDs, rubros operativos, conceptos de proyecto y actividad de las 263 cuentas existentes.
- Conservadas cantidades y totales de los libros, Cash y presupuestos.
- Vista previa posterior: cero altas, cero cambios y cero conflictos.
- Vista previa de producción, solo lectura: 264 cuentas existentes, 149 altas propuestas y cero conflictos. Estas cantidades corresponden al momento de la prueba y deben recalcularse antes de ejecutar allí.
- Verificación final: 53 pruebas focalizadas aprobadas, chequeo de tipos TypeScript y ESLint de los archivos frontend modificados aprobados. Las pruebas mantienen avisos previos de dependencias y del borrado de tablas cíclicas en SQLite, sin fallas.

Pruebas focalizadas:

```powershell
python -m pytest tests/unit/test_erp_cuenta_initial_import.py tests/unit/test_erp_libro_mayor_panel_service.py tests/unit/test_erp_cash_diario_panel.py tests/unit/test_erp_cash_diario_sync.py -q -p no:cacheprovider
```

La clasificación pendiente no excluye importes de los paneles de Mayor y presupuesto: se muestran en un grupo explícito cuando falta rubro operativo. Esta adaptación no incorpora movimientos nuevos ni amplía la selección de asientos en los procesos existentes.

## 1. Qué cambia

Se ampliará la tabla existente `erp_cuentas`, conservando sus registros e identificadores. Tendrá los datos del maestro ERP y las clasificaciones propias del sistema local.

La cuenta se identificará por su **número**, no por el código extendido:

- `nro_cuenta = 2902`: número que identifica una cuenta y no puede repetirse.
- `cod_cuenta = 5.01.06.003`: código del plan contable, que sí puede repetirse. En el ERP también lo tiene la cuenta número `3897`.

Hoy la base local tiene las restricciones contrarias: `cod_cuenta` es único y `nro_cuenta` no. La migración quitará la primera restricción y agregará la segunda. No se generarán sufijos artificiales para diferenciar códigos repetidos.

Este paso comprende el maestro de cuentas y sus catálogos. La importación de movimientos y el cálculo de saldos se especificarán después.

El proceso periódico se denomina **Actualización ERP** para distinguirlo de la sincronización existente. Su especificación se mantiene en [Actualización ERP](actualizacion_erp.md), con las reglas acordadas, las propuestas y las decisiones pendientes de movimientos y saldos.

## 2. Dos escenarios de importación

### Escenario 1 — Carga inicial desde ERP, por única vez

Se traen las cuentas desde `public.dim_cuenta` y los saldos históricos de 2024 y 2025 desde el Mayor del ERP. Se cargan primero los maestros y después los saldos, exclusivamente con `nivel = 'subcuenta'`. No se toman saldos de nivel `cuenta`.

El maestro ERP aporta las clasificaciones contables que no están en el CSV. Se propone importar el maestro completo. El filtro de nivel corresponde al Mayor, no al maestro de cuentas.

Alcance acordado de los saldos iniciales: todas las empresas, períodos 2024 y 2025, exclusivamente nivel `subcuenta`. No limitar la carga al alcance actual de Cashflow y gastos de obra. Antes de implementar, revisar el impacto sobre los consumidores de los libros locales; ampliar los datos almacenados no define por sí solo qué movimientos debe consumir cada proceso.

Esta carga no es una sincronización periódica con ERP. Las cuentas nuevas recibidas del ERP se consideran completas; los parámetros locales `rubro_id` y `proyectos_concepto_id` se mantienen cuando existen y se completan cuando corresponda. Los atributos contables se importan del ERP y no se exige reclasificarlos por ser una cuenta nueva localmente.

### Escenario 2 — Procesamiento periódico de CSV

Se procesan los movimientos de un rango inclusivo de períodos desde enero de 2026, sin consultar el maestro ni los libros del ERP.

- Si la cuenta ya existe, se usa el maestro local y se conservan sus clasificaciones.
- Si no existe, se crea activa, con el número y nombre disponibles en el CSV, y **siempre se marca `PENDIENTE` de clasificación**. El archivo no contiene todos los datos necesarios para clasificarla.
- Reprocesar un CSV no quita esa marca ni sobrescribe los datos completados localmente.

En la lista de campos, **carga inicial** significa escenario 1 y **cargas posteriores** significa escenario 2. La edición del usuario es mantenimiento local del maestro, no un tercer escenario de importación. Decisión confirmada el 7 de diciembre de 2026: al guardar, el backend evalúa los campos obligatorios y asigna automáticamente `COMPLETA` si están informados. Se reemplaza la propuesta de casilla de confirmación manual. Al volver al listado se refrescan las pendientes; se conserva el origen.

El maestro de cuentas no tiene un registro diferente por período. Reprocesar un mes de CSV no cambia automáticamente su clasificación actual. Esta etapa no incorpora versiones de clasificación por fecha.

Regla acordada para la carga inicial sobre cuentas que ya existen localmente: conservar `id`, `rubro_id` y `proyectos_concepto_id`; actualizar los atributos contables desde ERP, presentando antes un informe de diferencias. Esto incluye los códigos que el proceso anterior haya alterado con sufijos. Respetar las reglas específicas ya acordadas para el estado de actividad. El informe debe anteceder al reemplazo; no se sobrescriben valores locales en silencio.

Las cuentas que ya existían localmente se consideran `COMPLETA` al inicializar este nuevo estado, sin exigir reclasificarlas ni deducir pendientes de sus campos locales vacíos. Las cuentas creadas durante la carga inicial desde ERP también se consideran `COMPLETA`. Las altas periódicas desde CSV siguen una regla diferente: siempre quedan pendientes de clasificación.

## 3. Lista de campos de `erp_cuentas`

### Identificación y nombre

**`id` — Identificador local de la cuenta.**

- Origen: lo genera la base local; no viene del ERP ni del CSV.
- Carga inicial: conservar el existente; generar uno solamente para una cuenta nueva.
- Cargas posteriores: conservar siempre. Presupuestos y otras relaciones actuales siguen apuntando a este ID.

**`nro_cuenta` — Número único de la cuenta.**

- Origen: `dim_cuenta.nro_cta` del ERP. Para una cuenta nueva detectada en CSV, columna `nro_cta` del archivo.
- Carga inicial: buscar la cuenta local por este número; crearla si no existe.
- Cargas posteriores: usarlo para encontrar la cuenta, sin cambiarlo. Si el ERP trae un número diferente, se trata de otra cuenta.
- Restricción: obligatorio y único, también entre registros eliminados lógicamente. En la carga inicial ERP, resolver su recuperación explícitamente sin duplicarla. En el proceso periódico CSV, recuperarla automáticamente con el mismo ID, activa y pendiente de clasificación, registrando una señal de reactivación; ver [Actualización ERP](actualizacion_erp.md).

**`cod_cuenta` — Código extendido del plan contable.**

- Origen: `dim_cuenta.extendido` del ERP. El CSV operativo no lo contiene.
- Carga inicial: copiar el código ERP. En cuentas existentes, actualizarlo desde ERP después de presentar el informe de diferencias, conservando el ID local. No conservar sufijos artificiales del código local.
- Cargas posteriores: conservar el valor local. Para una cuenta nueva de CSV, dejarlo vacío hasta que el usuario lo complete localmente; el proceso periódico no consulta ERP.
- Restricción: puede ser nulo y puede repetirse. Por ejemplo, `5.01.06.003` no identifica por sí solo una cuenta.

**`descripcion` — Nombre de la cuenta.**

- Origen inicial: `dim_cuenta.nombre` del ERP.
- Carga inicial: tomar siempre `dim_cuenta.nombre` como nombre efectivo de la cuenta, tanto para altas nuevas como para cuentas locales existentes. Actualizar `descripcion` desde ese valor después de presentar el informe de diferencias; no conservar el nombre local en lugar del nombre ERP. Criterio confirmado por el usuario.
- Cargas posteriores: conservar el nombre existente. Para una cuenta nueva de CSV, usar `desc_pdc` como nombre provisional; si falta, `Cuenta <número>`.
- Edición local: el usuario puede corregirlo. Tener nombre provisional no valida la cuenta.

### Clasificación contable recibida del ERP

En los cuatro campos de clasificación siguientes, el ERP entrega **un texto**, no una FK. La base local busca o crea ese texto en el catálogo correspondiente y guarda su ID local. Los IDs de esos catálogos no vienen del ERP.

**`rubro_contable_id` — Rubro contable. Campo nuevo.**

- Origen: texto `dim_cuenta.rubro` del ERP; por ejemplo, `01 - RESULTADO ACTIVIDADES`.
- Destino: FK a `erp_rubros_contables.id`.
- Carga inicial: resolver el texto en ese catálogo y asignar el ID local; si el origen es nulo, dejarlo vacío.
- Cargas posteriores: conservar la asignación. Para una cuenta nueva de CSV, dejar vacío y pendiente de clasificación. El usuario lo completa localmente.

**`subrubro_contable_id` — Subrubro contable. Campo nuevo.**

- Origen: texto `dim_cuenta.sub_rubro` del ERP.
- Destino: FK a `erp_subrubros_contables.id`.
- Carga inicial: resolverlo dentro de su rubro contable; si es nulo, dejar vacío. Si viene informado sin rubro, reportar la inconsistencia antes de asignarlo.
- Cargas posteriores: conservarlo; para una cuenta nueva de CSV, dejar vacío hasta clasificarla.
- Restricción: no asignar un subrubro perteneciente a otro rubro contable.

**`fase_id` — Fase contable. Campo nuevo.**

- Origen: texto `dim_cuenta.fases` del ERP; por ejemplo, `10-Pintura`.
- Destino: FK a `erp_fases_contables.id`.
- Carga inicial: resolver la etiqueta en el catálogo; si es nula, dejar vacío.
- Cargas posteriores: conservarla. Para una cuenta nueva de CSV, dejar vacío; el usuario determina si corresponde completarla.
- Formulario de cuentas: oculto. Conservar el dato almacenado; guardar el formulario no lo elimina ni lo reemplaza.

**`analisis_id` — Clasificación para análisis. Campo nuevo.**

- Origen: texto `dim_cuenta.analisis` del ERP; por ejemplo, `03-Materiales`.
- Destino: FK a `erp_analisis_contables.id`.
- Carga inicial: resolver la etiqueta en el catálogo; si es nula, dejar vacío.
- Cargas posteriores: conservarla. Para una cuenta nueva de CSV, dejar vacío; el usuario determina la clasificación aplicable.

### Otros atributos provenientes del ERP

**`tipo` — Tipo contable. Campo nuevo.**

- Origen: `dim_cuenta.tipo`: Activo, Pasivo, Patrimonio o Resultado en los datos relevados.
- Carga inicial: copiar el valor recibido, incluido nulo.
- Cargas posteriores: conservarlo. Una cuenta nueva de CSV queda sin tipo hasta completarlo localmente.

**`moneda` — Moneda de la cuenta. Campo nuevo.**

- Origen: `dim_cuenta.moneda`; se observaron ARS, USD y EUR.
- Carga inicial: copiar el valor recibido, incluido nulo.
- Cargas posteriores: conservarlo. Para una cuenta nueva de CSV, dejar vacío; el archivo no permite determinar la moneda de la cuenta y no se asumirá ARS.

**`activo` — Estado de actividad. Campo existente.**

- Origen inicial: `dim_cuenta.activa` del ERP.
- Carga inicial: copiar `true/false`. Para una cuenta nueva, si ERP entrega nulo, usar `activo = true`; esta regla fue acordada con el usuario. En cuentas existentes, conservar el estado local y reportar diferencias.
- Cargas posteriores: conservarlo; no desactivar una cuenta por no aparecer en un CSV.
- Cuenta nueva detectada desde CSV: crear con `activo = true`, porque el archivo contiene asientos contables de esa cuenta. Esta regla fue acordada con el usuario. La cuenta queda pendiente de clasificación; actividad y clasificación son estados independientes.
- Esta regla de alta no reactiva automáticamente una cuenta existente inactiva si aparecen movimientos en el CSV.

**`es_resultado` — Indicador de cuenta de resultado. Campo nuevo.**

- Origen: `dim_cuenta.es_resultado`, texto `S/N`, no booleano.
- Carga inicial: copiar `S`, `N` o nulo.
- Edición local: campo de solo lectura, calculado a partir de `tipo`: `Resultado` asigna `S`; `Activo`, `Pasivo` o `Patrimonio` asignan `N`. Sin tipo definido, queda nulo. El formulario muestra el valor calculado y lo recalcula al guardar.
- Cargas posteriores: conservarlo mientras no cambie el tipo. Para una cuenta nueva de CSV sin tipo, dejar nulo; al completar el tipo localmente se aplica la regla anterior.

**`nivel_1` — Primer nivel del plan contable. Campo nuevo.**

- Origen: `dim_cuenta.nivel_1`.
- Carga inicial: copiar el entero o nulo.
- Sincronización periódica: calcularlo desde el primer segmento numérico de `cod_cuenta`. No se edita ni se envía desde el formulario de cuentas.

**`nivel_2` — Segundo nivel del plan contable. Campo nuevo.**

- Origen: `dim_cuenta.nivel_2`.
- Carga inicial: copiar el entero o nulo.
- Sincronización periódica: calcularlo desde el segundo segmento numérico de `cod_cuenta`. No se edita ni se envía desde el formulario de cuentas.

**`nivel_3` — Tercer nivel del plan contable. Campo nuevo.**

- Origen: `dim_cuenta.nivel_3`.
- Carga inicial: copiar el entero o nulo.
- Sincronización periódica: calcularlo desde el tercer segmento numérico de `cod_cuenta`. No se edita ni se envía desde el formulario de cuentas.

Regla acordada para la futura sincronización: los niveles se derivan del código extendido, convirtiendo los tres primeros segmentos separados por puntos a enteros. Ejemplo: `1.01.02.002` produce niveles `1`, `1`, `2`; el último segmento identifica la cuenta y no es un cuarto nivel de estos campos. Si el código falta o no tiene los segmentos numéricos necesarios, informar que no se pueden calcular, sin inventar ceros. Esta regla se implementará con el proceso periódico; la carga inicial ya ejecutada conserva los niveles recibidos del ERP. Los tres controles se ocultan del formulario y su guardado no sobrescribe los niveles almacenados.

**`prueba_acida_x_y` — Clasificación para prueba ácida. Campo nuevo.**

- Origen: `dim_cuenta.prueba_acida_x_y`.
- Carga inicial: copiar `X`, `Y` o nulo.
- Cargas posteriores: conservarlo; para una cuenta nueva de CSV, dejar nulo hasta su revisión.

**`creado_en_erp` — Fecha de creación en el ERP. Campo nuevo.**

- Origen: `dim_cuenta.creado_en`, timestamp sin zona horaria.
- Carga inicial: copiar la fecha recibida, incluida nula; no atribuirle una zona horaria sin conocer la convención de origen.
- Cargas posteriores: los CSV no lo actualizan. Para una cuenta nueva de CSV queda vacío, porque no se consulta ERP.
- No equivale a `created_at`, que indica cuándo se creó el registro local.

### Clasificaciones propias del sistema local

**`rubro_id` — Rubro operativo de obra. Campo existente.**

- Origen: asignación local en `erp_rubros`; ejemplos: Estructura, Pintura o Ingresos.
- Carga inicial: conservar su asignación actual. Para una cuenta nueva, dejar vacío salvo que exista una correspondencia explícita y aprobada. No completarlo automáticamente con `dim_cuenta.rubro` ni con `dim_cuenta.fases`.
- Cargas posteriores: conservarlo. Para una cuenta nueva, dejar vacío hasta que el usuario determine su clasificación operativa.
- Cambio de estructura: permitir nulos y evitar que una cuenta sin rubro desaparezca de informes.

**`proyectos_concepto_id` — Concepto operativo local. Campo existente.**

- Origen: asignación local al maestro `proyectos_conceptos`.
- Carga inicial: conservar el valor existente; para cuentas nuevas, dejar vacío salvo que exista una correspondencia explícita y aprobada.
- Cargas posteriores: solo cambia por edición local. No asignarlo automáticamente desde `analisis` del ERP.

**Diferencia entre los dos rubros:** `rubro_contable_id` responde a cómo se agrupa la cuenta en el plan contable; `rubro_id` responde a cómo se agrupa para presupuestos y seguimiento de obra. Ejemplo ilustrativo: una misma cuenta de gastos de pintura podría tener rubro contable `01 - RESULTADO ACTIVIDADES` y rubro operativo `Pintura`. No son dos nombres del mismo dato y uno no reemplaza al otro.

La fase ERP `10-Pintura` puede parecerse al rubro operativo `Pintura`, pero no se ha acordado una equivalencia automática. Una futura unificación requerirá correspondencias explícitas.

Para cuentas nuevas de la carga inicial, los dos parámetros locales se completan cuando corresponda. Un campo vacío no determina por sí solo que la clasificación esté incompleta, porque no todas las cuentas pertenecen a un rubro de obra o concepto de proyecto. El alta inicial se considera completa y no exige una revisión manual para cambiar su estado.

### Seguimiento de clasificación y auditoría local

**`estado_clasificacion` — `PENDIENTE` o `COMPLETA`. Campo nuevo.**

Extensión implementada por Actualización ERP mediante la migración `9f144e1d4bea`, aplicada en desarrollo: reutilizar este mismo campo con `PENDIENTE_REACTIVADA` al recuperar automáticamente una cuenta eliminada detectada en CSV. Cuenta como pendiente a todos los efectos y se conserva al reimportar. La restricción y las opciones del campo existente admiten el nuevo valor; no se agregó una columna para registrar la reactivación. El filtro «Pendientes (todas)» incluye ambos estados pendientes. Al guardar localmente, se conserva la señal de reactivación mientras falten campos obligatorios y se pasa automáticamente a `COMPLETA` al completarlos.

- Origen: regla y revisión locales, no viene del ERP.
- Carga inicial: una cuenta nueva desde ERP queda `COMPLETA`, con el nombre y los atributos recibidos del maestro. Los parámetros locales vacíos no la convierten automáticamente en pendiente. Las cuentas que ya existían localmente se inicializan como `COMPLETA` al migrar; posteriores ejecuciones del importador conservan su estado y sus asignaciones, incluidas las cuentas pendientes creadas por CSV. Es una decisión de carga inicial acordada, no una validación automática de esos campos.
- Cargas posteriores: una cuenta nueva de CSV siempre queda pendiente; una cuenta existente no eliminada conserva su estado. Si el CSV recupera una cuenta eliminada, esta vuelve a `PENDIENTE`, conservando sus asignaciones para revisión y registrando su reactivación.
- Edición local: el backend deriva el estado con los datos efectivos de la cuenta después del cambio, tanto en PUT como en PATCH. Si están los cinco campos obligatorios, queda `COMPLETA`; si falta alguno, queda `PENDIENTE`, conservando `PENDIENTE_REACTIVADA` mientras siga incompleta una cuenta reactivada. Se permiten guardados parciales. No se puede forzar `COMPLETA` por API con datos incompletos. Quitar un campo obligatorio de una cuenta completa la devuelve a pendiente.

**`origen_alta` — ERP_INICIAL, CSV o MANUAL. Campo nuevo.**

- Origen: lo determina el proceso que crea la cuenta.
- Carga inicial: asignar `ERP_INICIAL` a las cuentas creadas desde ese origen. Para registros ya existentes, no inventar su procedencia: permitir un valor legado o desconocido, por definir.
- Cargas posteriores: una nueva cuenta detectada en CSV recibe CSV; una creada por el usuario, MANUAL. Una relectura no cambia el origen de alta.

**Propuesta anterior de `clasificada_en` y `clasificada_por_id`.**

Estos campos no existen en el modelo. Se propusieron para una confirmación manual que fue reemplazada por la evaluación automática al guardar. Esta implementación utiliza `updated_at` y `version` del guardado habitual; no registra ni atribuye una revisión manual inexistente. Una auditoría específica de cambios con usuario requerirá una definición separada.

**`ultima_sincronizacion_erp` — Fecha de lectura del maestro ERP. Campo nuevo.**

- Origen: fecha generada por el proceso local al leer esa cuenta del ERP.
- Carga inicial: registrar la fecha de lectura.
- Cargas posteriores: procesar CSV no modifica esta fecha. Para cuentas creadas desde CSV queda vacía. No hay una relectura periódica del maestro ERP en este diseño.

**`created_at`, `updated_at`, `deleted_at`, `version` — Auditoría local existente.**

- Origen: mecanismos habituales del sistema local.
- Carga inicial: conservar la auditoría de registros existentes y generarla para los nuevos.
- Cargas posteriores: actualizar según las reglas habituales al modificar la cuenta. Reprocesar sin cambios no debe crearla otra vez ni alterar su fecha de creación.

### Requisitos para completar la clasificación — criterio acordado

Al guardar localmente, la clasificación se considera completa si están informados estos campos, sin contar como valor los espacios vacíos:

- `descripcion`: nombre de la cuenta.
- `cod_cuenta`: código extendido, sin exigir unicidad.
- `tipo`: tipo contable.
- `moneda`: moneda de la cuenta.
- `rubro_contable_id`: rubro contable, con referencia válida al catálogo local.

Estos requisitos no bloquean la importación, el cálculo de saldos ni el guardado de avances del formulario: si faltan datos, la cuenta permanece pendiente. El cálculo automático corresponde al CRUD local; la importación de CSV sigue dejando toda alta nueva pendiente y la carga inicial ERP conserva su criterio propio.

Subrubro contable, fase, análisis, rubro operativo y concepto de proyecto se completan cuando corresponda y pueden quedar vacíos. Si se informa una categoría contable, debe existir localmente y no estar eliminada. El subrubro debe pertenecer al rubro contable seleccionado. El backend también deriva `es_resultado` a partir de `tipo` al guardar.

El listado solicita datos frescos al volver del formulario, manteniendo los filtros. Una actualización exitosa invalida además las consultas de listas de cuentas, incluido el contador de pendientes de sincronización. Las cuentas que pasan a completas desaparecen del filtro de pendientes.

Las cuentas nuevas de la carga inicial ERP quedan completas. `rubro_id` y `proyectos_concepto_id` se completan cuando correspondan; no condicionan el estado inicial. No se exige volver a clasificar los atributos contables recibidos del ERP.

Se comprobó la presencia de los cinco datos contables obligatorios sobre las 413 cuentas del maestro ERP: todas los tienen informados. La comprobación considera nulos, vacíos y espacios. Subrubro falta en 11 cuentas, fase en 314 y análisis en 208; no se exigen para todas las cuentas. Esta verificación es de presencia de datos, no de su corrección semántica.

## 4. Catálogos locales y resolución de FK

El ERP guarda rubro, subrubro, fase y análisis como textos dentro de `dim_cuenta`. No existen FK salientes de esa tabla que requieran copiar otros maestros ERP. Se propone crear estos catálogos locales para que el usuario seleccione valores consistentes:

- **`erp_rubros_contables`:** `id`, `nombre`, `activo` y auditoría. Nombre completo único.
- **`erp_subrubros_contables`:** `id`, `rubro_contable_id`, `nombre`, `activo` y auditoría. Nombre único dentro del rubro padre.
- **`erp_fases_contables`:** `id`, `nombre`, `activo` y auditoría. Nombre completo único.
- **`erp_analisis_contables`:** `id`, `nombre`, `activo` y auditoría. Nombre completo único.

En la carga inicial se crean o resuelven las etiquetas antes de asignar las cuentas. En cargas posteriores de CSV no se crean categorías porque esos archivos no contienen esta clasificación; el usuario usa los catálogos locales.

Reglas:

- Las cuatro FK de clasificación pueden ser nulas mientras la cuenta está pendiente o cuando el atributo no aplica.
- Un subrubro informado requiere rubro contable y debe pertenecer a él; exigirlo también en la base de datos.
- Conservar el nombre completo recibido, incluidos prefijos como `01 -`. No identificar categorías por esos prefijos.
- No fusionar variantes ortográficas automáticamente. Definir el tratamiento de espacios externos y vacíos antes de cargar.
- Una categoría referenciada se puede desactivar, pero no borrar junto con sus cuentas.
- No reutilizar `erp_rubros` para rubros contables ni `erp_cuenta_tipos` para el atributo `tipo`: tienen otras funciones locales.
- No equiparar automáticamente fase con rubro operativo ni análisis con concepto de proyecto.

## 5. Conservación de datos después de la carga inicial

La carga desde ERP se ejecuta por única vez. Después, el proceso periódico trabaja con CSV y el maestro local.

- Se propone conservar una copia de los 16 campos originales recibidos en la carga inicial para auditoría. No es un segundo maestro editable ni se actualiza con los CSV.
- Los campos efectivos de la cuenta son los de la lista anterior y se mantienen localmente.
- El proceso periódico no trae clasificaciones adicionales desde ERP ni cambia las de cuentas existentes.
- Todas las cuentas nuevas detectadas en CSV quedan pendientes, aunque tengan número, nombre y movimientos.
- La ausencia de una cuenta en un CSV no significa que deba desactivarse o eliminarse.
- La inicialización es una carga única de negocio, pero debe poder reejecutarse por recuperación: reemplazar los saldos por empresa y período sin duplicarlos y ejecutar controles antes de confirmar. Mantener los IDs de cuentas y sus relaciones locales. No forma parte del flujo periódico CSV.

La clasificación se mantiene como dato actual del maestro. Conservar referencias de movimientos y presupuestos no congela las etiquetas históricas: definir clasificación por fecha sería otro alcance.

## 6. Compatibilidad y migración

- Conservar `erp_cuentas.id` y las referencias de presupuestos existentes.
- Revisar duplicados de número incluyendo eliminados lógicos antes de agregar unicidad. Los conflictos se informan, no se fusionan automáticamente.
- Permitir `cod_cuenta` nulo y repetido; no truncar datos locales para ajustarlos a longitudes ERP menores.
- Revisar consultas que identifiquen cuentas por código extendido; deben usar número o ID.
- Permitir rubro operativo nulo y retirar `cascade="all, delete-orphan"` de la relación de rubros a cuentas.
- Evitar joins obligatorios que excluyan cuentas pendientes de los totales; mostrarlas en un grupo explícito cuando corresponda.
- Mantener mapeos de Cash y relaciones con conceptos locales.
- Adaptar formularios para recibir cuentas incompletas y ofrecer el filtro de pendientes. Definir por separado cómo se da por completada su clasificación.
- Una cuenta pendiente podrá recibir movimientos y saldos; no se perderán sus importes por faltar clasificación.
- Separar la migración de estructura de la carga de datos: ejecutar migraciones no requerirá conexión al ERP.

## 7. Decisiones todavía pendientes

- [x] Separar origen (`ERP_INICIAL` o `CSV`) y estado (`PENDIENTE` o `COMPLETA`); completar la clasificación no cambia el origen.
- [x] Cuenta nueva desde ERP con `activa = NULL`: crear activa. Respetar `true/false` cuando estén informados; no sobrescribir automáticamente estados de cuentas existentes.
- [x] Cuenta nueva detectada en CSV: crear con `activo = true` y clasificación pendiente, porque el archivo contiene asientos contables. Conservar el estado de cuentas existentes.
- [x] Cuenta nueva de la carga inicial ERP: completa; conservar los datos contables recibidos y permitir parámetros locales vacíos cuando no correspondan.
- [x] Para cuentas nuevas desde CSV, exigir nombre, código, tipo, moneda y rubro contable al completar clasificación. Subrubro, fase, análisis y clasificaciones operativas según corresponda, admitiendo no aplicabilidad.
- [x] Reemplazar la casilla por evaluación automática al guardar y refrescar pendientes al volver del formulario; conservar el origen.
- [x] Los campos opcionales vacíos no bloquean el estado completo; no se exige una confirmación separada de no aplicabilidad.
- [x] Origen desconocido de cuentas existentes: `LEGADO`; no atribuirles una procedencia inventada.
- [ ] Auditoría específica con usuario de los cambios del maestro, fuera de la evaluación automática implementada.
- [x] Copia del maestro recibido en `erp_cuentas.erp_origen` (JSON); informe de diferencias y huella en el archivo JSON indicado por `--report`.
- [x] Cuentas eliminadas localmente presentes en ERP: reportarlas y resolver su recuperación antes de ejecutar la carga, conservando su ID. No recuperarlas silenciosamente ni crear duplicados.
- [x] Cuentas existentes: conservar ID, rubro operativo y concepto de proyecto; actualizar atributos contables desde ERP con informe previo de diferencias y respetando la regla específica de actividad.
- [x] Saldos iniciales: todas las empresas, 2024–2025 y solo nivel subcuenta.
- [x] Reejecución inicial por recuperación: reemplazo por empresa y período, sin duplicados y con controles antes de confirmar.
- [x] Cuentas que ya existían localmente: inicializar clasificación como `COMPLETA`, conservando asignaciones y sin exigir nueva revisión; no fabricar usuario ni fecha de validación manual.
- [x] Nombre de cuenta en la carga inicial: tomar `dim_cuenta.nombre` del ERP y actualizar `descripcion`, también para cuentas locales existentes.
- [x] Catálogos con los nombres indicados en este documento. Etiquetas sin espacios externos; vacíos como nulos; sin fusionar variantes internas. Conservar el valor original en `erp_origen`.

## 8. Seguimiento y aceptación

- [x] Auditar conflictos de números, códigos y referencias en las vistas previas.
- [x] Crear campos, catálogos y restricciones mediante migración; aplicada en desarrollo.
- [x] Adaptar contratos y consultas existentes para consultar el maestro y no excluir importes por falta de rubro.
- [x] Implementar lectura inicial del maestro ERP y reporte de diferencias.
- [x] Conservar IDs locales, presupuestos, rubros operativos y conceptos de proyecto; verificado en desarrollo.
- [x] Verificar que cuentas distintas puedan compartir código sin sufijos artificiales.
- [x] Carga inicial sin duplicados en repeticiones; unicidad de número y bloqueo transaccional en PostgreSQL. Alta desde CSV aún fuera de este paso.
- [x] Estructura y formulario compatibles con cuenta pendiente sin código ni rubro operativo; generación desde CSV aún fuera de este paso.
- [x] Implementar evaluación automática de clasificación en el CRUD, validación de categorías y refresh al volver del formulario, conforme a la decisión posterior del usuario.
- [ ] Verificar la separación entre carga única ERP y proceso periódico CSV, sin consultas ERP en el segundo.
- [ ] Verificar que toda cuenta nueva detectada en CSV quede pendiente y que reprocesar movimientos no quite la marca.
- [x] Verificar que toda cuenta nueva de la carga inicial ERP quede completa, incluso con parámetros opcionales vacíos. Conservar el estado de cuentas existentes y la regla de pendientes para altas posteriores de CSV.
- [x] Verificar integridad rubro/subrubro. Catálogos de consulta sin rutas de borrado; FK que protege categorías referenciadas.
- [x] Verificar que los importes de cuentas pendientes sigan presentes en los informes.

## 9. Referencias

- [Modelo de cuentas](../../backend/app/models/erp/cuenta.py).
- [Rubros operativos actuales](../../backend/app/models/erp/rubro.py).
- [Alta automática actual](../../backend/app/models/erp/libro_diario_sync.py).
- [Formulario y contrato de cuentas](../../frontend/src/app/resources/erp/cuentas/model.ts).
- [Patrón de migraciones](../patrones/migraciones.md).

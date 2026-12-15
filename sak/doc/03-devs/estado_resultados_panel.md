# Estado de resultados simplificado

Acceso: **ERP → Estado de resultados**, ruta `/erp/estado-resultados`.

Reutiliza el formato del Estado patrimonial, alineado a la izquierda: período vigente predeterminado, selección múltiple de empresas, búsqueda, expansión, edición de cuentas con retorno y exportación CSV. Los filtros se conservan de manera independiente.

El resultado del período seleccionado se presenta en tarjetas de cabecera y una fila final, con variación en millones y porcentaje, y acceso al detalle de imputaciones. El nivel **Resultado** del servicio se conserva como fuente del indicador, pero no se muestra en el árbol. La tabla comienza en **Rubro**; por defecto se abren los rubros y se muestran sus subrubros cerrados. **Contraer todo** restaura esa vista, sin mostrar Análisis ni cuentas hasta expandir un subrubro. La expansión elegida posteriormente se conserva al editar y volver. El CSV agrega el resultado total como fila identificada al final.

## Fuente y signos

Solo incluye cuentas con `tipo = Resultado`, con jerarquía Resultado → Rubro contable → Subrubro contable → **Análisis** → Cuenta → combinación Subcuenta/Centro de costo. Análisis procede de `erp_cuentas.analisis_id` y su catálogo local. Las cuentas sin ese dato se agrupan en **Sin análisis**, sin omitir importes. Conserva las comparaciones, exportación y detalle de imputaciones por grupo. Este nivel se aplica al Estado de resultados. Las cuentas sin tipo se informan y los tipos patrimoniales se excluyen.

El resultado es mensual, calculado sobre el Mayor local con `nivel = subcuenta`:

`Resultado mensual = −(total_debe + total_haber)`

No utiliza el saldo acumulado ni arrastra aperturas. La inversión uniforme muestra ingresos acreedores positivos y egresos deudores negativos. No aplica valor absoluto: las reversiones conservan su efecto económico. No modifica libros ni excluye automáticamente asientos de cierre o ajustes contenidos en el mes.

## Comparación

### Apertura de OBRAS por centro de costo

En el subrubro contable `01 - OBRAS`, la jerarquía es Subrubro → Centro de costo
→ Análisis → Cuenta → Subcuenta/Centro de costo. Se aplica tanto en Estado
Resultado como en ERP Balance, en modo mensual y acumulado/interanual. Los demás
subrubros mantienen su jerarquía anterior y los importes agregados no cambian.

Cada centro muestra su código y el nombre del proyecto local, resumido a 40
caracteres. Si hay varios proyectos no eliminados para el mismo centro, se usa
un solo nombre (primero alfabéticamente) sin multiplicar importes. Un código sin
proyecto se muestra como «Sin obra identificada» y la apertura sin código como
«Sin centro de costo». No se omiten sus saldos. Los nombres se resuelven en la
misma consulta agrupada, sin consultas adicionales por obra o mes.

Dentro de OBRAS solo se muestran centros y descendientes con movimientos en
alguna de las dos ventanas visibles: mes seleccionado o anterior en Mensual;
los dos tramos enero-mes comparados en Acumulado. El arrastre de saldos o la
actividad exclusiva de los meses usados como base histórica no los habilitan.
Se mide actividad con la suma de valores absolutos de Debe/Haber del Mayor,
antes de agrupar: los movimientos que se compensan, incluidas reversiones en
la misma apertura, conservan la obra aunque su resultado sea cero. El filtro
se aplica a pantalla y CSV, sin alterar los cálculos ni los demás subrubros.

El nodo Centro de costo y sus descendientes conservan un filtro de centro para
el detalle: `/panel-resultados/detail?centro_costo=1224`. Enviar el parámetro vacío
selecciona únicamente las aperturas sin centro; omitirlo conserva el alcance
completo del grupo. El filtro se combina con cuentas, empresas, dimensiones,
acumulado y comparación interanual. La búsqueda incluye el código y nombre
resumido de la obra, y el CSV refleja el nivel adicional.

Dos meses visibles, en orden cronológico: anterior con **Resultado**, y seleccionado con **Resultado, Var. y %** agrupados bajo su período. Importes en millones (M). Var. = resultado actual − resultado anterior; % = Var. / valor absoluto del resultado anterior × 100. Base cero: `—`. El servicio comparte los controles de cobertura del comparativo patrimonial; no considera datos faltantes como cero y bloquea Mayores pendientes.

El selector **Mensual / Acumulado** conserva el modo elegido. En acumulado, cada mes suma los movimientos desde enero de su propio año, sin aperturas: agosto compara enero–agosto con enero–julio. Enero compara enero con enero–diciembre del año anterior. Las variaciones, tarjetas, CSV y detalle usan esos mismos tramos. Se exige cobertura de los meses de cada tramo para las empresas seleccionadas; un faltante muestra valores no disponibles, nunca cero.

`GET /erp/libro-mayor/panel-resultados?periodo=YYYY-MM&empresas=1&empresas=2&acumulado=true` utiliza el contrato comparativo, con `saldo_neto` como resultado y valores por período en cada nodo. Período y empresas son opcionales; `acumulado` es falso por defecto.

## Detalle

Reutiliza el popup de imputaciones y su exportación XLS, conservando Debe y Haber originales. El importe respeta el signo del estado; no se edita la subcuenta ni se presenta Cuenta Cash.

`GET /erp/libro-mayor/panel-resultados/detail?periodo=YYYY-MM&cuentas=100&modo=mes|variacion`

- `mes`: asientos del mes, importe = −(Debe + Haber), sin apertura.
- `variacion`: ambos meses. Los asientos anteriores se identifican como **Mes anterior (resta)** y aportan Debe + Haber; los seleccionados aportan −(Debe + Haber). Su suma explica la diferencia de resultados.

Acepta empresas y dimensiones JSON como el Mayor, incluyendo la equivalencia de subcuenta cero y vacía. Restringe las cuentas a tipo Resultado. Las diferencias Diario/Mayor se advierten sin generar ajustes ficticios.

El detalle también acepta `acumulado=true`: `mes` devuelve los asientos de enero al mes indicado y `variacion` resta los del tramo anual anterior a los del tramo seleccionado, conservando Debe y Haber originales.

Pruebas: `backend/tests/unit/test_erp_resultados_panel.py`, junto con la regresión de los paneles patrimonial y Mayor. Cubren signos, reversiones, resultado mensual sin acumulados, variaciones, empresas, faltantes, dimensiones y ambos modos del detalle.

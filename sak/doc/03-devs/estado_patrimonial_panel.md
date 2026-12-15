# Estado patrimonial simplificado

Acceso: **ERP → Estado patrimonial**, ruta `/erp/estado-patrimonial`.

## ERP Balance

Acceso adicional: **ERP → ERP Balance**, ruta `/erp/balance`. Reutiliza el panel
con la variante `balance` y combina Activo, Pasivo, Patrimonio y Resultado en
un mismo árbol. Consulta los endpoints patrimonial y de resultados existentes,
resolviendo primero el período patrimonial para que ambos usen el mismo mes y
las mismas empresas (1, 2 y 5). Conserva filtros y expansión independientes.

Las cinco tarjetas se ordenan como Resultado neto, Operación
(01 - RESULTADO ACTIVIDADES), Estructura (02 - GASTOS DE ESTRUCTURA), Activo y Pasivo.
Resultado neto tiene fondo destacado, mayor ancho e importe más grande;
Operación y Estructura usan fondo neutro y Activo y Pasivo un fondo tenue.
Estructura muestra además su importe absoluto como porcentaje de Operación,
solo cuando esta última es positiva y ambos valores están disponibles.
La flecha de Pasivo representa el cambio de su magnitud: una reducción se
muestra favorable aunque el saldo contable sea negativo. La etiqueta Estructura admite
las variantes del nombre contable con o sin la palabra «de», incluida la grafía
`02 - GASTOS DE ESTRUCUTURA` existente en el maestro.
No se muestra una tarjeta adicional de variación. Se distribuyen en hasta cinco
columnas según el ancho disponible, con importes en millones. Patrimonio conserva
su grupo en la tabla, sin tarjeta de cabecera.
En Mensual se compara con el mes anterior. En Acumulado se compara el mismo
mes de ambos años: Resultado suma enero al mes seleccionado de cada año;
Activo, Pasivo y Patrimonio conservan los saldos de cierre de esos dos meses,
sin sumar aperturas. Ejemplo: noviembre de 2026 contra noviembre de 2025,
con Resultado enero-noviembre de cada año. La columna anterior muestra solo
su saldo/resultado; la actual agrega variación interanual y porcentaje.
No se suman los cuatro tipos en un total general ni se incorpora el resultado
al patrimonio.

La búsqueda, comparación, CSV y edición con retorno incluyen ambos estados.
El detalle usa saldo/apertura y movimientos para los grupos patrimoniales,
y el endpoint de resultados con su modo y signo para Resultado y todos sus
descendientes. Las referencias incompletas de cualquiera de los dos estados
se advierten sin convertir los valores desconocidos en cero. La actualización
de cuentas o catálogos invalida también la consulta de Balance.

Balance envía `interanual=true` a `/panel-patrimonial` y `/panel-resultados`
solo en modo Acumulado; también envía `acumulado=true` al segundo endpoint.
Los modos predeterminados de los paneles individuales no cambian. El detalle
de variación de Resultado compara ambos tramos enero-mes, identificando los
asientos del año anterior como resta. El detalle de variación patrimonial usa
`/panel-contable/detail?modo=movimientos&columna=neto&interanual=true` y muestra
los doce meses posteriores al cierre anterior hasta el cierre seleccionado.
Si el Diario no explica la diferencia entre saldos, conserva el aviso habitual
sin generar ajustes. Los detalles de saldo siguen usando su mes exacto.

### Lectura del comparativo

Los servicios patrimonial y de resultados consultan todos los meses de su ventana
en bloque: una validación de Mayor vigente, una lectura de cobertura y totales,
y una lectura de aperturas agrupadas por mes y dimensiones. Esta última filtra
en SQL los tipos del estado y las cuentas sin clasificación que deben avisarse.
El árbol se construye una sola vez, acumulando importes mensuales por nodo antes
de calcular saldos y variaciones. No se construye un Mayor completo por mes ni se
consulta al ERP. La cantidad de consultas no crece con la cantidad de meses:
tres por estado con período y empresas explícitos, más la resolución de Vigente
cuando corresponde. Se conserva la cobertura por empresa/mes y los nulos por
referencias incompletas; no se cachean saldos ni se modifican libros.

Verificación de rendimiento de noviembre 2026 sobre una misma lectura de la base:
los dos estados interanuales pasaron de 50 a 6 consultas SQL. Se compararon las
respuestas completas antes/después, sin diferencias en importes, jerarquía,
cuentas, dimensiones, orden ni metadatos. Los tiempos observados dependen de la
base y la conexión; las pruebas fijan la cantidad de consultas para enero y
noviembre, además de comprobar signos, ventanas, faltantes y detalle.

## Estado patrimonial

Se reutiliza el panel Mayor con sus selectores de período (predeterminado vigente) y empresas (predeterminado todas), jerarquía, búsqueda, expansión y enlaces a edición de cuentas. Los filtros se conservan independientemente de los del Mayor. Esta vista corresponde a Activo, Pasivo y Patrimonio, no al estado de resultados.

La cabecera comparte el estilo de Estado Resultado: empresas, navegador de período, Vigente, actualizar y exportar junto al título. Solo se consideran las empresas 1, 2 y 5. Las tarjetas compactas muestran Patrimonio destacado, Activo y Pasivo, con sus saldos en millones, porcentaje de variación y enlace al detalle. Buscar y Contraer todo se ubican en una misma fila; este último restaura la vista inicial: tipos abiertos y rubros cerrados, mostrando únicamente Tipo y Rubro. No incluye selector Mensual/Acumulado. Conserva los signos y cálculos patrimoniales.

## Alcance y cálculos

- Fuente: Mayor local, solo registros no eliminados con `nivel = subcuenta`. No consulta al ERP, escribe ni recalcula libros.
- Jerarquía: Tipo → Rubro contable → Subrubro contable → Cuenta → combinación Subcuenta/Centro de costo. Solo tipos Activo, Pasivo y Patrimonio, incluso sin cuentas. Los tipos Resultado y sin tipo no integran estos grupos; se avisa si existen cuentas sin tipo.
- Saldo neto: `saldo_acumulado` (saldo final del Mayor). Se conserva el signo contable; no se aplica valor absoluto a los saldos de Pasivo o Patrimonio.
- Ventana de cálculo del servicio: tres meses calendario y un cuarto como base de la primera variación. Cada variación compara contra su mes inmediato anterior, incluyendo diciembre/enero. La presentación utiliza únicamente el seleccionado y el anterior. Se incluyen cuentas/aperturas que existan en cualquiera de los cuatro meses. Si los libros de la empresa están presentes, una cuenta ausente aporta cero.
- Variación neta: saldo actual − saldo anterior.
- Variación porcentual: `(saldo actual − saldo anterior) / abs(saldo anterior) × 100`. Si el saldo anterior es cero, se muestra `—`.
- Pantalla y CSV: saldos y variación neta expresados en **millones (M)**, con dos decimales; el porcentaje no se escala. La división por 1.000.000 es de presentación, los cálculos se realizan antes de redondear.

La vista muestra únicamente dos meses, en orden cronológico: el anterior con **Saldo y %**, y el seleccionado con **Saldo, Var. y %**. El porcentaje del mes anterior compara contra su propio mes previo. El histórico utiliza tipografía más pequeña y menos contraste; el seleccionado se destaca con fondo neutro suave y mayor peso tipográfico. Todos los importes son millones. No se agrega un total que mezcle Activo, Pasivo y Patrimonio. El CSV incluye los cinco valores visibles con su período identificado. Los cálculos del servicio conservan su ventana de datos; solo se muestran avisos correspondientes a los meses visibles.

## Disponibilidad y límites

`GET /erp/libro-mayor/panel-patrimonial?periodo=YYYY-MM&empresas=1&empresas=2` devuelve el árbol comparativo y `periodos` con los tres meses visibles, la cobertura de cada uno y su comparación. Cada nodo contiene sus valores en `periodos[YYYY-MM]`; los campos anteriores del nodo siguen reflejando el mes seleccionado. El período es opcional. Omitir empresas incluye las que tienen Mayor en cualquiera de los cuatro meses consultados; si se eligen expresamente, se comprueba esa selección completa.

No se presenta falta de Mayor como saldo cero. Si falta el Mayor de alguna empresa en un mes, sus importes agregados se muestran como `—`; no se calculan variaciones entre coberturas incompletas. La tabla conserva siempre los tres meses, señalando las referencias incompletas. La ausencia de la base no oculta el saldo conocido del mes comparado. Las marcas de Mayor pendiente bloquean la consulta con su aviso habitual.

Patrimonio muestra exclusivamente las cuentas de ese tipo. No se incorpora automáticamente el resultado del ejercicio ni se realiza una consolidación con eliminaciones entre empresas. Es una comparación de saldos contables históricos.

La búsqueda conserva el criterio del Mayor: filtra filas, sin cambiar los saldos completos de sus antecesores. El CSV incluye las filas filtradas y sus importes en millones. Los cambios de cuentas o nombres de catálogos invalidan ambas consultas para refrescarlas.

## Detalle de imputaciones

Saldo y Var. tienen enlace en los tres meses y en cada nivel. Se reutiliza el popup del Mayor, con el mes exacto de la columna, la selección de empresas, las cuentas del grupo (unión de las cuentas de los períodos consultados) y, en una apertura, la combinación de subcuenta/centro de costo.

- **Saldo:** apertura del Mayor del mes + neto de los asientos del Diario del mes. La apertura se presenta como una fila de saldo anterior, diferenciada de los asientos. También permite consultar/exportar un saldo sin movimientos.
- **Var.:** asientos del mes, importe por renglón = Debe + Haber. Si su suma no coincide con la diferencia de saldos mensuales, el popup señala la diferencia; no incorpora ajustes ficticios.
- **%:** dato calculado, sin enlace a asientos.

Se usa `/erp/libro-mayor/panel-contable/detail` con `columna=neto`; `modo=saldo` incorpora la apertura y devuelve `saldo_inicial`, `modo=movimientos` mantiene solo los asientos. El detalle conserva los importes sin escala del popup existente, con exportación XLS. La presentación histórica es más estrecha que el bloque seleccionado.

Pruebas focalizadas: `backend/tests/unit/test_erp_patrimonial_panel.py` (saldos, signo, variaciones, base cero, cambio de año, cuentas presentes en un único mes, selección de empresas, faltantes, Mayor pendiente y contrato HTTP) y regresión del panel Mayor existente.

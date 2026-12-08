# Estado patrimonial simplificado

Acceso: **ERP → Estado patrimonial**, ruta `/erp/estado-patrimonial`.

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

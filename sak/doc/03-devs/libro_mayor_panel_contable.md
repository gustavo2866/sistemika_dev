# Panel contable del Libro Mayor

- Pantalla: `/erp/libro-mayor/panel`, acceso **ERP → Panel Mayor**.
- Selección mensual en cabecera. Por defecto usa el único período EN_CIERRE o, si no existe, el primer ABIERTO desde 2026. Permite consultar otros períodos, incluido el histórico.
- Jerarquía desplegable: Tipo → Rubro contable → Subrubro contable → Cuenta. Las clasificaciones proceden del maestro local de cuentas; no se utiliza el rubro operativo de Cash/presupuesto. Las cuentas sin clasificación o sin maestro conservan sus importes en grupos explícitos.
- Importes: saldo inicial, Debe, Haber y saldo final históricos del Mayor local. El selector múltiple de empresas comienza en **Todas las empresas** y filtra tanto el árbol como el detalle del Diario; utiliza `empresa_id` del ERP, no el ID local del maestro. Si no se selecciona ninguna, la pantalla pide elegir al menos una empresa. Solo se suman filas con `nivel = subcuenta`, para evitar duplicar los totales de nivel cuenta. Se conservan los signos almacenados, incluidos importes negativos del Haber.
- No se recalculan libros ni se escribe en la base. Un Mayor marcado pendiente genera un aviso; no se presenta como un mes sin movimientos.

## Endpoints

Debajo de Cuenta se abre un único nivel de **Subcuenta**, cuya etiqueta combina tipo, número y centro de costo. Se agrupa por esa combinación, manteniendo la selección de empresas. Los valores vacíos se muestran como `—`; el número de subcuenta `0` equivale a vacío, según la regla del Mayor. Los totales superiores suman estas aperturas sin duplicar cuentas. Las filas de Tipo utilizan un fondo neutro suave.

El detalle de una apertura envía `dimensiones` como objeto JSON con `tipo_subcuenta`, `nro_subcuenta` y `centro_costo` (texto o nulo). Filtra las tres dimensiones simultáneamente, normalizando espacios y la equivalencia cero/vacío del número. Los niveles superiores omiten este filtro y conservan el detalle completo de sus cuentas.

`GET /erp/libro-mayor/panel-contable?periodo=YYYY-MM` devuelve el período, árbol de clasificación, cuentas que integran cada nodo y sus totales. El parámetro período es opcional; su valor predeterminado se resuelve en el servidor. La agregación de las dimensiones del Mayor se realiza en SQL antes de construir el árbol.

`GET /erp/libro-mayor/panel-contable/detail?periodo=YYYY-MM&columna=debe|haber&cuentas=100&cuentas=200` devuelve los renglones del Diario local correspondientes a la columna y cuentas elegidas. Conserva duplicados e importes con su signo; excluye importes cero de esa columna. No consulta el ERP ni limita el detalle a los movimientos Cash.

Ambos endpoints aceptan `empresas=1&empresas=2` para limitar la consulta. Omitirlo incluye todas. Las marcas de Mayor pendiente se verifican para las empresas consultadas.

## Popup de asientos

La descripción de una cuenta con maestro abre su formulario CRUD por `cuenta_id` local (no por número de cuenta). Al guardar vuelve al panel; también se puede cancelar o usar **Volver al Mayor**. Período, empresas, búsqueda y expansión se conservan en el Store de React Admin. Al guardar se invalida la consulta del panel para recuperar descripción y clasificación actualizadas. Una cuenta sin maestro se muestra sin enlace.

La cabecera ofrece **Exportar** a CSV compatible con Excel. Incluye todos los niveles del árbol del período y empresas seleccionadas, aunque estén contraídos, con su ruta jerárquica, código, cuatro importes y total general. Los subtotales se identifican por nivel y no deben sumarse junto con sus aperturas.

Se reutiliza `CashMovementDetailDialog`, con un origen opcional `mayor`, columna, números de cuenta y el importe esperado del Mayor. Se abre desde Debe o Haber de cualquier nivel, incluido Total. Para este origen no muestra la columna Cuenta Cash ni permite editar subcuentas. Conserva la exportación existente y muestra una advertencia si la suma del Diario difiere del importe del Mayor. El comportamiento del popup Cash permanece bajo su origen predeterminado.

## Verificación

La edición del buscador mantiene su texto en un componente local: no renderiza el árbol por cada tecla. Aplica el filtro después de una pausa de 250 ms, con una transición de React, y cancela la búsqueda pendiente si cambia el texto. El formato de importes reutiliza una única instancia de `Intl.NumberFormat`.

El buscador local admite descripción/número/código de cuenta, número de subcuenta y centro de costo; ignora mayúsculas y acentos. Una coincidencia de cuenta conserva todas sus aperturas; una coincidencia de subcuenta o centro de costo conserva la apertura y sus antecesores. Durante la búsqueda se despliegan las coincidencias automáticamente; al limpiar se recupera la expansión anterior. Solo se filtran filas: saldos, totales y detalle de cada nodo mantienen su alcance contable completo, indicado junto al buscador. La exportación respeta las filas filtradas y conserva sus saldos completos.

`backend/tests/unit/test_erp_libro_mayor_contable.py` verifica jerarquía, importes, exclusión de nivel cuenta, conservación de cuentas sin maestro, período vigente, detalle por columna y contrato HTTP del popup.

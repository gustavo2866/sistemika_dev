# ERP Dashboard

Acceso: **ERP → ERP Dashboard**, ruta `/erp/dashboard`.

Resumen económico y financiero mensual con selector de período (por defecto el
vigente del servidor) y empresa (todas las empresas contables 1, 2 y 5 o una de
ellas). Conserva ambos filtros independientemente de ERP Balance.

Reutiliza `/erp/libro-mayor/panel-patrimonial` y `/panel-resultados`. Resuelve el
período vigente una sola vez mediante el patrimonial y utiliza ese mismo mes y
empresas para resultados. No consulta el ERP externo ni modifica libros.

- Resultado neto: total mensual de cuentas Resultado, con su signo.
- Resultado de actividades: rubro contable `01 - RESULTADO ACTIVIDADES`
  y sus subrubros, sin restringirlos a Obras.
- Estructura total: rubro contable Gastos de estructura (incluye la grafía histórica
  `ESTRUCUTURA`). La tarjeta muestra su magnitud; el detalle conserva el signo.
  Porcentaje sobre operación solo si operación es positiva y ambos son conocidos.
- Patrimonio: saldos contables de cierre del Mayor, sin agregar resultados sin
  cierre. La variación se calcula sobre la magnitud del saldo; una reducción del
  Pasivo se muestra favorable.
- Nulos por falta de cobertura se muestran como `—`; no se sustituyen por cero.
  Se advierten las empresas sin cobertura y las cuentas sin tipo.

## Cash

Consulta `/erp/cash/panel` con el mes resuelto. Este panel es **consolidado** y su
API no acepta empresa: el bloque lo indica explícitamente, también cuando el
filtro contable selecciona una empresa. Nunca se presenta Cash como filtrado.

La columna Real usa `balances.real`, no los saldos superiores que pueden mezclar
proyecciones en períodos abiertos. Si `record_counts` no registra saldos del mes,
se muestra `—`. El presupuesto usa `balances.presup` y los `projected_months` de
los grupos. Los datos de Sin cuenta no se inventan en presupuesto. Las fallas
de Cash se muestran en su bloque y no ocultan el resto del dashboard.

## Interacción y responsive

Resumen ejecutivo y detalle contable desplegable. Los importes contables abren
el diálogo existente de movimientos usando período, empresas, cuentas y
dimensiones del nodo. La exportación CSV incluye los estados completos y Cash
disponible, con importes nominales en ARS (sin escalar), contexto del período y
alcance de empresa; protege los textos de fórmulas al abrirlos en una planilla.

Las tarjetas se apilan en celular; las actividades pasan de tabla a tarjetas.
En escritorio se usan márgenes y filas compactos; hasta 850 px de altura se
reducen los espacios verticales y se omite el subtítulo redundante de cabecera.
El cambio de tabla de actividades a tarjetas depende también del ancho útil
del contenedor (780 px), para conservar el comparativo en notebooks con menú
lateral. No se fija una altura ni se recorta contenido para forzarlo a caber.
El detalle contable conserva las columnas en una región con desplazamiento
horizontal propio, sin ensanchar la página. Hay navegación por teclado, nombres
accesibles, foco visible y estados de carga, error y referencias incompletas.

Verificación focalizada:

```powershell
cd frontend
node --import tsx --test src/app/resources/erp/dashboard/model.test.ts
```

## Salud del negocio

La nueva solapa consulta `GET /erp/libro-mayor/salud-negocio` con `periodo` y
`empresas` (1, 2 y/o 5). Todos sus indicadores, incluidos los de Caja, respetan
esas empresas. Esto es independiente del bloque Cash consolidado del resumen,
que conserva su API existente. La consulta no modifica libros, saldos ni Settings.

Trae doce meses del Mayor en una consulta agrupada y quince meses de Cash para
disponer de los tres anteriores al inicio de la serie. No consulta un panel por
mes. Los meses con Mayor pendiente o sin alguna empresa quedan como desconocidos
sin perder los puntos disponibles del resto de la serie. Un período de 2026 en
adelante que no esté CERRADO se identifica como provisional. La cobertura no se
deduce solo del estado del período: se comprueba la presencia de las empresas.
Una sincronización PENDIENTE, EJECUTANDO o ERROR invalida el diagnóstico de los
meses de su rango, tanto contable como Cash. Los tres meses usados como base
de cobertura tampoco pueden pertenecer a una sincronización sin terminar.

### Fórmulas acordadas

- Ingresos: cuentas de Resultado del rubro Resultado actividades cuyo análisis
  pertenece al grupo `01` (incluye sus variantes `01.1`, `01.2`, etc.). Los demás
  análisis del rubro son costos directos; se conservan reintegros y anulaciones.
- Bruto = ingresos − costos directos. Operativo = bruto − gastos comerciales y
  administrativos. Final = resultado mensual completo. Margen = resultado / ingresos.
- Costos / ingresos; estructura / ingresos; estructura / bruto. En esta solapa,
  estructura significa comerciales y administrativos; financieros e impuestos
  se descuentan solo al llegar al resultado final. El resumen se etiqueta
  Resultado de actividades y Estructura total para evitar usar dos definiciones
  de «operativo» bajo el mismo nombre.
- Activo = saldo contable del tipo Activo. Pasivo = signo invertido del tipo
  Pasivo. Patrimonio económico = signo invertido de Patrimonio más el saldo
  acumulado completo de Resultado. Se concilia con Activo − Pasivo con tolerancia
  de 1 ARS por diferencias de redondeo. Sin conciliación no se publican autonomía
  ni Pasivo / patrimonio; no se sustituye el patrimonio por una resta para ocultarla.
- Endeudamiento = Pasivo / Activo. Autonomía = patrimonio económico / Activo.
  Pasivo / patrimonio usa el patrimonio económico positivo.
- Prueba ácida = suma de saldos marcados X / obligaciones marcadas Y con signo
  invertido. Las marcas del BI determinan exclusivamente la inclusión. No se
  incorporan otras cuentas por nombre ni se consideran incompletas por no tener marca.
- Flujo operativo = cobros operativos − pagos operativos reales.
- Conversión = flujo operativo / resultado final positivo del mismo mes.
- Cobertura = saldo real de fondos Cash / promedio de pagos operativos de los
  tres meses calendario anteriores, todos CERRADOS y con cobertura.
  Los pagos no se compensan con cobros en el cálculo del promedio. Este indicador
  usa saldos registrados y no asegura disponibilidad libre de restricciones.

Clasificación de Caja confirmada:

- Operativos: cobro de obras, loteos, comisiones, alquileres socios, venta de
  inmuebles, diversos; proveedores, sueldos, cargas sociales, impuestos, planes
  impositivos, intereses/gastos bancarios, cheques emitidos, cajas compensadoras
  y sueldos/alquileres de socios.
- Inversión: compra de bienes de uso, inversiones en proyectos, inversiones en
  proyectos socios e inversiones financieras. Quedan fuera del flujo operativo.
- Se excluyen financiación (aportes, retiros y capital de préstamos), diferencias
  de cambio y cobros/rendiciones de alquileres de terceros. Los movimientos de
  fondos se excluyen por los mapas ERP para no contarlos dos veces.
- Solo para los indicadores, los conceptos pendientes de clasificar (incluidos
  los movimientos sin cuenta Cash) se consideran Varios operativos. Se incluyen
  sus cobros y pagos con los signos originales, también en la tendencia y en
  los pagos históricos de cobertura. No se modifican los mapas ni las cuentas
  Cash persistidas. Las exclusiones explícitas y de fondos conservan prioridad.

### Objetivos en Setup general

Se guardan trece filas en `settings`, editables desde el recurso Settings del
Setup general y desde cada valor de objetivo en Salud del negocio. El popup
permite editar el valor, conserva el criterio mínimo/máximo y guarda mediante
el CRUD existente de Settings; crea la clave si todavía no existe. Informa
errores de guardado y permanece abierto para reintentar. Al guardar invalida
las consultas de Salud y Settings para actualizar los semáforos y la lectura.
Los porcentajes se guardan en puntos porcentuales (25 significa 25 %), y la
prueba ácida en veces. Caja usa ARS (no millones), porcentaje y meses según
el indicador. Se aceptan punto o coma decimal; el popup valida números finitos
no negativos, sin separadores de miles. Un objetivo inválido
se informa sin emitir semáforo. La consulta usa las metas iniciales si aún
no se cargaron; el origen queda disponible en `objetivo_origen` de la API.

| Sufijo de `ERP_SALUD_OBJ_` | Valor inicial | Criterio |
| --- | ---: | --- |
| MARGEN_BRUTO | 25 | ≥ |
| MARGEN_OPERATIVO | 9 | ≥ |
| MARGEN_FINAL | 8 | ≥ |
| COSTOS_INGRESOS | 75 | ≤ |
| ESTRUCTURA_INGRESOS | 13 | ≤ |
| ESTRUCTURA_BRUTO | 55 | ≤ |
| ENDEUDAMIENTO | 45 | ≤ |
| AUTONOMIA | 55 | ≥ |
| PASIVO_PATRIMONIO | 80 | ≤ |
| PRUEBA_ACIDA | 1.20 | ≥ |
| FLUJO_OPERATIVO | 0 ARS | ≥ |
| CONVERSION_CAJA | 100 % | ≥ |
| COBERTURA_CAJA | 3 meses | ≥ |

Las metas iniciales de Caja buscan evitar consumo operativo de efectivo,
convertir el resultado contable en caja y disponer de tres meses de pagos
históricos. Son referencias de gestión editables, no parámetros sectoriales.
Los objetivos son generales para todas las empresas y períodos y se aplican
a las empresas seleccionadas. La inicialización es
idempotente, agrega solo claves ausentes y no sobrescribe ediciones ni revive
filas eliminadas. No requiere cambios de esquema ni una migración Alembic.

```powershell
# Desde la raíz, revisar el ambiente explícito y luego aplicar.
python backend/scripts/seed_erp_business_health_targets.py --env-file backend/.env
python backend/scripts/seed_erp_business_health_targets.py --env-file backend/.env --apply
```

El despliegue a otro ambiente debe ejecutar el mismo script indicando su archivo
de configuración o preparando un archivo privado con su DATABASE_URL. No se
guardan credenciales ni se usa la base de producción por defecto.

La lectura del mes se deriva de margen final y prueba ácida contra sus metas;
no es un texto ilustrativo ni una llamada LLM. Sin datos u objetivo válido no
afirma buena salud. El CSV exporta indicadores, unidades, objetivos y la serie.
En celular las tendencias completas se consultan en un desplegable por bloque.
Los motivos de datos faltantes y errores de metas se agrupan sin repeticiones
en un desplegable por bloque y en el diálogo explicativo de cada indicador.
El conteo de meses de
una tendencia aparece solo cuando no están disponibles los doce puntos.

El nombre de cada uno de los trece indicadores es un enlace que abre un diálogo
con significado, interpretación, fórmula, valor actual, objetivo y componentes
monetarios del cálculo. `indicadores[].bases` proviene de las mismas agregaciones
que generan el indicador; no dispara consultas adicionales ni usa valores
ilustrativos. Se muestran importes nominales exactos en ARS, período y empresas.
Cobertura incluye los pagos de cada uno de los tres meses de referencia y su
promedio; patrimonio incluye la conciliación y los resultados acumulados; prueba
ácida muestra exclusivamente los totales X/Y. Las bases incompletas permanecen
nulas y se explica el motivo. El diálogo permite desplazamiento en pantallas
pequeñas y devuelve el foco al enlace que lo abrió.

Cada nombre de componente con importe disponible abre un segundo diálogo con
las cuentas que lo componen. La consulta se hace al abrirlo mediante
`GET /erp/libro-mayor/salud-negocio/detalle?periodo=AAAA-MM&concepto=clave&empresas=1...`.
No se precargan las cuentas en el resumen. El servicio reutiliza el cálculo de
Salud y sus ocho consultas agrupadas, sin escrituras, para que el detalle use
las mismas clasificaciones, empresas, signos y controles de datos incompletos.

La respuesta incluye código y descripción de cuenta, empresa, período, origen
Mayor/Cash, tipo de importe (movimiento mensual o saldo acumulado) y aporte
firmado al cálculo. Las bases contables derivadas suman los aportes de las
mismas cuentas de sus componentes. En Caja se conserva el concepto Cash y se
identifican los Varios operativos; se mantienen las exclusiones de fondos y
conceptos no operativos. El promedio de cobertura detalla los tres meses con
importe original, divisor tres y aporte al promedio. No se presentan cuentas
parciales cuando la base no está disponible; los aportes cero se omiten.
El segundo diálogo permite desplazamiento horizontal en pantallas pequeñas,
informa errores y permite reintentar. Al cerrarlo vuelve al concepto de origen.

Verificación focalizada adicional:

```powershell
cd backend
python -m pytest tests/unit/test_erp_business_health.py -q -p no:cacheprovider
cd ../frontend
node --import tsx --test src/app/resources/erp/dashboard/health-model.test.ts
```

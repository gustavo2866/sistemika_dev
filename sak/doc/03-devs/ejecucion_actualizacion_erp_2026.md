# Ejecución verificada de Actualización ERP — 2026

Fecha: 6 de diciembre de 2026. Ambiente: desarrollo (`backend/.env`).

## Alcance y estado

Se inició la actualización enero–noviembre de 2026 con los cinco CSV de `backend/data/erp`, procesando cada mes para las empresas 1–5 y comparando su Mayor con el ERP antes de avanzar al siguiente mes.

**Actualización completada hasta noviembre.** La primera ejecución se detuvo en agosto por una diferencia de agrupación en NORFORK. El usuario confirmó después la equivalencia entre subcuenta `0` y vacía para el Mayor. Se implementó esa regla, se repitió agosto y se continuó mes por mes hasta noviembre, verificando las cinco empresas antes de avanzar.

| Período | BATIA (1) | NORFORK (2) | GUARE (3) | TORRES (4) | WEROLICH (5) |
|---|---|---|---|---|---|
| Enero | Coincide | Coincide | Coincide | Coincide | Coincide |
| Febrero | Coincide | Coincide | Coincide | Coincide | Coincide |
| Marzo | Coincide | Coincide | Coincide | Coincide | Coincide |
| Abril | Coincide | Coincide | Coincide | Coincide | Coincide |
| Mayo | Coincide | Coincide | Coincide | Coincide | Coincide |
| Junio | Coincide | Coincide | Coincide | Coincide | Coincide |
| Julio | Coincide | Coincide | Coincide | Coincide | Coincide |
| Agosto | Coincide | Coincide | Coincide | Coincide | Coincide |
| Septiembre | Coincide | Coincide | Coincide | Coincide | Coincide |
| Octubre | Coincide | Coincide | Coincide | Coincide | Coincide |
| Noviembre | Coincide | Coincide | Coincide | Coincide | Coincide |

En la primera ejecución se cargaron 67.071 movimientos de enero–agosto y se detectó una diferencia entre las 40 comparaciones empresa/mes. La ejecución de continuación sustituye agosto y completa septiembre–noviembre. La ventana completa contiene 86.419 movimientos; agosto se cuenta una sola vez.

Verificación final: **55 comparaciones empresa/mes sin diferencias**, 184.947 filas locales de Mayor y 55 marcadores de Mayor vigente. Sin advertencias del importador ni grupos adicionales de importes exclusivamente cero. Los recuentos persistidos del Diario coinciden con las filas CSV seleccionadas: BATIA 57.271, NORFORK 23.096, GUARE 353, TORRES 3.173 y WEROLICH 2.526.

## Criterio de comparación

Consulta de solo lectura al Mayor ERP, exclusivamente nivel `subcuenta`. Agrupación por cuenta, tipo de subcuenta, número de subcuenta y centro de costo, dentro de cada empresa y período. Se comparan exactamente, con decimales, Debe, Haber, saldo anterior, saldo del período y saldo acumulado. Subcuenta `0` y vacía se consideran equivalentes en ambos lados, conforme a la regla aprobada. La coincidencia de totales generales no oculta diferencias entre agrupaciones.

## Diferencia de agosto — NORFORK

Cuenta `1545`, tipo de subcuenta `6`, centro de costo vacío. Los dos movimientos involucrados suman:

- Debe: 250.598,43.
- Haber: -1.848.897,11.
- Movimiento neto: -1.598.298,68.

Tanto el CSV como el **Diario ERP** identifican estos movimientos con número de subcuenta `0`. El **Mayor ERP** los aplica a la subcuenta vacía (`NULL`). El importador local conserva `0` como valor distinto de vacío, conforme al criterio vigente.

| Subcuenta | Saldo anterior agosto | Movimiento local | Saldo final local | Movimiento Mayor ERP | Saldo final ERP |
|---|---:|---:|---:|---:|---:|
| Vacía | 1.598.298,68 | 0,00 | 1.598.298,68 | -1.598.298,68 | 0,00 |
| `0` | 0,00 | -1.598.298,68 | -1.598.298,68 | Sin fila | Sin fila |

La tabla describe el resultado anterior a la nueva regla. El saldo anterior de la subcuenta vacía proviene del cierre de julio. Una consulta posterior a los 573.095 registros de nivel subcuenta del Mayor ERP (2024–2026) no encontró cuentas con `0` y vacío simultáneos en la misma empresa/mes. El usuario aprobó equiparar ambos valores al agrupar el Mayor. Tras recalcular agosto, el saldo local queda en cero y coincide con el ERP.

La normalización se aplica a aperturas, movimientos y filas existentes del Mayor recalculado. El Diario y el histórico conservan sus valores originales; tipo de subcuenta, centro de costo y códigos como `001` mantienen su identidad. La prueba de regresión comprueba la suma de aperturas y movimientos, la consolidación de filas existentes, la propagación al mes siguiente y la preservación del Diario e histórico. Las 24 pruebas focalizadas del proceso pasan.

## Estado persistido y precauciones para continuar

- Ejecuciones 6–10, empresas 1–5 respectivamente: conservan `ERROR` como registro del primer intento y su detención en la verificación externa. No se reescribió ese registro histórico.
- La continuación agosto–noviembre tiene ejecuciones 11–15, empresas 1–5 respectivamente, todas `COMPLETA`; enero–julio conserva la carga ya confirmada. La verificación final vuelve a comparar los once meses contra el ERP con la regla aprobada.
- La vigencia indica recálculo local completo; la coincidencia con el ERP se acredita en el informe de verificación separado.
- Histórico 2024–2025 conservado: 182.437 filas de Diario y 372.115 de Mayor, mismos recuentos anteriores a la ejecución.
- Enero–octubre fueron reabiertos con autorización del usuario, tras el bloqueo inicial de los triggers de períodos cerrados. Enero–noviembre permanecen `ABIERTO`; no se cerraron automáticamente.
- No se modificó producción. No se ejecutó actualización de Cash, presupuesto ni derivados.

## Evidencia operativa

- Ejecutor: `backend/scripts/ejecutar_actualizacion_erp_verificada.py`.
- Primer intento: `backend/tmp/actualizacion_erp_verificada_2026.json`.
- Continuación agosto–noviembre: `backend/tmp/actualizacion_erp_verificada_2026_continuacion.json`.
- Verificación final enero–noviembre: `backend/tmp/actualizacion_erp_verificada_2026_final.json`.
- Estos informes operativos están ignorados por Git.
- Verificación posterior de persistencia: `backend/tmp/verificar_resultado_actualizacion_2026.py`.

El informe contiene los recuentos por empresa/mes, totales por campo y las dos claves diferentes. El campo técnico `empresa_id` del error general conserva la última empresa recorrida por el comparador (5); la diferencia real, identificada en `meses[].empresas[].comparacion.diferencias`, corresponde únicamente a la empresa 2.

# Reapertura de un período ERP

## Contrato

`app.services.erp_periodo_reapertura_service.reabrir_periodo(session, period, *, auto_commit=True)` recibe un período existente desde enero de 2026 (`YYYY-MM` o fecha). Opera sobre todas las empresas del mes indicado, dentro de una única transacción.

El llamador debe haber validado el alcance y la exclusión de otras ejecuciones. El servicio no consulta períodos posteriores ni pide confirmación al usuario.

## Pasos

1. **Eliminar reales Cash.** Borra los movimientos y saldos del mes en `erp_cash_diarios` y `erp_cash_saldos`, antes de eliminar los libros que referencian.
2. **Eliminar Diario y Mayor.** Borra los registros del mes en `erp_libro_diario` y `erp_libro_mayor`. No conserva datos reales del período como si estuviera procesado.
3. **Limpiar reales contables del presupuesto.** Pone en cero `real_egreso` y los `real_ingreso` de cuentas cuyo rubro operativo sea `Ingresos`, siguiendo el criterio del consumidor contable vigente. Conserva ingresos manuales de los demás rubros, importes presupuestados y parámetros de obreros. No elimina filas del presupuesto.
4. **Restablecer el procesamiento.** Limpia indicadores de Diario y Mayor importados, cantidades y última sincronización en `erp_cash_periodos`. Invalida `mayor_vigente` en `erp_actualizaciones_periodos` sin borrar su referencia a la ejecución histórica. Un Mayor eliminado no representa un mes sin movimientos confirmado.
5. **Dejar el período ABIERTO.** Limpia fecha y usuario de cierre. Conserva la cotización del dólar. Únicamente la sincronización posterior puede establecer EN_CIERRE.

Se conservan maestros, archivos CSV de GCP, pendientes por empresa, proyecciones y registros históricos de ejecución. No se modifica ningún otro período ni se recalculan saldos posteriores.

## Transacción y errores

Por las protecciones de la base, el servicio cambia internamente el estado a ABIERTO antes de borrar los registros. Ese cambio pertenece a la misma transacción: si cualquier paso falla, se revierten el estado, los borrados y todas las actualizaciones.

`auto_commit=False` permite incorporar la reapertura a la transacción del llamador. Ante un error el servicio revierte la transacción completa. Repetir una reapertura ya completada no vuelve a generar datos ni afecta otros meses. La respuesta incluye el período, estado final y cantidades de registros eliminados o actualizados por tabla.

## Nivel superior existente

La pantalla Sincronizar ERP ofrece **Reabrir períodos**. El popup permite elegir **Desde**, nunca anterior a enero de 2026, con el último período CERRADO como valor inicial calculado por el servidor. Si no existe ninguno, requiere elegir Desde explícitamente. **Hasta** es de solo lectura y corresponde al último período procesado obtenido del servidor, incluyendo datos reales aunque falten sus indicadores de importación. No se consideran procesados los meses que solo tienen proyecciones o presupuesto planificado/manual.

`GET /erp/sincronizaciones/reapertura/alcance?periodo_desde=YYYY-MM` valida la exclusión, la existencia de todos los períodos del rango y el límite final; sin `periodo_desde` devuelve el último procesado. No modifica datos. El popup presenta el rango y el efecto de la operación antes de confirmar.

`POST /erp/sincronizaciones/reapertura` recibe `periodo_desde` y el `periodo_hasta` mostrado al usuario. Rechaza un límite final obsoleto. El coordinador `erp_reapertura_rango_service.reabrir_rango` recorre desde Hasta hacia Desde utilizando el servicio individual y confirma una transacción por mes. Entre meses vuelve a comprobar la exclusión y la ausencia de datos posteriores al siguiente mes a reabrir. Si falla, detiene el recorrido, revierte solo el mes fallido y devuelve los períodos completados y pendientes. Los ya confirmados permanecen reabiertos. Para continuar, se consulta y confirma nuevamente el alcance pendiente.

`POST /erp/sincronizaciones/reabrir-periodo` conserva los parámetros `periodo` y `periodo_vigente`. El coordinador `reopen_period` verifica el vigente esperado, excluye sincronizaciones pendientes, en ejecución o error y actualizaciones ERP en curso, y rechaza cualquier período posterior con libros, reales Cash, reales contables del presupuesto, Mayor vigente o marcas de procesamiento/cierre. No alcanza con revisar solo el mes inmediatamente siguiente.

Presupuesto planificado, ingresos manuales, proyecciones y pendientes por empresa no bloquean por sí mismos esta validación. La confirmación del usuario se presenta en la pantalla antes de invocar el endpoint. El nivel superior llama al servicio de un solo período y confirma la misma transacción; no reabre meses en cascada.

## Verificación

- `backend/tests/unit/test_erp_periodo_reapertura.py`: alcance de un mes, preservación de datos, rollback tardío, repetición e integración transaccional.
- `backend/tests/unit/test_erp_reapertura_rango.py`: validación de alcance, límite obsoleto, ejecución descendente y continuación tras un fallo parcial.
- `backend/tests/unit/test_erp_sincronizacion.py -k reopen`: validaciones del coordinador.
- `backend/tests/scripts/test_erp_sincronizacion_postgres.py -k reapertura`: rollback y borrado con los triggers de cierre y referencias locales en un esquema PostgreSQL aislado. Requiere `ERP_ACTUALIZACION_TEST_DB_URL` explícito.

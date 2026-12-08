# Carga histórica ERP — Diario y Mayor 2024–2025

Estado: implementada y ejecutada en desarrollo. Producción no fue modificada por esta carga.

## Alcance confirmado

Copia directa desde el ERP a las tablas locales, de todas las empresas:

- `libro_diario` → `erp_libro_diario`: todos los movimientos cuyo `periodo_anio` sea 2024 o 2025.
- `libro_mayor` → `erp_libro_mayor`: todos los registros de esos años, exclusivamente `nivel = 'subcuenta'`.

No realiza recálculos de saldos ni validaciones de balance contable, no completa períodos sin filas, no deduplica asientos y no corrige datos del origen. No aplica los filtros de Cash, obra, proyectos o centros de costo de la sincronización anterior. Conserva signos, importes, descripciones y dimensiones del origen.

No modifica maestros, libros de otros años, presupuestos, tablas derivadas de Cash ni estados de cierre. No ejecuta la sincronización existente.

## Ejecución

Desde `backend`, indicar explícitamente el archivo de entorno del destino:

```powershell
python -u scripts/import_erp_historical_books.py --env-file .env --report tmp/historicos_2024_2025_cargados.json
```

Es una ejecución directa: no requiere una vista previa ni aprobación de un plan. La selección histórica está fija en 2024 y 2025 para no extender accidentalmente la carga a otros años.

Para limitar tanto la lectura como el reemplazo y los controles a determinadas empresas, usar `--empresas 1 2 5`. Sin ese parámetro mantiene el alcance original de todas las empresas. Las filas locales de otras empresas quedan intactas; una colisión de `source_id` con otra empresa también bloquea la carga.

```powershell
python -u scripts/import_erp_historical_books.py --env-file .env.production.local --empresas 1 2 5 --report tmp/historicos_produccion_2024_2025_empresas_125.json
```

El origen se lee en una transacción de solo lectura con una instantánea consistente para ambos libros. Primero se copian sus filas a tablas temporales del destino. Después se sustituye el contenido histórico local en una única transacción para Diario y Mayor. Se bloquean escrituras concurrentes en los dos libros durante esa transacción, manteniendo disponibles las lecturas.

Los controles son técnicos: restricciones de la base, IDs de origen, inserción de valores sin truncamientos y coincidencia exacta de todos los campos copiados. No se rechaza un saldo por una regla contable. Si un ID del histórico colisiona con un registro local de otro año, se detiene sin modificar ese otro año.

## Identificadores y atributos locales

- El `id` del ERP se guarda como `source_id`. No se usa una combinación de asiento/renglón para deduplicar.
- Si ya existe ese `source_id` en el histórico local, se conserva su `id` local y se actualizan solamente los campos recibidos y la auditoría local cuando hay cambios.
- Los registros históricos locales ausentes de la nueva copia se eliminan. Esto también retira registros históricos locales de nivel `cuenta` del Mayor.
- Las filas nuevas reciben ID y auditoría locales. Las secuencias atrasadas se avanzan sin renumerar registros existentes ni retrocederlas.
- `es_obra` es local y no existe en el origen. Se conserva para filas existentes; las nuevas se insertan con `false`, sin clasificarlas automáticamente.
- Los campos locales del Mayor `total_debe_actualizado` y `total_haber_actualizado` no están en el origen: se conservan para filas existentes y quedan nulos para filas nuevas. No se ejecuta su recálculo.

## Rollback

Si falla la lectura, inserción o comprobación técnica, se revierte toda la carga de ambos libros, incluidos los cambios del Diario realizados antes de un fallo en el Mayor. No se confirma parcialmente por mes ni por libro.

Las secuencias PostgreSQL pueden dejar huecos tras un intento fallido; esto no deja movimientos o saldos parcialmente cargados.

Antes del commit se verifica la cantidad de filas y la igualdad, campo por campo, entre la instantánea del origen y los registros históricos del destino. El informe se escribe después del commit y describe la carga confirmada.

## Resultado en desarrollo

| Libro | Filas de origen | Filas locales finales | Diferencias en campos copiados |
|---|---:|---:|---:|
| Diario 2024–2025 | 182.437 | 182.437 | 0 |
| Mayor 2024–2025, subcuenta | 372.115 | 372.115 | 0 |

Se copiaron datos de las cinco empresas. El informe detallado de la ejecución queda en `backend/tmp/historicos_2024_2025_cargados.json` (archivo operativo local).

## Verificación automatizada

Pruebas PostgreSQL con tablas temporales aisladas:

- Copia de empresas fuera de los filtros operativos, conservación de filas repetidas, exclusión de nivel cuenta y conservación literal de saldos sin corregirlos.
- Reejecución sin acumulación de filas ni modificación innecesaria de IDs.
- Fallo al aplicar el Mayor después de modificar el Diario: rollback de ambos libros.
- Colisión de un ID con otro año: rechazo sin modificar ese año.

El archivo de pruebas requiere `HISTORICAL_IMPORT_TEST_DB_URL` explícito. No modifica libros reales y usa conexiones directas porque sus tablas temporales deben persistir entre transacciones de prueba.

## Archivos

- [Servicio de copia histórica](../../backend/app/services/erp_historical_import_service.py).
- [Script de ejecución](../../backend/scripts/import_erp_historical_books.py).
- [Pruebas](../../backend/tests/scripts/test_import_erp_historical_books.py).
- [Actualización ERP periódica](actualizacion_erp.md).

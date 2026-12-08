# Mantenimiento de catálogos contables

El orden principal de Setup ERP es **Empresas ERP → Cuentas → Rubros ERP → Macro Rubro**. **Rubros ERP** agrupa las subopciones **Rubro**, **Subrubro** y **Análisis** y permanece marcado como activo al consultar, crear o editar cualquiera de sus catálogos. Se conservan las rutas de cada recurso. **Macro Rubro** corresponde al recurso operativo `erp/rubros`, también en los títulos de listado y formularios; no corresponde a `erp/rubros-contables`.

Cada recurso utiliza el patrón CRUD estándar: listado con búsqueda por nombre, filtro opcional Activo, creación, edición, eliminación lógica y exportación. Paginación predeterminada: **10 filas**. Subrubros agrega referencia y filtro por Rubro contable; el padre es obligatorio.

Se mantienen las tablas y FK existentes, sin migración ni recarga desde el ERP. No confundir Rubros contables con Rubros operativos de Cash/presupuesto. Los campos son `nombre` (obligatorio, hasta 100 caracteres), `activo` y, para Subrubro, `rubro_contable_id`. Se conservan las restricciones de unicidad y relación padre/subrubro de la base. Las respuestas CRUD incluyen `version` para el control de edición concurrente.

| Recurso | Ruta en Setup | Endpoint |
|---|---|---|
| Rubros contables | `/erp/setup/rubros-contables` | `/erp/rubros-contables` |
| Subrubros contables | `/erp/setup/subrubros-contables` | `/erp/subrubros-contables` |
| Análisis | `/erp/setup/analisis-contables` | `/erp/analisis-contables` |

Los recursos también tienen rutas CRUD independientes. Los formularios abiertos desde Setup regresan a su listado dentro del mismo contexto. Los selectores de Cuentas utilizan estos mismos recursos. Al guardar se invalidan las consultas del catálogo y del panel Mayor para reflejar los nombres nuevos. Fases conserva su consulta existente y no se incorpora a este mantenimiento.

Verificación focalizada: `backend/tests/unit/test_erp_cuenta_catalogos_crud.py` cubre alta, consulta, búsqueda/paginación, edición, conflicto de versión, eliminación lógica y permanencia de Fases como solo lectura. No se modifican datos de negocio para verificar el cambio.

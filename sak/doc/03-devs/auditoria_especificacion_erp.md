# Auditoría de cumplimiento de la especificación ERP

Fecha: 7 de diciembre de 2026. Estado: revisión terminada con desvíos y pendientes abiertos; no constituye una aprobación integral del proceso.

Se contrastaron documentos, implementación, pruebas focalizadas y consultas de solo lectura a DEV. Durante esta revisión no se modificaron datos de negocio, no se ejecutó una sincronización real ni se desplegó. Los cambios de esta revisión son este informe y pruebas que reproducen desvíos.

## Referencias y criterio de revisión

- [Paso 1: maestro de cuentas](importacion_local_erp_paso_1_maestros_cuentas.md).
- [Actualización ERP](actualizacion_erp.md).
- [Sincronización ERP desde libros locales](sincronizacion_erp_desde_libros_locales.md).
- [Carga histórica](carga_historica_erp_2024_2025.md), inspección de la implementación; no se repitió la importación ni la comparación completa con ERP.

Ante contradicciones, se identifica el conflicto y se toma como criterio la última decisión explícita del usuario. No se modificó la especificación durante esta auditoría para hacerla coincidir con el código.

Las últimas decisiones que afectan esta revisión son:

1. Las altas de la carga inicial del maestro ERP se consideran completas. Las altas posteriores de CSV quedan activas y pendientes.
2. El aviso de cuentas nuevas se obtiene de las altas registradas por esa ejecución, no de campos vacíos en cuentas existentes.
3. La identificación de movimientos de obra depende de su centro de costo en el maestro de proyectos; no depende de código, rubro o subrubro de la cuenta.
4. El listado de cuentas se reutiliza en Setup y como CRUD independiente desde sincronización. Se abre en la misma ventana, conserva filtros y muestra Volver.

## Hallazgos y seguimiento

### AUD-01 — Circuito de clasificación: corregido con la decisión posterior

Estado: resuelto en código y pruebas después de la auditoría. El usuario reemplazó la confirmación manual por evaluación automática al guardar y refresh al volver del formulario.

Hallazgo original: el documento proponía una casilla «Clasificación completa», pero no estaba implementada la transición desde el formulario ni la validación en backend.

Corrección vigente: el CRUD calcula el estado usando los valores efectivos al guardar, incluyendo los campos que no cambian en un PATCH. Nombre, código, tipo, moneda y rubro contable informados producen `COMPLETA`. Los campos opcionales pueden quedar vacíos; las categorías informadas deben existir y el subrubro debe corresponder a su rubro. Los guardados parciales siguen pendientes, conservando la señal de reactivación cuando corresponde. No se agregaron campos de confirmación manual; se utiliza la auditoría habitual del guardado. Una auditoría específica de usuario queda como alcance separado.

El intento de forzar `COMPLETA` con datos incompletos ahora se rechaza. Al guardar correctamente se invalidan las listas de cuentas; al volver al listado se solicita información fresca y la cuenta completa desaparece del filtro de pendientes. La regla no cambia la detección de altas de CSV ni su estado inicial.

Evidencia: [formulario](../../frontend/src/app/resources/erp/cuentas/form.tsx), [schema y payload](../../frontend/src/app/resources/erp/cuentas/model.ts), [modelo](../../backend/app/models/erp/cuenta.py), [CRUD de cuentas](../../backend/app/routers/erp_cuenta_router.py).

Verificación posterior: 18 casos de clasificación, las 15 pruebas del maestro inicial y el caso AUD-01 pasan. Se verifican guardados parciales, transición automática, referencia rubro/subrubro, categorías inexistentes o eliminadas, estado reactivado, exclusión del filtro de pendientes y conflicto de versión. Un caso HTTP guarda por PUT y vuelve a consultar el listado filtrado: la cuenta completa ya no aparece y el total pendiente es cero. TypeScript y ESLint de los componentes tocados pasan. La prueba AUD-01 ya no tiene marca `xfail`. La revisión visual del flujo permanece pendiente.

### AUD-02 — Una ejecución reemplazada puede ser reclamada otra vez

Tipo: desvío de implementación. Prioridad: media.

`sync_info` presenta `REEMPLAZADA` como no reintentable, pero el endpoint de reanudación llama a `claim`, que solo excluye una ejecución completa o una ejecución activa con reserva vigente. `REEMPLAZADA` no se rechaza: puede volver a `EJECUTANDO` si no hay otra ejecución reteniendo la exclusividad. Si la sucesora está activa, puede producirse una colisión con el índice de exclusividad en vez de un rechazo funcional controlado.

Evidencia: [claim](../../backend/app/services/erp_sincronizacion_service.py#L175), [endpoint reanudar](../../backend/app/routers/erp_sincronizacion_router.py).

Reproducción: `test_replaced_sync_cannot_be_resumed` espera un rechazo; actualmente no se produce.

Aceptación pendiente: validar explícitamente los estados admitidos por la reanudación y rechazar una ejecución reemplazada antes de modificar su estado.

### AUD-03 — La vista previa inicial anuncia un estado distinto del aplicado

Tipo: desvío de implementación. Prioridad: media.

`preview_initial_accounts` devuelve `reglas.clasificacion_altas = PENDIENTE`, mientras `import_initial_accounts` crea las cuentas como `COMPLETA`. La corrección anterior del estado efectivo no actualizó ese dato del informe previo. Un usuario revisaría un criterio diferente del que se aplica.

Evidencia: [vista previa](../../backend/app/services/erp_cuenta_initial_import_service.py#L160) e importación del mismo archivo.

Reproducción: `test_initial_preview_agrees_with_applied_classification` obtiene `PENDIENTE` en la vista previa y `COMPLETA` en la cuenta guardada.

Aceptación pendiente: unificar el criterio informado y aplicado, con una prueba que los compare.

### AUD-04 — Los datos calculados en DEV conservan la regla anterior de obra

Tipo: desfase de datos respecto de la última regla, después de corregir el código. Prioridad: alta antes de dar esos derivados por verificados con la regla nueva.

Consulta de solo lectura: ejecución #1, `COMPLETA`, desde enero hasta febrero de 2026, empresas 1, 2 y 5.

| Libro del alcance | Filas | Marcas `es_obra` distintas de la regla por centro de proyecto |
|---|---:|---:|
| Diario | 17.782 | 47 |
| Mayor | 31.736 | 241 |

La comparación usa proyectos locales no eliminados, con centro de costo informado y distinto de cero, frente al centro de costo de cada fila. Los números son diferencias de marcas, no diferencias monetarias ni cuentas nuevas.

Esto es consistente con que la ejecución precede al cambio de criterio. Cambiar el código no recalculó esos datos. Los reales de presupuesto calculados a partir de las marcas anteriores requieren revisión; esta auditoría no cuantificó su diferencia monetaria ni la de otros derivados.

Aceptación pendiente: aplicar el criterio actualizado al alcance y reconstruir sus consumidores en una operación controlada, con las validaciones de períodos y concurrencia del coordinador. No basta cambiar el texto del aviso o su resultado JSON. No se ejecutó ese reproceso en esta revisión.

### AUD-05 — Pendientes en OFF se procesan correctamente, pero no se muestran como omitidos

Seguimiento posterior: la nueva vista de cuatro etapas ya muestra `Omitido` cuando las tres empresas están en OFF, con pruebas para ese caso y para la configuración mixta. Esta última aparece como completada al resolver las tres empresas. El detalle conserva la agrupación por etapa; un desglose de pendientes por empresa no se incorporó en este cambio de presentación. El defecto principal de indicar completado sin aclaración cuando todo está en OFF queda corregido.

Tipo: desvío de presentación. Prioridad: baja.

El backend registra `pendientes:<archivo_id>` con `omitido: true` cuando el tag está en OFF, conservando los pendientes existentes. El frontend agrupa esos pasos bajo una clave sintética `pendientes`, pero busca `omitido` en esa clave, que no existe en el resultado. Con las tres empresas en OFF aparece un check completo sin la indicación de omitido exigida por el documento.

Evidencia: [pasos del backend](../../backend/app/services/erp_sincronizacion_service.py), [agrupación y presentación](../../frontend/src/app/resources/erp/sincronizar/list.tsx).

Aceptación pendiente: mostrar omitido cuando todas estén en OFF y distinguir el resultado por empresa cuando la configuración sea mixta. La importación efectiva en OFF ya está cubierta por pruebas y coincide con el contrato.

### AUD-06 — La documentación todavía conserva contradicciones y estados antiguos

Tipo: inconsistencia documental. Prioridad: media.

- El documento de maestros, apartado 7, aún marca como acordado «Cuenta nueva desde ERP: pendiente de revisar…». Contradice la regla de altas iniciales completas de sus apartados 2 y 3 y la decisión confirmada por el usuario.
- La tabla de situación anterior de sincronización dice «aplicar la misma regla» de obra, aunque el apartado 5.1 ya establece el criterio por centro de costo. Debe identificarse claramente como antecedente o actualizar su columna de cambio definido.
- El estado inicial de sincronización dice que no se ejecutó una sincronización de negocio como parte de la implementación. Eso describe un hito anterior; actualmente DEV tiene la ejecución #1 completa. No debe leerse como estado actual del ambiente.
- El documento de Actualización ERP conserva textos que remiten la integración y `es_obra` a una revisión posterior, aunque también enlaza la integración ya implementada. Debe distinguir el contrato independiente del estado actual de su integración.
- La cantidad histórica de 171 pruebas corresponde a una verificación anterior, no a los casos de aceptación reproducidos en esta revisión ni a una garantía de conformidad de todos los requisitos.

Aceptación pendiente: consolidar decisiones vigentes, antecedentes y pendientes, sin eliminar los pendientes reales ni dar por aprobado lo que todavía falla.

### AUD-07 — Las cuentas dadas de alta en un mes confirmado no aparecen si falla el siguiente

Tipo: desvío del seguimiento de resultados confirmados. Prioridad: media.

Caso reproducido: se crea la cuenta 999 al confirmar noviembre de la empresa 1; falla diciembre de esa misma empresa. La cuenta y el resultado mensual del hijo quedan correctamente conservados. Sin embargo, el padre solo copia los meses al completar el paso entero `libros:1`. Mientras ese paso falla, su respuesta no expone la cuenta nueva. El helper del frontend consulta únicamente esos pasos del padre, por lo que no puede mostrarla en el aviso.

Evidencia: [coordinación y copia del resultado del hijo](../../backend/app/services/erp_sincronizacion_service.py), [helper de cuentas nuevas](../../frontend/src/app/resources/erp/sincronizar/model.ts).

Reproducción: `test_audit_partial_month_new_accounts_reach_sync_response` comprueba que la cuenta existe pendiente y está en el mes confirmado del hijo, pero falta en los datos consumidos por el listado.

Aceptación pendiente: exponer las altas de meses confirmados aun con el paso por empresa incompleto, conservando su trazabilidad y sin incluir altas revertidas por rollback.

## Matriz de conformidad revisada

«Coincide» refiere al código y a los casos indicados, no a una certificación de todas las combinaciones ni de producción.

| Grupo | Requisito contrastado | Resultado y evidencia |
|---|---|---|
| Maestro | Número ERP único; código nullable y no único | Coincide: modelo de cuenta, restricciones y pruebas de carga inicial con códigos repetidos |
| Maestro | Nombre y 16 atributos originales del ERP, con copia de origen | Coincide: `ERP_FIELDS`, `DIRECT_FIELDS`, asignación de catálogos y `erp_origen` |
| Maestro | Conservar IDs, rubro operativo, concepto y actividad de existentes | Coincide: importador y pruebas de preservación |
| Maestro | Catálogos locales y FK rubro/subrubro coherentes | Coincide: cuatro catálogos, FK compuesta y pruebas de integridad |
| Maestro | Nuevas de carga inicial completas | Estado aplicado correcto; informe previo incorrecto: AUD-03 |
| Maestro | Activa si el ERP trae actividad nula; respetar true/false en altas | Coincide: importador y pruebas |
| Maestro | Nuevas CSV activas y pendientes; no sobrescribir existentes | Coincide: `_cuentas` y pruebas de Actualización ERP |
| Maestro | Reactivar eliminadas con el mismo ID y señal pendiente | Coincide: `PENDIENTE_REACTIVADA`, filtro de pendientes y rollback mensual |
| Maestro | Completar clasificación al guardar y refrescar pendientes | Corregido según decisión posterior: AUD-01; sin confirmación manual ni columnas nuevas |
| Histórico | Copia directa 2024–2025, todas las empresas y solo subcuenta del Mayor | Coincide por inspección del servicio histórico; no se repitió la copia ni su comparación externa |
| CSV | Una empresa, ruta local, rango inclusivo posterior a 2025 | Coincide: entradas del servicio, parser y pruebas de parámetros |
| CSV | Fecha contable, posiciones, codificaciones y campos repetidos | Coincide: parser posicional de 22 columnas y copia por SHA-256 |
| CSV | Conservar signos y filas duplicadas; ID local independiente | Coincide: inserción de todas las filas, Decimal y pruebas de duplicados |
| CSV | Nombre provisional desde primera descripción disponible | Coincide: lectura previa de nombres en la ventana y pruebas de cuentas |
| Mayor | Agrupar por cuenta/subcuenta/centro; nivel subcuenta; fórmulas locales | Coincide: `recalcular_mayor_mes` y pruebas de dimensiones y saldos |
| Mayor | Subcuenta cero equivalente a vacía; conservar original en Diario | Coincide: normalización del Mayor y prueba de regresión |
| Mayor | Separar Diario y Mayor; confirmar por mes; parar y reanudar | Coincide en los casos de rollback y reanudación probados |
| Mayor | Ventana y propagación general; sincronización normal acotada | Coincide: servicio independiente propaga; el coordinador usa `limitado=True` |
| Mayor | Mes vacío arrastra saldo; apertura faltante bloquea | Coincide: pruebas de mes vacío, base vacía procesada y falta de apertura |
| Sync | Exactamente empresas de negocio 1, 2 y 5 | Coincide: validación, orden y prueba que excluye empresa 3 de consumidores |
| Sync | Mes operativo y abierto siguiente si hay movimientos en cualquier CSV | Coincide: fechas contables, alcance común y pruebas de noviembre/diciembre |
| Sync | Upload por empresa; pendientes opcionales; recepción sin cambiar libros | Coincide: almacenamiento, API y pruebas de recepción y pendientes |
| Sync | Validar las tres configuraciones antes de modificar la primera empresa | Coincide: `validate_configuration` antes de crear/iniciar ejecución |
| Sync | Archivos y seguimiento durables; reserva y exclusión de trabajadores | Coincide en la implementación y pruebas de recuperación y exclusión; error de estado AUD-02 |
| Sync | Identificar obra por centro de proyecto, sin clasificación de cuenta | Código y pruebas corregidos; datos anteriores desfasados: AUD-04 |
| Sync | ICC, presupuesto y reales Cash incluyen ambos meses del alcance | Coincide: prueba integrada de noviembre/diciembre; ICC conserva su alcance histórico propio |
| Sync | Cash y conciliación solo locales; FK locales y source_id externo opcional | Coincide por código, pruebas unitarias y migración inspeccionada; no se repitieron pruebas PostgreSQL en esta revisión |
| Sync | Cierre solo del operativo, junto con Cash; rollback si falla conciliación | Coincide: pruebas de cierre y fallo de Cash |
| Sync | Aviso de cuentas nuevas, filtrado por ejecución y estado pendiente actual | Coincide al completar empresa; falta resultado parcial: AUD-07; falta cerrar clasificación: AUD-01 |
| UI | Tag OFF conserva pendientes y muestra etapa omitida | Backend correcto; indicación omitida ausente en grupo: AUD-05 |
| UI | CRUD independiente, filtros y Volver; sin ventana emergente | Coincide por inspección de enlaces, recurso y componente compartido; sin prueba visual en esta revisión |
| UI | Progreso de subida y pasos con checks | Implementado; progreso XHR y estados diferenciados; sin prueba visual en esta revisión |

## Evidencia de DEV y límites

En el maestro se comprobaron 413 cuentas no eliminadas: 150 de origen `ERP_INICIAL` y 263 `LEGADO`, todas completas después de la corrección previa. La ejecución #1 no registra altas nuevas de CSV. Esto confirma que el aviso anterior no correspondía a cuentas creadas por esa sincronización.

Las consultas fueron de solo lectura. No se inspeccionó ni modificó producción. No se volvió a consultar ERP ni se verificó de nuevo la igualdad de los libros con la base externa. La auditoría no incluye una prueba de despliegue Cloud Run, continuidad real tras terminar una instancia ni verificación visual en navegador. Las pruebas SQLite no sustituyen la comprobación de bloqueos y restricciones en PostgreSQL.

## Pruebas ejecutadas

Se ejecutaron ocho archivos focalizados: maestro inicial, Actualización ERP, coordinador, reconstrucción Cash, período operativo, ICC, conciliación y nuevas reproducciones de auditoría. Resultado de esa corrida: **138 aprobadas y 2 fallas conocidas marcadas `xfail`**. Luego se agregaron las reproducciones de AUD-03 y AUD-07 y se ejecutaron los cuatro casos de auditoría con `--runxfail`: **los cuatro fallan por el desvío esperado**, no por errores de infraestructura. No deben contabilizarse como pruebas aprobadas.

- [Reproducciones AUD-01, AUD-02 y AUD-03](../../backend/tests/unit/test_erp_especificacion_auditoria.py).
- [Reproducción AUD-07](../../backend/tests/unit/test_erp_sincronizacion.py), caso `test_audit_partial_month_new_accounts_reach_sync_response`.
- Los casos se conservan con `xfail(strict=True)` para que un arreglo que los haga pasar obligue a actualizar el pendiente. Pueden verificarse sin esa marca:

```powershell
python -m pytest backend/tests/unit/test_erp_especificacion_auditoria.py backend/tests/unit/test_erp_sincronizacion.py -k "audit_partial or initial_preview or incomplete_csv or replaced_sync" --runxfail -q
```

Los desvíos no se corrigieron durante la auditoría inicial. Posteriormente se resolvió AUD-01 con el criterio automático confirmado por el usuario; los restantes hallazgos siguen abiertos. Los resultados de pruebas anteriores describen el momento original de la revisión, no el estado posterior de AUD-01.

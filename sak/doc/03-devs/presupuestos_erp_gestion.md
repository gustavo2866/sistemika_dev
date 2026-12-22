# Gestion en Presupuestos ERP

El filtro Gestion (`incluir_honorarios`) incluye o excluye conjuntamente las
cuentas exactas `4.01.02.002` (ingreso contable por direccion) y `5.01.01.001`
(egreso por proyecto y direccion) en el panel mensual y anual. No se aplica a
otros codigos con los mismos prefijos. La exclusion ocurre antes de agregar
proyectos, rubros y cuentas; no se resta un ingreso manual al ingreso contable.

La cuenta `5.01.01.001` conserva sus ingresos presupuestados y egresos, pero su
`real_ingreso` debe ser cero. El formulario y el popup Cuentas impiden editarlo
o copiar el presupuesto al real. El CRUD y `/panel/real-income` rechazan valores
distintos de cero para esta cuenta. El Excel exportado protege su ingreso real
y la importacion rechaza valores no nulos.

La limpieza de ingresos manuales existentes usa
`backend/scripts/zero_gestion_manual_income.py --env-file <archivo>`.
Por defecto simula y revierte; `--apply` confirma. Usa la exclusion compartida
ERP, respalda los registros afectados en `backend/tmp/gestion_ingreso_manual_*`
y verifica que no cambien egresos, presupuestos, personal ni identificadores.
No modifica Diario ni Mayor ni reabre periodos.

Pruebas focalizadas:

```powershell
cd backend
$env:PYTHONPATH='.'
python -m pytest tests/test_erp_presupuesto.py -k 'gestion or toggle_honorarios or export_filters or import' -q
python -m pytest tests/unit/test_erp_presupuesto_gestion.py -q
```

Ejecutar estos archivos por separado: el conftest de unit modifica globalmente
el compilador SQLite y rompe los parametros SQL de los tests del directorio raiz.

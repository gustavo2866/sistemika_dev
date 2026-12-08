"""Clasificacion automatica del maestro al guardar una cuenta localmente."""
from app.models.erp.cuenta_catalogos import (
    ErpAnalisisContable, ErpFaseContable, ErpRubroContable, ErpSubrubroContable,
)


REQUIRED_FIELDS = ('descripcion', 'cod_cuenta', 'tipo', 'moneda', 'rubro_contable_id')
CATALOG_FIELDS = {
    'rubro_contable_id': ErpRubroContable,
    'subrubro_contable_id': ErpSubrubroContable,
    'fase_id': ErpFaseContable,
    'analisis_id': ErpAnalisisContable,
}


def prepare_account_save(session, data, account=None):
    """Permite guardar borradores; deriva el estado con los valores efectivos."""
    changes = dict(data)
    for field in ('descripcion', 'cod_cuenta', 'tipo', 'moneda'):
        if field in changes:
            value = changes[field]
            changes[field] = str(value).strip() if value is not None else None
            if field != 'descripcion' and not changes[field]:
                changes[field] = None
    for field in CATALOG_FIELDS:
        if field in changes:
            value = changes[field]
            if value is None or value == '':
                changes[field] = None
            else:
                try:
                    if isinstance(value, bool) or int(value) <= 0 or str(int(value)) != str(value).strip():
                        raise ValueError()
                    changes[field] = int(value)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(f'{field}: seleccionar una referencia valida') from None
    effective = {**(account.model_dump() if account is not None else {}), **changes}
    categories = {}
    for field, model in CATALOG_FIELDS.items():
        value = effective.get(field)
        if value is not None:
            category = session.get(model, value)
            if category is None or category.deleted_at is not None:
                raise ValueError(f'{field}: la categoria seleccionada no existe o fue eliminada')
            categories[field] = category
    sub = categories.get('subrubro_contable_id')
    if sub is not None and sub.rubro_contable_id != effective.get('rubro_contable_id'):
        raise ValueError('El subrubro contable debe pertenecer al rubro contable seleccionado')
    complete = all(str(effective.get(field) or '').strip() for field in REQUIRED_FIELDS)
    if changes.get('estado_clasificacion') == 'COMPLETA' and not complete:
        raise ValueError('Faltan nombre, codigo, tipo, moneda o rubro contable para completar la clasificacion')
    previous_state = account.estado_clasificacion if account is not None else 'PENDIENTE'
    changes['estado_clasificacion'] = ('COMPLETA' if complete else
        'PENDIENTE_REACTIVADA' if previous_state == 'PENDIENTE_REACTIVADA' else 'PENDIENTE')
    tipo = effective.get('tipo')
    changes['es_resultado'] = None if not tipo else ('S' if tipo == 'Resultado' else 'N')
    return changes

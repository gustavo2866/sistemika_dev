from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlmodel import select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpAnalisisContable, ErpRubroContable, ErpSubrubroContable
from app.routers.erp_cuenta_router import erp_cuenta_crud as crud


@pytest.fixture
def account_data(db_session):
    rubro = ErpRubroContable(nombre='Resultados')
    db_session.add(rubro); db_session.commit()
    return {'nro_cuenta': 999, 'descripcion': 'Cuenta CSV', 'cod_cuenta': '5.01.01.001',
            'tipo': 'Resultado', 'moneda': 'ARS', 'rubro_contable_id': rubro.id}


def pending_numbers(session):
    stmt = crud._apply_filters(select(ErpCuenta), {'estado_clasificacion': 'PENDIENTE'})
    return {account.nro_cuenta for account in session.exec(stmt)}


def test_new_account_filter_excludes_classified_reactivated_and_other_origins(db_session, account_data):
    s = db_session
    s.add_all([ErpCuenta(nro_cuenta=999, descripcion='Nueva', origen_alta='CSV'),
               ErpCuenta(nro_cuenta=998, descripcion='Clasificada', origen_alta='CSV', estado_clasificacion='COMPLETA'),
               ErpCuenta(nro_cuenta=997, descripcion='Reactivada', origen_alta='CSV', estado_clasificacion='PENDIENTE_REACTIVADA'),
               ErpCuenta(nro_cuenta=996, descripcion='Inicial', origen_alta='ERP_INICIAL')])
    s.commit()
    def numbers(value):
        return {r.nro_cuenta for r in s.exec(crud._apply_filters(select(ErpCuenta), {'cuenta_nueva': value}))}
    assert numbers('true') == {999}
    assert numbers(False) == {998, 997, 996}
    account = s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 999)).one()
    crud.update_partial(s, account.id, account_data)
    assert numbers(True) == set()


def test_partial_saves_complete_automatically_and_leave_pending_list(db_session, account_data):
    account = ErpCuenta(nro_cuenta=999, descripcion='Desde CSV', origen_alta='CSV')
    db_session.add(account); db_session.commit()
    assert pending_numbers(db_session) == {999}
    account = crud.update_partial(db_session, account.id, {'cod_cuenta': account_data['cod_cuenta']})
    assert account.estado_clasificacion == 'PENDIENTE'
    account = crud.update_partial(db_session, account.id, {
        key: value for key, value in account_data.items() if key not in ('nro_cuenta', 'cod_cuenta')})
    assert account.estado_clasificacion == 'COMPLETA'
    assert account.es_resultado == 'S'
    assert account.origen_alta == 'CSV'
    assert account.subrubro_contable_id is None and account.analisis_id is None
    assert pending_numbers(db_session) == set()


@pytest.mark.parametrize('field', ['descripcion', 'cod_cuenta', 'tipo', 'moneda', 'rubro_contable_id'])
def test_missing_required_value_keeps_account_pending(db_session, account_data, field):
    account_data[field] = None if field == 'rubro_contable_id' else '   '
    account = crud.create(db_session, account_data)
    assert account.estado_clasificacion == 'PENDIENTE'


def test_reactivated_account_keeps_signal_until_complete(db_session, account_data):
    account = ErpCuenta(nro_cuenta=999, descripcion='Reactivada', origen_alta='LEGADO',
                        estado_clasificacion='PENDIENTE_REACTIVADA')
    db_session.add(account); db_session.commit()
    account = crud.update_partial(db_session, account.id, {'descripcion': 'Nombre actualizado'})
    assert account.estado_clasificacion == 'PENDIENTE_REACTIVADA'
    account = crud.update_partial(db_session, account.id, account_data)
    assert account.estado_clasificacion == 'COMPLETA'
    assert account.origen_alta == 'LEGADO'


def test_removing_required_field_returns_to_pending(db_session, account_data):
    account = crud.create(db_session, account_data)
    assert account.estado_clasificacion == 'COMPLETA'
    account = crud.update_partial(db_session, account.id, {'moneda': ''})
    assert account.estado_clasificacion == 'PENDIENTE'
    assert pending_numbers(db_session) == {999}


def test_subrubro_must_match_parent_before_saving(db_session, account_data):
    account = crud.create(db_session, account_data)
    other = ErpRubroContable(nombre='Otro')
    db_session.add(other); db_session.flush()
    sub = ErpSubrubroContable(nombre='Sub', rubro_contable_id=other.id)
    db_session.add(sub); db_session.commit()
    version = account.version
    with pytest.raises(ValueError, match='pertenecer'):
        crud.update_partial(db_session, account.id, {'subrubro_contable_id': sub.id})
    db_session.refresh(account)
    assert account.subrubro_contable_id is None and account.version == version


@pytest.mark.parametrize('field', ['rubro_contable_id', 'subrubro_contable_id', 'fase_id', 'analisis_id'])
def test_nonexistent_catalog_reference_is_rejected(db_session, account_data, field):
    account = crud.create(db_session, account_data)
    with pytest.raises(ValueError, match='no existe'):
        crud.update_partial(db_session, account.id, {field: 98765})


def test_deleted_optional_category_is_rejected(db_session, account_data):
    account = crud.create(db_session, account_data)
    category = ErpAnalisisContable(nombre='Eliminada', deleted_at=datetime(2026, 1, 1))
    db_session.add(category); db_session.commit()
    with pytest.raises(ValueError, match='eliminada'):
        crud.update_partial(db_session, account.id, {'analisis_id': category.id})


def test_valid_optional_categories_are_preserved(db_session, account_data):
    sub = ErpSubrubroContable(nombre='Sub', rubro_contable_id=account_data['rubro_contable_id'])
    analysis = ErpAnalisisContable(nombre='Analisis')
    db_session.add_all([sub, analysis]); db_session.commit()
    account = crud.create(db_session, {**account_data, 'subrubro_contable_id': sub.id,
                                      'analisis_id': analysis.id})
    assert account.estado_clasificacion == 'COMPLETA'
    assert account.subrubro_contable_id == sub.id and account.analisis_id == analysis.id


def test_stale_version_does_not_complete_or_mutate_account(db_session, account_data):
    account = ErpCuenta(nro_cuenta=999, descripcion='Desde CSV', origen_alta='CSV')
    db_session.add(account); db_session.commit()
    with pytest.raises(HTTPException) as exc:
        crud.update(db_session, account.id, {**account_data, 'version': account.version + 1})
    assert exc.value.status_code == 409
    db_session.refresh(account)
    assert account.estado_clasificacion == 'PENDIENTE' and account.cod_cuenta is None


def test_es_resultado_is_derived_on_server(db_session, account_data):
    account = crud.create(db_session, {**account_data, 'es_resultado': 'N'})
    assert account.es_resultado == 'S'
    account = crud.update_partial(db_session, account.id, {'tipo': 'Activo', 'es_resultado': 'S'})
    assert account.es_resultado == 'N'


def test_http_save_then_refresh_pending_list(db_session, account_data):
    import json
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.db import get_session
    from app.routers.erp_cuenta_router import erp_cuenta_router

    account = ErpCuenta(nro_cuenta=999, descripcion='Desde CSV', origen_alta='CSV')
    db_session.add(account); db_session.commit()
    app = FastAPI()
    app.include_router(erp_cuenta_router)
    app.dependency_overrides[get_session] = lambda: db_session
    params = {'filter': json.dumps({'nro_cuenta': [999], 'estado_clasificacion': 'PENDIENTE'})}
    with TestClient(app) as client:
        before = client.get('/erp/cuentas', params=params)
        assert before.status_code == 200 and len(before.json()) == 1
        saved = client.put(f'/erp/cuentas/{account.id}',
            json={**account_data, 'version': account.version})
        assert saved.status_code == 200, saved.text
        assert saved.json()['estado_clasificacion'] == 'COMPLETA'
        after = client.get('/erp/cuentas', params=params)
        assert after.status_code == 200 and after.json() == []
        assert after.headers['content-range'].endswith('/0')

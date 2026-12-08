import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import get_session
from app.routers.erp_cuenta_catalogos_router import erp_cuenta_catalogos_router


@pytest.fixture
def client(db_session):
    app = FastAPI()
    app.include_router(erp_cuenta_catalogos_router)
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize('resource', ['rubros-contables', 'subrubros-contables', 'analisis-contables'])
def test_catalog_crud_filter_and_pagination(client, resource):
    path = f'/erp/{resource}'
    payload = {'nombre': 'Clasificacion prueba', 'activo': True}
    if resource == 'subrubros-contables':
        parent = client.post('/erp/rubros-contables', json={'nombre': 'Padre'}).json()
        payload['rubro_contable_id'] = parent['id']
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record['nombre'] == payload['nombre']
    if resource == 'subrubros-contables':
        assert record['rubro_contable_id'] == parent['id']
    response = client.get(path, params={'sort': json.dumps(['nombre', 'ASC']),
        'range': '[0,9]', 'filter': json.dumps({'q': 'Clasificacion'})})
    assert response.status_code == 200, response.text
    assert response.headers['Content-Range'].endswith('/1')
    assert response.json()[0]['id'] == record['id']
    response = client.put(f"{path}/{record['id']}", json={**payload, 'nombre': 'Revisada',
                          'activo': False, 'version': record['version']})
    assert response.status_code == 200, response.text
    assert response.json()['nombre'] == 'Revisada' and response.json()['activo'] is False
    assert client.put(f"{path}/{record['id']}", json={**payload, 'version': record['version']}).status_code == 409
    assert client.get(f"{path}/{record['id']}").json()['nombre'] == 'Revisada'
    response = client.delete(f"{path}/{record['id']}")
    assert response.status_code == 200, response.text
    assert client.get(path, params={'q': 'Revisada'}).json() == []


def test_phase_remains_read_only(client):
    assert client.get('/erp/fases-contables').status_code == 200
    assert client.post('/erp/fases-contables', json={'nombre': 'Fase'}).status_code == 405

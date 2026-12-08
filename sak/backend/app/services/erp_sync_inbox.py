"""Bandeja ERP: últimos CSV en GCS; sin archivos binarios en la base."""
import csv
import io
from pathlib import Path

from google.api_core.exceptions import NotFound, PreconditionFailed

from app.services.erp_actualizacion_csv import HEADER, leer_csv_secuencial
from app.services.gcs_storage_service import storage_service


EMPRESAS = (1, 2, 5)


def _blob(company, kind):
    if company not in EMPRESAS or kind not in ('diario_operativo', 'pendientes'):
        raise ValueError('Empresa o tipo de archivo inválido')
    return storage_service._get_bucket().blob(f'erp/inbox/{company}/{kind}.csv')


def _info(blob):
    return {'bucket': blob.bucket.name, 'blob_name': blob.name,
            'generation': str(blob.generation), 'size': blob.size,
            'actualizado_en': blob.updated.isoformat() if blob.updated else None,
            'encoding': (blob.metadata or {}).get('encoding', 'cp1252')}


def available(company):
    result = {'id': company, 'empresa_id': company, 'actualizar_pendientes': False,
              'nombre_diario': None, 'nombre_pendientes': None, 'ubicacion': f'erp/inbox/{company}',
              'diario': None, 'pendientes': None}
    for kind, field in [('diario_operativo', 'diario'), ('pendientes', 'pendientes')]:
        blob = _blob(company, kind)
        try:
            blob.reload()
        except NotFound:
            continue
        result[field] = _info(blob)
        result[f'nombre_{field}'] = Path(blob.name).name
    return result


def _encoding(content):
    try:
        content.decode('utf-8-sig')
        return 'utf-8-sig'
    except UnicodeDecodeError:
        return 'cp1252'


def validate_daily_header(content):
    encoding = _encoding(content)
    if content:
        # Solo encabezado: el recorrido completo se hace una vez al ejecutar.
        try:
            with io.TextIOWrapper(io.BytesIO(content), encoding=encoding, newline='') as stream:
                header = next(csv.reader(stream, delimiter=';', strict=True), [])
        except csv.Error as exc:
            raise ValueError('Encabezado CSV inválido') from exc
        normalized = [item.strip().lower().lstrip('\ufeff') for item in header]
        if normalized and normalized[-1] == '':
            normalized.pop()
        if tuple(normalized) != HEADER:
            raise ValueError('El encabezado no coincide con el CSV operativo esperado (22 columnas)')
    return encoding


def upload(company, kind, content, *, encoding=None):
    encoding = encoding or _encoding(content)
    blob = _blob(company, kind)
    blob.metadata = {'encoding': encoding}
    blob.upload_from_string(content, content_type=f'text/csv; charset={encoding}')


def _check(blob, reference):
    try:
        blob.reload()
    except NotFound as exc:
        raise ValueError('Falta un archivo de la entrega ERP en GCP') from exc
    if (blob.bucket.name != reference['bucket'] or blob.name != reference['blob_name']
            or str(blob.generation) != reference['generation']):
        raise ValueError('Los archivos de GCP cambiaron; iniciar con la entrega corregida')


def verify_delivery(entries):
    for company, entry in entries.items():
        if entry.get('diario'):
            _check(_blob(int(company), 'diario_operativo'), entry['diario'])
        if entry['actualizar_pendientes']:
            _check(_blob(int(company), 'pendientes'), entry['pendientes'])


def read_daily(company, reference, start, end, work_dir):
    blob = _blob(company, 'diario_operativo')
    blob.chunk_size = 8 * 1024 * 1024
    _check(blob, reference)
    path = Path(work_dir) / str(company) / 'diario_operativo.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        blob.download_to_filename(str(path), if_generation_match=int(reference['generation']))
    except (NotFound, PreconditionFailed) as exc:
        raise ValueError('El Diario de GCP cambió durante la lectura; iniciar con la entrega corregida') from exc
    return leer_csv_secuencial(path, start, end, encoding=reference['encoding'])


def read_pending(company, reference):
    blob = _blob(company, 'pendientes')
    _check(blob, reference)
    try:
        return blob.download_as_bytes(if_generation_match=int(reference['generation']))
    except (NotFound, PreconditionFailed) as exc:
        raise ValueError('El archivo de pendientes cambió; iniciar con la entrega corregida') from exc

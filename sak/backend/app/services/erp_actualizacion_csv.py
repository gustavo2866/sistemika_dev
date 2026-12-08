"""Lectura posicional del CSV operativo; no deduplica ni corrige el origen."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import string
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path


HEADER = (
    "fecasi", "tipo_asiento", "nro_asiento", "nro_renglon", "referencia",
    "descrip_movs", "nro_cta", "desc_pdc", "subs_descrip", "tipo_subcta",
    "nro_subcuenta", "descrip", "tipo_comp", "sucursal", "nrocomp", "descrip",
    "descrip_asis", "feccar", "nombre", "debe", "haber", "ccosto",
)
ARCHIVE_ROOT = Path(__file__).resolve().parents[2] / "data" / "erp" / "actualizaciones"
# Mismos caracteres que str.strip(), para normalizar también dentro de SQL.
STRIP_CHARACTERS = string.whitespace + '\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000'


def texto_sql(column):
    from sqlalchemy import func
    return func.nullif(func.trim(column, STRIP_CHARACTERS), '')


def periodo(value: str | date) -> date:
    if isinstance(value, date):
        result = value.replace(day=1)
    else:
        if not re.fullmatch(r"\d{4}-\d{2}", value):
            raise ValueError("Período inválido: usar YYYY-MM")
        result = date.fromisoformat(value + "-01")
    if result.year <= 2025:
        raise ValueError("Actualización ERP solo admite períodos posteriores a 2025")
    return result


def siguiente(value: date, offset: int = 1) -> date:
    number = value.year * 12 + value.month - 1 + offset
    return date(number // 12, number % 12 + 1, 1)


def meses(desde: date, hasta: date):
    current = desde
    while current <= hasta:
        yield current
        if current == hasta:
            break
        current = siguiente(current)


def texto(value):
    return (str(value).strip() or None) if value is not None else None


def subcuenta_mayor(value):
    """Clave del Mayor: subcuenta 0 equivale a vacía; el Diario conserva su valor."""
    value = texto(value)
    return None if value == "0" else value


def importe(value: str) -> Decimal:
    value = value.strip()
    if not value:
        return Decimal(0)
    if not re.fullmatch(r"[+-]?(?:(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?|,\d+)", value):
        raise ValueError(f"Importe inválido: {value!r}")
    return Decimal(value.replace(".", "").replace(",", "."))


@dataclass
class CsvOperativo:
    path: Path
    archived: Path
    sha256: str
    encoding: str
    rows: dict[date, list[tuple[int, list[str]]]]
    names: dict[int, str]
    excluded: int


def leer_csv_secuencial(archivo, desde, hasta, *, encoding):
    """Recorre el CSV una vez y conserva solo los períodos solicitados.

    La copia de trabajo ya proviene de GCS: no crea otro archivo conservado.
    """
    path = Path(archivo)
    digest = hashlib.sha256()
    rows = {month: [] for month in meses(desde, hasta)}
    names, excluded = {}, 0
    with path.open('rb') as binary:
        def lines():
            import codecs
            def chunks():
                for line in binary:
                    digest.update(line)
                    yield line
            yield from codecs.iterdecode(chunks(), encoding, errors='strict')
        reader = csv.reader(lines(), delimiter=';', strict=True)
        header = [c.strip().lower().lstrip('\ufeff') for c in next(reader, [])]
        if header and header[-1] == '':
            header.pop()
        if tuple(header) != HEADER:
            raise ValueError('El encabezado no coincide con el CSV operativo esperado (22 columnas)')
        try:
            for row in reader:
                if not row or not any(c.strip() for c in row):
                    continue
                line = reader.line_num
                try:
                    day = datetime.strptime(row[0].strip(), '%d/%m/%Y').date()
                except (ValueError, IndexError) as exc:
                    raise ValueError(f'{path.name}, línea {line}: fecha contable inválida') from exc
                month = day.replace(day=1)
                if month not in rows:
                    excluded += 1
                    continue
                if len(row) == len(HEADER) + 1 and row[-1] == '':
                    row = row[:-1]
                rows[month].append((line, row))
                if len(row) == len(HEADER) and row[6].strip().isdigit() and texto(row[7]):
                    names.setdefault(int(row[6]), row[7].strip())
        except csv.Error as exc:
            raise ValueError(f'{path.name}, línea {reader.line_num}: CSV inválido: {exc}') from exc
    return CsvOperativo(path, path, digest.hexdigest(), encoding, rows, names, excluded)


def leer_csv(archivo: str | Path, desde: date, hasta: date, *, encoding=None, archive_dir=None) -> CsvOperativo:
    if "://" in str(archivo):
        raise ValueError("archivo_csv debe ser una ruta local, no una URL")
    path = Path(archivo).resolve(strict=True)
    if not path.is_file():
        raise ValueError("La ruta no corresponde a un archivo CSV")
    raw = path.read_bytes()
    if encoding:
        content = raw.decode(encoding, errors="strict")
    else:
        try:
            content = raw.decode("utf-8-sig", errors="strict")
            encoding = "utf-8-sig"
        except UnicodeDecodeError:
            content = raw.decode("cp1252", errors="strict")
            encoding = "cp1252"
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=";", strict=True)
    header = next(reader, [])
    normalized = [c.strip().lower().lstrip("\ufeff") for c in header]
    if normalized and normalized[-1] == "":
        normalized.pop()
    if tuple(normalized) != HEADER:
        raise ValueError("El encabezado no coincide con el CSV operativo esperado (22 columnas)")
    rows = {month: [] for month in meses(desde, hasta)}
    names, excluded = {}, 0
    while True:
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            raise ValueError(f"{path.name}, línea {reader.line_num}: CSV inválido: {exc}") from exc
        if not row or not any(c.strip() for c in row):
            continue
        line = reader.line_num
        try:
            day = datetime.strptime(row[0].strip(), "%d/%m/%Y").date()
        except (ValueError, IndexError) as exc:
            raise ValueError(f"{path.name}, línea {line}: fecha contable inválida") from exc
        month = day.replace(day=1)
        if month not in rows:
            excluded += 1
            continue
        if len(row) == len(HEADER) + 1 and row[-1] == "":
            row = row[:-1]
        rows[month].append((line, row))
        if len(row) == len(HEADER) and row[6].strip().isdigit() and texto(row[7]):
            names.setdefault(int(row[6]), row[7].strip())
    digest = hashlib.sha256(raw).hexdigest()
    archived = Path(archive_dir or ARCHIVE_ROOT) / f"{digest}.csv"
    archived.parent.mkdir(parents=True, exist_ok=True)
    try:
        with archived.open("xb") as output:
            output.write(raw)
    except FileExistsError:
        if hashlib.sha256(archived.read_bytes()).hexdigest() != digest:
            raise ValueError("La copia conservada del CSV no coincide con su huella")
    return CsvOperativo(path, archived.resolve(), digest, encoding, rows, names, excluded)


def movimiento(row: list[str], line: int, empresa_id: int, archivo: str, now: datetime) -> dict:
    try:
        if len(row) != len(HEADER):
            raise ValueError("Cantidad de columnas incorrecta")
        if not row[6].strip().isdigit():
            raise ValueError("Número de cuenta inválido")
        day = datetime.strptime(row[0].strip(), "%d/%m/%Y").date()
        values = dict(
            source_id=None, empresa_id=empresa_id, fecha=day,
            periodo_anio=day.year, periodo_mes=day.month,
            tipo_asiento=texto(row[1]), nro_asiento=texto(row[2]), nro_renglon=texto(row[3]),
            cuenta_codigo=int(row[6]), descripcion=texto(row[5]) or texto(row[16]),
            tipo_subcuenta=texto(row[9]), nro_subcuenta=texto(row[10]), centro_costo=texto(row[21]),
            debe=importe(row[19]), haber=importe(row[20]), cargado_en=now,
            archivo_origen=archivo, es_obra=False, created_at=now, updated_at=now,
            version=1, deleted_at=None,
        )
        for field, length in (("tipo_asiento", 255), ("nro_asiento", 255), ("nro_renglon", 255),
                              ("tipo_subcuenta", 50), ("nro_subcuenta", 50), ("centro_costo", 20),
                              ("archivo_origen", 255)):
            if values[field] is not None and len(values[field]) > length:
                raise ValueError(f"{field} excede {length} caracteres")
        return values
    except ValueError as exc:
        raise ValueError(f"{archivo}, línea {line}: {exc}") from exc

import asyncio
import json
from io import BytesIO

import pytest
from fastapi import UploadFile
from sqlmodel import select

from app.models.erp.cash_pendientes_input import ErpCashPendientesInput
from app.models.erp.empresa import ErpEmpresa
from app.services.erp_cash_pendientes_import_service import (
    import_cash_pendientes_csv,
    parse_cash_pendientes_csv,
)


HEADER = (
    "TIPCOMP;NOMBRE;SUCURSAL;NROCOMP;TIPSUB;NROSUB;SUBS_DESCRIP;"
    "FECVENC;FECPRE;SALDO;IMP EXT.;NROCTA;DESCRIP;\n"
)
NEW_HEADER = HEADER.replace("NROCTA;DESCRIP", "NROCTA;CCOSTO;DESCRIP")


@pytest.mark.parametrize("trailing_columns", [0, 1, 2])
@pytest.mark.parametrize("with_cost_center", [False, True])
def test_parse_accepts_trailing_empty_columns(trailing_columns, with_cost_center):
    header = (NEW_HEADER if with_cost_center else HEADER).rstrip(";\n")
    prefix = "90;PrTer;0;20070419;4;479;Persona;19/04/2007;19/04/2007;11263;0;1362;"
    if with_cost_center:
        prefix += "9;"
    suffix = ";" * trailing_columns + "\n"
    content = (header + suffix + prefix + "Texto; adicional" + suffix).encode("cp1252")

    row = parse_cash_pendientes_csv(content)[0]

    assert row["is_valid"] is True
    assert row["descrip_raw"] == "Texto; adicional"
    assert row["ccosto_raw"] == ("9" if with_cost_center else None)
    assert row["nrocta_raw"] == "1362"


@pytest.mark.parametrize("cost_center", ["9", "", "001"])
@pytest.mark.parametrize("encoding", ["cp1252", "utf-8-sig"])
def test_new_format_preserves_optional_cost_center_and_description(cost_center, encoding):
    content = (NEW_HEADER +
        f"90;PrTer;0;20070419;4;479;Peñón;19/04/2007;19/04/2007;-13,55;0;1362;{cost_center};Texto; adicional;\n").encode(encoding)
    row = parse_cash_pendientes_csv(content)[0]
    assert row["is_valid"] is True
    assert row["ccosto_raw"] == (cost_center or None)
    assert row["descrip_raw"] == "Texto; adicional"
    assert row["saldo_raw"] == "-13,55"
    assert row["nrocta_raw"] == "1362"
    assert json.loads(row["raw_row"])["CCOSTO"] == cost_center


def test_new_format_validation_and_import_preserve_cost_center(db_session):
    from app.routers.erp_cash_pendientes_input_router import validate_erp_cash_pendientes_input

    empresa = _empresa(db_session)
    content = (NEW_HEADER +
        "90;PrTer;0;20070419;4;479;Persona;19/04/2007;19/04/2007;11263;0;1362;9;Descripción;\n").encode("cp1252")
    validation = asyncio.run(validate_erp_cash_pendientes_input(
        erp_empresa_id=empresa.id, file=UploadFile(filename="nuevo.csv", file=BytesIO(content)),
        session=db_session, current_user=None,
    ))
    assert validation["rows_valid"] == 1
    result = import_cash_pendientes_csv(db_session, content=content,
        file_name="nuevo.csv", erp_empresa_id=empresa.id)
    assert result["rows_imported"] == 1
    row = db_session.exec(select(ErpCashPendientesInput)).one()
    assert row.ccosto_raw == "9"
    assert row.descrip_raw == "Descripción"


def test_new_format_rejects_unknown_headers():
    with pytest.raises(ValueError, match="cabecera"):
        parse_cash_pendientes_csv(NEW_HEADER.replace("CCOSTO", "OTRA").encode())


def test_new_format_missing_columns_and_empty_description_are_invalid():
    content = (NEW_HEADER +
        "90;PrTer;0;20070419;4;479;Persona;19/04/2007;19/04/2007;11263;0;1362;9;;\n" +
        "90;PrTer;0;20070419;4;479;Persona;19/04/2007;19/04/2007;11263;0;1362\n").encode()
    rows = parse_cash_pendientes_csv(content)
    assert not rows[0]["is_valid"]
    assert "DESCRIP" in rows[0]["validation_errors"]
    assert not rows[1]["is_valid"]
    assert "12 columnas" in rows[1]["validation_errors"]


def _csv(*rows: str) -> bytes:
    return (HEADER + "\n".join(rows) + "\n").encode("cp1252")


def _empresa(db_session) -> ErpEmpresa:
    empresa = ErpEmpresa(empresa_id=1, empresa_nombre="BATIA", grupo="wcl")
    db_session.add(empresa)
    db_session.commit()
    db_session.refresh(empresa)
    return empresa


def test_parse_supports_cp1252_and_unescaped_semicolon_in_description():
    content = _csv(
        "4;OpAlq;3;2599;1;1238;PEÑÓN;30/09/2013;25/03/2019;-59310;0;1392;Texto; adicional;"
    )

    rows = parse_cash_pendientes_csv(content)

    assert len(rows) == 1
    assert rows[0]["subs_descrip_raw"] == "PEÑÓN"
    assert rows[0]["descrip_raw"] == "Texto; adicional"
    assert rows[0]["row_number"] == 2
    assert rows[0]["is_valid"] is True


def test_import_replaces_only_rows_for_selected_empresa(db_session):
    empresa = _empresa(db_session)
    first = _csv(
        "4;OpAlq;3;2599;1;1238;Persona;30/09/2013;25/03/2019;-59310;0;1392;Primero;"
    )
    second = _csv(
        "9;DGtaP;0;3781;1;4118;Otra;13/04/2023;13/04/2023;-50000;0;144;Segundo;"
    )

    first_result = import_cash_pendientes_csv(
        db_session,
        content=first,
        file_name="primero.csv",
        erp_empresa_id=empresa.id,
    )
    second_result = import_cash_pendientes_csv(
        db_session,
        content=second,
        file_name="segundo.csv",
        erp_empresa_id=empresa.id,
    )

    records = db_session.exec(select(ErpCashPendientesInput)).all()
    assert first_result["rows_imported"] == 1
    assert second_result["rows_deleted"] == 1
    assert len(records) == 1
    assert records[0].erp_empresa_id == empresa.id
    assert records[0].file_name == "segundo.csv"
    assert records[0].descrip_raw == "Segundo"


def test_import_is_idempotent_for_same_file(db_session):
    empresa = _empresa(db_session)
    content = _csv(
        "4;OpAlq;3;2599;1;1238;Persona;30/09/2013;25/03/2019;-59310;0;1392;Registro;"
    )

    import_cash_pendientes_csv(
        db_session,
        content=content,
        file_name="pendientes.csv",
        erp_empresa_id=empresa.id,
    )
    duplicate = import_cash_pendientes_csv(
        db_session,
        content=content,
        file_name="pendientes.csv",
        erp_empresa_id=empresa.id,
    )

    assert duplicate["duplicate"] is True
    assert duplicate["rows_imported"] == 0
    assert len(db_session.exec(select(ErpCashPendientesInput)).all()) == 1

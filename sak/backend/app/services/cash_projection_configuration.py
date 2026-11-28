"""Validación y bloqueo de la configuración compartida de proyecciones."""
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlmodel import Session, select

from app.models.erp.cash_cuenta import ErpCashCuenta, ErpCashCuentaReferencia
from app.models.metodo_proyeccion import FuncionProyeccion, MetodoProyeccion

CALCULATION_TYPES = {"HISTORICO", "RELACIONAL", "PENDIENTE"}


def relational_reference_ids(values: dict, account: ErpCashCuenta) -> list[int]:
    if "cuentas_cash_referencia_ids" in values:
        references = values["cuentas_cash_referencia_ids"]
        if not isinstance(references, list) or any(type(key) is not int or key <= 0 for key in references):
            raise ValueError("Las cuentas Cash de referencia deben ser una lista de IDs positivos")
        if len(set(references)) != len(references):
            raise ValueError("Las cuentas Cash de referencia no pueden repetirse")
        return sorted(references)
    if "cuenta_cash_referencia_id" in values:
        reference = values["cuenta_cash_referencia_id"]
        if reference is not None and (type(reference) is not int or reference <= 0):
            raise ValueError("La cuenta Cash de referencia debe ser un ID positivo")
        return [reference] if reference is not None else []
    return account.cuentas_cash_referencia_ids


def set_relational_configuration(account: ErpCashCuenta, values: dict) -> None:
    references = relational_reference_ids(values, account)
    if "cuentas_cash_referencia_ids" in values:
        current = {link.cuenta_cash_referencia_id: link for link in account.referencias}
        account.referencias = [current.get(key) or ErpCashCuentaReferencia(cuenta_cash_referencia_id=key)
            for key in references]
        account.cuenta_cash_referencia_id = references[0] if len(references) == 1 else None
    elif "cuenta_cash_referencia_id" in values:
        account.referencias = []
        account.cuenta_cash_referencia_id = values["cuenta_cash_referencia_id"]
    if "porcentaje" in values:
        account.porcentaje = values["porcentaje"]


def clear_relational_configuration(account: ErpCashCuenta) -> None:
    account.referencias = []
    account.cuenta_cash_referencia_id = None
    account.porcentaje = None


def lock_projection_configuration(session: Session) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(673482901)"))


def validate_method_rules(kind: str, rules: list) -> None:
    if kind not in CALCULATION_TYPES:
        raise ValueError("Tipo de cálculo inválido")
    if kind != "HISTORICO":
        if rules:
            raise ValueError("Solo los métodos históricos admiten reglas de cálculo")
        return
    if not rules:
        raise ValueError("Un método histórico requiere al menos una regla de cálculo")
    seen = set()
    for rule in rules:
        values = rule if isinstance(rule, dict) else rule.model_dump()
        month = int(values["mes_destino"])
        if month not in range(1, 13) or month in seen:
            raise ValueError("Los meses destino deben estar entre 1 y 12 y no repetirse")
        seen.add(month)
        if not int(values["mes_base_desde"]) <= int(values["mes_base_hasta"]) < 0:
            raise ValueError("Las bases deben ser meses anteriores y formar un rango ordenado")
        try:
            FuncionProyeccion(values.get("funcion"))
            if not Decimal(str(values.get("factor"))).is_finite():
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise ValueError("La regla requiere una función válida y un factor finito") from None
        if values.get("funcion") == FuncionProyeccion.AJUSTE_PONDERADO and not Decimal("0") <= Decimal(str(values["factor"])) <= Decimal("1"):
            raise ValueError("El factor de Ajuste ponderado debe estar entre 0 y 1")


def validate_cash_dependencies(session: Session, *, method_overrides: dict[int, int] | None = None,
    relational_overrides: dict[int, dict] | None = None) -> None:
    accounts = {a.id: a for a in session.exec(select(ErpCashCuenta).where(ErpCashCuenta.deleted_at.is_(None))).all()}
    methods = {m.id: m for m in session.exec(select(MetodoProyeccion).where(MetodoProyeccion.deleted_at.is_(None))).all()}
    edges = {}
    for account_id, account in accounts.items():
        method_id = (method_overrides or {}).get(account_id, account.id_metodo_proyeccion)
        method = methods.get(method_id)
        if method_id and method is None:
            raise ValueError(f"El método de {account.descripcion} no existe")
        if method and method.tipo_calculo == "RELACIONAL":
            relational = (relational_overrides or {}).get(account_id, {})
            references = relational_reference_ids(relational, account)
            percentage = relational.get("porcentaje", account.porcentaje)
            if not references or any(reference not in accounts for reference in references):
                raise ValueError(f"{account.descripcion}: la cuenta Cash de referencia es obligatoria y debe existir")
            if percentage is None or not Decimal(str(percentage)).is_finite():
                raise ValueError(f"{account.descripcion}: el porcentaje es obligatorio y debe ser finito")
            edges[account_id] = references

    done, path = set(), []

    def visit(account_id):
        if account_id in path:
            cycle = path[path.index(account_id):] + [account_id]
            names = " → ".join(accounts[key].descripcion for key in cycle)
            raise ValueError(f"Dependencia circular: {names}")
        if account_id in done:
            return
        path.append(account_id)
        for reference in edges.get(account_id, []):
            visit(reference)
        path.pop()
        done.add(account_id)

    for account_id in accounts:
        visit(account_id)

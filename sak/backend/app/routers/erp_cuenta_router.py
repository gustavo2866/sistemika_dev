from app.core.generic_crud import GenericCRUD
from app.core.router import create_generic_router
from app.models.erp.cuenta import ErpCuenta
from app.services.erp_cuenta_classification_service import prepare_account_save
from sqlalchemy import and_, func

class ErpCuentaCRUD(GenericCRUD):
    def create(self, session, data, auto_commit=True):
        values = prepare_account_save(session, self._clean_create(data))
        return super().create(session, values, auto_commit=auto_commit)

    def update(self, session, obj_id, data, check_version=True, auto_commit=True):
        account = self.get(session, obj_id)
        if account is None:
            return None
        values = prepare_account_save(session, self._extract_update(data), account)
        if 'version' in data:
            values['version'] = data['version']
        return super().update(session, obj_id, values,
            check_version=check_version, auto_commit=auto_commit)

    def _apply_filters(self, stmt, filters):
        filters = dict(filters)
        new_account = filters.pop("cuenta_nueva", None)
        if new_account is not None and new_account != "":
            value = str(new_account).strip().lower()
            if value not in ("true", "false", "1", "0"):
                raise ValueError("cuenta_nueva: seleccionar Sí o No")
            condition = and_(func.coalesce(ErpCuenta.origen_alta, "") == "CSV",
                             func.coalesce(ErpCuenta.estado_clasificacion, "") == "PENDIENTE")
            stmt = stmt.where(condition if value in ("true", "1") else ~condition)
        if filters.get("estado_clasificacion") == "PENDIENTE":
            filters["estado_clasificacion"] = ["PENDIENTE", "PENDIENTE_REACTIVADA"]
        return super()._apply_filters(stmt, filters)


erp_cuenta_crud = ErpCuentaCRUD(ErpCuenta)
erp_cuenta_router = create_generic_router(
    model=ErpCuenta,
    crud=erp_cuenta_crud,
    prefix="/erp/cuentas",
    tags=["erp-cuentas"],
)

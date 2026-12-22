"""Verifica los servicios modificados contra produccion, con conexion de solo lectura."""
import json
import os
import sys
from datetime import UTC,date,datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dotenv import dotenv_values

config=dotenv_values(ROOT/'.env.production.local')
os.environ['DATABASE_URL']=config['DATABASE_URL']
os.environ['SQLALCHEMY_ECHO']='0'
from sqlmodel import Session,create_engine
from app.routers.erp_presupuesto_router import get_erp_presupuesto_panel
from app.services.erp_libro_mayor_contable_service import get_resultados_panel
from app.services.erp_libro_mayor_panel_service import get_libro_mayor_reales_panel

def main():
    url=config['DATABASE_URL'].replace('postgresql://','postgresql+psycopg://')
    engine=create_engine(url,connect_args={'connect_timeout':15,'options':'-c default_transaction_read_only=on'},echo=False)
    with Session(engine) as session:
        budget=get_erp_presupuesto_panel(fecha_desde=date(2024,1,1),fecha_hasta=date(2026,12,31),
            estado='all',proyecto_id=None,incluir_honorarios=True,incluir_trabajos_terceros=True,session=session)
        historical=get_libro_mayor_reales_panel(session,anio_desde=2024,anio_hasta=2026,
            estado='all',incluir_meses=True)
        balance=get_resultados_panel(session,period='2026-11',company_ids=[1,2,5],por_proyecto=True)
        budget_results={}
        for project in budget['rows']:
            for month,values in project['months'].items():
                income=sum(r['months'][month]['real_ingresos'] for r in project['rubros']
                    if r['rubro_nombre'].strip().lower()=='ingresos')
                budget_results[project['proyecto_id'],month]=income-values['real_egresos']
        historical_results={(p['proyecto_id'],month):v['historico'] for p in historical['rows'] for month,v in p['months'].items()}
        differences=[]
        for key in sorted(budget_results.keys()|historical_results.keys()):
            actual=budget_results.get(key,0)
            expected=historical_results.get(key,0)
            if abs(actual-expected)>.005:
                differences.append({'proyecto':key[0],'mes':key[1],'presupuesto':actual,'mayor':expected,'diferencia':actual-expected})
        project=next(p for p in balance['total']['children'][0]['children'] if p.get('centro_costo')=='1212')
        divisadero_budget=budget_results[9,'2026-11']
        report={'fecha_utc':datetime.now(UTC).isoformat(),'solo_lectura':True,
            'combinaciones_proyecto_mes':len(budget_results.keys()|historical_results.keys()),
            'diferencias_presupuesto_vs_mayor':differences,
            'divisadero_balance':project['saldo_neto'],'divisadero_presupuesto':divisadero_budget,
            'divisadero_rubros':[{k:r[k] for k in ('label','saldo_neto')} for r in project['children']]}
        path=ROOT/'tmp'/'verificacion_presupuesto_resultado_servicios_produccion.json'
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'informe':str(path),**report},default=str),flush=True)
        if differences or abs(project['saldo_neto']-divisadero_budget)>.005:
            raise RuntimeError('Los paneles no concilian')
    engine.dispose()

if __name__=='__main__':
    main()

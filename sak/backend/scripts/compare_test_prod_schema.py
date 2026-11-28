"""Compara estructuras PostgreSQL de test y producción sin modificar las bases."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
USER_SCHEMA = "n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"
QUERIES = {
    "schemas": f"SELECT n.nspname AS key FROM pg_namespace n WHERE {USER_SCHEMA} ORDER BY 1",
    "tables": f"""SELECT n.nspname||'.'||c.relname AS key, c.relkind, c.relpersistence,
        c.relrowsecurity, c.relforcerowsecurity, c.relreplident, c.reloptions,
        pg_get_partkeydef(c.oid) AS partition_key,
        pg_get_expr(c.relpartbound,c.oid,true) AS partition_bound,
        ARRAY(SELECT pn.nspname||'.'||pc.relname FROM pg_inherits h JOIN pg_class pc ON pc.oid=h.inhparent
            JOIN pg_namespace pn ON pn.oid=pc.relnamespace WHERE h.inhrelid=c.oid ORDER BY h.inhseqno) AS inherits
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE {USER_SCHEMA} AND c.relkind IN ('r','p','f') ORDER BY 1""",
    "columns": f"""SELECT n.nspname||'.'||c.relname||'.'||a.attname AS key, a.attnum AS position,
        format_type(a.atttypid,a.atttypmod) AS type, a.attnotnull AS not_null,
        pg_get_expr(d.adbin,d.adrelid,true) AS default_value, a.attidentity AS identity,
        a.attgenerated AS generated, cn.nspname||'.'||co.collname AS collation
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        LEFT JOIN pg_collation co ON co.oid=a.attcollation
        LEFT JOIN pg_namespace cn ON cn.oid=co.collnamespace
        WHERE {USER_SCHEMA} AND c.relkind IN ('r','p','v','m','f','c') AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1""",
    "constraints": f"""SELECT n.nspname||'.'||COALESCE(c.relname,t.typname)||'.'||con.conname AS key,
        con.contype, pg_get_constraintdef(con.oid,true) AS definition,
        con.condeferrable, con.condeferred, con.convalidated
        FROM pg_constraint con JOIN pg_namespace n ON n.oid=con.connamespace
        LEFT JOIN pg_class c ON c.oid=con.conrelid LEFT JOIN pg_type t ON t.oid=con.contypid
        WHERE {USER_SCHEMA} ORDER BY 1""",
    "indexes": f"""SELECT n.nspname||'.'||ci.relname AS key, pg_get_indexdef(i.indexrelid) AS definition,
        i.indisvalid, i.indisready, i.indisclustered, i.indisreplident
        FROM pg_index i JOIN pg_class ci ON ci.oid=i.indexrelid JOIN pg_namespace n ON n.oid=ci.relnamespace
        WHERE {USER_SCHEMA} ORDER BY 1""",
    "sequences": f"""SELECT n.nspname||'.'||c.relname AS key, format_type(s.seqtypid,NULL) AS type,
        s.seqstart,s.seqincrement,s.seqmax,s.seqmin,s.seqcache,s.seqcycle,
        ARRAY(SELECT rn.nspname||'.'||rc.relname||'.'||a.attname FROM pg_depend d
            JOIN pg_class rc ON rc.oid=d.refobjid JOIN pg_namespace rn ON rn.oid=rc.relnamespace
            JOIN pg_attribute a ON a.attrelid=rc.oid AND a.attnum=d.refobjsubid
            WHERE d.classid='pg_class'::regclass AND d.objid=c.oid AND d.deptype IN ('a','i') ORDER BY 1) AS owned_by
        FROM pg_sequence s JOIN pg_class c ON c.oid=s.seqrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE {USER_SCHEMA} ORDER BY 1""",
    "views": f"""SELECT n.nspname||'.'||c.relname AS key,c.relkind,c.reloptions,pg_get_viewdef(c.oid,true) AS definition
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE {USER_SCHEMA} AND c.relkind IN ('v','m') ORDER BY 1""",
    "functions": f"""SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')' AS key,
        p.prokind, pg_get_functiondef(p.oid) AS definition
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE {USER_SCHEMA} AND p.prokind <> 'a' ORDER BY 1""",
    "triggers": f"""SELECT n.nspname||'.'||c.relname||'.'||t.tgname AS key,t.tgenabled,
        pg_get_triggerdef(t.oid,true) AS definition FROM pg_trigger t
        JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE {USER_SCHEMA} AND NOT t.tgisinternal ORDER BY 1""",
    "policies": f"""SELECT n.nspname||'.'||c.relname||'.'||p.polname AS key,p.polcmd,p.polpermissive,
        ARRAY(SELECT CASE WHEN role_id=0 THEN 'public' ELSE pg_get_userbyid(role_id)::text END
            FROM unnest(p.polroles) role_id ORDER BY 1) AS roles,
        pg_get_expr(p.polqual,p.polrelid,true) AS using_expression,
        pg_get_expr(p.polwithcheck,p.polrelid,true) AS check_expression
        FROM pg_policy p JOIN pg_class c ON c.oid=p.polrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE {USER_SCHEMA} ORDER BY 1""",
    "types": f"""SELECT n.nspname||'.'||t.typname AS key,t.typtype,
        CASE WHEN t.typbasetype<>0 THEN format_type(t.typbasetype,t.typtypmod) END AS base_type,
        t.typnotnull,t.typdefault,
        ARRAY(SELECT e.enumlabel FROM pg_enum e WHERE e.enumtypid=t.oid ORDER BY e.enumsortorder) AS enum_values
        FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace LEFT JOIN pg_class c ON c.oid=t.typrelid
        WHERE {USER_SCHEMA} AND (t.typtype IN ('d','e','r','m') OR (t.typtype='c' AND c.relkind='c')) ORDER BY 1""",
    "extensions": """SELECT e.extname AS key,n.nspname AS schema,e.extversion
        FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace ORDER BY 1""",
    "foreign_tables": f"""SELECT n.nspname||'.'||c.relname AS key,s.srvname,f.ftoptions
        FROM pg_foreign_table f JOIN pg_class c ON c.oid=f.ftrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_foreign_server s ON s.oid=f.ftserver
        WHERE {USER_SCHEMA} ORDER BY 1""",
}


def snapshot(filename):
    url = dotenv_values(ROOT / filename)["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, connect_timeout=15, row_factory=dict_row) as connection:
        connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        connection.read_only = True
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout='30s'")
            cursor.execute("SET LOCAL search_path=public,pg_catalog")
            cursor.execute("SELECT version_num FROM public.alembic_version ORDER BY version_num")
            result = {"revision": [r["version_num"] for r in cursor.fetchall()]}
            cursor.execute("SELECT current_setting('server_version') AS version,pg_encoding_to_char(encoding) AS encoding,datcollate,datctype FROM pg_database WHERE datname=current_database()")
            result["database"] = cursor.fetchone()
            for category, query in QUERIES.items():
                cursor.execute(query)
                result[category] = {row["key"]: {key: value for key, value in row.items() if key != "key"} for row in cursor.fetchall()}
    return result


def main():
    with ThreadPoolExecutor(max_workers=2) as pool:
        test_future = pool.submit(snapshot, ".env")
        production_future = pool.submit(snapshot, ".env.production.local")
        test, production = test_future.result(), production_future.result()
    differences = {}
    counts = {}
    for category in QUERIES:
        a, b = test[category], production[category]
        counts[category] = {"test": len(a), "production": len(b)}
        only_test, only_production = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
        changed = {key: {"test": a[key], "production": b[key]} for key in sorted(a.keys() & b.keys()) if a[key] != b[key]}
        if only_test or only_production or changed:
            differences[category] = {"only_test": {key: a[key] for key in only_test},
                "only_production": {key: b[key] for key in only_production}, "changed": changed}
    report = {"checked_at_utc": datetime.now(UTC).isoformat(), "test_revision": test["revision"],
        "production_revision": production["revision"], "test_database": test["database"],
        "production_database": production["database"], "object_counts": counts, "differences": differences}
    path = ROOT / "tmp" / ("schema_test_prod_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"test_revision": test["revision"], "production_revision": production["revision"],
        "test_database": test["database"], "production_database": production["database"], "object_counts": counts,
        "differences": {category: {kind: list(values) for kind, values in diff.items()} for category, diff in differences.items()},
        "report": str(path)}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

"""Verify the seven shared columns exist on every business table in PG16."""
import json
import os
import sys

import psycopg

TABLES = ['sd_item', 'ai_extract', 'tag_link', 'review_l1']
SHARED = ['id', 'org_id', 'site_id', 'created_at', 'created_by', 'updated_at', 'deleted_at']

dsn = os.environ['PG16_DSN']
conn = psycopg.connect(dsn)
ok = True
try:
    with conn.cursor() as cur:
        cur.execute('select version()')
        print('server:', cur.fetchone()[0].split()[1])
        cur.execute("select extname, extversion from pg_extension where extname='vector'")
        row = cur.fetchone()
        print('pgvector:', f'{row[0]} {row[1]}' if row else 'ABSENT')
        if row is None:
            ok = False
        cur.execute(
            "select data_type, udt_name from information_schema.columns "
            "where table_name='sd_item' and column_name='embedding'"
        )
        print('sd_item.embedding:', cur.fetchone())
        for table in TABLES:
            cur.execute(
                'select column_name from information_schema.columns '
                'where table_schema=%s and table_name=%s order by ordinal_position',
                ('public', table),
            )
            cols = [r[0] for r in cur.fetchall()]
            missing = [c for c in SHARED if c not in cols]
            status = 'OK' if not missing else 'MISSING ' + ','.join(missing)
            ok = ok and not missing
            print(f'{table}: {len(cols)} columns -> {status}')
        cur.execute("select table_name from information_schema.tables where table_schema='public' order by 1")
        print('tables:', [r[0] for r in cur.fetchall()])
finally:
    conn.close()
print('RESULT:', 'OK' if ok else 'FAIL')
sys.exit(0 if ok else 1)
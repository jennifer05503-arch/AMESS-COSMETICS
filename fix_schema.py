import os
import sys
import psycopg2

url = os.environ.get("DATABASE_URL")
if not url:
    sys.exit("DATABASE_URL is not set. Run: DATABASE_URL='postgres://...' python fix_schema.py")

# Render uses postgres:// ; psycopg2 accepts both, but be explicit
conn = psycopg2.connect(url)
conn.autocommit = True
cur = conn.cursor()

def columns(table):
    cur.execute("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = %s
        ORDER BY ordinal_position
    """, (table,))
    return cur.fetchall()

print("purchases:", columns("purchases"))
print("claims:   ", columns("claims"))

adds = [
    "ALTER TABLE purchases ADD COLUMN IF NOT EXISTS product_name TEXT",
    "ALTER TABLE purchases ADD COLUMN IF NOT EXISTS brand TEXT",
    "ALTER TABLE claims ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT now()",
]

for sql in adds:
    cur.execute(sql)
    print("OK:", sql)

cur.close()
conn.close()
print("Done.")
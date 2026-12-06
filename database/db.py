import os
import re
import sqlite3
import time
import threading
import datetime
from contextlib import contextmanager

# ---------- Optional Postgres imports (Render only) ----------
try:
    import psycopg2
    from psycopg2 import pool
except ImportError:
    psycopg2 = None
    pool = None

# ---------- Ensure folders exist ----------
DB_DIR = "database"
RECEIPTS_DIR = "receipts"
REPORTS_DIR = "reports"

os.makedirs(DB_DIR, exist_ok=True)
os.makedirs(RECEIPTS_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)

# ---------- DATABASE PATHS (for SQLite) ----------
DB_PATH = os.path.join(DB_DIR, "retail.db")
AUTH_DB_PATH = os.path.join(DB_DIR, "auth.db")

# ---------- Check if we are on Render (PostgreSQL) ----------
DATABASE_URL = os.getenv("DATABASE_URL")
USE_POSTGRES = DATABASE_URL is not None and psycopg2 is not None

# ==================================================================
# Connection pool — RESILIENCE FIX
# ==================================================================
connection_pool = None
MAX_RETRIES = 3
RETRY_DELAY = 1                          # seconds, only used for direct connects
_pool_initialized = False                # suppress repeated "pool created" spam
_schema_verified = False                 # only check CREATE TABLE once per process
_pool_lock = threading.Lock()            # serialise pool rebuilds
_schema_lock = threading.Lock()          # serialise schema creation


# ==================================================================
# SQLite placeholder & syntax shim (unchanged)
# ==================================================================
def _sqlite_timestamp_converter(raw):
    s = raw.decode('utf-8') if isinstance(raw, (bytes, bytearray)) else str(raw)
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s)
    except ValueError:
        try:
            return datetime.datetime.strptime(s[:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return s


sqlite3.register_converter("TIMESTAMP", _sqlite_timestamp_converter)
sqlite3.register_converter("DATETIME",  _sqlite_timestamp_converter)
sqlite3.register_converter("DATE",      _sqlite_timestamp_converter)


_PARAM_RE = re.compile(r'%s')
_NAMED_RE = re.compile(r'(?<![:%\w]):([a-zA-Z_][a-zA-Z0-9_]*)')
_CAST_RE  = re.compile(
    r'::[a-zA-Z_][a-zA-Z0-9_]*'
    r'(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?'
    r'(?:\s*\[\s*\])?'
)


def _rewrite(sql, params):
    if not isinstance(sql, str):
        return sql, params
    sql = _CAST_RE.sub('', sql)
    if isinstance(params, dict):
        order = []
        def repl(m):
            order.append(m.group(1))
            return '?'
        sql = _NAMED_RE.sub(repl, sql)
        try:
            new_params = [params[n] for n in order]
        except KeyError:
            return sql, params
        return sql, new_params
    sql = _PARAM_RE.sub('?', sql)
    return sql, params


class _ArrayAgg:
    def __init__(self):
        self.items = []
    def step(self, value):
        if value is not None:
            self.items.append(value)
    def finalize(self):
        return ','.join(str(x) for x in self.items)


class _JsonAgg:
    def __init__(self):
        self.items = []
    def step(self, value):
        if value is not None:
            self.items.append(value)
    def finalize(self):
        import json
        return json.dumps(self.items)


def _register_sqlite_functions(conn):
    try:
        conn.create_aggregate('array_agg',  1, _ArrayAgg)
        conn.create_aggregate('json_agg',   1, _JsonAgg)
        conn.create_aggregate('string_agg', 1, _ArrayAgg)
    except Exception as e:
        print(f"⚠️ Could not register SQLite function shims: {e}")


class _SQLiteShimCursor:
    def __init__(self, cursor):
        self._cursor = cursor
    def execute(self, sql, params=None):
        sql, params = _rewrite(sql, params)
        if params is None:
            return self._cursor.execute(sql)
        return self._cursor.execute(sql, params)
    def executemany(self, sql, seq_of_params):
        if isinstance(sql, str):
            sql = _CAST_RE.sub('', sql)
            sql = _PARAM_RE.sub('?', sql)
        return self._cursor.executemany(sql, seq_of_params)
    def executescript(self, sql):
        return self._cursor.executescript(sql)
    def __getattr__(self, name):
        return getattr(self._cursor, name)
    def __iter__(self):
        return iter(self._cursor)


class _SQLiteShimConnection:
    def __init__(self, conn):
        self._conn = conn
    def cursor(self):
        return _SQLiteShimCursor(self._conn.cursor())
    def execute(self, sql, params=None):
        sql, params = _rewrite(sql, params)
        if params is None:
            return self._conn.execute(sql)
        return self._conn.execute(sql, params)
    def executemany(self, sql, seq_of_params):
        if isinstance(sql, str):
            sql = _CAST_RE.sub('', sql)
            sql = _PARAM_RE.sub('?', sql)
        return self._conn.executemany(sql, seq_of_params)
    def executescript(self, sql):
        return self._conn.executescript(sql)
    def commit(self):
        return self._conn.commit()
    def rollback(self):
        return self._conn.rollback()
    def close(self):
        return self._conn.close()
    def __getattr__(self, name):
        return getattr(self._conn, name)
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return self._conn.__exit__(exc_type, exc, tb)


if USE_POSTGRES:
    print("Using PostgreSQL (Supabase) with connection pooling")

    if "sslmode" not in DATABASE_URL:
        if "?" in DATABASE_URL:
            DATABASE_URL += "&sslmode=require"
        else:
            DATABASE_URL += "?sslmode=require"

    if "connect_timeout" not in DATABASE_URL:
        DATABASE_URL += "&connect_timeout=10"

    print("PostgreSQL URL configured (SSL required)")

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS products (
        id SERIAL PRIMARY KEY,
        name TEXT NOT NULL,
        brand TEXT,
        cost_price REAL,
        selling_price REAL,
        stock INTEGER,
        category TEXT,
        discount REAL DEFAULT 0,
        base_unit TEXT DEFAULT 'piece'
    );

    CREATE TABLE IF NOT EXISTS sales (
        id SERIAL PRIMARY KEY,
        subtotal REAL DEFAULT 0,
        discount REAL DEFAULT 0,
        total REAL,
        profit REAL,
        date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        payment_method VARCHAR(50) DEFAULT 'cash',
        cheque_number VARCHAR(100),
        user_id INTEGER REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS deleted_products (
        id SERIAL PRIMARY KEY,
        name TEXT,
        brand TEXT,
        cost_price REAL,
        selling_price REAL,
        stock INTEGER,
        category TEXT,
        discount REAL DEFAULT 0,
        action TEXT DEFAULT 'deleted',
        source TEXT DEFAULT 'product',
        deleted_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        batch_id INTEGER,
        batch_quantity INTEGER,
        batch_remaining INTEGER,
        product_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS purchases (
        id SERIAL PRIMARY KEY,
        product_name TEXT NOT NULL,
        brand TEXT,
        category TEXT,
        quantity INTEGER,
        cost_price REAL,
        discount REAL DEFAULT 0,
        total REAL,
        selling_price REAL,
        date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        remaining_stock INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS purchase_batches (
        id SERIAL PRIMARY KEY,
        product_id INTEGER,
        quantity INTEGER,
        remaining_quantity INTEGER,
        claimed_quantity INTEGER DEFAULT 0,
        cost_price REAL,
        discount REAL,
        selling_price REAL,
        date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        action TEXT DEFAULT 'created',
        source TEXT DEFAULT 'created',
        original_quantity INTEGER,
        original_date TIMESTAMP WITH TIME ZONE,
        original_cost_price REAL,
        original_selling_price REAL,
        original_discount REAL DEFAULT 0,
        is_faulty BOOLEAN DEFAULT FALSE
    );

    CREATE TABLE IF NOT EXISTS sales_items (
        id SERIAL PRIMARY KEY,
        sale_id INTEGER,
        product_id INTEGER,
        batch_id INTEGER,
        quantity INTEGER,
        cost_price REAL,
        selling_price REAL,
        profit REAL,
        unit_id INTEGER,
        unit_quantity REAL
    );

    CREATE TABLE IF NOT EXISTS product_units (
        id SERIAL PRIMARY KEY,
        product_id INTEGER,
        unit_name TEXT,
        conversion_factor REAL,
        selling_price REAL
    );

    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS user_logs (
        id SERIAL PRIMARY KEY,
        user_id INTEGER,
        username TEXT,
        action TEXT,
        ip_address TEXT,
        user_agent TEXT,
        timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS user_settings (
        id SERIAL PRIMARY KEY,
        user_id INTEGER UNIQUE,
        settings_json TEXT,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );

    CREATE INDEX IF NOT EXISTS idx_purchase_batches_product_id ON purchase_batches(product_id);
    CREATE INDEX IF NOT EXISTS idx_purchase_batches_remaining ON purchase_batches(remaining_quantity);
    CREATE INDEX IF NOT EXISTS idx_sales_items_sale_id ON sales_items(sale_id);
    CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(date);
    CREATE INDEX IF NOT EXISTS idx_products_stock ON products(stock);
    CREATE INDEX IF NOT EXISTS idx_products_name ON products(name);
    CREATE INDEX IF NOT EXISTS idx_sales_payment_method ON sales(payment_method);
    CREATE INDEX IF NOT EXISTS idx_sales_user_id ON sales(user_id);
    CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
    CREATE INDEX IF NOT EXISTS idx_user_logs_user_id ON user_logs(user_id);
    CREATE INDEX IF NOT EXISTS idx_user_logs_timestamp ON user_logs(timestamp);
    """

    POSTGRES_MIGRATIONS = [
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS category TEXT",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS discount REAL DEFAULT 0",
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS base_unit TEXT DEFAULT 'piece'",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS discount REAL DEFAULT 0",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS subtotal REAL DEFAULT 0",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS product_id INTEGER",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS reversed INTEGER DEFAULT 0",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS payment_method VARCHAR(50) DEFAULT 'cash'",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS cheque_number VARCHAR(100)",
        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)",
        "ALTER TABLE purchases ADD COLUMN IF NOT EXISTS selling_price REAL DEFAULT 0",
        "ALTER TABLE purchases ADD COLUMN IF NOT EXISTS remaining_stock INTEGER DEFAULT 0",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS selling_price REAL DEFAULT 0",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS action TEXT DEFAULT 'created'",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS claimed_quantity INTEGER DEFAULT 0",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'created'",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS original_quantity INTEGER",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS original_date TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS original_cost_price REAL",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS original_selling_price REAL",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS original_discount REAL DEFAULT 0",
        "ALTER TABLE purchase_batches ADD COLUMN IF NOT EXISTS is_faulty BOOLEAN DEFAULT FALSE",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS category TEXT",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS discount REAL DEFAULT 0",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS action TEXT DEFAULT 'deleted'",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'product'",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS batch_id INTEGER",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS batch_quantity INTEGER",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS batch_remaining INTEGER",
        "ALTER TABLE deleted_products ADD COLUMN IF NOT EXISTS product_id INTEGER",
        "ALTER TABLE sales_items ADD COLUMN IF NOT EXISTS unit_id INTEGER",
        "ALTER TABLE sales_items ADD COLUMN IF NOT EXISTS unit_quantity REAL",
        "CREATE TABLE IF NOT EXISTS product_units (id SERIAL PRIMARY KEY, product_id INTEGER, unit_name TEXT, conversion_factor REAL, selling_price REAL)",
        "CREATE TABLE IF NOT EXISTS user_logs (id SERIAL PRIMARY KEY, user_id INTEGER, username TEXT, action TEXT, ip_address TEXT, user_agent TEXT, timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP)",
        "CREATE TABLE IF NOT EXISTS user_settings (id SERIAL PRIMARY KEY, user_id INTEGER UNIQUE, settings_json TEXT, updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP)",
        "CREATE INDEX IF NOT EXISTS idx_purchase_batches_product_id ON purchase_batches(product_id)",
        "CREATE INDEX IF NOT EXISTS idx_sales_items_sale_id ON sales_items(sale_id)",
        "CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(date)",
        "CREATE INDEX IF NOT EXISTS idx_sales_payment_method ON sales(payment_method)",
        "CREATE INDEX IF NOT EXISTS idx_sales_user_id ON sales(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)",
        "CREATE INDEX IF NOT EXISTS idx_user_logs_user_id ON user_logs(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_user_logs_timestamp ON user_logs(timestamp)",
    ]

    # ------------------------------------------------------------------
    # SCHEMA MIGRATIONS — always replay, not just on first direct connect
    # ------------------------------------------------------------------
    def _run_schema_migrations(conn):
        """Idempotent: create base schema if missing, then ALWAYS replay every
        migration. Every migration uses IF NOT EXISTS, so re-running is a
        no-op for existing columns — but it *will* add columns that a previous
        deploy missed."""
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT EXISTS (SELECT FROM information_schema.tables "
                "WHERE table_name = 'products')"
            )
            tables_exist = cur.fetchone()[0]

            if not tables_exist:
                print("Creating database schema...")
                cur.execute(SCHEMA)
                conn.commit()
                print("✅ Base schema created")

            ok, warn = 0, 0
            for migration in POSTGRES_MIGRATIONS:
                try:
                    cur.execute(migration)
                    ok += 1
                except Exception as e:
                    warn += 1
                    print(f"Migration warning: {e}")
            conn.commit()
            print(f"✅ Schema + migrations applied ({ok} ok, {warn} warnings)")
        finally:
            try:
                cur.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # POOLED CONNECTION WRAPPER
    # ------------------------------------------------------------------
    # Every `conn.close()` call in the codebase — and there are hundreds —
    # used to kill the underlying socket without telling the pool. The pool
    # slot stayed "checked out" forever, and after 15 closes the pool was
    # dead (PoolError: connection pool exhausted) even though nothing was
    # actually in use.
    #
    # `_wrap_pooled_conn()` replaces `conn.close` with a method that:
    #   • rolls back any open transaction
    #   • puts the connection back into the pool (slot freed)
    #   • falls back to real close only if putconn itself fails
    #
    # Because psycopg2 connection objects allow arbitrary attribute
    # assignment, this works with zero changes in any route. Direct
    # connections (`get_direct_connection()`) are not wrapped — their
    # close() still actually closes them, which is correct.
    # ------------------------------------------------------------------
    def _wrap_pooled_conn(conn):
        # Fresh lease — reset the returned flag
        try:
            conn._pool_returned = False
        except Exception:
            pass

        if getattr(conn, '_pool_close_wrapped', False):
            return conn

        _orig_close = conn.close

        def _pooled_close():
            # Idempotent: a second close() is a no-op
            if getattr(conn, '_pool_returned', False):
                return
            try:
                conn._pool_returned = True
            except Exception:
                pass

            # Clean state before handing back to the pool
            try:
                conn.rollback()
            except Exception:
                pass

            try:
                if connection_pool is not None:
                    connection_pool.putconn(conn)
                    return
            except Exception:
                pass

            # Pool gone (shutdown / rebuild) — close for real
            try:
                _orig_close()
            except Exception:
                pass

        try:
            conn.close = _pooled_close
            conn._pool_close_wrapped = True
        except Exception:
            # If we can't patch it, fall back to old behavior (leaks a slot
            # rather than crashing) — shouldn't happen on real psycopg2 conns.
            pass

        return conn

    # ------------------------------------------------------------------
    # POOL_INIT — runs migrations once, no spam, aggressive keepalives
    # ------------------------------------------------------------------
    def init_pool():
        global connection_pool, _pool_initialized, _schema_verified
        with _pool_lock:
            if connection_pool is not None:
                try:
                    connection_pool.closeall()
                except Exception:
                    pass
                connection_pool = None

            try:
                # min=2 keeps idle connections low (Supabase free tier has
                # limited pooler slots). max=15 handles concurrent API +
                # page-load traffic without hitting the "Pool exhausted"
                # retry loop that was adding 0.5–1.5s under load.
                connection_pool = pool.ThreadedConnectionPool(
                    2,
                    15,
                    DATABASE_URL,
                    keepalives=1,
                    keepalives_idle=20,
                    keepalives_interval=10,
                    keepalives_count=3,
                    connect_timeout=10,
                    sslmode='require',
                    options='-c statement_timeout=30000 -c idle_in_transaction_session_timeout=60000',
                    application_name='amess-pos',
                )
                # Verify pool works
                test_conn = connection_pool.getconn()
                try:
                    cursor = test_conn.cursor()
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
                    cursor.close()
                finally:
                    connection_pool.putconn(test_conn)

                # ✅ Run migrations once on first pool init — the schema ALTERs
                # never executed before because they were only reached inside
                # get_direct_connection(), which only runs on pool failure.
                if not _schema_verified:
                    with _schema_lock:
                        if not _schema_verified:
                            mig_conn = connection_pool.getconn()
                            try:
                                _run_schema_migrations(mig_conn)
                                _schema_verified = True
                            except Exception as e:
                                print(f"⚠️ Migrations on pool init failed: {e}")
                            finally:
                                try:
                                    connection_pool.putconn(mig_conn)
                                except Exception:
                                    pass

                if not _pool_initialized:
                    print("PostgreSQL connection pool created successfully")
                    _pool_initialized = True
                return True
            except Exception as e:
                print(f"Failed to create connection pool: {e}")
                connection_pool = None
                return False

    # ------------------------------------------------------------------
    # GET_CONNECTION — fast pre-ping, pooled-close wrapper
    # ------------------------------------------------------------------
    def get_connection():
        global connection_pool

        if connection_pool is None:
            if not init_pool():
                print("Pool init failed, using direct connection")
                return get_direct_connection()

        for attempt in range(MAX_RETRIES):
            conn = None

            # Step 1: get a connection from the pool
            try:
                conn = connection_pool.getconn()
            except pool.PoolError as e:
                print(f"Pool exhausted (attempt {attempt+1}/{MAX_RETRIES}): {e}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                return get_direct_connection()
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
                print(f"Pool connect error (attempt {attempt+1}/{MAX_RETRIES}): {e}")
                if attempt == 0:
                    init_pool()
                if attempt < MAX_RETRIES - 1:
                    time.sleep(0.5)
                    continue
                return get_direct_connection()

            # Step 2: pre-ping — is this specific connection alive?
            try:
                if getattr(conn, 'closed', 0) != 0:
                    connection_pool.putconn(conn, close=True)
                    continue

                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                cursor.fetchone()
                cursor.close()

                # ✅ Wrap close() BEFORE returning to the caller so any
                # `conn.close()` in any route returns the slot to the pool.
                return _wrap_pooled_conn(conn)

            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                try:
                    connection_pool.putconn(conn, close=True)
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass
                continue

        print("Pool failed after retries, using direct connection")
        return get_direct_connection()

    # ------------------------------------------------------------------
    # GET_DIRECT_CONNECTION — NOT wrapped (real close = real close)
    # ------------------------------------------------------------------
    def get_direct_connection():
        global _schema_verified

        for attempt in range(MAX_RETRIES):
            try:
                conn = psycopg2.connect(
                    DATABASE_URL,
                    sslmode='require',
                    connect_timeout=10,
                    keepalives=1,
                    keepalives_idle=20,
                    keepalives_interval=10,
                    keepalives_count=3,
                    application_name='amess-pos-direct',
                )

                if not _schema_verified:
                    with _schema_lock:
                        if not _schema_verified:
                            try:
                                _run_schema_migrations(conn)
                                _schema_verified = True
                            except Exception as e:
                                print(f"⚠️ Migrations on direct init failed: {e}")

                return conn

            except Exception as e:
                print(f"Direct connection attempt {attempt+1} failed: {e}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                else:
                    raise

    # ------------------------------------------------------------------
    # RETURN_CONNECTION — safe to call alongside close() (idempotent)
    # ------------------------------------------------------------------
    def return_connection(conn):
        global connection_pool
        if conn is None:
            return

        # The wrapped close() already returned it — nothing to do
        if getattr(conn, '_pool_returned', False):
            return

        if getattr(conn, 'closed', 0) != 0:
            try:
                conn.close()
            except Exception:
                pass
            return

        try:
            conn.rollback()
        except Exception:
            pass

        if connection_pool is not None:
            try:
                connection_pool.putconn(conn)
                try:
                    conn._pool_returned = True
                except Exception:
                    pass
                return
            except Exception:
                pass

        try:
            conn.close()
        except Exception:
            pass

    def get_auth_connection():
        return get_connection()

    def return_auth_connection(conn):
        return_connection(conn)

else:
    # ==================================================================
    # SQLite (local development) — unchanged
    # ==================================================================
    print("Using SQLite (local)")

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        brand TEXT,
        cost_price REAL,
        selling_price REAL,
        stock INTEGER,
        category TEXT,
        discount REAL DEFAULT 0,
        base_unit TEXT DEFAULT 'piece'
    );

    CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subtotal REAL DEFAULT 0,
        discount REAL DEFAULT 0,
        total REAL,
        profit REAL,
        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        payment_method VARCHAR(50) DEFAULT 'cash',
        cheque_number VARCHAR(100),
        user_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS deleted_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        brand TEXT,
        cost_price REAL,
        selling_price REAL,
        stock INTEGER,
        category TEXT,
        discount REAL DEFAULT 0,
        action TEXT DEFAULT 'deleted',
        source TEXT DEFAULT 'product',
        deleted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        batch_id INTEGER,
        batch_quantity INTEGER,
        batch_remaining INTEGER,
        product_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_name TEXT NOT NULL,
        brand TEXT,
        category TEXT,
        quantity INTEGER,
        cost_price REAL,
        discount REAL DEFAULT 0,
        total REAL,
        selling_price REAL,
        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        remaining_stock INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS purchase_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        quantity INTEGER,
        remaining_quantity INTEGER,
        claimed_quantity INTEGER DEFAULT 0,
        cost_price REAL,
        discount REAL,
        selling_price REAL,
        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        action TEXT DEFAULT 'created',
        source TEXT DEFAULT 'created',
        original_quantity INTEGER,
        original_date TIMESTAMP,
        original_cost_price REAL,
        original_selling_price REAL,
        original_discount REAL DEFAULT 0,
        is_faulty BOOLEAN DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS sales_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER,
        product_id INTEGER,
        batch_id INTEGER,
        quantity INTEGER,
        cost_price REAL,
        selling_price REAL,
        profit REAL,
        unit_id INTEGER,
        unit_quantity REAL
    );

    CREATE TABLE IF NOT EXISTS product_units (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        unit_name TEXT,
        conversion_factor REAL,
        selling_price REAL,
        FOREIGN KEY (product_id) REFERENCES products(id)
    );

    CREATE INDEX IF NOT EXISTS idx_purchase_batches_product_id ON purchase_batches(product_id);
    CREATE INDEX IF NOT EXISTS idx_sales_items_sale_id ON sales_items(sale_id);
    CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(date);
    CREATE INDEX IF NOT EXISTS idx_sales_payment_method ON sales(payment_method);
    CREATE INDEX IF NOT EXISTS idx_sales_user_id ON sales(user_id);
    """

    AUTH_SCHEMA = """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS user_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        action TEXT,
        ip_address TEXT,
        user_agent TEXT,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS user_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        settings_json TEXT,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
    CREATE INDEX IF NOT EXISTS idx_user_logs_user_id ON user_logs(user_id);
    CREATE INDEX IF NOT EXISTS idx_user_logs_timestamp ON user_logs(timestamp);
    """

    def get_connection():
        conn = sqlite3.connect(
            DB_PATH,
            detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
        )
        conn.row_factory = sqlite3.Row
        _register_sqlite_functions(conn)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        cursor.executescript(SCHEMA)

        try: cursor.execute("ALTER TABLE products ADD COLUMN category TEXT")
        except Exception: pass
        try: cursor.execute("ALTER TABLE products ADD COLUMN discount REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE products ADD COLUMN base_unit TEXT DEFAULT 'piece'")
        except Exception: pass

        try: cursor.execute("ALTER TABLE sales ADD COLUMN discount REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN subtotal REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN product_id INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN reversed INTEGER DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN payment_method VARCHAR(50) DEFAULT 'cash'")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN cheque_number VARCHAR(100)")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales ADD COLUMN user_id INTEGER")
        except Exception: pass

        try: cursor.execute("ALTER TABLE purchases ADD COLUMN selling_price REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchases ADD COLUMN remaining_stock INTEGER DEFAULT 0")
        except Exception: pass

        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN selling_price REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN action TEXT DEFAULT 'created'")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN claimed_quantity INTEGER DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN source TEXT DEFAULT 'created'")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN original_quantity INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN original_date TIMESTAMP")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN original_cost_price REAL")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN original_selling_price REAL")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN original_discount REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE purchase_batches ADD COLUMN is_faulty BOOLEAN DEFAULT 0")
        except Exception: pass

        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN category TEXT")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN discount REAL DEFAULT 0")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN action TEXT DEFAULT 'deleted'")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN source TEXT DEFAULT 'product'")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN batch_id INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN batch_quantity INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN batch_remaining INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE deleted_products ADD COLUMN product_id INTEGER")
        except Exception: pass

        try: cursor.execute("ALTER TABLE sales_items ADD COLUMN unit_id INTEGER")
        except Exception: pass
        try: cursor.execute("ALTER TABLE sales_items ADD COLUMN unit_quantity REAL")
        except Exception: pass

        try:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_units (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER,
                    unit_name TEXT,
                    conversion_factor REAL,
                    selling_price REAL,
                    FOREIGN KEY (product_id) REFERENCES products(id)
                )
            """)
        except Exception: pass

        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_purchase_batches_product_id ON purchase_batches(product_id)")
        except Exception: pass
        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_items_sale_id ON sales_items(sale_id)")
        except Exception: pass
        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(date)")
        except Exception: pass
        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_stock ON products(stock)")
        except Exception: pass
        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_payment_method ON sales(payment_method)")
        except Exception: pass
        try: cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_user_id ON sales(user_id)")
        except Exception: pass

        conn.commit()
        _ensure_auth_db()
        return _SQLiteShimConnection(conn)

    def return_connection(conn):
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    def _ensure_auth_db():
        try:
            auth_conn = sqlite3.connect(AUTH_DB_PATH)
            auth_conn.executescript(AUTH_SCHEMA)
            auth_conn.commit()
            auth_conn.close()
        except Exception as e:
            print(f"⚠️ Could not initialize auth.db: {e}")

    def get_auth_connection():
        conn = sqlite3.connect(
            AUTH_DB_PATH,
            detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
        )
        conn.row_factory = sqlite3.Row
        _register_sqlite_functions(conn)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.executescript(AUTH_SCHEMA)
        conn.commit()
        return _SQLiteShimConnection(conn)

    def return_auth_connection(conn):
        if conn:
            try:
                conn.close()
            except Exception:
                pass


# ---------- Helper ----------
def get_param_style(cursor):
    if hasattr(cursor, 'connection'):
        if hasattr(cursor.connection, 'psycopg2_version'):
            return "%s"
    return "?"


# ---------- Context manager ----------
@contextmanager
def get_db_connection():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        return_connection(conn)


# ---------- Health check ----------
def check_database_health():
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return_connection(conn)
        return True
    except Exception as e:
        print(f"Database health check failed: {e}")
        return False


# ---------- Shutdown ----------
def close_all_connections():
    global connection_pool, _pool_initialized
    if connection_pool:
        try:
            connection_pool.closeall()
            print("All database connections closed")
        except Exception as e:
            print(f"Error closing connection pool: {e}")
        finally:
            connection_pool = None
            _pool_initialized = False
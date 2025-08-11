import sqlite3, os, hashlib, time
from pathlib import Path

BASE = Path(__file__).parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)
PLAIN_DB = DATA_DIR / "pos.db"
ENC_DB = DATA_DIR / "pos.db.enc"
KEY_FILE = Path(__file__).parent / "config" / "key.key"

def get_key():
    # Return existing key or generate a new one
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()
    else:
        # generate 32 bytes key (for Fernet) but we'll just use raw bytes stored
        import secrets
        k = secrets.token_bytes(32)
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_bytes(k)
        return k

def is_encrypted_present():
    return ENC_DB.exists() and not PLAIN_DB.exists()

def ensure_decrypted():
    # If encrypted DB exists and plain not present, decrypt it to PLAIN_DB
    if is_encrypted_present():
        try:
            from cryptography.fernet import Fernet, InvalidToken
            key = get_key()
            # Fernet key must be 32 url-safe base64-encoded bytes
            import base64
            fk = base64.urlsafe_b64encode(key[:32])
            f = Fernet(fk)
            data = ENC_DB.read_bytes()
            dec = f.decrypt(data)
            PLAIN_DB.write_bytes(dec)
            return True
        except Exception as e:
            print("DB decrypt failed:", e)
            return False
    return True

def encrypt_plain_db():
    # Encrypt plain DB to ENC_DB and remove plain DB file
    if PLAIN_DB.exists():
        try:
            from cryptography.fernet import Fernet
            import base64
            key = get_key()
            fk = base64.urlsafe_b64encode(key[:32])
            f = Fernet(fk)
            data = PLAIN_DB.read_bytes()
            enc = f.encrypt(data)
            ENC_DB.write_bytes(enc)
            try:
                PLAIN_DB.unlink()
            except Exception:
                pass
            return True
        except Exception as e:
            print("DB encrypt error:", e)
            return False
    return False

def get_conn():
    ensure_decrypted()
    conn = sqlite3.connect(str(PLAIN_DB), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    ensure_decrypted()
    conn = get_conn()
    c = conn.cursor()
    # users (password hashed with bcrypt)
    c.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password_hash TEXT,
        role TEXT,
        full_name TEXT,
        created_at TEXT
    )""")
    # audit log
    c.execute("""CREATE TABLE IF NOT EXISTS audit(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        who TEXT,
        action TEXT,
        ts TEXT
    )""")
    # settings
    c.execute("""CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)""")
    # products
    c.execute("""CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT,
        barcode TEXT UNIQUE,
        name TEXT,
        category TEXT,
        cost_usd REAL DEFAULT 0,
        price_usd REAL DEFAULT 0,
        price_syp REAL DEFAULT 0,
        stock_qty INTEGER DEFAULT 0,
        reorder_level INTEGER DEFAULT 0,
        attachment TEXT
    )""")
    # customers
    c.execute("""CREATE TABLE IF NOT EXISTS customers(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT,
        name TEXT,
        phone TEXT,
        email TEXT,
        balance REAL DEFAULT 0
    )""")
    # sales and items
    c.execute("""CREATE TABLE IF NOT EXISTS sales(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id TEXT,
        date TEXT,
        customer_id INTEGER,
        subtotal_usd REAL,
        tax_usd REAL,
        discount_usd REAL,
        total_usd REAL,
        total_syp REAL,
        payment_method TEXT,
        created_by TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS sale_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER,
        product_id INTEGER,
        sku TEXT,
        barcode TEXT,
        name TEXT,
        qty INTEGER,
        price_usd REAL,
        discount_usd REAL,
        line_total_usd REAL
    )""")
    # attachments table
    c.execute("""CREATE TABLE IF NOT EXISTS attachments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ref_type TEXT,
        ref_id INTEGER,
        filename TEXT,
        path TEXT,
        drive_url TEXT
    )""")
    # purchases/returns/payments/salaries
    c.execute("""CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY AUTOINCREMENT, purchase_id TEXT, date TEXT, supplier TEXT, total_usd REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS returns(id INTEGER PRIMARY KEY AUTOINCREMENT, return_id TEXT, date TEXT, sale_id INTEGER, total_usd REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, type TEXT, to_from TEXT, amount_usd REAL, method TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS salaries(id INTEGER PRIMARY KEY AUTOINCREMENT, employee TEXT, date TEXT, amount_usd REAL, notes TEXT)""")
    conn.commit()
    # default admin
    try:
        import bcrypt, datetime
        pw = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode()
        c.execute("INSERT OR IGNORE INTO users(username,password_hash,role,full_name,created_at) VALUES (?,?,?,?,?)", ("admin", pw, "admin", "Administrator", datetime.datetime.now().isoformat()))
    except Exception as e:
        print("Could not create default admin:", e)
    # default settings
    try:
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)", ("exchange_rate","2500"))
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)", ("tax_percent","0"))
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)", ("next_invoice","1001"))
    except Exception:
        pass
    conn.commit()
    conn.close()

def get_setting(key, default=None):
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    r = c.fetchone(); conn.close()
    return r["value"] if r else default

def set_setting(key, value):
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (key,str(value)))
    conn.commit(); conn.close()

def log_action(who, action):
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO audit(who,action,ts) VALUES (?,?,datetime('now'))", (who, action))
    conn.commit(); conn.close()

if __name__ == "__main__":
    init_db()
    print("Initialized DB. Plain DB at", PLAIN_DB)

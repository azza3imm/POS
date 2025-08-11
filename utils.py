import os, base64, datetime, shutil, csv
from pathlib import Path
from db import DATA_DIR, PLAIN_DB, ENC_DB, KEY_FILE, get_key
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

def generate_invoice_pdf(invoice_id, sale_rows, sale_info, out_folder=None):
    out_folder = out_folder or (Path(__file__).parent / "data" / "invoices")
    out_folder.mkdir(parents=True, exist_ok=True)
    filename = f"{invoice_id}.pdf"
    path = out_folder / filename
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4; x=50; y=height-50
    c.setFont("Helvetica-Bold", 14); c.drawString(x,y,"INVOICE")
    c.setFont("Helvetica", 10); y-=30
    c.drawString(x,y,f"Invoice ID: {invoice_id}"); y-=15
    c.drawString(x,y,f"Date: {sale_info.get('date','')}"); y-=15
    c.drawString(x,y,f"Created by: {sale_info.get('created_by','')}"); y-=25
    c.drawString(x,y,"Items:"); y-=20
    c.drawString(x,y,"SKU | Name | Qty | Price USD | Line Total USD"); y-=15
    for it in sale_rows:
        line = f\"{it['sku']} | {it['name']} | {it['qty']} | {it['price_usd']:.2f} | {it['line_total_usd']:.2f}\"
        c.drawString(x,y,line); y-=12
        if y<100:
            c.showPage(); y = height-50
    y-=10
    c.drawString(x,y,f\"Subtotal USD: {sale_info.get('subtotal_usd',0):.2f}\"); y-=15
    c.drawString(x,y,f\"Tax USD: {sale_info.get('tax_usd',0):.2f}\"); y-=15
    c.drawString(x,y,f\"Discount USD: {sale_info.get('discount_usd',0):.2f}\"); y-=15
    c.drawString(x,y,f\"Total USD: {sale_info.get('total_usd',0):.2f}\"); y-=15
    c.drawString(x,y,f\"Total SYP: {sale_info.get('total_syp',0):.2f}\"); c.save()
    return str(path)

def encrypt_file(filepath):
    # encrypt a file in place to .enc using Fernet with key from config/key.key
    try:
        from cryptography.fernet import Fernet
        key = get_key()
        fk = base64.urlsafe_b64encode(key[:32])
        f = Fernet(fk)
        data = Path(filepath).read_bytes()
        enc = f.encrypt(data)
        out = Path(str(filepath)+'.enc')
        out.write_bytes(enc)
        try:
            os.remove(filepath)
        except Exception:
            pass
        return str(out)
    except Exception as e:
        raise

def decrypt_file(enc_path, out_path):
    try:
        from cryptography.fernet import Fernet
        key = get_key()
        fk = base64.urlsafe_b64encode(key[:32])
        f = Fernet(fk)
        data = Path(enc_path).read_bytes()
        dec = f.decrypt(data)
        Path(out_path).write_bytes(dec)
        return True
    except Exception as e:
        raise

def save_attachment(src_path, dest_folder=None):
    dest_folder = dest_folder or (Path(__file__).parent / "attachments")
    dest_folder.mkdir(parents=True, exist_ok=True)
    fn = Path(src_path).name
    dst = dest_folder / (datetime.datetime.now().strftime("%Y%m%d%H%M%S_") + fn)
    shutil.copy(src_path, dst)
    return str(dst)

# Google Drive upload stub: instruct user how to enable in README and provide credentials.json
def upload_to_drive(filepath, folder_name=None, credentials_json_path=None):
    raise NotImplementedError("Google Drive upload requires configuring OAuth credentials. See README.")

# CSV import/export helpers
def export_products_csv(out_path):
    from db import get_conn
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT sku,barcode,name,category,cost_usd,price_usd,stock_qty FROM products")
    rows = c.fetchall()
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(["SKU","Barcode","Name","Category","Cost USD","Price USD","Stock Qty"])
        for r in rows:
            w.writerow([r["sku"], r["barcode"], r["name"], r["category"], r["cost_usd"], r["price_usd"], r["stock_qty"]])
    return out_path

def import_products_csv(in_path):
    from db import get_conn
    conn = get_conn(); c = conn.cursor()
    import csv
    with open(in_path, newline='', encoding='utf-8') as f:
        r = csv.reader(f); headers = next(r, None)
        for row in r:
            try:
                c.execute("INSERT INTO products(sku,barcode,name,category,cost_usd,price_usd,stock_qty) VALUES (?,?,?,?,?,?,?)",
                          (row[0], row[1], row[2], row[3], float(row[4] or 0), float(row[5] or 0), int(row[6] or 0)))
            except Exception:
                pass
    conn.commit()
    return True

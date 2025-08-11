import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import datetime, os, getpass, platform, subprocess, sys
from db import init_db, get_conn, get_setting, set_setting, log_action, encrypt_plain_db, ensure_decrypted, KEY_FILE
from utils import generate_invoice_pdf, save_attachment, export_products_csv, import_products_csv
import bcrypt, json
BASE = os.path.dirname(__file__)
init_db()

def hash_password(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

def check_password(pw, hashed):
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except Exception:
        return False

class LoginWindow(tk.Toplevel):
    def __init__(self, master, on_success):
        super().__init__(master); self.on_success = on_success
        self.title("POS Login"); self.geometry("320x180")
        ttk.Label(self, text="Username").pack(pady=5); self.user = ttk.Entry(self); self.user.pack()
        ttk.Label(self, text="Password").pack(pady=5); self.pw = ttk.Entry(self, show="*"); self.pw.pack()
        ttk.Button(self, text="Login", command=self.try_login).pack(pady=10)
    def try_login(self):
        u = self.user.get().strip(); p = self.pw.get().strip()
        conn = get_conn(); c = conn.cursor(); c.execute("SELECT * FROM users WHERE username=?", (u,))
        r = c.fetchone()
        if r and check_password(p, r["password_hash"]):
            self.on_success(r["username"], r["role"]); self.destroy()
        else:
            messagebox.showerror("Login failed", "Invalid credentials. Default admin/admin")

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title("SOFYA POS"); self.geometry("1000x700")
        self.current_user = None; self.current_role = None
        self.create_menu(); self.create_tabs(); self.show_login()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def create_menu(self):
        menubar = tk.Menu(self); filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Backup DB (encrypted)", command=self.backup_db)
        filemenu.add_command(label="Export Products CSV", command=self.export_products)
        filemenu.add_command(label="Import Products CSV", command=self.import_products)
        filemenu.add_separator(); filemenu.add_command(label="Exit", command=self.on_close)
        menubar.add_cascade(label="File", menu=filemenu)
        sync_menu = tk.Menu(menubar, tearoff=0); sync_menu.add_command(label="Sync to Google Sheets (manual)", command=self.sync_google_sheets)
        menubar.add_cascade(label="Sync", menu=sync_menu)
        menubar.add_command(label="About", command=lambda: messagebox.showinfo("About","SOFYA POS - MVP"))
        self.config(menu=menubar)

    def create_tabs(self):
        self.tabs = ttk.Notebook(self)
        self.tab_sales = ttk.Frame(self.tabs); self.tab_products = ttk.Frame(self.tabs)
        self.tab_customers = ttk.Frame(self.tabs); self.tab_users = ttk.Frame(self.tabs)
        self.tab_settings = ttk.Frame(self.tabs); self.tab_reports = ttk.Frame(self.tabs)
        self.tabs.add(self.tab_sales, text="Sales (Cashier)"); self.tabs.add(self.tab_products, text="Products")
        self.tabs.add(self.tab_customers, text="Customers"); self.tabs.add(self.tab_users, text="Users (Admin)")
        self.tabs.add(self.tab_settings, text="Settings"); self.tabs.add(self.tab_reports, text="Reports")
        self.tabs.pack(expand=1, fill="both")
        self.build_sales_tab(); self.build_products_tab(); self.build_customers_tab(); self.build_users_tab(); self.build_settings_tab(); self.build_reports_tab()

    def show_login(self):
        LoginWindow(self, self.on_login)

    def on_login(self, username, role):
        self.current_user = username; self.current_role = role; self.title(f"SOFYA POS - {username} ({role})"); log_action(username, "login")

    # --- Sales tab ---
    def build_sales_tab(self):
        frame = self.tab_sales; top = ttk.Frame(frame); top.pack(fill="x", pady=5)
        ttk.Label(top, text="Barcode:").pack(side="left", padx=5); self.barcode_entry = ttk.Entry(top); self.barcode_entry.pack(side="left")
        ttk.Label(top, text="Qty:").pack(side="left", padx=5); self.qty_entry = ttk.Entry(top, width=6); self.qty_entry.pack(side="left")
        ttk.Button(top, text="Add Item", command=self.add_sale_item).pack(side="left", padx=5); ttk.Button(top, text="Finalize Sale", command=self.finalize_sale).pack(side="left", padx=10)
        ttk.Button(top, text="Attach File", command=self.attach_file_to_pending).pack(side="left", padx=5)
        cols = ("sku","name","qty","price_usd","line_total")
        self.sales_tree = ttk.Treeview(frame, columns=cols, show="headings", height=18)
        for c in cols: self.sales_tree.heading(c, text=c.title())
        self.sales_tree.pack(fill="both", expand=1, padx=10, pady=5)
        bottom = ttk.Frame(frame); bottom.pack(fill="x", pady=5)
        ttk.Label(bottom, text="Subtotal USD:").pack(side="left", padx=5); self.subtotal_var = tk.StringVar(value="0.00"); ttk.Label(bottom, textvariable=self.subtotal_var).pack(side="left")
        ttk.Label(bottom, text="Total SYP:").pack(side="left", padx=10); self.totalsyp_var = tk.StringVar(value="0.00"); ttk.Label(bottom, textvariable=self.totalsyp_var).pack(side="left")
        self.pending_items = []; self.pending_attachments = []

    def lookup_product_by_barcode(self, barcode):
        conn = get_conn(); c = conn.cursor(); c.execute("SELECT * FROM products WHERE barcode=?", (barcode,))
        return c.fetchone()

    def add_sale_item(self):
        b = self.barcode_entry.get().strip(); q = self.qty_entry.get().strip()
        if not b or not q: messagebox.showwarning("Missing", "Enter barcode and qty"); return
        try: q = int(q)
        except: messagebox.showerror("Qty", "Quantity must be integer"); return
        prod = self.lookup_product_by_barcode(b)
        if not prod: messagebox.showerror("Not found", "Product not found"); return
        price = prod["price_usd"] or 0.0; line_total = round(price * q, 2)
        self.pending_items.append({"product_id": prod["id"], "sku": prod["sku"], "barcode": prod["barcode"], "name": prod["name"], "qty": q, "price_usd": price, "line_total": line_total})
        self.sales_tree.insert("", "end", values=(prod["sku"], prod["name"], q, f"{price:.2f}", f"{line_total:.2f}"))
        self.update_totals(); self.barcode_entry.delete(0, "end"); self.qty_entry.delete(0, "end")

    def update_totals(self):
        subtotal = sum([p["line_total"] for p in self.pending_items])
        exch = float(get_setting("exchange_rate","2500")); self.subtotal_var.set(f"{subtotal:.2f}"); self.totalsyp_var.set(f"{round(subtotal*exch,2):.2f}")

    def attach_file_to_pending(self):
        if not self.pending_items: messagebox.showwarning("No sale","Add items before attaching files"); return
        p = filedialog.askopenfilename(title="Select file to attach"); 
        if not p: return
        dst = save_attachment(p); self.pending_attachments.append(dst); messagebox.showinfo("Attached", f"File copied to {dst} (local). For Drive upload, configure credentials.")

    def finalize_sale(self):
        if not self.pending_items: messagebox.showwarning("No items","Add at least one item"); return
        conn = get_conn(); c = conn.cursor(); next_inv = int(get_setting("next_invoice","1001")); invoice_id = f"INV-{next_inv}"
        date = datetime.datetime.now().isoformat(sep=" ", timespec="seconds"); subtotal = sum([p["line_total"] for p in self.pending_items])
        tax_percent = float(get_setting("tax_percent","0")); tax = round(subtotal*(tax_percent/100.0),2); discount = 0.0; exch = float(get_setting("exchange_rate","2500"))
        total = round(subtotal + tax - discount,2); total_syp = round(total*exch,2)
        c.execute("""INSERT INTO sales(invoice_id,date,customer_id,subtotal_usd,tax_usd,discount_usd,total_usd,total_syp,payment_method,created_by) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  (invoice_id,date,None,subtotal,tax,discount,total,total_syp,"Cash", self.current_user or "system"))
        sale_id = c.lastrowid
        for it in self.pending_items:
            c.execute("INSERT INTO sale_items(sale_id,product_id,sku,barcode,name,qty,price_usd,discount_usd,line_total_usd) VALUES (?,?,?,?,?,?,?,?,?)",
                      (sale_id,it["product_id"],it["sku"],it["barcode"],it["name"],it["qty"],it["price_usd"],0.0,it["line_total"]))
            c.execute("UPDATE products SET stock_qty = stock_qty - ? WHERE id=?", (it["qty"], it["product_id"]))
        for p in self.pending_attachments:
            c.execute("INSERT INTO attachments(ref_type,ref_id,filename,path,drive_url) VALUES (?,?,?,?,?)", ("sale", sale_id, os.path.basename(p), p, None))
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", ("next_invoice", str(next_inv+1))); conn.commit()
        # Prepare sale rows for PDF
        c.execute("SELECT * FROM sale_items WHERE sale_id=?", (sale_id,)); items = c.fetchall(); sale_rows = [dict(it) for it in items]
        sale_info = {"date": date, "created_by": self.current_user, "subtotal_usd": subtotal, "tax_usd": tax, "discount_usd": discount, "total_usd": total, "total_syp": total_syp}
        try:
            pdf_path = generate_invoice_pdf(invoice_id, sale_rows, sale_info)
            messagebox.showinfo("Sale saved", f"Invoice {invoice_id} saved. PDF: {pdf_path}")
        except Exception as e:
            messagebox.showwarning("Saved", f"Sale saved but invoice PDF failed: {e}")
        self.pending_items = []; self.pending_attachments = []; self.sales_tree.delete(*self.sales_tree.get_children()); self.update_totals(); log_action(self.current_user, f"created sale {invoice_id}")

    # --- Products tab ---
    def build_products_tab(self):
        frame = self.tab_products; top = ttk.Frame(frame); top.pack(fill="x", pady=5)
        ttk.Button(top, text="Add Product", command=self.show_add_product).pack(side="left", padx=5); ttk.Button(top, text="Refresh", command=self.load_products).pack(side="left", padx=5)
        ttk.Button(top, text="Import CSV", command=self.import_products).pack(side="left", padx=5); ttk.Button(top, text="Export CSV", command=self.export_products).pack(side="left", padx=5)
        cols = ("id","sku","barcode","name","price_usd","stock_qty","reorder")
        self.prod_tree = ttk.Treeview(frame, columns=cols, show="headings", height=18)
        for c in cols: self.prod_tree.heading(c, text=c.title())
        self.prod_tree.pack(fill="both", expand=1, padx=10, pady=5); self.load_products()

    def show_add_product(self):
        win = tk.Toplevel(self); win.title("Add Product"); labels = ["SKU","Barcode","Name","Category","Cost USD","Price USD","Stock Qty","Reorder Level"]; entries={}
        for i,l in enumerate(labels):
            ttk.Label(win, text=l).grid(row=i, column=0, sticky="w", padx=5, pady=3); e = ttk.Entry(win); e.grid(row=i, column=1, padx=5, pady=3); entries[l]=e
        def save():
            vals = {k:entries[k].get().strip() for k in entries}; conn = get_conn(); c = conn.cursor()
            c.execute("INSERT INTO products(sku,barcode,name,category,cost_usd,price_usd,stock_qty,reorder_level) VALUES (?,?,?,?,?,?,?,?)",
                      (vals["SKU"], vals["Barcode"], vals["Name"], vals["Category"] or None, float(vals["Cost USD"] or 0), float(vals["Price USD"] or 0), int(vals["Stock Qty"] or 0), int(vals["Reorder Level"] or 0)))
            conn.commit(); win.destroy(); self.load_products(); log_action(self.current_user, f"added product {vals['Name']}")
        ttk.Button(win, text="Save", command=save).grid(row=len(labels), column=0, columnspan=2, pady=8)

    def load_products(self):
        for i in self.prod_tree.get_children(): self.prod_tree.delete(i)
        conn = get_conn(); c = conn.cursor(); c.execute("SELECT id,sku,barcode,name,price_usd,stock_qty,reorder_level FROM products ORDER BY id DESC")
        for r in c.fetchall():
            self.prod_tree.insert("", "end", values=(r["id"], r["sku"], r["barcode"], r["name"], f"{r['price_usd']:.2f}", r["stock_qty"], r["reorder_level"]))

    # --- Customers tab ---
    def build_customers_tab(self):
        frame = self.tab_customers; top = ttk.Frame(frame); top.pack(fill="x", pady=5)
        ttk.Button(top, text="Add Customer", command=self.show_add_customer).pack(side="left", padx=5); ttk.Button(top, text="Refresh", command=self.load_customers).pack(side="left", padx=5)
        cols = ("id","code","name","phone","email","balance"); self.cust_tree = ttk.Treeview(frame, columns=cols, show="headings", height=18)
        for c in cols: self.cust_tree.heading(c, text=c.title()); self.cust_tree.pack(fill="both", expand=1, padx=10, pady=5); self.load_customers()

    def show_add_customer(self):
        win = tk.Toplevel(self); win.title("Add Customer"); labels=["Code","Name","Phone","Email"]; entries={}
        for i,l in enumerate(labels):
            ttk.Label(win, text=l).grid(row=i, column=0, sticky="w", padx=5, pady=3); e = ttk.Entry(win); e.grid(row=i, column=1, padx=5, pady=3); entries[l]=e
        def save():
            vals={k:entries[k].get().strip() for k in entries}; conn = get_conn(); c = conn.cursor(); c.execute("INSERT INTO customers(code,name,phone,email) VALUES (?,?,?,?)", (vals["Code"], vals["Name"], vals["Phone"], vals["Email"])); conn.commit(); win.destroy(); self.load_customers(); log_action(self.current_user, f"added customer {vals['Name']}")
        ttk.Button(win, text="Save", command=save).grid(row=len(labels), column=0, columnspan=2, pady=8)

    def load_customers(self):
        for i in self.cust_tree.get_children(): self.cust_tree.delete(i); conn = get_conn(); c = conn.cursor(); c.execute("SELECT id,code,name,phone,email,balance FROM customers ORDER BY id DESC")
        for r in c.fetchall(): self.cust_tree.insert("", "end", values=(r["id"], r["code"], r["name"], r["phone"], r["email"], f"{r['balance']:.2f}"))

    # --- Users tab ---
    def build_users_tab(self):
        frame = self.tab_users; top = ttk.Frame(frame); top.pack(fill="x", pady=5)
        ttk.Button(top, text="Add User", command=self.show_add_user).pack(side="left", padx=5); ttk.Button(top, text="Refresh", command=self.load_users).pack(side="left", padx=5)
        cols = ("id","username","role","full_name","created_at"); self.user_tree = ttk.Treeview(frame, columns=cols, show="headings", height=18)
        for c in cols: self.user_tree.heading(c, text=c.title()); self.user_tree.pack(fill="both", expand=1, padx=10, pady=5); self.load_users()

    def show_add_user(self):
        win = tk.Toplevel(self); win.title("Add User"); labels=["Username","Password","Role (admin/manager/cashier)","Full Name"]; entries={}
        for i,l in enumerate(labels):
            ttk.Label(win, text=l).grid(row=i, column=0, sticky="w", padx=5, pady=3); e = ttk.Entry(win); e.grid(row=i, column=1, padx=5, pady=3); entries[l]=e
        def save():
            vals={k:entries[k].get().strip() for k in entries}; conn = get_conn(); c = conn.cursor()
            ph = hash_password(vals["Password"]); c.execute("INSERT INTO users(username,password_hash,role,full_name,created_at) VALUES (?,?,?,?,?)", (vals["Username"], ph, vals["Role"], vals["Full Name"], datetime.datetime.now().isoformat())); conn.commit(); win.destroy(); self.load_users(); log_action(self.current_user, f"created user {vals['Username']}")
        ttk.Button(win, text="Save", command=save).grid(row=len(labels), column=0, columnspan=2, pady=8)

    def load_users(self):
        for i in self.user_tree.get_children(): self.user_tree.delete(i); conn = get_conn(); c = conn.cursor(); c.execute("SELECT id,username,role,full_name,created_at FROM users ORDER BY id DESC")
        for r in c.fetchall(): self.user_tree.insert("", "end", values=(r["id"], r["username"], r["role"], r["full_name"], r["created_at"]))

    # --- Settings tab ---
    def build_settings_tab(self):
        frame = self.tab_settings; ttk.Label(frame, text="Exchange rate (SYP per 1 USD):").pack(pady=5); self.exch_entry = ttk.Entry(frame); self.exch_entry.pack(pady=3)
        ttk.Label(frame, text="Tax percent (%):").pack(pady=5); self.tax_entry = ttk.Entry(frame); self.tax_entry.pack(pady=3)
        ttk.Button(frame, text="Save Settings", command=self.save_settings).pack(pady=10)
        self.exch_entry.delete(0,"end"); self.exch_entry.insert(0, get_setting("exchange_rate","2500")); self.tax_entry.delete(0,"end"); self.tax_entry.insert(0, get_setting("tax_percent","0"))

    def save_settings(self):
        set_setting("exchange_rate", self.exch_entry.get().strip()); set_setting("tax_percent", self.tax_entry.get().strip()); messagebox.showinfo("Saved","Settings saved"); log_action(self.current_user, "updated settings")

    # --- Reports tab ---
    def build_reports_tab(self):
        frame = self.tab_reports; ttk.Button(frame, text="Show Sales Today", command=self.report_sales_today).pack(pady=5); self.report_tree = ttk.Treeview(frame, columns=("invoice","date","total"), show="headings"); self.report_tree.heading("invoice","Invoice"); self.report_tree.heading("date","Date"); self.report_tree.heading("total","Total"); self.report_tree.pack(fill="both", expand=1, padx=10, pady=5)

    def report_sales_today(self):
        conn = get_conn(); c = conn.cursor(); today = datetime.date.today().isoformat(); c.execute("SELECT invoice_id,date,total_usd FROM sales WHERE date LIKE ?", (today+'%',)); rows = c.fetchall(); self.report_tree.delete(*self.report_tree.get_children())
        for r in rows: self.report_tree.insert("", "end", values=(r["invoice_id"], r["date"], f"{r['total_usd']:.2f}"))

    # --- Utility functions ---
    def backup_db(self):
        # create encrypted copy of DB file
        try:
            import shutil, time, base64
            src = os.path.join(BASE, "data", "pos.db")
            if not os.path.exists(src):
                messagebox.showwarning("No DB", "No plain DB found to backup (it may be encrypted).")
                return
            ts = datetime.datetime.now().strftime("%Y%m%d%H%M%S"); dst = os.path.join(BASE, "data", f"backup_{ts}.db")
            shutil.copy(src, dst)
            # encrypt dst using utils.encrypt_file if available
            from utils import encrypt_file
            enc = encrypt_file(dst)
            messagebox.showinfo("Backup", f"Encrypted backup created: {enc}")
        except Exception as e:
            messagebox.showerror("Backup error", str(e))

    def export_products(self):
        try:
            out = os.path.join(BASE, "data", "products_export.csv"); export_products_csv(out); messagebox.showinfo("Exported", f"Products exported to {out}")
        except Exception as e:
            messagebox.showerror("Export error", str(e))

    def import_products(self):
        p = filedialog.askopenfilename(title="Select CSV to import"); 
        if not p: return
        try:
            import_products_csv(p); messagebox.showinfo("Imported", "Products imported"); self.load_products()
        except Exception as e:
            messagebox.showerror("Import error", str(e))

    def sync_google_sheets(self):
        messagebox.showinfo("Sync", "Google Sheets sync needs OAuth credentials and setup. See README for steps.")

    def on_close(self):
        # encrypt DB then exit
        try:
            from db import encrypt_plain_db
            encrypt_plain_db()
        except Exception as e:
            print("Encrypt on exit failed:", e)
        self.destroy()

if __name__ == "__main__":
    app = App(); app.mainloop()

import hashlib
import hmac
import json
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DB_PATH = BASE_DIR / "deovolente.db"
app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-change-this-secret"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0") == "1",
)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL,
      email TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL,
      created_at TEXT NOT NULL,
      role TEXT NOT NULL DEFAULT 'customer',
      email_verified INTEGER NOT NULL DEFAULT 0,
      verification_token TEXT,
      reset_token TEXT,
      reset_expires TEXT
    );
    CREATE TABLE IF NOT EXISTS orders (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      uuid TEXT NOT NULL UNIQUE,
      user_id INTEGER,
      email TEXT NOT NULL,
      customer_name TEXT NOT NULL,
      address TEXT NOT NULL,
      city TEXT NOT NULL,
      postal_code TEXT NOT NULL,
      items_json TEXT NOT NULL,
      total_cents INTEGER NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending',
      yoco_checkout_id TEXT,
      created_at TEXT NOT NULL,
      paid_at TEXT
    );
    CREATE TABLE IF NOT EXISTS sell_requests (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      uuid TEXT NOT NULL UNIQUE,
      user_id INTEGER,
      item TEXT NOT NULL,
      category TEXT NOT NULL,
      condition TEXT NOT NULL,
      details TEXT NOT NULL,
      name TEXT NOT NULL,
      email TEXT NOT NULL,
      photo TEXT,
      offer_cents INTEGER,
      offer_note TEXT,
      status TEXT NOT NULL DEFAULT 'new',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS collections (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      uuid TEXT NOT NULL UNIQUE,
      user_id INTEGER,
      purpose TEXT NOT NULL,
      date TEXT NOT NULL,
      time_slot TEXT NOT NULL,
      address TEXT NOT NULL,
      name TEXT NOT NULL,
      phone TEXT NOT NULL,
      email TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'requested',
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS products (
      id INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      category TEXT NOT NULL,
      price_cents INTEGER NOT NULL,
      old_price_cents INTEGER,
      stock_label TEXT NOT NULL DEFAULT 'New',
      quantity INTEGER NOT NULL DEFAULT 1,
      description TEXT NOT NULL,
      image_url TEXT NOT NULL,
      active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS addresses (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      label TEXT NOT NULL,
      recipient TEXT NOT NULL,
      address TEXT NOT NULL,
      city TEXT NOT NULL,
      postal_code TEXT NOT NULL,
      phone TEXT,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS wishlist (
      user_id INTEGER NOT NULL,
      product_id INTEGER NOT NULL,
      created_at TEXT NOT NULL,
      PRIMARY KEY(user_id,product_id)
    );
    CREATE TABLE IF NOT EXISTS audit_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      admin_id INTEGER,
      action TEXT NOT NULL,
      entity TEXT NOT NULL,
      entity_id TEXT,
      details TEXT,
      created_at TEXT NOT NULL
    );
    """)
    # Migrate databases created by earlier versions.
    user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    had_role_column = "role" in user_columns
    migrations = {
        "role": "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'",
        "email_verified": "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0",
        "verification_token": "ALTER TABLE users ADD COLUMN verification_token TEXT",
        "reset_token": "ALTER TABLE users ADD COLUMN reset_token TEXT",
        "reset_expires": "ALTER TABLE users ADD COLUMN reset_expires TEXT",
    }
    for column, sql in migrations.items():
        if column not in user_columns:
            conn.execute(sql)
    collection_columns = {row["name"] for row in conn.execute("PRAGMA table_info(collections)").fetchall()}
    if "email" not in collection_columns:
        conn.execute("ALTER TABLE collections ADD COLUMN email TEXT NOT NULL DEFAULT ''")
    sell_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sell_requests)").fetchall()}
    if "offer_cents" not in sell_columns:
        conn.execute("ALTER TABLE sell_requests ADD COLUMN offer_cents INTEGER")
    if "offer_note" not in sell_columns:
        conn.execute("ALTER TABLE sell_requests ADD COLUMN offer_note TEXT")
    if not had_role_column:
        conn.execute("UPDATE users SET email_verified=1 WHERE email_verified=0")
    seed = [
        (1,"Aster Lounge Chair","Living room",429000,520000,"New",10,"Solid oak frame · Bouclé upholstery","https://images.unsplash.com/photo-1567538096630-e0c55bd6374c?auto=format&fit=crop&w=800&q=80"),
        (2,"Solstice Sideboard","Living room",785000,None,"Only 1",1,"Vintage teak · Restored","https://images.unsplash.com/photo-1538688423619-a81d3f23454b?auto=format&fit=crop&w=800&q=80"),
        (3,"Riva Dining Table","Dining",1180000,None,"New",3,"Solid oak · Seats 6–8","https://images.unsplash.com/photo-1577140917170-285929fb55b7?auto=format&fit=crop&w=800&q=80"),
        (4,"Noma Bedside Table","Bedroom",195000,None,"New",8,"Walnut veneer · Two drawers","https://images.unsplash.com/photo-1532372320572-cda25653a694?auto=format&fit=crop&w=800&q=80"),
        (5,"Luma Floor Lamp","Decor",165000,None,"New",12,"Brushed brass · Linen shade","https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=800&q=80"),
        (6,"Elio Coffee Table","Living room",365000,None,"Only 1",1,"Travertine · Hand-finished","https://images.unsplash.com/photo-1533090481720-856c6e3c1fdc?auto=format&fit=crop&w=800&q=80"),
        (7,"Arlo Desk","Office",495000,None,"New",5,"Oak · Cable management","https://images.unsplash.com/photo-1593642632823-8f785ba67e45?auto=format&fit=crop&w=800&q=80"),
        (8,"Cielo Accent Chair","Living room",325000,None,"Only 1",1,"Velvet upholstery · Pre-loved","https://images.unsplash.com/photo-1598300042247-d088f8ab3a91?auto=format&fit=crop&w=800&q=80"),
    ]
    for p in seed:
        conn.execute("""INSERT OR IGNORE INTO products(id,name,category,price_cents,old_price_cents,
                     stock_label,quantity,description,image_url,active,created_at,updated_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?)""", (*p, now(), now()))
    admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    if admin_email and len(admin_password) >= 8:
        existing = conn.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
        if existing:
            conn.execute("UPDATE users SET role='admin',email_verified=1 WHERE id=?", (existing["id"],))
        else:
            conn.execute("""INSERT INTO users(name,email,password_hash,created_at,role,email_verified)
                            VALUES(?,?,?,?,?,1)""",
                         ("Administrator", admin_email, generate_password_hash(admin_password), now(), "admin"))
    conn.commit()
    conn.close()


def now():
    return datetime.now(timezone.utc).isoformat()


def json_error(message, status=400):
    return jsonify({"error": message}), status


def require_admin():
    user = current_user()
    if not user or user["role"] != "admin":
        return None
    return user


def audit(user, action, entity, entity_id, details=None):
    conn = db()
    conn.execute("INSERT INTO audit_log(admin_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                 (user["id"], action, entity, str(entity_id), json.dumps(details) if details else None, now()))
    conn.commit()
    conn.close()


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = db()
    row = conn.execute("SELECT id,name,email,role,email_verified FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def send_email(subject, text, recipient=None):
    import smtplib
    from email.message import EmailMessage

    host = os.getenv("SMTP_HOST")
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    if not host or not user or not password:
        app.logger.warning("SMTP is not configured; email was not sent")
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.getenv("SMTP_FROM", user)
    msg["To"] = recipient or os.getenv("SHOP_EMAIL", user)
    msg.set_content(text)
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587"))) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        app.logger.error("SMTP delivery failed: %s", exc)
        return False
    return True


def csrf_token():
    token = session.get("csrf")
    if not token:
        token = uuid.uuid4().hex
        session["csrf"] = token
    return token


@app.before_request
def protect_state():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if request.path == "/api/yoco/webhook":
            return
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf")
        if not supplied or not hmac.compare_digest(supplied, session.get("csrf", "")):
            return json_error("Invalid CSRF token", 403)


@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/<path:path>")
def static_files(path):
    if path in {"styles.css", "app.js", "customer.html", "customer.css", "customer.js",
                "admin.html", "admin.css", "admin.js"}:
        return send_from_directory(BASE_DIR, path)
    return jsonify({"error": "Not found"}), 404


@app.get("/api/csrf")
def get_csrf():
    return jsonify({"csrf": csrf_token(), "user": current_user()})


@app.get("/api/products")
def public_products():
    conn = db()
    rows = conn.execute("""SELECT id,name,category,price_cents,old_price_cents,stock_label,
                           quantity,description,image_url FROM products
                           WHERE active=1 ORDER BY id""").fetchall()
    conn.close()
    return jsonify({"products": [dict(row) for row in rows]})


@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    name, email, password = data.get("name", "").strip(), data.get("email", "").strip().lower(), data.get("password", "")
    if len(name) < 2 or "@" not in email or len(password) < 8:
        return json_error("Use a valid name, email and a password of at least 8 characters")
    verification_token = uuid.uuid4().hex
    conn = db()
    try:
        conn.execute("""INSERT INTO users(name,email,password_hash,created_at,role,email_verified,verification_token)
                        VALUES(?,?,?,?,?,?,?)""",
                     (name, email, generate_password_hash(password), now(), "customer", 0, verification_token))
        conn.commit()
        user_id = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
    except sqlite3.IntegrityError:
        conn.close()
        return json_error("An account with this email already exists", 409)
    conn.close()
    public_url = os.getenv("PUBLIC_URL", "http://localhost:5000").rstrip("/")
    send_email("Verify your De'o Volen'te account",
               f"Hi {name},\n\nVerify your account:\n{public_url}/api/auth/verify?token={verification_token}",
               email)
    return jsonify({"ok": True, "message": "Account created. Check your email to verify it."})


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email, password = data.get("email", "").strip().lower(), data.get("password", "")
    conn = db()
    row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    if not row or not check_password_hash(row["password_hash"], password):
        return json_error("Invalid email or password", 401)
    if row["email_verified"] != 1:
        return json_error("Verify your email before signing in", 403)
    session.clear()
    session["user_id"] = row["id"]
    return jsonify({"user": {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"]}})


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/auth/verify")
def verify_email():
    token = request.args.get("token", "")
    conn = db()
    row = conn.execute("SELECT id FROM users WHERE verification_token=?", (token,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Invalid or expired verification link"}), 400
    conn.execute("UPDATE users SET email_verified=1,verification_token=NULL WHERE id=?", (row["id"],))
    conn.commit()
    conn.close()
    public_url = os.getenv("PUBLIC_URL", "http://localhost:5000").rstrip("/")
    return redirect(f"{public_url}/?verified=1")


@app.post("/api/auth/forgot")
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    conn = db()
    row = conn.execute("SELECT id,name FROM users WHERE email=?", (email,)).fetchone()
    if row:
        token = uuid.uuid4().hex
        conn.execute("UPDATE users SET reset_token=?,reset_expires=? WHERE id=?",
                     (token, datetime.now(timezone.utc).timestamp() + 3600, row["id"]))
        conn.commit()
        public_url = os.getenv("PUBLIC_URL", "http://localhost:5000").rstrip("/")
        send_email("Reset your De'o Volen'te password",
                   f"Hi {row['name']},\n\nReset your password:\n{public_url}/?reset={token}\n"
                   "This link expires in one hour.", email)
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/auth/reset")
def reset_password():
    data = request.get_json(silent=True) or {}
    token, password = data.get("token", ""), data.get("password", "")
    if len(password) < 8:
        return json_error("Password must be at least 8 characters")
    conn = db()
    row = conn.execute("SELECT id,reset_expires FROM users WHERE reset_token=?", (token,)).fetchone()
    if not row or not row["reset_expires"] or float(row["reset_expires"]) < datetime.now(timezone.utc).timestamp():
        conn.close()
        return json_error("Invalid or expired reset link", 400)
    conn.execute("UPDATE users SET password_hash=?,reset_token=NULL,reset_expires=NULL WHERE id=?",
                 (generate_password_hash(password), row["id"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/orders")
def create_order():
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if not isinstance(items, list) or not items:
        return json_error("Your cart is empty")
    required = ("email", "name", "address", "city", "postal")
    if any(not str(data.get(k, "")).strip() for k in required):
        return json_error("Complete all checkout fields")
    conn = db()
    catalog = {row["id"]: dict(row) for row in conn.execute(
        "SELECT id,name,price_cents,quantity FROM products WHERE active=1").fetchall()}
    clean_items = []
    total = 0
    for item in items:
        pid, qty = item.get("id"), item.get("qty")
        if pid not in catalog or not isinstance(qty, int) or qty < 1 or qty > catalog[pid]["quantity"]:
            return json_error("Invalid cart item")
        product = catalog[pid]
        clean_items.append({"id": pid, "name": product["name"], "qty": qty,
                            "unit_cents": product["price_cents"]})
        total += product["price_cents"] * qty
    order_uuid = uuid.uuid4().hex
    user = current_user()
    conn.execute("""INSERT INTO orders(uuid,user_id,email,customer_name,address,city,postal_code,
                   items_json,total_cents,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                 (order_uuid, user["id"] if user else None, data["email"].strip().lower(),
                  data["name"].strip(), data["address"].strip(), data["city"].strip(),
                  data["postal"].strip(), __import__("json").dumps(clean_items), total, "pending", now()))
    conn.commit()
    order_id = conn.execute("SELECT id FROM orders WHERE uuid=?", (order_uuid,)).fetchone()["id"]
    conn.close()
    public_url = os.getenv("PUBLIC_URL", "http://localhost:5000").rstrip("/")
    payload = {
        "amountInCents": total,
        "currency": "ZAR",
        "successUrl": f"{public_url}/payment/return?order={order_uuid}",
        "cancelUrl": f"{public_url}/payment/return?order={order_uuid}&cancelled=1",
        "failureUrl": f"{public_url}/payment/return?order={order_uuid}&failed=1",
    }
    secret = os.getenv("YOCO_SECRET_KEY")
    if not secret:
        return json_error("Yoco is not configured on the server", 503)
    response = requests.post("https://payments.yoco.com/api/checkouts", json=payload,
                             headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
                             timeout=20)
    if response.status_code >= 300:
        app.logger.error("Yoco checkout failed: %s", response.text)
        return json_error("Payment provider rejected the checkout", 502)
    checkout = response.json()
    redirect_url = checkout.get("redirectUrl")
    checkout_id = checkout.get("id") or checkout.get("checkoutId")
    if not redirect_url:
        return json_error("Payment provider returned no redirect URL", 502)
    conn = db()
    conn.execute("UPDATE orders SET yoco_checkout_id=? WHERE id=?", (checkout_id, order_id))
    conn.commit()
    conn.close()
    return jsonify({"order": order_uuid, "redirectUrl": redirect_url})


@app.post("/api/yoco/webhook")
def yoco_webhook():
    raw = request.get_data()
    secret = os.getenv("YOCO_WEBHOOK_SECRET")
    signature = request.headers.get("X-Yoco-Signature", "")
    if secret and signature:
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return json_error("Invalid webhook signature", 401)
    event = request.get_json(silent=True) or {}
    event_type = event.get("type")
    obj = event.get("data", {}).get("object", {})
    checkout_id = obj.get("checkoutId") or obj.get("checkout_id") or obj.get("id")
    if event_type == "payment.succeeded" and checkout_id:
        conn = db()
        row = conn.execute("SELECT * FROM orders WHERE yoco_checkout_id=?", (checkout_id,)).fetchone()
        if row and row["status"] != "paid":
            conn.execute("UPDATE orders SET status='paid',paid_at=? WHERE id=?", (now(), row["id"]))
            conn.commit()
            send_email("Payment received — De'o Volen'te",
                       f"Order {row['uuid']} was paid successfully.\nTotal: R {row['total_cents']/100:.2f}",
                       row["email"])
            send_email("New paid order — De'o Volen'te",
                       f"Order {row['uuid']} paid.\nCustomer: {row['customer_name']}\nEmail: {row['email']}")
        conn.close()
    return jsonify({"ok": True})


@app.get("/payment/return")
def payment_return():
    order = request.args.get("order", "")
    conn = db()
    row = conn.execute("SELECT status FROM orders WHERE uuid=?", (order,)).fetchone()
    conn.close()
    status = row["status"] if row else "not_found"
    if request.args.get("cancelled") == "1":
        state = "cancelled"
    elif request.args.get("failed") == "1":
        state = "failed"
    elif status == "paid":
        state = "paid"
    else:
        state = "pending"
    public_url = os.getenv("PUBLIC_URL", "http://localhost:5000").rstrip("/")
    return redirect(f"{public_url}/?payment={state}&order={order}")


@app.post("/api/sell")
def sell_request():
    data = request.get_json(silent=True) or {}
    fields = ("item", "category", "condition", "details", "name", "email")
    if any(not str(data.get(k, "")).strip() for k in fields):
        return json_error("Complete all required fields")
    user = current_user()
    uuid_value = uuid.uuid4().hex
    conn = db()
    conn.execute("""INSERT INTO sell_requests(uuid,user_id,item,category,condition,details,name,email,photo,status,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                 (uuid_value, user["id"] if user else None, data["item"].strip(), data["category"].strip(),
                  data["condition"].strip(), data["details"].strip(), data["name"].strip(),
                  data["email"].strip().lower(), data.get("photo", "").strip(), "new", now()))
    conn.commit()
    conn.close()
    send_email("New sell request — De'o Volen'te",
               f"Item: {data['item']}\nCategory: {data['category']}\nCondition: {data['condition']}\n"
               f"Details: {data['details']}\nCustomer: {data['name']} ({data['email']})")
    send_email("We received your furniture sell request",
               f"Hi {data['name']},\n\nWe received your request for {data['item']}. "
               "Our team will review it and reply by email.", data["email"].strip().lower())
    return jsonify({"request": uuid_value})


@app.post("/api/collections")
def collection_request():
    data = request.get_json(silent=True) or {}
    fields = ("purpose", "date", "time", "address", "name", "phone", "email")
    if any(not str(data.get(k, "")).strip() for k in fields):
        return json_error("Complete all required fields")
    user = current_user()
    uuid_value = uuid.uuid4().hex
    conn = db()
    conn.execute("""INSERT INTO collections(uuid,user_id,purpose,date,time_slot,address,name,phone,email,status,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                 (uuid_value, user["id"] if user else None, data["purpose"].strip(), data["date"].strip(),
                  data["time"].strip(), data["address"].strip(), data["name"].strip(),
                  data["phone"].strip(), data["email"].strip().lower(), "requested", now()))
    conn.commit()
    conn.close()
    send_email("New collection request — De'o Volen'te",
               f"Purpose: {data['purpose']}\nDate: {data['date']} {data['time']}\n"
               f"Address: {data['address']}\nCustomer: {data['name']} ({data['phone']}, {data['email']})")
    send_email("Collection request received",
               f"Hi {data['name']},\n\nWe received your collection request for "
               f"{data['date']} at {data['time']}. We will confirm the slot by phone.",
               data["email"].strip().lower())
    return jsonify({"request": uuid_value})


@app.get("/api/customer/dashboard")
def customer_dashboard():
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    conn = db()
    orders = conn.execute("""SELECT uuid,email,customer_name,address,city,postal_code,items_json,
                             total_cents,status,created_at,paid_at FROM orders WHERE user_id=? ORDER BY id DESC""",
                          (user["id"],)).fetchall()
    sells = conn.execute("""SELECT uuid,item,category,condition,details,status,offer_cents,offer_note,created_at
                            FROM sell_requests WHERE user_id=? ORDER BY id DESC""", (user["id"],)).fetchall()
    collections = conn.execute("""SELECT uuid,purpose,date,time_slot,address,email,status,created_at
                                  FROM collections WHERE user_id=? ORDER BY id DESC""", (user["id"],)).fetchall()
    addresses = conn.execute("""SELECT id,label,recipient,address,city,postal_code,phone FROM addresses
                                WHERE user_id=? ORDER BY id DESC""", (user["id"],)).fetchall()
    wishlist = conn.execute("""SELECT p.id,p.name,p.category,p.price_cents,p.image_url,p.stock_label
                               FROM wishlist w JOIN products p ON p.id=w.product_id
                               WHERE w.user_id=? AND p.active=1 ORDER BY w.created_at DESC""", (user["id"],)).fetchall()
    conn.close()
    return jsonify({"user": user, "orders": [dict(r) for r in orders],
                    "sellRequests": [dict(r) for r in sells],
                    "collections": [dict(r) for r in collections],
                    "addresses": [dict(r) for r in addresses],
                    "wishlist": [dict(r) for r in wishlist]})


@app.get("/api/customer/profile")
def customer_profile():
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    return jsonify({"user": user})


@app.patch("/api/customer/profile")
def update_customer_profile():
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    if len(name) < 2:
        return json_error("Name is required")
    conn = db()
    conn.execute("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/customer/addresses")
def add_address():
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    data = request.get_json(silent=True) or {}
    fields = ("label", "recipient", "address", "city", "postal")
    if any(not str(data.get(k, "")).strip() for k in fields):
        return json_error("Complete all required address fields")
    conn = db()
    conn.execute("""INSERT INTO addresses(user_id,label,recipient,address,city,postal_code,phone,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                 (user["id"], data["label"].strip(), data["recipient"].strip(), data["address"].strip(),
                  data["city"].strip(), data["postal"].strip(), data.get("phone", "").strip(), now()))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.delete("/api/customer/addresses/<int:address_id>")
def delete_address(address_id):
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    conn = db()
    conn.execute("DELETE FROM addresses WHERE id=? AND user_id=?", (address_id, user["id"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/customer/wishlist/<int:product_id>")
def add_wishlist(product_id):
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    conn = db()
    if not conn.execute("SELECT id FROM products WHERE id=? AND active=1", (product_id,)).fetchone():
        conn.close()
        return json_error("Product not found", 404)
    conn.execute("INSERT OR IGNORE INTO wishlist(user_id,product_id,created_at) VALUES(?,?,?)",
                 (user["id"], product_id, now()))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.delete("/api/customer/wishlist/<int:product_id>")
def delete_wishlist(product_id):
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    conn = db()
    conn.execute("DELETE FROM wishlist WHERE user_id=? AND product_id=?", (user["id"], product_id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.get("/api/admin/dashboard")
def admin_dashboard():
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    conn = db()
    counts = {
        "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "paid": conn.execute("SELECT COUNT(*) FROM orders WHERE status='paid'").fetchone()[0],
        "sell": conn.execute("SELECT COUNT(*) FROM sell_requests WHERE status='new'").fetchone()[0],
        "collections": conn.execute("SELECT COUNT(*) FROM collections WHERE status='requested'").fetchone()[0],
        "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "revenue_cents": conn.execute("SELECT COALESCE(SUM(total_cents),0) FROM orders WHERE status='paid'").fetchone()[0],
    }
    orders = conn.execute("""SELECT uuid,email,customer_name,address,city,postal_code,items_json,total_cents,
                             status,created_at,paid_at FROM orders ORDER BY id DESC LIMIT 100""").fetchall()
    sells = conn.execute("""SELECT uuid,item,category,condition,details,name,email,photo,status,
                            offer_cents,offer_note,created_at
                            FROM sell_requests ORDER BY id DESC LIMIT 100""").fetchall()
    collections = conn.execute("""SELECT uuid,purpose,date,time_slot,address,name,phone,email,status,created_at
                                  FROM collections ORDER BY id DESC LIMIT 100""").fetchall()
    users = conn.execute("SELECT id,name,email,role,email_verified,created_at FROM users ORDER BY id DESC").fetchall()
    products = conn.execute("""SELECT id,name,category,price_cents,old_price_cents,stock_label,quantity,
                               description,image_url,active FROM products ORDER BY id""").fetchall()
    conn.close()
    return jsonify({"counts": counts, "orders": [dict(r) for r in orders],
                    "sellRequests": [dict(r) for r in sells],
                    "collections": [dict(r) for r in collections],
                    "users": [dict(r) for r in users],
                    "products": [dict(r) for r in products]})


@app.patch("/api/admin/orders/<uuid_value>/status")
def admin_order_status(uuid_value):
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    status = (request.get_json(silent=True) or {}).get("status", "")
    valid = {"pending","paid","processing","ready_for_collection","out_for_delivery","completed","cancelled","refunded"}
    if status not in valid:
        return json_error("Invalid order status")
    conn = db()
    row = conn.execute("SELECT id,email,customer_name FROM orders WHERE uuid=?", (uuid_value,)).fetchone()
    if not row:
        conn.close()
        return json_error("Order not found", 404)
    conn.execute("UPDATE orders SET status=? WHERE id=?", (status, row["id"]))
    conn.commit()
    conn.close()
    audit(admin, "status_update", "order", uuid_value, {"status": status})
    send_email(f"Order update — {status.replace('_',' ').title()}",
               f"Hi {row['customer_name']},\n\nYour order {uuid_value} is now: "
               f"{status.replace('_',' ').title()}.", row["email"])
    return jsonify({"ok": True})


@app.patch("/api/admin/sell/<uuid_value>/status")
def admin_sell_status(uuid_value):
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    data = request.get_json(silent=True) or {}
    status = data.get("status", "")
    valid = {"new","reviewing","offer_sent","accepted","declined","collected","completed"}
    if status not in valid:
        return json_error("Invalid sell status")
    conn = db()
    row = conn.execute("SELECT id,name,email FROM sell_requests WHERE uuid=?", (uuid_value,)).fetchone()
    if not row:
        conn.close()
        return json_error("Sell request not found", 404)
    offer_cents = data.get("offer")
    offer_note = data.get("offerNote", "").strip()
    if status == "offer_sent":
        try:
            offer_cents = int(float(offer_cents) * 100)
        except (TypeError, ValueError):
            return json_error("Offer amount is required")
        if offer_cents < 1:
            return json_error("Offer amount must be positive")
        conn.execute("""UPDATE sell_requests SET status=?,offer_cents=?,offer_note=? WHERE id=?""",
                     (status, offer_cents, offer_note, row["id"]))
    else:
        conn.execute("UPDATE sell_requests SET status=? WHERE id=?", (status, row["id"]))
    conn.commit()
    conn.close()
    audit(admin, "status_update", "sell", uuid_value, {"status": status})
    offer_text = f"\nOffer: R {offer_cents/100:.2f}\nNote: {offer_note}" if status == "offer_sent" else ""
    send_email("Furniture sell request update",
               f"Hi {row['name']},\n\nYour sell request status is now: "
               f"{status.replace('_',' ').title()}.{offer_text}", row["email"])
    return jsonify({"ok": True})


@app.patch("/api/admin/collections/<uuid_value>/status")
def admin_collection_status(uuid_value):
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    status = (request.get_json(silent=True) or {}).get("status", "")
    valid = {"requested","confirmed","scheduled","in_progress","completed","cancelled"}
    if status not in valid:
        return json_error("Invalid collection status")
    conn = db()
    row = conn.execute("SELECT id,name,email FROM collections WHERE uuid=?", (uuid_value,)).fetchone()
    if not row:
        conn.close()
        return json_error("Collection not found", 404)
    conn.execute("UPDATE collections SET status=? WHERE id=?", (status, row["id"]))
    conn.commit()
    conn.close()
    audit(admin, "status_update", "collection", uuid_value, {"status": status})
    send_email("Collection request update",
               f"Hi {row['name']},\n\nYour collection status is now: "
               f"{status.replace('_',' ').title()}.", row["email"])
    return jsonify({"ok": True})


@app.post("/api/admin/products")
def admin_create_product():
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    data = request.get_json(silent=True) or {}
    fields = ("name", "category", "price", "description", "image")
    if any(not str(data.get(k, "")).strip() for k in fields):
        return json_error("Complete all required product fields")
    try:
        price_cents = int(float(data["price"]) * 100)
        old_cents = int(float(data.get("oldPrice", 0) or 0) * 100)
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return json_error("Price and quantity must be numbers")
    if price_cents < 1 or quantity < 0:
        return json_error("Price must be positive and quantity cannot be negative")
    conn = db()
    cursor = conn.execute("""INSERT INTO products(name,category,price_cents,old_price_cents,stock_label,
                             quantity,description,image_url,active,created_at,updated_at)
                             VALUES(?,?,?,?,?,?,?,?,1,?,?)""",
                          (data["name"].strip(), data["category"].strip(), price_cents,
                           old_cents or None, data.get("stockLabel", "New").strip() or "New",
                           quantity, data["description"].strip(), data["image"].strip(), now(), now()))
    product_id = cursor.lastrowid
    conn.commit()
    conn.close()
    audit(admin, "create", "product", product_id, {"name": data["name"]})
    return jsonify({"id": product_id})


@app.put("/api/admin/products/<int:product_id>")
def admin_update_product(product_id):
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    data = request.get_json(silent=True) or {}
    try:
        price_cents = int(float(data["price"]) * 100)
        old_cents = int(float(data.get("oldPrice", 0) or 0) * 100)
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return json_error("Price and quantity must be numbers")
    if price_cents < 1 or quantity < 0:
        return json_error("Price must be positive and quantity cannot be negative")
    conn = db()
    row = conn.execute("SELECT id FROM products WHERE id=?", (product_id,)).fetchone()
    if not row:
        conn.close()
        return json_error("Product not found", 404)
    conn.execute("""UPDATE products SET name=?,category=?,price_cents=?,old_price_cents=?,
                    stock_label=?,quantity=?,description=?,image_url=?,active=?,updated_at=? WHERE id=?""",
                 (data["name"].strip(), data["category"].strip(), price_cents, old_cents or None,
                  data.get("stockLabel", "New").strip() or "New", quantity,
                  data["description"].strip(), data["image"].strip(),
                  int(data.get("active", 1)), now(), product_id))
    conn.commit()
    conn.close()
    audit(admin, "update", "product", product_id, {"name": data["name"]})
    return jsonify({"ok": True})


@app.delete("/api/admin/products/<int:product_id>")
def admin_delete_product(product_id):
    admin = require_admin()
    if not admin:
        return json_error("Administrator access required", 403)
    conn = db()
    row = conn.execute("SELECT id FROM products WHERE id=?", (product_id,)).fetchone()
    if not row:
        conn.close()
        return json_error("Product not found", 404)
    conn.execute("UPDATE products SET active=0,updated_at=? WHERE id=?", (now(), product_id))
    conn.commit()
    conn.close()
    audit(admin, "archive", "product", product_id)
    return jsonify({"ok": True})


@app.post("/api/customer/password")
def customer_password():
    user = current_user()
    if not user:
        return json_error("Sign in required", 401)
    data = request.get_json(silent=True) or {}
    current, new = data.get("current", ""), data.get("new", "")
    if len(new) < 8:
        return json_error("New password must be at least 8 characters")
    conn = db()
    row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
    if not row or not check_password_hash(row["password_hash"], current):
        conn.close()
        return json_error("Current password is incorrect", 401)
    conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                 (generate_password_hash(new), user["id"]))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")

import os
from datetime import datetime
import bcrypt
import smtplib
import secrets
from itsdangerous import URLSafeTimedSerializer, BadData
from email.message import EmailMessage
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from dotenv import load_dotenv
from db import get_connection

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")


app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
TYPES = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG"}


def save_image(file, folder, name):
    """Save a JPG or PNG under static/uploads/<folder>; return the filename or None."""
    head = file.stream.read(4) if file else b""
    ext = next((e for e, sig in TYPES.items() if head.startswith(sig)), None)
    if not ext:
        return None
    file.stream.seek(0)
    path = os.path.join(app.static_folder, "uploads", folder)
    os.makedirs(path, exist_ok=True)
    for old in TYPES:
        old_file = os.path.join(path, f"{name}.{old}")
        if os.path.exists(old_file):
            os.remove(old_file)
    file.save(os.path.join(path, f"{name}.{ext}"))
    return f"{name}.{ext}"


@app.template_global()
def book_image(book_id):
    for ext in TYPES:
        rel = f"uploads/books/{book_id}.{ext}"
        full = os.path.join(app.static_folder, rel)
        if os.path.exists(full):
            return url_for("static", filename=rel, v=int(os.path.getmtime(full)))


@app.errorhandler(413)
def too_large(_):
    flash("Image is too large (max 2 MB).", "error")
    return redirect(request.referrer or url_for("index"))


@app.context_processor
def nav_data():
    if not session.get("user_id"):
        return {"cart_count": 0, "unread": 0}
    row = run("SELECT COALESCE(SUM(quantity), 0) AS n FROM cart_items WHERE customer_id = %s",
              (session["user_id"],), one=True)
    unread = run("SELECT COUNT(*) AS n FROM notifications WHERE customer_id = %s AND is_read = FALSE",
                 (session["user_id"],), one=True)
    return {"cart_count": row["n"], "unread": unread["n"]}


def current_user(conn=None):
    user_id = session.get("user_id")
    if not user_id:
        return None
    own = conn is None
    conn = conn or get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, full_name, email, role, address, avatar_path FROM users WHERE user_id = %s",
                (user_id,),
            )
            return cur.fetchone()
    finally:
        if own:
            conn.close()


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    category_id = request.args.get("category_id", "").strip()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT category_id, name FROM categories ORDER BY name")
            categories = cur.fetchall()

            sql = """
                SELECT b.book_id, b.isbn, b.title, b.author, b.price, b.stock_qty,
                       b.reorder_level, b.is_active, c.name AS category_name, s.name AS supplier_name
                FROM books b
                JOIN categories c ON b.category_id = c.category_id
                JOIN suppliers s ON b.supplier_id = s.supplier_id
                WHERE b.is_active = TRUE
            """
            params = []
            if q:
                sql += " AND (b.title LIKE %s OR b.author LIKE %s OR b.isbn LIKE %s)"
                like = f"%{q}%"
                params.extend([like, like, like])
            if category_id.isdigit():
                sql += " AND b.category_id = %s"
                params.append(int(category_id))
            sql += " ORDER BY b.title"
            cur.execute(sql, params)
            books = cur.fetchall()
            cur.execute("SELECT book_id, AVG(rating) AS r FROM reviews GROUP BY book_id")
            ratings = {row["book_id"]: round(row["r"]) for row in cur.fetchall()}
        user = current_user(conn)
    finally:
        conn.close()
    return render_template(
        "catalog.html",
        user=user,
        books=books,
        ratings=ratings,
        categories=categories,
        q=q,
        category_id=category_id,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form["full_name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"].encode("utf-8")
        address = request.form.get("address", "").strip()
        if not email.endswith("@gmail.com"):
            flash("Please use a Gmail address.", "error")
            return redirect(url_for("register"))
        pw_hash = bcrypt.hashpw(password, bcrypt.gensalt()).decode("utf-8")

        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash, role, address)
                    VALUES (%s, %s, %s, 'CUSTOMER', %s)
                    """,
                    (full_name, email, pw_hash, address),
                )
            conn.commit()
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
        except Exception as exc:
            conn.rollback()
            flash(f"Registration failed: {exc}", "error")
        finally:
            conn.close()
    return render_template("register.html", user=current_user())


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"].encode("utf-8")
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM users WHERE email = %s", (email,))
                user = cur.fetchone()
        finally:
            conn.close()

        valid = False
        if user:
            stored = user["password_hash"].encode("utf-8")
            if stored.startswith(b"$2b$") or stored.startswith(b"$2a$"):
                try:
                    valid = bcrypt.checkpw(password, stored)
                except ValueError:
                    valid = False

        if not email.endswith("@gmail.com"):
            flash("Please log in with a Gmail address.", "error")
        elif user and valid:
            session["user_id"] = user["user_id"]
            flash("Logged in.", "success")
            return redirect(url_for("admin_dashboard" if user["role"] == "ADMIN" else "index"))
        if email.endswith("@gmail.com"):
            flash("Invalid email or password.", "error")
    return render_template("login.html", user=current_user())


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "success")
    return redirect(url_for("index"))


@app.route("/profile", methods=["GET", "POST"])
def profile():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        full_name = request.form["full_name"].strip()
        address = request.form.get("address", "").strip()
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET full_name = %s, address = %s WHERE user_id = %s",
                    (full_name, address, user["user_id"]),
                )
            conn.commit()
            flash("Profile updated.", "success")
        finally:
            conn.close()
        return redirect(url_for("profile"))
    with_stats = get_connection()
    try:
        with with_stats.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(total_amount), 0) AS total "
                "FROM orders WHERE customer_id = %s AND status = 'PAID'",
                (user["user_id"],),
            )
            stats = cur.fetchone()
    finally:
        with_stats.close()
    avatar = os.path.basename(user["avatar_path"] or "")
    return render_template("profile.html", user=user, stats=stats, avatar=avatar)


@app.route("/profile/avatar", methods=["POST"])
def upload_avatar():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    name = save_image(request.files.get("image"), "avatars", f"user{user['user_id']}")
    if not name:
        flash("Choose a JPG or PNG image.", "error")
        return redirect(url_for("profile"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET avatar_path = %s WHERE user_id = %s",
                (f"uploads/avatars/{name}", user["user_id"]),
            )
        conn.commit()
        flash("Photo updated.", "success")
    finally:
        conn.close()
    return redirect(url_for("profile"))


@app.route("/profile/password", methods=["POST"])
def change_password():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    old = request.form["old_password"].encode("utf-8")
    new = request.form["new_password"].encode("utf-8")
    if not 8 <= len(new) <= 72:
        flash("New password must be 8 to 72 characters.", "error")
        return redirect(url_for("profile"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE user_id = %s", (user["user_id"],))
            stored = cur.fetchone()["password_hash"].encode("utf-8")
            if not bcrypt.checkpw(old, stored):
                flash("Current password is wrong.", "error")
                return redirect(url_for("profile"))
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE user_id = %s",
                (bcrypt.hashpw(new, bcrypt.gensalt()).decode("utf-8"), user["user_id"]),
            )
        conn.commit()
        flash("Password changed.", "success")
    finally:
        conn.close()
    return redirect(url_for("profile"))


@app.route("/admin/<kind>/add", methods=["POST"])
def admin_add_name(kind):
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    if kind not in ("categories", "suppliers"):
        abort(404)
    name = request.form.get("name", "").strip()
    if not name:
        flash("Enter a name.", "error")
    elif run(f"SELECT 1 FROM {kind} WHERE name = %s", (name,), one=True):
        flash("This name already exists.", "error")
    else:
        run(f"INSERT INTO {kind} (name) VALUES (%s)", (name,))
        flash(f"{name} added.", "success")
    return redirect(url_for("admin_dashboard"))


STAGES = {
    "todo": "o.status = 'PAID' AND o.shipped_at IS NULL",
    "shipped": "o.status = 'PAID' AND o.shipped_at IS NOT NULL",
    "cancelled": "o.status = 'CANCELLED'",
}


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not sent or not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()):
            abort(400, "The form expired. Go back, refresh the page and try again.")


def reset_serializer():
    return URLSafeTimedSerializer(app.secret_key, salt="password-reset")


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        user = run("SELECT user_id, password_hash FROM users WHERE email = %s", (email,), one=True)
        sender, key = os.getenv("MAIL_USER"), os.getenv("MAIL_APP_PASSWORD")
        if user and sender and key:
            token = reset_serializer().dumps([user["user_id"], user["password_hash"][-12:]])
            link = os.getenv("APP_URL", "http://127.0.0.1:5000") + url_for("reset", token=token)
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = sender, email, "Sueños de Papel: reset your password"
            msg.set_content(f"لتغيير الباسورد افتح اللينك خلال 30 دقيقة:\nReset your password within 30 minutes:\n{link}")
            try:
                with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
                    server.login(sender, key)
                    server.send_message(msg)
            except (OSError, smtplib.SMTPException):
                app.logger.exception("Reset email failed")
        flash("If this email has an account, a reset link was sent.", "success")
        return redirect(url_for("login"))
    return render_template("forgot.html", user=None)


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    try:
        user_id, tail = reset_serializer().loads(token, max_age=1800)
    except BadData:
        user_id, tail = None, None
    row = run("SELECT password_hash FROM users WHERE user_id = %s", (user_id,), one=True)
    if not row or row["password_hash"][-12:] != tail:
        flash("This link is no longer valid. Request a new one.", "error")
        return redirect(url_for("forgot"))
    if request.method == "POST":
        new = request.form["password"].encode("utf-8")
        if 8 <= len(new) <= 72:
            run("UPDATE users SET password_hash = %s WHERE user_id = %s",
                (bcrypt.hashpw(new, bcrypt.gensalt()).decode("utf-8"), user_id))
            session.clear()
            flash("Password changed. Please log in.", "success")
            return redirect(url_for("login"))
        flash("Password must be 8 to 72 characters.", "error")
    return render_template("reset.html", user=None)


def notify(order_id, text):
    """Save an in-site notification, then try to email it."""
    row = run("SELECT u.user_id, u.email FROM orders o JOIN users u ON o.customer_id = u.user_id "
              "WHERE o.order_id = %s", (order_id,), one=True)
    run("INSERT INTO notifications (customer_id, message) VALUES (%s, %s)", (row["user_id"], text))
    sender, key = os.getenv("MAIL_USER"), os.getenv("MAIL_APP_PASSWORD")
    if not sender or not key:
        flash("Notification saved. Email is not set up.", "error")
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, row["email"], f"Sueños de Papel: order #{order_id}"
    msg.set_content(text)
    ar, _, en = text.partition("\n")
    msg.add_alternative(f"""\
<div style="background:#f3eadb;padding:24px;font-family:Arial,sans-serif;color:#4b2e1f;text-align:center">
  <div style="max-width:480px;margin:auto;background:#fffaf2;border-radius:16px;padding:24px">
    <img src="cid:logo" alt="Sueños de Papel" width="220" style="max-width:100%;border-radius:14px">
    <h2>Sueños de Papel ☕📚</h2>
    <p dir="rtl" style="font-size:18px">{ar}</p>
    <p style="font-size:16px">{en}</p>
  </div>
</div>""", subtype="html")
    with open(os.path.join(app.static_folder, "logo.jpg"), "rb") as logo:
        msg.get_payload()[1].add_related(logo.read(), "image", "jpeg", cid="<logo>")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
            server.login(sender, key)
            server.send_message(msg)
        flash("Email sent to the customer.", "success")
    except (OSError, smtplib.SMTPException) as exc:
        flash(f"Notification saved, but the email failed: {exc}", "error")


@app.route("/notifications")
def notifications():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    rows = run("SELECT message, is_read, created_at FROM notifications WHERE customer_id = %s "
               "ORDER BY notification_id DESC", (user["user_id"],))
    run("UPDATE notifications SET is_read = TRUE WHERE customer_id = %s", (user["user_id"],))
    return render_template("notifications.html", user=user, rows=rows)


@app.route("/admin/orders")
def admin_orders():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    stage = request.args.get("stage", "todo")
    if stage not in STAGES:
        stage = "todo"
    counts = {k: run(f"SELECT COUNT(*) AS n FROM orders o WHERE {v}", one=True)["n"]
              for k, v in STAGES.items()}
    q = request.args.get("q", "").strip().lstrip("#")
    where, args = STAGES[stage], ()
    if q.isdigit():
        where, args, stage = "o.order_id = %s", (int(q),), ""
    elif q:
        where, args, stage = "u.full_name LIKE %s", (f"%{q}%",), ""
    orders = run(
        "SELECT o.status, o.order_id, o.total_amount, o.created_at, o.shipped_at, u.full_name, u.address "
        f"FROM orders o JOIN users u ON o.customer_id = u.user_id WHERE {where} "
        "ORDER BY o.created_at", args
    )
    for o in orders:
        o["lines"] = run(
            "SELECT b.title, oi.quantity FROM order_items oi "
            "JOIN books b ON oi.book_id = b.book_id WHERE oi.order_id = %s",
            (o["order_id"],),
        )
    return render_template("admin_orders.html", user=user, orders=orders, stage=stage, counts=counts, q=q)


@app.route("/admin/orders/<int:order_id>/<action>", methods=["POST"])
def admin_order_action(order_id, action):
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    if action not in ("ship", "cancel"):
        abort(404)
    message = None
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT status, shipped_at, promo_id FROM orders WHERE order_id = %s FOR UPDATE",
                        (order_id,))
            order = cur.fetchone()
            if not order or order["status"] != "PAID" or order["shipped_at"]:
                flash("This order was already handled.", "error")
            elif action == "ship":
                cur.execute("UPDATE orders SET shipped_at = NOW() WHERE order_id = %s", (order_id,))
                flash(f"Order #{order_id} handed to shipping.", "success")
                message = (f"طلبك رقم {order_id} جهز واتسلم لشركة الشحن ☕📚\n"
                           f"Your order #{order_id} is ready and with the shipping company.")
            else:
                cur.execute("UPDATE orders SET status = 'CANCELLED' WHERE order_id = %s", (order_id,))
                cur.execute(
                    "UPDATE books b JOIN (SELECT book_id, SUM(quantity) AS q FROM order_items "
                    "WHERE order_id = %s GROUP BY book_id) i ON b.book_id = i.book_id "
                    "SET b.stock_qty = b.stock_qty + i.q", (order_id,))
                if order["promo_id"]:
                    cur.execute("UPDATE promo_codes SET used_count = used_count - 1 "
                                "WHERE promo_id = %s AND used_count > 0", (order["promo_id"],))
                flash(f"Order #{order_id} cancelled and books returned to stock.", "success")
                message = f"تم إلغاء طلبك رقم {order_id}.\nYour order #{order_id} has been cancelled."
        conn.commit()
        if message:
            notify(order_id, message)
    except Exception as exc:
        conn.rollback()
        flash(f"Order update failed: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_orders"))


@app.route("/admin/books/image", methods=["POST"])
def admin_book_image():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    book_id = int(request.form["book_id"])
    if save_image(request.files.get("image"), "books", book_id):
        flash("Book image saved.", "success")
    else:
        flash("Choose a JPG or PNG image.", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/cart")
def view_cart():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.cart_item_id, c.quantity, b.book_id, b.title, b.price, b.stock_qty
                FROM cart_items c
                JOIN books b ON c.book_id = b.book_id
                WHERE c.customer_id = %s
                """,
                (user["user_id"],),
            )
            items = cur.fetchall()
    finally:
        conn.close()
    subtotal = sum(float(i["price"]) * i["quantity"] for i in items)
    code = request.args.get("promo", "").strip().upper()
    discount = 0.0
    if code:
        promo = run(
            "SELECT discount_pct FROM promo_codes WHERE code = %s AND is_active = TRUE "
            "AND used_count < max_uses AND (expires_at IS NULL OR expires_at >= %s)",
            (code, datetime.now()), one=True,
        )
        if promo:
            discount = round(subtotal * float(promo["discount_pct"]) / 100, 2)
        else:
            flash("This promo code is not valid.", "error")
            code = ""
    return render_template("cart.html", user=user, items=items, subtotal=subtotal,
                           code=code, discount=discount)


@app.route("/cart/add/<int:book_id>", methods=["POST"])
def add_to_cart(book_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    qty = max(1, int(request.form.get("quantity", 1)))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cart_items (customer_id, book_id, quantity)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE quantity = quantity + VALUES(quantity)
                """,
                (user["user_id"], book_id, qty),
            )
        conn.commit()
        flash("Added to cart.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not add to cart: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("view_cart"))


@app.route("/cart/update/<int:cart_item_id>", methods=["POST"])
def update_cart_item(cart_item_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    qty = int(request.form.get("quantity", 1))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if qty <= 0:
                cur.execute(
                    "DELETE FROM cart_items WHERE cart_item_id = %s AND customer_id = %s",
                    (cart_item_id, user["user_id"]),
                )
            else:
                cur.execute(
                    "UPDATE cart_items SET quantity = %s WHERE cart_item_id = %s AND customer_id = %s",
                    (qty, cart_item_id, user["user_id"]),
                )
        conn.commit()
    finally:
        conn.close()
    return redirect(url_for("view_cart"))


@app.route("/checkout", methods=["POST"])
def checkout():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    promo_code = request.form.get("promo_code", "").strip().upper()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            conn.begin()
            cur.execute(
                """
                SELECT c.book_id, c.quantity, b.price, b.stock_qty, b.is_active
                FROM cart_items c
                JOIN books b ON c.book_id = b.book_id
                WHERE c.customer_id = %s
                FOR UPDATE
                """,
                (user["user_id"],),
            )
            items = cur.fetchall()
            if not items:
                raise ValueError("Cart is empty.")

            subtotal = 0.0
            for item in items:
                if not item["is_active"] or item["stock_qty"] < item["quantity"]:
                    raise ValueError("Insufficient stock for one or more books.")
                subtotal += float(item["price"]) * item["quantity"]

            promo_id = None
            discount_amount = 0.0
            if promo_code:
                cur.execute(
                    """
                    SELECT promo_id, discount_pct, max_uses, used_count, expires_at
                    FROM promo_codes
                    WHERE code = %s AND is_active = TRUE
                    FOR UPDATE
                    """,
                    (promo_code,),
                )
                promo = cur.fetchone()
                expired = promo and promo["expires_at"] and promo["expires_at"] < datetime.now()
                if not promo or expired or promo["used_count"] >= promo["max_uses"]:
                    raise ValueError("Invalid, expired, or exhausted promo code.")
                promo_id = promo["promo_id"]
                discount_amount = round(subtotal * (float(promo["discount_pct"]) / 100.0), 2)
                cur.execute(
                    "UPDATE promo_codes SET used_count = used_count + 1 WHERE promo_id = %s",
                    (promo_id,),
                )

            total_amount = round(subtotal - discount_amount, 2)
            cur.execute(
                """
                INSERT INTO orders (customer_id, promo_id, subtotal, discount_amount, total_amount, status)
                VALUES (%s, %s, %s, %s, %s, 'PAID')
                """,
                (user["user_id"], promo_id, subtotal, discount_amount, total_amount),
            )
            order_id = cur.lastrowid

            for item in items:
                cur.execute(
                    """
                    INSERT INTO order_items (order_id, book_id, quantity, unit_price)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (order_id, item["book_id"], item["quantity"], item["price"]),
                )
                cur.execute(
                    "UPDATE books SET stock_qty = stock_qty - %s WHERE book_id = %s",
                    (item["quantity"], item["book_id"]),
                )

            cur.execute("DELETE FROM cart_items WHERE customer_id = %s", (user["user_id"],))
            conn.commit()
            return redirect(url_for("order_page", order_id=order_id, new=1))
    except Exception as exc:
        conn.rollback()
        flash(f"Checkout failed (rolled back): {exc}", "error")
        return redirect(url_for("view_cart"))
    finally:
        conn.close()


@app.route("/orders")
def orders():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT o.order_id, o.subtotal, o.discount_amount, o.total_amount, o.status, o.created_at, o.shipped_at,
                       p.code AS promo_code
                FROM orders o
                LEFT JOIN promo_codes p ON o.promo_id = p.promo_id
                WHERE o.customer_id = %s
                ORDER BY o.created_at DESC
                """,
                (user["user_id"],),
            )
            user_orders = cur.fetchall()
    finally:
        conn.close()
    return render_template("orders.html", user=user, orders=user_orders)


@app.route("/admin")
def admin_dashboard():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT category_id, name FROM categories ORDER BY name")
            categories = cur.fetchall()
            cur.execute("SELECT supplier_id, name FROM suppliers ORDER BY name")
            suppliers = cur.fetchall()
            cur.execute(
                """
                SELECT b.*, c.name AS category_name, s.name AS supplier_name
                FROM books b
                JOIN categories c ON b.category_id = c.category_id
                JOIN suppliers s ON b.supplier_id = s.supplier_id
                ORDER BY b.book_id
                """
            )
            books = cur.fetchall()
            cur.execute("SELECT * FROM promo_codes ORDER BY promo_id DESC")
            promos = cur.fetchall()
            cur.execute(
                """
                SELECT so.*, s.name AS supplier_name
                FROM supplier_orders so
                JOIN suppliers s ON so.supplier_id = s.supplier_id
                ORDER BY so.sup_order_id DESC
                """
            )
            supplier_orders = cur.fetchall()
    finally:
        conn.close()
    edit_id = request.args.get("edit", type=int)
    return render_template(
        "admin_dashboard.html",
        edit=next((b for b in books if b["book_id"] == edit_id), None),
        user=user,
        categories=categories,
        suppliers=suppliers,
        books=books,
        promos=promos,
        supplier_orders=supplier_orders,
    )


@app.route("/admin/books/save", methods=["POST"])
def admin_save_book():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    book_id = request.form.get("book_id", "").strip()
    isbn = request.form["isbn"].strip()
    title = request.form["title"].strip()
    author = request.form["author"].strip()
    category_id = int(request.form["category_id"])
    supplier_id = int(request.form["supplier_id"])
    price = float(request.form["price"])
    stock_qty = int(request.form["stock_qty"])
    reorder_level = int(request.form["reorder_level"])

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if book_id.isdigit():
                cur.execute(
                    """
                    UPDATE books
                    SET isbn=%s, title=%s, author=%s, category_id=%s, supplier_id=%s,
                        price=%s, stock_qty=%s, reorder_level=%s
                    WHERE book_id=%s
                    """,
                    (isbn, title, author, category_id, supplier_id, price, stock_qty, reorder_level, int(book_id)),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO books (isbn, title, author, category_id, supplier_id, price, stock_qty, reorder_level)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (isbn, title, author, category_id, supplier_id, price, stock_qty, reorder_level),
                )
        conn.commit()
        flash("Book saved.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Book save failed: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/supplier-orders/create", methods=["POST"])
def admin_create_supplier_order():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    supplier_id = int(request.form["supplier_id"])
    book_id = int(request.form["book_id"])
    quantity = int(request.form["quantity"])
    unit_cost = float(request.form["unit_cost"])

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            conn.begin()
            cur.execute(
                "INSERT INTO supplier_orders (supplier_id, status) VALUES (%s, 'PENDING')",
                (supplier_id,),
            )
            sup_order_id = cur.lastrowid
            cur.execute(
                """
                INSERT INTO supplier_order_items (sup_order_id, book_id, quantity, unit_cost)
                VALUES (%s, %s, %s, %s)
                """,
                (sup_order_id, book_id, quantity, unit_cost),
            )
        conn.commit()
        flash(f"Supplier order #{sup_order_id} created.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Supplier order failed: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/supplier-orders/<int:sup_order_id>/confirm", methods=["POST"])
def admin_confirm_supplier_order(sup_order_id):
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE supplier_orders
                SET status = 'CONFIRMED', confirmed_at = NOW()
                WHERE sup_order_id = %s AND status = 'PENDING'
                """,
                (sup_order_id,),
            )
        conn.commit()
        flash("Supplier order confirmed; stock updated by trigger.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Confirm failed: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/promos/create", methods=["POST"])
def admin_create_promo():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    code = request.form["code"].strip().upper()
    discount_pct = float(request.form["discount_pct"])
    max_uses = int(request.form["max_uses"])
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO promo_codes (code, discount_pct, max_uses) VALUES (%s, %s, %s)",
                (code, discount_pct, max_uses),
            )
        conn.commit()
        flash("Promo code created.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Promo creation failed: {exc}", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/reports")
def admin_reports():
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS orders_count, COALESCE(SUM(total_amount), 0) AS total_sales
                FROM orders WHERE status = 'PAID'
                """
            )
            sales_summary = cur.fetchone()

            cur.execute(
                """
                SELECT u.full_name, u.email, COUNT(o.order_id) AS orders_count, SUM(o.total_amount) AS total_spent
                FROM users u
                JOIN orders o ON u.user_id = o.customer_id
                WHERE o.status = 'PAID'
                GROUP BY u.user_id
                ORDER BY total_spent DESC
                """
            )
            top_customers = cur.fetchall()

            cur.execute(
                """
                SELECT b.title, SUM(oi.quantity) AS units_sold, SUM(oi.quantity * oi.unit_price) AS revenue
                FROM order_items oi
                JOIN books b ON oi.book_id = b.book_id
                JOIN orders o ON oi.order_id = o.order_id
                WHERE o.status = 'PAID'
                GROUP BY b.book_id
                ORDER BY units_sold DESC
                """
            )
            best_sellers = cur.fetchall()

            cur.execute(
                """
                SELECT so.sup_order_id, s.name AS supplier_name, so.created_at
                FROM supplier_orders so
                JOIN suppliers s ON so.supplier_id = s.supplier_id
                WHERE so.status = 'PENDING'
                """
            )
            pending_supplier_orders = cur.fetchall()

            cur.execute(
                "SELECT code, discount_pct, used_count, max_uses, is_active FROM promo_codes ORDER BY used_count DESC"
            )
            promo_usage = cur.fetchall()
    finally:
        conn.close()
    return render_template(
        "admin_reports.html",
        user=user,
        sales_summary=sales_summary,
        top_customers=top_customers,
        best_sellers=best_sellers,
        pending_supplier_orders=pending_supplier_orders,
        promo_usage=promo_usage,
    )


def run(sql, args=(), one=False):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            result = cur.fetchone() if one else cur.fetchall()
        conn.commit()
        return result
    finally:
        conn.close()


def upgrade_db():
    if not run("SHOW COLUMNS FROM books LIKE 'description'"):
        run("ALTER TABLE books ADD COLUMN description TEXT NULL")
    if not run("SHOW COLUMNS FROM orders LIKE 'shipped_at'"):
        run("ALTER TABLE orders ADD COLUMN shipped_at DATETIME NULL")
    run("""CREATE TABLE IF NOT EXISTS notifications (
        notification_id INT AUTO_INCREMENT PRIMARY KEY,
        customer_id INT NOT NULL, message VARCHAR(255) NOT NULL,
        is_read BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (customer_id) REFERENCES users(user_id) ON DELETE CASCADE)""")
    run("""CREATE TABLE IF NOT EXISTS wishlist (
        customer_id INT NOT NULL, book_id INT NOT NULL,
        PRIMARY KEY (customer_id, book_id),
        FOREIGN KEY (customer_id) REFERENCES users(user_id) ON DELETE CASCADE,
        FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE)""")
    run("""CREATE TABLE IF NOT EXISTS reviews (
        customer_id INT NOT NULL, book_id INT NOT NULL,
        rating TINYINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
        comment VARCHAR(500),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (customer_id, book_id),
        FOREIGN KEY (customer_id) REFERENCES users(user_id) ON DELETE CASCADE,
        FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE)""")


@app.route("/book/<int:book_id>")
def book_page(book_id):
    user = current_user()
    admin = bool(user and user["role"] == "ADMIN")
    book = run(
        "SELECT b.*, c.name AS category_name FROM books b "
        "JOIN categories c ON b.category_id = c.category_id WHERE b.book_id = %s",
        (book_id,), one=True,
    )
    if not book or not (book["is_active"] or admin):
        abort(404)
    reviews = run(
        "SELECT r.rating, r.comment, u.full_name FROM reviews r "
        "JOIN users u ON r.customer_id = u.user_id WHERE r.book_id = %s ORDER BY r.created_at DESC",
        (book_id,),
    )
    average = sum(r["rating"] for r in reviews) / len(reviews) if reviews else None
    wished = bool(user and run(
        "SELECT 1 FROM wishlist WHERE customer_id = %s AND book_id = %s",
        (user["user_id"], book_id), one=True,
    ))
    return render_template("book.html", user=user, b=book, reviews=reviews, average=average, wished=wished)


@app.route("/book/<int:book_id>/review", methods=["POST"])
def add_review(book_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    rating = request.form.get("rating", type=int)
    if rating in range(1, 6):
        run(
            "REPLACE INTO reviews (customer_id, book_id, rating, comment) VALUES (%s, %s, %s, %s)",
            (user["user_id"], book_id, rating, request.form.get("comment", "").strip()[:500]),
        )
        flash("Review saved.", "success")
    return redirect(url_for("book_page", book_id=book_id))


@app.route("/book/<int:book_id>/wishlist", methods=["POST"])
def toggle_wishlist(book_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    key = (user["user_id"], book_id)
    if run("SELECT 1 FROM wishlist WHERE customer_id = %s AND book_id = %s", key, one=True):
        run("DELETE FROM wishlist WHERE customer_id = %s AND book_id = %s", key)
    else:
        run("INSERT INTO wishlist (customer_id, book_id) VALUES (%s, %s)", key)
    return redirect(url_for("book_page", book_id=book_id))


@app.route("/wishlist")
def wishlist():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    books = run(
        "SELECT b.book_id, b.title, b.author, b.price FROM wishlist w "
        "JOIN books b ON w.book_id = b.book_id WHERE w.customer_id = %s AND b.is_active = TRUE",
        (user["user_id"],),
    )
    return render_template("wishlist.html", user=user, books=books)


@app.route("/orders/<int:order_id>")
def order_page(order_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    order = run(
        "SELECT * FROM orders WHERE order_id = %s AND customer_id = %s",
        (order_id, user["user_id"]), one=True,
    )
    if not order:
        abort(404)
    items = run(
        "SELECT b.title, oi.quantity, oi.unit_price FROM order_items oi "
        "JOIN books b ON oi.book_id = b.book_id WHERE oi.order_id = %s",
        (order_id,),
    )
    return render_template("order.html", user=user, order=order, items=items)


@app.route("/admin/books/<int:book_id>/<action>", methods=["POST"])
def admin_edit_book(book_id, action):
    user = current_user()
    if not user or user["role"] != "ADMIN":
        return redirect(url_for("login"))
    if action == "toggle":
        run("UPDATE books SET is_active = NOT is_active WHERE book_id = %s", (book_id,))
    elif action == "description":
        run("UPDATE books SET description = %s WHERE book_id = %s",
            (request.form.get("description", "").strip(), book_id))
        flash("Description saved.", "success")
        return redirect(url_for("book_page", book_id=book_id))
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    upgrade_db()
    app.run(debug=True)
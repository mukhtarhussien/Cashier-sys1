from datetime import datetime
from pathlib import Path
import sqlite3

from flask import Flask, flash, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "dukkani.db"
app = Flask(__name__)
app.secret_key = "local-cashier-change-this-key"


def format_date_en(value):
    parsed = datetime.fromisoformat(value)
    date_part = f"{parsed.year:04d}/{parsed.month:02d}/{parsed.day:02d}"
    return f"{date_part} {parsed.hour:02d}:{parsed.minute:02d}"


app.add_template_filter(format_date_en, "date_en")


def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with connect_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY,
                barcode TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                price INTEGER NOT NULL CHECK(price >= 0),
                stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
                stock_tracked INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY,
                customer TEXT,
                payment_type TEXT NOT NULL CHECK(payment_type IN ('paid', 'debt')),
                debt_settled INTEGER NOT NULL DEFAULT 0,
                total INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS invoice_items (
                id INTEGER PRIMARY KEY,
                invoice_id INTEGER NOT NULL REFERENCES invoices(id),
                product_id INTEGER NOT NULL REFERENCES products(id),
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(products)")}
        if "stock_tracked" not in columns:
            db.execute("ALTER TABLE products ADD COLUMN stock_tracked INTEGER NOT NULL DEFAULT 1")
        invoice_columns = {row[1] for row in db.execute("PRAGMA table_info(invoices)")}
        if "debt_settled" not in invoice_columns:
            db.execute("ALTER TABLE invoices ADD COLUMN debt_settled INTEGER NOT NULL DEFAULT 0")
    with connect_db() as db:
        barcode_column = next(row for row in db.execute("PRAGMA table_info(products)") if row[1] == "barcode")
        if barcode_column[3]:
            db.execute("PRAGMA foreign_keys=OFF")
            db.executescript("""
                BEGIN;
                CREATE TABLE products_new (
                    id INTEGER PRIMARY KEY,
                    barcode TEXT UNIQUE,
                    name TEXT NOT NULL,
                    price INTEGER NOT NULL CHECK(price >= 0),
                    stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
                    stock_tracked INTEGER NOT NULL DEFAULT 1
                );
                INSERT INTO products_new(id,barcode,name,price,stock,stock_tracked)
                    SELECT id,barcode,name,price,stock,stock_tracked FROM products;
                DROP TABLE products;
                ALTER TABLE products_new RENAME TO products;
                COMMIT;
            """)
            db.execute("PRAGMA foreign_keys=ON")


@app.get("/")
def home():
    with connect_db() as db:
        invoices = db.execute("SELECT * FROM invoices ORDER BY id DESC LIMIT 12").fetchall()
        debt_total = db.execute("SELECT COALESCE(SUM(total), 0) FROM invoices WHERE payment_type='debt' AND debt_settled=0").fetchone()[0]
    return render_template("home.html", invoices=invoices, debt_total=debt_total)


@app.route("/products", methods=["GET", "POST"])
def products():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        barcode = request.form.get("barcode", "").strip() or None
        try:
            price, stock = int(request.form.get("price", "")), int(request.form.get("stock", ""))
            if not name or price < 0 or stock < 0:
                raise ValueError
            with connect_db() as db:
                db.execute("INSERT INTO products(barcode,name,price,stock,stock_tracked) VALUES(?,?,?,?,1)",
                           (barcode, name, price, stock))
                db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                           ("إضافة مادة", f"{name}، سعرها {price} دينار، مخزونها {stock}", datetime.now().isoformat(timespec="seconds")))
            flash("انضافت المادة")
        except (ValueError, sqlite3.IntegrityError):
            flash("تأكد من الاسم والباركود والسعر والكمية")
        return redirect(url_for("products"))
    with connect_db() as db:
        rows = db.execute("SELECT * FROM products ORDER BY name").fetchall()
    return render_template("products.html", products=rows)


@app.post("/products/<int:product_id>/update")
def update_product(product_id):
    try:
        price = int(request.form.get("price", ""))
        stock = int(request.form.get("stock", ""))
        if price < 0 or stock < 0:
            raise ValueError
        with connect_db() as db:
            old = db.execute("SELECT name,price,stock FROM products WHERE id=?", (product_id,)).fetchone()
            if old is None:
                flash("المادة مو موجودة")
            else:
                db.execute("UPDATE products SET price=?,stock=?,stock_tracked=1 WHERE id=?", (price, stock, product_id))
                changes = []
                if old["price"] != price: changes.append(f"السعر {old['price']} ← {price}")
                if old["stock"] != stock: changes.append(f"المخزون {old['stock']} ← {stock}")
                if changes:
                    db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                               ("تعديل مادة", f"{old['name']}: " + "، ".join(changes), datetime.now().isoformat(timespec="seconds")))
                flash("انحفظت التغييرات")
    except ValueError:
        flash("السعر والكمية لازم يكونن أرقام موجبة")
    return redirect(url_for("products"))


@app.get("/sell")
def sell():
    return render_template("sell.html")


@app.get("/api/product/<barcode>")
def product_by_barcode(barcode):
    with connect_db() as db:
        product = db.execute("SELECT id, barcode, name, price, stock FROM products WHERE barcode=?", (barcode,)).fetchone()
    if product is None:
        return {"error": "المادة غير موجودة"}, 404
    return dict(product)


@app.get("/api/products/search")
def search_products():
    query = request.args.get("q", "").strip()
    if len(query) < 2:
        return []
    with connect_db() as db:
        products = db.execute(
            "SELECT id, barcode, name, price, stock, stock_tracked FROM products "
            "WHERE barcode=? OR name LIKE ? ORDER BY name LIMIT 12",
            (query, f"%{query}%"),
        ).fetchall()
    return [dict(product) for product in products]


@app.post("/checkout")
def checkout():
    items = request.get_json(silent=True) or {}
    lines = items.get("items", [])
    payment_type = items.get("payment_type")
    customer = (items.get("customer") or "").strip()
    if not lines or payment_type not in ("paid", "debt"):
        return {"error": "الفاتورة أو طريقة الدفع غير صحيحة"}, 400
    if payment_type == "debt" and not customer:
        return {"error": "اسم الزبون مطلوب للبيع بالدين"}, 400

    try:
        with connect_db() as db:
            checked = []
            total = 0
            for line in lines:
                qty = int(line.get("quantity", 0))
                if qty < 1:
                    db.rollback()
                    return {"error": "الكمية لازم تكون واحد أو أكثر"}, 400
                if line.get("id") is None:
                    name = str(line.get("name", "")).strip()
                    price = int(line.get("price", -1))
                    if not name or price < 0:
                        db.rollback()
                        return {"error": "اكتب اسم المادة وسعرها"}, 400
                    product = db.execute("SELECT * FROM products WHERE lower(name)=lower(?)", (name,)).fetchone()
                    if product is None:
                        created = db.execute(
                            "INSERT INTO products(barcode,name,price,stock,stock_tracked) VALUES(NULL,?,?,0,0)",
                            (name, price),
                        )
                        product = db.execute("SELECT * FROM products WHERE id=?", (created.lastrowid,)).fetchone()
                        db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                                   ("إضافة مادة من البيع", f"{name} بسعر {price} دينار", datetime.now().isoformat(timespec="seconds")))
                else:
                    product = db.execute("SELECT * FROM products WHERE id=?", (line.get("id"),)).fetchone()
                if product is None or (product["stock_tracked"] and product["stock"] < qty):
                    db.rollback()
                    return {"error": "المادة غير موجودة أو الكمية بالمخزون غير كافية"}, 400
                checked.append((product, qty))
                total += product["price"] * qty
            cur = db.execute("INSERT INTO invoices(customer,payment_type,total,created_at) VALUES(?,?,?,?)",
                             (customer or None, payment_type, total, datetime.now().isoformat(timespec="seconds")))
            invoice_id = cur.lastrowid
            for product, qty in checked:
                db.execute("INSERT INTO invoice_items(invoice_id,product_id,product_name,quantity,unit_price) VALUES(?,?,?,?,?)",
                           (invoice_id, product["id"], product["name"], qty, product["price"]))
                if product["stock_tracked"]:
                    db.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, product["id"]))
            db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                       ("بيع", f"فاتورة رقم {invoice_id} بمبلغ {total} دينار", datetime.now().isoformat(timespec="seconds")))
        return {"ok": True, "invoice_id": invoice_id, "total": total}
    except (ValueError, TypeError):
        return {"error": "بيانات الكمية غير صحيحة"}, 400


@app.get("/debts")
def debts():
    with connect_db() as db:
        invoices = db.execute("SELECT * FROM invoices WHERE payment_type='debt' ORDER BY id DESC").fetchall()
    return render_template("list.html", title="الديون", invoices=invoices)


@app.post("/debts/<int:invoice_id>/settle")
def settle_debt(invoice_id):
    with connect_db() as db:
        invoice = db.execute("SELECT customer,total,debt_settled FROM invoices WHERE id=? AND payment_type='debt'", (invoice_id,)).fetchone()
        if invoice is None:
            flash("الفاتورة مو موجودة")
        elif invoice["debt_settled"]:
            flash("هذا الدين مسدد من قبل")
        else:
            db.execute("UPDATE invoices SET debt_settled=1 WHERE id=?", (invoice_id,))
            db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                       ("تسديد دين", f"الفاتورة رقم {invoice_id}، الزبون {invoice['customer'] or '—'}، المبلغ {invoice['total']} دينار", datetime.now().isoformat(timespec="seconds")))
            flash("تسجل استلام الفلوس، والدين صار مسدد")
    return redirect(url_for("debts"))


@app.route("/debts/<int:invoice_id>", methods=["GET", "POST"])
def debt_status(invoice_id):
    with connect_db() as db:
        invoice = db.execute("SELECT * FROM invoices WHERE id=? AND payment_type='debt'", (invoice_id,)).fetchone()
        if invoice is None:
            flash("الفاتورة مو موجودة")
            return redirect(url_for("debts"))
        if request.method == "POST":
            settled = request.form.get("status")
            if settled not in ("paid", "unpaid"):
                flash("اختار حالة الدين")
            else:
                next_value = int(settled == "paid")
                if next_value != invoice["debt_settled"]:
                    db.execute("UPDATE invoices SET debt_settled=? WHERE id=?", (next_value, invoice_id))
                    db.execute("INSERT INTO activity_log(action,details,created_at) VALUES(?,?,?)",
                               ("تغيير حالة دين", f"الفاتورة رقم {invoice_id}: {'مسدد' if next_value else 'غير مسدد'}", datetime.now().isoformat(timespec="seconds")))
                flash("انحفظت حالة الدين")
                return redirect(url_for("debts"))
    return render_template("debt_status.html", invoice=invoice)


@app.get("/activity")
def activity():
    with connect_db() as db:
        entries = db.execute("SELECT * FROM activity_log ORDER BY id DESC LIMIT 100").fetchall()
    return render_template("activity.html", entries=entries)


@app.get("/report")
def report():
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    invoices = []
    total = paid = debt = 0
    error = ""
    if start and end:
        try:
            start_date = datetime.strptime(start, "%Y/%m/%d").date()
            end_date = datetime.strptime(end, "%Y/%m/%d").date()
            if start_date.strftime("%Y/%m/%d") != start or end_date.strftime("%Y/%m/%d") != end:
                raise ValueError
            if end_date < start_date:
                error = "تاريخ النهاية لازم يكون بعد تاريخ البداية"
            else:
                with connect_db() as db:
                    invoices = db.execute("SELECT * FROM invoices WHERE date(created_at) BETWEEN date(?) AND date(?) ORDER BY id", (start_date.isoformat(), end_date.isoformat())).fetchall()
                total = sum(row["total"] for row in invoices)
                paid = sum(row["total"] for row in invoices if row["payment_type"] == "paid" or row["debt_settled"])
                debt = total - paid
        except ValueError:
            error = "اكتب التاريخ بهالصيغة: سنة/شهر/يوم، مثال 2026/12/21"
    elif start or end:
        error = "اكتب تاريخ البداية والنهاية"
    return render_template("report.html", start=start, end=end, invoices=invoices, total=total, paid=paid, debt=debt, error=error)


init_db()

if __name__ == "__main__":
    from waitress import serve
    serve(app, host="127.0.0.1", port=5000)

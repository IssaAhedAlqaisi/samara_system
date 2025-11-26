from flask import Flask, render_template, request, redirect, url_for
import sqlite3
from datetime import datetime
import random

app = Flask(__name__)

DB_NAME = "samara.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    # العملاء
    cur.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            location TEXT,
            phone TEXT,
            notes TEXT
        )
    """)

    # المركبات
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            water_m3 REAL,
            notes TEXT
        )
    """)

    # السائقين
    cur.execute("""
        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            notes TEXT,
            vehicle_id INTEGER,
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )
    """)

    # أنواع المصاريف
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expense_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
    """)

    # المصاريف
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            expense_type_id INTEGER,
            receiver TEXT,
            amount REAL NOT NULL,
            description TEXT,
            FOREIGN KEY(expense_type_id) REFERENCES expense_types(id)
        )
    """)

    # الإيرادات (مع حقل حجم النقلة trip_volume)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS revenues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            customer_id INTEGER,
            vehicle_id INTEGER,
            amount REAL NOT NULL,
            payment_type TEXT,   -- cash / card / credit
            trip_volume REAL,
            description TEXT,
            FOREIGN KEY(customer_id) REFERENCES customers(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )
    """)

    # تتبع العدادات
    cur.execute("""
        CREATE TABLE IF NOT EXISTS odometer_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            vehicle_id INTEGER NOT NULL,
            driver_id INTEGER,
            start_meter REAL NOT NULL,
            end_meter REAL NOT NULL,
            distance REAL NOT NULL,
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
            FOREIGN KEY(driver_id) REFERENCES drivers(id)
        )
    """)

    # الفواتير
    cur.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT NOT NULL UNIQUE,
            customer_id INTEGER,
            date TEXT NOT NULL,
            volume REAL,
            amount REAL,
            notes TEXT,
            FOREIGN KEY(customer_id) REFERENCES customers(id)
        )
    """)

    conn.commit()
    conn.close()


with app.app_context():
    init_db()


def generate_invoice_no():
    """رقم فاتورة يبدأ بـ 01 ثم 6 أرقام عشوائية، ويتأكد إنه مش مكرر في قاعدة البيانات"""
    conn = get_db()
    cur = conn.cursor()
    while True:
        rnd = random.randint(0, 999999)          # من 000000 إلى 999999
        inv_no = f"01{rnd:06d}"                  # مثال: 01004587
        cur.execute("SELECT 1 FROM invoices WHERE invoice_no = ?", (inv_no,))
        if cur.fetchone() is None:
            conn.close()
            return inv_no


# ======================
#   الصفحة الرئيسية
# ======================
@app.route("/", methods=["GET", "POST"])
def home():
    conn = get_db()
    cur = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")

    if request.method == "POST":
        form_type = request.form.get("form_type")

        # إضافة إيراد يومي
        if form_type == "add_revenue":
            date_val = request.form.get("date") or today
            amount = request.form.get("amount")
            customer_id = request.form.get("customer_id") or None
            vehicle_id = request.form.get("vehicle_id") or None
            payment_type = request.form.get("payment_type") or "cash"
            trip_volume = request.form.get("trip_volume") or None
            description = request.form.get("description")

            cur.execute("""
                INSERT INTO revenues (date, customer_id, vehicle_id, amount, payment_type, trip_volume, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (date_val, customer_id, vehicle_id, amount, payment_type, trip_volume, description))
            conn.commit()

        # إضافة مصروف يومي
        elif form_type == "add_expense":
            date_val = request.form.get("date") or today
            amount = request.form.get("amount")
            expense_type_id = request.form.get("expense_type_id") or None
            receiver = request.form.get("receiver")
            description = request.form.get("description")

            cur.execute("""
                INSERT INTO expenses (date, expense_type_id, receiver, amount, description)
                VALUES (?, ?, ?, ?, ?)
            """, (date_val, expense_type_id, receiver, amount, description))
            conn.commit()

        conn.close()
        return redirect(url_for("home"))

    # بيانات القوائم المنسدلة
    cur.execute("SELECT * FROM customers ORDER BY name")
    customers = cur.fetchall()

    cur.execute("SELECT * FROM vehicles ORDER BY name")
    vehicles = cur.fetchall()

    cur.execute("SELECT * FROM expense_types ORDER BY name")
    expense_types = cur.fetchall()

    # أحجام النقلات (من جدول المركبات)
    cur.execute("SELECT DISTINCT water_m3 FROM vehicles WHERE water_m3 IS NOT NULL ORDER BY water_m3")
    trip_sizes = cur.fetchall()

    # جدول موحد (إيراد + مصروف) مع حجم النقلة + مستلم المصروف
    cur.execute("""
        SELECT
            r.id AS record_id,
            r.date AS date,
            'إيراد' AS record_type,
            r.amount AS amount,
            r.description AS description,
            r.payment_type AS payment_type,
            c.name AS customer_name,
            '' AS expense_type_name,
            'revenue' AS source,
            r.trip_volume AS trip_volume,
            '' AS receiver
        FROM revenues r
        LEFT JOIN customers c ON r.customer_id = c.id

        UNION ALL

        SELECT
            e.id AS record_id,
            e.date AS date,
            'مصروف' AS record_type,
            -e.amount AS amount,
            e.description AS description,
            '' AS payment_type,
            '' AS customer_name,
            et.name AS expense_type_name,
            'expense' AS source,
            NULL AS trip_volume,
            e.receiver AS receiver
        FROM expenses e
        LEFT JOIN expense_types et ON e.expense_type_id = et.id

        ORDER BY date DESC, record_id DESC
        LIMIT 200
    """)
    rows = cur.fetchall()

    conn.close()
    return render_template(
        "home.html",
        rows=rows,
        customers=customers,
        vehicles=vehicles,
        expense_types=expense_types,
        trip_sizes=trip_sizes
    )


# ======================
#       الإيرادات
# ======================
@app.route("/revenues", methods=["GET", "POST"])
def revenues():
    conn = get_db()
    cur = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")

    if request.method == "POST":
        date_val = request.form.get("date") or today
        amount = request.form.get("amount")
        customer_id = request.form.get("customer_id") or None
        vehicle_id = request.form.get("vehicle_id") or None
        payment_type = request.form.get("payment_type") or "cash"
        trip_volume = request.form.get("trip_volume") or None
        description = request.form.get("description")

        cur.execute("""
            INSERT INTO revenues (date, customer_id, vehicle_id, amount, payment_type, trip_volume, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (date_val, customer_id, vehicle_id, amount, payment_type, trip_volume, description))
        conn.commit()
        conn.close()
        return redirect(url_for("revenues"))

    cur.execute("SELECT * FROM customers ORDER BY name")
    customers = cur.fetchall()

    cur.execute("SELECT * FROM vehicles ORDER BY name")
    vehicles = cur.fetchall()

    # أحجام النقلات من جدول المركبات
    cur.execute("SELECT DISTINCT water_m3 FROM vehicles WHERE water_m3 IS NOT NULL ORDER BY water_m3")
    trip_sizes = cur.fetchall()

    cur.execute("""
        SELECT r.id, r.date, r.amount, r.payment_type, r.trip_volume, r.description,
               c.name AS customer_name,
               v.name AS vehicle_name
        FROM revenues r
        LEFT JOIN customers c ON r.customer_id = c.id
        LEFT JOIN vehicles v ON r.vehicle_id = v.id
        ORDER BY r.id DESC
        LIMIT 300
    """)
    revenues_rows = cur.fetchall()

    conn.close()
    return render_template(
        "revenues.html",
        customers=customers,
        vehicles=vehicles,
        revenues=revenues_rows,
        trip_sizes=trip_sizes,
    )


@app.route("/revenues/edit/<int:rev_id>", methods=["GET", "POST"])
def edit_revenue(rev_id):
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        date_val = request.form.get("date") or datetime.now().strftime("%Y-%m-%d")
        amount = request.form.get("amount")
        customer_id = request.form.get("customer_id") or None
        vehicle_id = request.form.get("vehicle_id") or None
        payment_type = request.form.get("payment_type") or "cash"
        trip_volume = request.form.get("trip_volume") or None
        description = request.form.get("description")

        cur.execute("""
            UPDATE revenues
            SET date = ?, customer_id = ?, vehicle_id = ?, amount = ?, payment_type = ?, trip_volume = ?, description = ?
            WHERE id = ?
        """, (date_val, customer_id, vehicle_id, amount, payment_type, trip_volume, description, rev_id))
        conn.commit()
        conn.close()
        return redirect(url_for("revenues"))

    cur.execute("SELECT * FROM revenues WHERE id = ?", (rev_id,))
    revenue = cur.fetchone()
    if revenue is None:
        conn.close()
        return redirect(url_for("revenues"))

    cur.execute("SELECT * FROM customers ORDER BY name")
    customers = cur.fetchall()

    cur.execute("SELECT * FROM vehicles ORDER BY name")
    vehicles = cur.fetchall()

    # أحجام النقلات
    cur.execute("SELECT DISTINCT water_m3 FROM vehicles WHERE water_m3 IS NOT NULL ORDER BY water_m3")
    trip_sizes = cur.fetchall()

    conn.close()
    return render_template(
        "revenue_edit.html",
        revenue=revenue,
        customers=customers,
        vehicles=vehicles,
        trip_sizes=trip_sizes
    )


@app.route("/revenues/delete/<int:rev_id>", methods=["POST"])
def delete_revenue(rev_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM revenues WHERE id = ?", (rev_id,))
    conn.commit()
    conn.close()
    ref = request.referrer or url_for("revenues")
    return redirect(ref)


# ======================
#       المصاريف
# ======================
@app.route("/expenses", methods=["GET", "POST"])
def expenses():
    conn = get_db()
    cur = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")

    if request.method == "POST":
        form_type = request.form.get("form_type")

        # إنشاء نوع مصروف جديد
        if form_type == "add_type":
            name = request.form.get("name")
            if name:
                try:
                    cur.execute("INSERT INTO expense_types (name) VALUES (?)", (name,))
                    conn.commit()
                except sqlite3.IntegrityError:
                    pass  # موجود مسبقاً

        # إضافة مصروف
        elif form_type == "add_expense":
            date_val = request.form.get("date") or today
            amount = request.form.get("amount")
            expense_type_id = request.form.get("expense_type_id") or None
            receiver = request.form.get("receiver")
            description = request.form.get("description")

            cur.execute("""
                INSERT INTO expenses (date, expense_type_id, receiver, amount, description)
                VALUES (?, ?, ?, ?, ?)
            """, (date_val, expense_type_id, receiver, amount, description))
            conn.commit()

        conn.close()
        return redirect(url_for("expenses"))

    cur.execute("SELECT * FROM expense_types ORDER BY name")
    expense_types = cur.fetchall()

    cur.execute("""
        SELECT e.id, e.date, e.receiver, e.amount, e.description,
               et.name AS expense_type_name
        FROM expenses e
        LEFT JOIN expense_types et ON e.expense_type_id = et.id
        ORDER BY e.id DESC
        LIMIT 300
    """)
    expenses_rows = cur.fetchall()
    conn.close()
    return render_template(
        "expenses.html",
        expenses=expenses_rows,
        expense_types=expense_types
    )


@app.route("/expenses/edit/<int:exp_id>", methods=["GET", "POST"])
def edit_expense(exp_id):
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        date_val = request.form.get("date") or datetime.now().strftime("%Y-%m-%d")
        amount = request.form.get("amount")
        expense_type_id = request.form.get("expense_type_id") or None
        receiver = request.form.get("receiver")
        description = request.form.get("description")

        cur.execute("""
            UPDATE expenses
            SET date = ?, expense_type_id = ?, receiver = ?, amount = ?, description = ?
            WHERE id = ?
        """, (date_val, expense_type_id, receiver, amount, description, exp_id))
        conn.commit()
        conn.close()
        return redirect(url_for("expenses"))

    cur.execute("SELECT * FROM expenses WHERE id = ?", (exp_id,))
    expense = cur.fetchone()
    if expense is None:
        conn.close()
        return redirect(url_for("expenses"))

    cur.execute("SELECT * FROM expense_types ORDER BY name")
    expense_types = cur.fetchall()

    conn.close()
    return render_template(
        "expense_edit.html",
        expense=expense,
        expense_types=expense_types
    )


@app.route("/expenses/delete/<int:exp_id>", methods=["POST"])
def delete_expense(exp_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM expenses WHERE id = ?", (exp_id,))
    conn.commit()
    conn.close()
    ref = request.referrer or url_for("expenses")
    return redirect(ref)


# ======================
#       العملاء + الذمم
# ======================
@app.route("/customers", methods=["GET", "POST"])
def customers():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        name = request.form.get("name")
        location = request.form.get("location")
        phone = request.form.get("phone")
        notes = request.form.get("notes")

        cur.execute("""
            INSERT INTO customers (name, location, phone, notes)
            VALUES (?, ?, ?, ?)
        """, (name, location, phone, notes))
        conn.commit()
        conn.close()
        return redirect(url_for("customers"))

    # إجمالي الذمم لكل عميل (إيرادات نوعها credit)
    cur.execute("""
        SELECT
            c.*,
            IFNULL(SUM(CASE WHEN r.payment_type='credit' THEN r.amount ELSE 0 END), 0) AS credit_balance
        FROM customers c
        LEFT JOIN revenues r ON r.customer_id = c.id
        GROUP BY c.id
        ORDER BY c.id DESC
    """)
    customers_rows = cur.fetchall()
    conn.close()
    return render_template("customers.html", customers=customers_rows)


# ======================
#       المركبات + السائقين + العدادات
# ======================
@app.route("/vehicles", methods=["GET", "POST"])
def vehicles():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        form_type = request.form.get("form_type")

        # إضافة مركبة
        if form_type == "add_vehicle":
            name = request.form.get("name")
            water_m3 = request.form.get("water_m3") or None
            notes = request.form.get("notes")
            cur.execute("""
                INSERT INTO vehicles (name, water_m3, notes)
                VALUES (?, ?, ?)
            """, (name, water_m3, notes))
            conn.commit()

        # إضافة سائق
        elif form_type == "add_driver":
            name = request.form.get("name")
            phone = request.form.get("phone")
            notes = request.form.get("notes")
            vehicle_id = request.form.get("vehicle_id") or None
            cur.execute("""
                INSERT INTO drivers (name, phone, notes, vehicle_id)
                VALUES (?, ?, ?, ?)
            """, (name, phone, notes, vehicle_id))
            conn.commit()

        # إضافة سجل عداد
        elif form_type == "add_meter":
            date_val = request.form.get("date") or datetime.now().strftime("%Y-%m-%d")
            vehicle_id = request.form.get("vehicle_id")
            driver_id = request.form.get("driver_id") or None
            start_meter = float(request.form.get("start_meter"))
            end_meter = float(request.form.get("end_meter"))
            distance = end_meter - start_meter
            cur.execute("""
                INSERT INTO odometer_logs (date, vehicle_id, driver_id, start_meter, end_meter, distance)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (date_val, vehicle_id, driver_id, start_meter, end_meter, distance))
            conn.commit()

        conn.close()
        return redirect(url_for("vehicles"))

    # بيانات العرض
    cur.execute("SELECT * FROM vehicles ORDER BY id DESC")
    vehicles_rows = cur.fetchall()

    cur.execute("""
        SELECT d.id, d.name, d.phone, d.notes,
               v.name AS vehicle_name
        FROM drivers d
        LEFT JOIN vehicles v ON d.vehicle_id = v.id
        ORDER BY d.id DESC
    """)
    drivers_rows = cur.fetchall()

    cur.execute("""
        SELECT
            o.id, o.date, o.start_meter, o.end_meter, o.distance,
            v.name AS vehicle_name,
            d.name AS driver_name
        FROM odometer_logs o
        LEFT JOIN vehicles v ON o.vehicle_id = v.id
        LEFT JOIN drivers d ON o.driver_id = d.id
        ORDER BY o.id DESC
        LIMIT 300
    """)
    meters_rows = cur.fetchall()

    conn.close()
    return render_template(
        "vehicles.html",
        vehicles=vehicles_rows,
        drivers=drivers_rows,
        meters=meters_rows
    )


@app.route("/vehicles/edit/<int:veh_id>", methods=["GET", "POST"])
def edit_vehicle(veh_id):
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        name = request.form.get("name")
        water_m3 = request.form.get("water_m3") or None
        notes = request.form.get("notes")
        cur.execute("""
            UPDATE vehicles
            SET name = ?, water_m3 = ?, notes = ?
            WHERE id = ?
        """, (name, water_m3, notes, veh_id))
        conn.commit()
        conn.close()
        return redirect(url_for("vehicles"))

    cur.execute("SELECT * FROM vehicles WHERE id = ?", (veh_id,))
    vehicle = cur.fetchone()
    conn.close()
    if vehicle is None:
        return redirect(url_for("vehicles"))
    return render_template("vehicle_edit.html", vehicle=vehicle)


@app.route("/vehicles/delete/<int:veh_id>", methods=["POST"])
def delete_vehicle(veh_id):
    conn = get_db()
    cur = conn.cursor()
    # حذف سجلات العدادات المرتبطة وتفريغ المركبة من السائقين
    cur.execute("DELETE FROM odometer_logs WHERE vehicle_id = ?", (veh_id,))
    cur.execute("UPDATE drivers SET vehicle_id = NULL WHERE vehicle_id = ?", (veh_id,))
    cur.execute("DELETE FROM vehicles WHERE id = ?", (veh_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("vehicles"))


@app.route("/meters/edit/<int:log_id>", methods=["GET", "POST"])
def edit_meter(log_id):
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        date_val = request.form.get("date") or datetime.now().strftime("%Y-%m-%d")
        vehicle_id = request.form.get("vehicle_id")
        driver_id = request.form.get("driver_id") or None
        start_meter = float(request.form.get("start_meter"))
        end_meter = float(request.form.get("end_meter"))
        distance = end_meter - start_meter

        cur.execute("""
            UPDATE odometer_logs
            SET date = ?, vehicle_id = ?, driver_id = ?, start_meter = ?, end_meter = ?, distance = ?
            WHERE id = ?
        """, (date_val, vehicle_id, driver_id, start_meter, end_meter, distance, log_id))
        conn.commit()
        conn.close()
        return redirect(url_for("vehicles"))

    cur.execute("SELECT * FROM odometer_logs WHERE id = ?", (log_id,))
    meter = cur.fetchone()
    if meter is None:
        conn.close()
        return redirect(url_for("vehicles"))

    cur.execute("SELECT * FROM vehicles ORDER BY name")
    vehicles = cur.fetchall()

    cur.execute("SELECT * FROM drivers ORDER BY name")
    drivers = cur.fetchall()

    conn.close()
    return render_template("meter_edit.html", meter=meter, vehicles=vehicles, drivers=drivers)


@app.route("/meters/delete/<int:log_id>", methods=["POST"])
def delete_meter(log_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM odometer_logs WHERE id = ?", (log_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("vehicles"))


# ======================
#       قسم المحاسبة
# ======================
@app.route("/accounting")
def accounting():
    conn = get_db()
    cur = conn.cursor()

    start_date = request.args.get("start_date") or ""
    end_date = request.args.get("end_date") or ""

    # شروط التاريخ للإيرادات
    rev_conds = ["1=1"]
    rev_params = []

    # شروط التاريخ للمصاريف
    exp_conds = ["1=1"]
    exp_params = []

    if start_date:
        rev_conds.append("r.date >= ?")
        rev_params.append(start_date)
        exp_conds.append("e.date >= ?")
        exp_params.append(start_date)

    if end_date:
        rev_conds.append("r.date <= ?")
        rev_params.append(end_date)
        exp_conds.append("e.date <= ?")
        exp_params.append(end_date)

    rev_where = " AND ".join(rev_conds)
    exp_where = " AND ".join(exp_conds)

    # جدول موحد
    query = f"""
        SELECT
            r.date AS date,
            'إيراد' AS record_type,
            r.amount AS amount,
            r.payment_type AS payment_type,
            '' AS expense_type_name,
            '' AS receiver,
            c.name AS customer_name,
            r.description AS description
        FROM revenues r
        LEFT JOIN customers c ON r.customer_id = c.id
        WHERE {rev_where}

        UNION ALL

        SELECT
            e.date AS date,
            'مصروف' AS record_type,
            -e.amount AS amount,
            '' AS payment_type,
            et.name AS expense_type_name,
            e.receiver AS receiver,
            '' AS customer_name,
            e.description AS description
        FROM expenses e
        LEFT JOIN expense_types et ON e.expense_type_id = et.id
        WHERE {exp_where}

        ORDER BY date DESC
    """

    cur.execute(query, rev_params + exp_params)
    rows = cur.fetchall()

    # إجماليات
    cur.execute(f"SELECT IFNULL(SUM(amount),0) FROM revenues r WHERE {rev_where}", rev_params)
    total_revenues = cur.fetchone()[0]

    cur.execute(f"SELECT IFNULL(SUM(amount),0) FROM expenses e WHERE {exp_where}", exp_params)
    total_expenses = cur.fetchone()[0]

    net_profit = total_revenues - total_expenses

    conn.close()
    return render_template(
        "accounting.html",
        rows=rows,
        total_revenues=total_revenues,
        total_expenses=total_expenses,
        net_profit=net_profit,
        start_date=start_date,
        end_date=end_date
    )


# ======================
#       إصدار الفواتير
# ======================
@app.route("/invoices", methods=["GET", "POST"])
def invoices():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":
        customer_id = request.form.get("customer_id") or None
        date_val = request.form.get("date") or datetime.now().strftime("%Y-%m-%d")
        volume = request.form.get("volume") or None
        amount = request.form.get("amount") or None
        notes = request.form.get("notes")

        invoice_no = generate_invoice_no()

        cur.execute("""
            INSERT INTO invoices (invoice_no, customer_id, date, volume, amount, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (invoice_no, customer_id, date_val, volume, amount, notes))
        inv_id = cur.lastrowid
        conn.commit()
        conn.close()
        return redirect(url_for("invoice_view", inv_id=inv_id))

    # GET: عرض نموذج إصدار الفاتورة + آخر الفواتير
    cur.execute("SELECT * FROM customers ORDER BY name")
    customers = cur.fetchall()

    cur.execute("""
        SELECT i.id, i.invoice_no, i.date, i.amount, i.volume,
               c.name AS customer_name
        FROM invoices i
        LEFT JOIN customers c ON i.customer_id = c.id
        ORDER BY i.id DESC
        LIMIT 50
    """)
    invoices_rows = cur.fetchall()

    conn.close()
    return render_template("invoices.html", customers=customers, invoices=invoices_rows)


@app.route("/invoices/<int:inv_id>")
def invoice_view(inv_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT i.*,
               c.name AS customer_name,
               c.location AS customer_location,
               c.phone AS customer_phone
        FROM invoices i
        LEFT JOIN customers c ON i.customer_id = c.id
        WHERE i.id = ?
    """, (inv_id,))
    invoice = cur.fetchone()
    conn.close()
    if invoice is None:
        return redirect(url_for("invoices"))

    return render_template("invoice_view.html", invoice=invoice)

# ======================
#       قسم الذمم
# ======================
@app.route("/debts")
def debts():
    conn = get_db()
    cur = conn.cursor()

    # كل العملاء للقائمة المنسدلة
    cur.execute("SELECT * FROM customers ORDER BY name")
    customers = cur.fetchall()

    # فلتر حسب العميل (اختياري)
    customer_id = request.args.get("customer_id") or ""

    where = ["r.payment_type = 'credit'"]
    params = []

    if customer_id:
        where.append("r.customer_id = ?")
        params.append(customer_id)

    where_sql = " AND ".join(where)

    # كل الحركات المذممة
    cur.execute(f"""
        SELECT
            r.id,
            r.date,
            r.amount,
            r.description,
            c.name AS customer_name
        FROM revenues r
        LEFT JOIN customers c ON r.customer_id = c.id
        WHERE {where_sql}
        ORDER BY r.date DESC, r.id DESC
    """, params)
    rows = cur.fetchall()

    # مجموع الذمم حسب الفلتر
    cur.execute(f"""
        SELECT IFNULL(SUM(r.amount), 0)
        FROM revenues r
        WHERE {where_sql}
    """, params)
    total_debt = cur.fetchone()[0]

    conn.close()
    return render_template(
        "debts.html",
        rows=rows,
        customers=customers,
        customer_id=customer_id,
        total_debt=total_debt
    )


# ======================
#       العقــود
# ======================
@app.route("/contracts")
def contracts_menu():
    return render_template("contracts_menu.html")


@app.route("/contracts/supply")
def contract_supply():
    today = datetime.now().strftime("%Y-%m-%d")
    return render_template("contract_supply.html", today=today)


@app.route("/contracts/vehicle")
def contract_vehicle():
    today = datetime.now().strftime("%Y-%m-%d")
    return render_template("contract_vehicle.html", today=today)


@app.route("/contracts/external")
def contract_external():
    today = datetime.now().strftime("%Y-%m-%d")
    return render_template("contract_external.html", today=today)


if __name__ == "__main__":
    app.run(debug=True)

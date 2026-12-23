import io
import os
import base64
import secrets
from decimal import Decimal, InvalidOperation
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file

from app.database import Database
from app.models import Product
from app.notification_service import NotificationService
from app.auth_service import AuthService
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService
from app.analytics_service import AnalyticsService
from app.import_service import ImportService
from app.bulk_service import BulkService
from app.backup_service import BackupService
from seed_demo import populate_database

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

DB_PATH = os.environ.get("WAREHOUSE_DB_PATH", "warehouse.db")
BACKUP_DIR = os.environ.get("WAREHOUSE_BACKUP_DIR", "backups")

def get_services():
    db = Database(DB_PATH)
    with db.connect() as conn:
        if conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 0:
            populate_database(DB_PATH, reset=False)

    notif = NotificationService(db)
    auth = AuthService(db, notif)
    if "username" in session:
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (session["username"],)).fetchone()
            if row and row["is_active"]:
                auth.current_user = auth._row_to_user(row)

    catalog = CatalogService(db, auth)
    stock = StockService(db, catalog, auth, notif)
    reports = ReportService(db, catalog, auth)
    analytics = AnalyticsService(db, auth)
    importer = ImportService(db, catalog, auth)
    bulk = BulkService(db, catalog, stock, auth)
    backups = BackupService(db, auth, BACKUP_DIR)
    return db, auth, catalog, stock, reports, analytics, importer, bulk, backups

@app.route("/")
def index():
    return redirect(url_for("catalog_view") if "username" in session else url_for("login_view"))

@app.route("/login", methods=["GET", "POST"])
def login_view():
    _, auth, *_ = get_services()
    if request.method == "POST":
        try:
            user = auth.login(request.form.get("username", ""), request.form.get("password", ""))
            session["username"] = user.username
            flash(f"Добро пожаловать, {user.full_name}!", "success")
            return redirect(url_for("catalog_view"))
        except Exception as e:
            flash(str(e), "error")
    return render_template("login.html")

@app.route("/logout")
def logout_view():
    _, auth, *_ = get_services()
    auth.logout()
    session.clear()
    flash("Вы вышли из учётной записи.", "info")
    return redirect(url_for("login_view"))

@app.route("/catalog", methods=["GET", "POST"])
def catalog_view():
    db, auth, catalog, _, _, analytics, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    if request.method == "POST":
        action = request.form.get("form_action")
        try:
            pid = int(request.form.get("product_id", "0"))
            name = request.form.get("name", "")
            cat_id = int(request.form.get("category_id", "0"))
            sup_id = int(request.form.get("supplier_id", "0"))
            price = Decimal(request.form.get("price", "0").replace(",", "."))
            min_stock = int(request.form.get("min_stock", "0"))

            if action == "create":
                catalog.add_product(Product(pid, name, cat_id, sup_id, price, min_stock))
                flash(f"Товар '{name}' (ID {pid}) успешно добавлен в каталог.", "success")
            elif action == "edit":
                catalog.update_product(pid, name, cat_id, sup_id, price, min_stock)
                flash(f"Карточка товара ID {pid} успешно обновлена.", "success")
        except (ValueError, InvalidOperation, KeyError, Exception) as e:
            flash(f"Ошибка операции: {e}", "error")

    search_q = request.args.get("q", "")
    status_f = request.args.get("status", "ALL")
    archive_f = request.args.get("archive", "ACTIVE")
    sort_by = request.args.get("sort_by", "id")
    sort_desc = request.args.get("sort_desc") == "1"

    result = analytics.query_products(
        search_text=search_q,
        stock_status=status_f,
        archive_filter=archive_f,
        sort_by=sort_by,
        sort_desc=sort_desc,
    )

    with db.connect() as conn:
        categories = conn.execute("SELECT id, name FROM categories").fetchall()
        suppliers = conn.execute("SELECT id, name FROM suppliers").fetchall()

    bulk_report = session.pop("last_bulk_report", None)

    return render_template(
        "catalog.html",
        user=auth.current_user,
        items=result["items"],
        message=result["message"],
        categories=categories,
        suppliers=suppliers,
        q=search_q,
        status_f=status_f,
        archive_f=archive_f,
        sort_by=sort_by,
        sort_desc=sort_desc,
        bulk_report=bulk_report,
    )

@app.route("/products/<int:product_id>/archive", methods=["POST"])
def archive_product_view(product_id: int):
    _, auth, catalog, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))
    try:
        reason = request.form.get("reason", "Вывод из ассортимента")
        prod = catalog.archive_product(product_id, reason=reason)
        flash(f"Товар '{prod.name}' (ID {product_id}) переведён в архив ({prod.archived_at}).", "success")
    except Exception as e:
        flash(f"Не удалось архивировать товар: {e}", "error")
    return redirect(url_for("catalog_view"))

@app.route("/products/<int:product_id>/restore", methods=["POST"])
def restore_product_view(product_id: int):
    _, auth, catalog, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))
    try:
        prod = catalog.restore_product(product_id)
        flash(f"Товар '{prod.name}' (ID {product_id}) успешно восстановлен из архива.", "success")
    except Exception as e:
        flash(f"Не удалось восстановить товар: {e}", "error")
    return redirect(url_for("catalog_view", archive="ARCHIVED"))

@app.route("/bulk", methods=["POST"])
def bulk_action_view():
    _, auth, _, _, _, _, _, bulk, _ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    raw_ids = request.form.getlist("selected_ids")
    product_ids = [int(x) for x in raw_ids]
    bulk_type = request.form.get("bulk_type")

    try:
        if bulk_type == "incoming":
            amount = int(request.form.get("amount", "0"))
            res = bulk.bulk_incoming(product_ids, amount)
            res["operation_name"] = f"Массовое поступление (+{amount} шт.)"
        elif bulk_type == "category":
            new_cat = int(request.form.get("new_category_id", "0"))
            res = bulk.bulk_change_category(product_ids, new_cat)
            res["operation_name"] = f"Массовая смена категории на ID {new_cat}"
        else:
            raise ValueError("Неизвестный тип массовой операции.")

        session["last_bulk_report"] = res
        flash(
            f"{res['operation_name']}: выбрано {res['selected_count']}, успешно {len(res['succeeded'])}, ошибок {len(res['failed'])}.",
            "success" if not res["failed"] else "info",
        )
    except Exception as e:
        flash(f"Ошибка массовой операции: {e}", "error")
    return redirect(url_for("catalog_view"))

@app.route("/stock", methods=["GET", "POST"])
def stock_view():
    _, auth, catalog, stock, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    if request.method == "POST":
        try:
            pid = int(request.form.get("product_id", "0"))
            amount = int(request.form.get("amount", "0"))
            move_type = request.form.get("move_type", "in")
            note = request.form.get("note", "")

            if move_type == "in":
                stock.register_incoming(pid, amount, note)
                flash(f"Поступление товара ID {pid} (+{amount} шт.) успешно проведено.", "success")
            else:
                stock.register_outgoing(pid, amount, note)
                flash(f"Списание товара ID {pid} (-{amount} шт.) успешно проведено.", "success")
        except Exception as e:
            flash(f"Ошибка складской операции: {e}", "error")

    products = catalog.list_all_products()
    movements = list(reversed(stock.get_movements_history()))[:25]
    return render_template("stock.html", user=auth.current_user, products=products, movements=movements)

@app.route("/import", methods=["GET", "POST"])
def import_view():
    _, auth, _, _, _, _, importer, _, _ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    preview = None
    import_report = None
    if request.method == "POST":
        step = request.form.get("step")
        try:
            if step == "preview":
                file = request.files.get("data_file")
                if not file or not file.filename:
                    raise ValueError("Файл не выбран.")
                preview = importer.preview_import(file.filename, file.read())
                session["last_import_preview"] = preview
            elif step == "confirm":
                saved_preview = session.pop("last_import_preview", None)
                if not saved_preview:
                    raise ValueError("Данные для подтверждения импорта устарели. Загрузите файл повторно.")
                import_report = importer.execute_import(saved_preview)
                msg = f"Импорт завершён! Загружено: {import_report['imported_count']}, отклонено: {import_report['rejected_count']}."
                flash(msg, "success" if import_report["imported_count"] > 0 else "info")
        except Exception as e:
            flash(f"Ошибка импорта: {e}", "error")

    return render_template("import.html", user=auth.current_user, preview=preview, import_report=import_report)

@app.route("/analytics")
def analytics_view():
    _, auth, _, _, _, analytics, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    date_from = request.args.get("date_from", "2026-01-01")
    date_to = request.args.get("date_to", "2026-12-31")
    summary = analytics.get_analytics_summary(date_from, date_to)

    fig = analytics.generate_charts(date_from, date_to)
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    buf.seek(0)
    chart_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

    return render_template(
        "analytics.html",
        user=auth.current_user,
        summary=summary,
        date_from=date_from,
        date_to=date_to,
        chart_b64=chart_b64,
    )

@app.route("/export/analytics")
def export_analytics_csv_view():
    _, auth, _, _, reports, analytics, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))
    try:
        date_from = request.args.get("date_from", "2026-01-01")
        date_to = request.args.get("date_to", "2026-12-31")
        summary = analytics.get_analytics_summary(date_from, date_to)
        filepath = "warehouse_analytics_full.csv"
        reports.export_analytics_csv(summary, filepath)
        return send_file(filepath, as_attachment=True, download_name=f"analytics_{date_from}_{date_to}.csv")
    except Exception as e:
        flash(str(e), "error")
        return redirect(url_for("analytics_view"))

@app.route("/backups", methods=["GET", "POST"])
def backups_view():
    db, auth, _, _, _, _, _, _, backups = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))

    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "create":
                info = backups.create_backup()
                flash(f"Резервная копия создана: {info['filename']}", "success")
            elif action == "restore":
                current_username = auth.current_user.username
                fname = request.form.get("filename", "")
                res = backups.restore_backup(fname)

                with db.connect() as conn:
                    restored_user = conn.execute(
                        "SELECT id, username, role, is_active FROM users WHERE username = ?",
                        (current_username,),
                    ).fetchone()

                if not restored_user or not restored_user["is_active"] or restored_user["role"] != "admin":
                    session.clear()
                    flash(
                        f"База восстановлена из '{res['restored_from']}', но ваша учётная запись в этой копии "
                        "отсутствует, заблокирована или не имеет прав администратора. Выполните вход заново.",
                        "error",
                    )
                    return redirect(url_for("login_view"))

                flash(
                    f"База восстановлена из '{res['restored_from']}'. Права администратора подтверждены. "
                    f"Страховочная копия: '{res['safety_backup']}'.",
                    "success",
                )
        except Exception as e:
            flash(f"Ошибка резервного копирования: {e}", "error")

    all_backups = backups.list_backups() if auth.current_user.role == "admin" else []
    return render_template("backups.html", user=auth.current_user, backups=all_backups)

@app.route("/export/csv")
def export_csv_view():
    _, auth, _, _, reports, analytics, *_ = get_services()
    if not auth.current_user:
        return redirect(url_for("login_view"))
    try:
        items = analytics.query_products()["items"]
        filepath = "warehouse_export.csv"
        reports.export_products_list_csv(items, filepath, "Веб-экспорт каталога")
        return send_file(filepath, as_attachment=True, download_name="warehouse_catalog.csv")
    except Exception as e:
        flash(str(e), "error")
        return redirect(url_for("catalog_view"))

if __name__ == "__main__":
    app.run(debug=True, port=5000)


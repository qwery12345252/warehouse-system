import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from decimal import Decimal, InvalidOperation
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from app.database import Database
from app.notification_service import NotificationService
from app.auth_service import AuthService
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService
from app.analytics_service import AnalyticsService
from seed_demo import populate_database


class WarehouseGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Система управления складом — Информационная система")
        self.geometry("1180x720")
        self.configure(bg="#F1F5F9")

        self.db = Database("warehouse.db")
        self.notif = NotificationService(self.db)
        self.auth = AuthService(self.db, self.notif)
        self.catalog = CatalogService(self.db, self.auth)
        self.stock = StockService(self.db, self.catalog, self.auth, self.notif)
        self.reports = ReportService(self.db, self.catalog, self.auth)
        self.analytics = AnalyticsService(self.db, self.auth)

        # Автозаполнение при первом пустом запуске
        with self.db.connect() as conn:
            if conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 0:
                populate_database("warehouse.db")

        self.current_filtered_items = []
        self._build_login_screen()

    def _clear_window(self):
        for widget in self.winfo_children():
            widget.destroy()

    # --- ЭКРАН АВТОРИЗАЦИИ ---
    def _build_login_screen(self):
        self._clear_window()
        frame = tk.Frame(self, bg="white", bd=1, relief="solid", padx=35, pady=30)
        frame.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(frame, text="Вход в систему склада", font=("Segoe UI", 16, "bold"), bg="white").pack(pady=(0, 15))

        tk.Label(frame, text="Логин:", bg="white", anchor="w").pack(fill="x")
        login_entry = ttk.Entry(frame, width=32)
        login_entry.insert(0, "admin")
        login_entry.pack(pady=(2, 10))

        tk.Label(frame, text="Пароль:", bg="white", anchor="w").pack(fill="x")
        pwd_entry = ttk.Entry(frame, width=32, show="*")
        pwd_entry.insert(0, "admin123")
        pwd_entry.pack(pady=(2, 15))

        def do_login():
            try:
                self.auth.login(login_entry.get(), pwd_entry.get())
                self._build_main_interface()
            except Exception as e:
                messagebox.showerror("Ошибка входа", str(e))

        ttk.Button(frame, text="Войти", command=do_login).pack(fill="x", pady=5)
        tk.Label(
            frame,
            text="Тестовые аккаунты:\nadmin / admin123 | manager / man12345 | keeper / keep1234",
            font=("Segoe UI", 8),
            fg="#64748B",
            bg="white",
        ).pack(pady=(12, 0))

    # --- ОСНОВНОЙ ИНТЕРФЕЙС ---
    def _build_main_interface(self):
        self._clear_window()
        user = self.auth.current_user

        # Верхняя панель навигации
        topbar = tk.Frame(self, bg="#1E293B", height=48, padx=15)
        topbar.pack(fill="x")

        unread = self.notif.get_unread_count(user)
        tk.Label(
            topbar,
            text=f"Складская ИС  |  Пользователь: {user.full_name} ({user.role})  |  Уведомлений: {unread}",
            fg="white",
            bg="#1E293B",
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left", pady=12)

        def logout():
            self.auth.logout()
            self._build_login_screen()

        ttk.Button(topbar, text="Выйти", command=logout).pack(side="right", pady=10)

        # Вкладки разделов
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_catalog = ttk.Frame(notebook)
        self.tab_stock = ttk.Frame(notebook)
        self.tab_analytics = ttk.Frame(notebook)
        self.tab_audit = ttk.Frame(notebook)

        notebook.add(self.tab_catalog, text="1. Каталог, поиск и экспорт")
        notebook.add(self.tab_stock, text="2. Складские операции")
        notebook.add(self.tab_analytics, text="3. Аналитика и графики")
        if user.role == "admin":
            notebook.add(self.tab_audit, text="4. Журнал действий (Аудит)")

        self._build_catalog_tab()
        self._build_stock_tab()
        self._build_analytics_tab()
        if user.role == "admin":
            self._build_audit_tab()

    # --- ВКЛАДКА 1: ПОИСК, ФИЛЬТРАЦИЯ, СОРТИРОВКА И ЭКСПОРТ ---
    def _build_catalog_tab(self):
        filter_box = ttk.LabelFrame(self.tab_catalog, text="Поиск, фильтры и сортировка", padding=10)
        filter_box.pack(fill="x", padx=8, pady=6)

        tk.Label(filter_box, text="Поиск:").grid(row=0, column=0, sticky="w")
        self.var_search = tk.StringVar()
        ttk.Entry(filter_box, textvariable=self.var_search, width=22).grid(row=0, column=1, padx=5)

        tk.Label(filter_box, text="Категория:").grid(row=0, column=2, sticky="w")
        with self.db.connect() as conn:
            cats = conn.execute("SELECT id, name FROM categories").fetchall()
            sups = conn.execute("SELECT id, name FROM suppliers").fetchall()

        self.cat_map = {"Все": None, **{r["name"]: r["id"] for r in cats}}
        self.var_cat = tk.StringVar(value="Все")
        ttk.Combobox(filter_box, textvariable=self.var_cat, values=list(self.cat_map.keys()), state="readonly", width=20).grid(row=0, column=3, padx=5)

        tk.Label(filter_box, text="Поставщик:").grid(row=0, column=4, sticky="w")
        self.sup_map = {"Все": None, **{r["name"]: r["id"] for r in sups}}
        self.var_sup = tk.StringVar(value="Все")
        ttk.Combobox(filter_box, textvariable=self.var_sup, values=list(self.sup_map.keys()), state="readonly", width=20).grid(row=0, column=5, padx=5)

        tk.Label(filter_box, text="Статус:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.status_map = {"Все": "ALL", "Дефицит": "DEFICIT", "В норме": "NORMAL", "Нулевой остаток": "ZERO"}
        self.var_status = tk.StringVar(value="Все")
        ttk.Combobox(filter_box, textvariable=self.var_status, values=list(self.status_map.keys()), state="readonly", width=20).grid(row=1, column=1, padx=5, pady=(8, 0))

        tk.Label(filter_box, text="Цена от / до:").grid(row=1, column=2, sticky="w", pady=(8, 0))
        price_frame = tk.Frame(filter_box)
        price_frame.grid(row=1, column=3, padx=5, pady=(8, 0))
        self.var_min_p = tk.StringVar()
        self.var_max_p = tk.StringVar()
        ttk.Entry(price_frame, textvariable=self.var_min_p, width=9).pack(side="left")
        tk.Label(price_frame, text=" - ").pack(side="left")
        ttk.Entry(price_frame, textvariable=self.var_max_p, width=9).pack(side="left")

        tk.Label(filter_box, text="Сортировка:").grid(row=1, column=4, sticky="w", pady=(8, 0))
        sort_frame = tk.Frame(filter_box)
        sort_frame.grid(row=1, column=5, padx=5, pady=(8, 0))
        self.sort_map = {"ID": "id", "Название": "name", "Цена": "price", "Остаток": "quantity"}
        self.var_sort = tk.StringVar(value="ID")
        ttk.Combobox(sort_frame, textvariable=self.var_sort, values=list(self.sort_map.keys()), state="readonly", width=11).pack(side="left")
        self.var_desc = tk.BooleanVar(value=False)
        ttk.Checkbutton(sort_frame, text="Убыв.", variable=self.var_desc).pack(side="left", padx=4)

        btn_frame = tk.Frame(filter_box)
        btn_frame.grid(row=0, column=6, rowspan=2, padx=10)
        ttk.Button(btn_frame, text="Применить", command=self._refresh_catalog_table).pack(fill="x", pady=2)
        ttk.Button(btn_frame, text="Сбросить", command=self._reset_filters).pack(fill="x", pady=2)

        # Панель статуса и экспорта
        action_bar = tk.Frame(self.tab_catalog)
        action_bar.pack(fill="x", padx=8, pady=4)
        self.lbl_found_count = tk.Label(action_bar, text="Найдено записей: 0", font=("Segoe UI", 10, "bold"))
        self.lbl_found_count.pack(side="left")

        ttk.Button(action_bar, text="Экспорт всего каталога (CSV)", command=lambda: self._export_csv(full=True)).pack(side="right", padx=4)
        ttk.Button(action_bar, text="Экспорт найденного (CSV)", command=lambda: self._export_csv(full=False)).pack(side="right", padx=4)

        # Таблица товаров
        cols = ("id", "name", "cat", "sup", "price", "qty", "min", "val", "status")
        self.tree_products = ttk.Treeview(self.tab_catalog, columns=cols, show="headings", height=18)
        headers = ["ID", "Наименование", "Категория", "Поставщик", "Цена", "Остаток", "Мин. порог", "Стоимость", "Статус"]
        widths = [50, 230, 150, 160, 90, 80, 85, 110, 90]
        for c, h, w in zip(cols, headers, widths):
            self.tree_products.heading(c, text=h)
            self.tree_products.column(c, width=w, anchor="center" if c not in ("name", "cat", "sup") else "w")
        self.tree_products.pack(fill="both", expand=True, padx=8, pady=6)

        self._refresh_catalog_table()

    def _reset_filters(self):
        self.var_search.set("")
        self.var_cat.set("Все")
        self.var_sup.set("Все")
        self.var_status.set("Все")
        self.var_min_p.set("")
        self.var_max_p.set("")
        self.var_sort.set("ID")
        self.var_desc.set(False)
        self._refresh_catalog_table()

    def _refresh_catalog_table(self):
        try:
            min_p = Decimal(self.var_min_p.get().strip()) if self.var_min_p.get().strip() else None
            max_p = Decimal(self.var_max_p.get().strip()) if self.var_max_p.get().strip() else None
        except InvalidOperation:
            messagebox.showerror("Ошибка фильтра", "Цена должна быть числом (например, 5000.00).")
            return

        res = self.analytics.query_products(
            search_text=self.var_search.get(),
            category_id=self.cat_map[self.var_cat.get()],
            supplier_id=self.sup_map[self.var_sup.get()],
            stock_status=self.status_map[self.var_status.get()],
            min_price=min_p,
            max_price=max_p,
            sort_by=self.sort_map[self.var_sort.get()],
            sort_desc=self.var_desc.get(),
        )
        self.current_filtered_items = res["items"]
        self.lbl_found_count.config(text=res["message"])

        for row in self.tree_products.get_children():
            self.tree_products.delete(row)

        for item in res["items"]:
            self.tree_products.insert("", "end", values=(
                item["id"], item["name"], item["category_name"], item["supplier_name"],
                f"{item['price']:.2f}", item["quantity"], item["min_stock"],
                f"{item['total_value']:.2f}", item["status"]
            ))

    def _export_csv(self, full: bool):
        filepath = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV файлы", "*.csv")])
        if not filepath:
            return
        try:
            items = self.analytics.query_products()["items"] if full else self.current_filtered_items
            label = "Полный каталог" if full else "Результаты поиска и фильтрации"
            self.reports.export_products_list_csv(items, filepath, label)
            messagebox.showinfo("Экспорт завершён", f"Данные успешно сохранены в файл:\n{filepath}")
            if self.auth.current_user.role == "admin":
                self._refresh_audit_table()
        except Exception as e:
            messagebox.showerror("Ошибка экспорта", str(e))

    def _build_stock_tab(self):
        box = ttk.LabelFrame(self.tab_stock, text="Оформление прихода и списания товара", padding=15)
        box.pack(fill="x", padx=10, pady=10)

        tk.Label(box, text="ID товара:").grid(row=0, column=0, sticky="w")
        ent_pid = ttk.Entry(box, width=15)
        ent_pid.grid(row=0, column=1, padx=6)

        tk.Label(box, text="Количество (шт.):").grid(row=0, column=2, sticky="w")
        ent_qty = ttk.Entry(box, width=15)
        ent_qty.grid(row=0, column=3, padx=6)

        tk.Label(box, text="Примечание:").grid(row=0, column=4, sticky="w")
        ent_note = ttk.Entry(box, width=30)
        ent_note.grid(row=0, column=5, padx=6)

        def execute_move(is_incoming: bool):
            try:
                pid = int(ent_pid.get().strip())
                qty = int(ent_qty.get().strip())
                note = ent_note.get().strip()
                op_name = "поступление" if is_incoming else "списание"

                if not messagebox.askyesno("Подтверждение операции", f"Подтвердить {op_name} товара ID {pid} в количестве {qty} шт.?"):
                    return

                if is_incoming:
                    self.stock.register_incoming(pid, qty, note)
                else:
                    self.stock.register_outgoing(pid, qty, note)

                messagebox.showinfo("Успех", f"Операция ({op_name}) успешно проведена! Статистика обновлена.")
                self._refresh_catalog_table()
                self._refresh_analytics()
                if self.auth.current_user.role == "admin":
                    self._refresh_audit_table()
            except ValueError as e:
                messagebox.showerror("Ошибка ввода", str(e))
            except Exception as e:
                messagebox.showerror("Отказ в операции", str(e))

        ttk.Button(box, text="Оформить приход (+)", command=lambda: execute_move(True)).grid(row=1, column=1, pady=12)
        ttk.Button(box, text="Оформить списание (-)", command=lambda: execute_move(False)).grid(row=1, column=3, pady=12)

    def _build_analytics_tab(self):
        ctrl = ttk.LabelFrame(self.tab_analytics, text="Параметры периода аналитики", padding=8)
        ctrl.pack(fill="x", padx=8, pady=5)

        tk.Label(ctrl, text="Дата с (ГГГГ-ММ-ДД):").pack(side="left")
        self.var_date_from = tk.StringVar(value="2026-01-01")
        ttk.Entry(ctrl, textvariable=self.var_date_from, width=14).pack(side="left", padx=6)

        tk.Label(ctrl, text="Дата по (ГГГГ-ММ-ДД):").pack(side="left")
        self.var_date_to = tk.StringVar(value="2026-12-31")
        ttk.Entry(ctrl, textvariable=self.var_date_to, width=14).pack(side="left", padx=6)

        ttk.Button(ctrl, text="Обновить аналитику", command=self._refresh_analytics).pack(side="left", padx=8)
        ttk.Button(ctrl, text="Экспорт отчёта аналитики (CSV)", command=self._export_analytics).pack(side="right", padx=6)

        self.lbl_kpi = tk.Label(self.tab_analytics, text="", font=("Segoe UI", 10), justify="left", bg="white", relief="solid", bd=1, padx=12, pady=8)
        self.lbl_kpi.pack(fill="x", padx=8, pady=5)

        self.chart_container = tk.Frame(self.tab_analytics, bg="#F8FAFC")
        self.chart_container.pack(fill="both", expand=True, padx=8, pady=5)

        self._refresh_analytics()

    def _refresh_analytics(self):
        summary = self.analytics.get_analytics_summary(self.var_date_from.get(), self.var_date_to.get())
        self.last_summary = summary
        kpi_text = (
            f"1. Всего товаров в каталоге (SKU): {summary['total_sku']} шт.    |    "
            f"2. Общая стоимость текущих остатков: {summary['total_inventory_value']} руб.\n"
            f"3. Позиций в дефиците: {summary['deficit_count']} шт.    |    "
            f"4. Средняя цена позиции: {summary['average_price']} руб.\n"
            f"5. Поступления за период: +{summary['period_incoming_qty']} шт.    |    "
            f"6. Списания за период: -{summary['period_outgoing_qty']} шт.    |    "
            f"Самый востребованный: {summary['top_demanded_product']}"
        )
        self.lbl_kpi.config(text=kpi_text)

        for w in self.chart_container.winfo_children():
            w.destroy()
        fig = self.analytics.generate_charts(self.var_date_from.get(), self.var_date_to.get())
        canvas = FigureCanvasTkAgg(fig, master=self.chart_container)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def _export_analytics(self):
        filepath = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV файлы", "*.csv")])
        if not filepath:
            return
        try:
            self.reports.export_analytics_csv(self.last_summary, filepath)
            messagebox.showinfo("Экспорт завершён", f"Аналитический отчёт сохранён:\n{filepath}")
            if self.auth.current_user.role == "admin":
                self._refresh_audit_table()
        except Exception as e:
            messagebox.showerror("Ошибка экспорта", str(e))

    def _build_audit_tab(self):
        fbar = ttk.LabelFrame(self.tab_audit, text="Фильтрация журнала аудита", padding=8)
        fbar.pack(fill="x", padx=8, pady=5)

        tk.Label(fbar, text="Пользователь:").pack(side="left")
        self.var_audit_user = tk.StringVar()
        ttk.Entry(fbar, textvariable=self.var_audit_user, width=18).pack(side="left", padx=6)

        tk.Label(fbar, text="Тип действия:").pack(side="left")
        self.var_audit_action = tk.StringVar()
        ttk.Combobox(
            fbar,
            textvariable=self.var_audit_action,
            values=["", "LOGIN", "LOGOUT", "ADD_PRODUCT", "UPDATE_PRICE", "STOCK_IN", "STOCK_OUT", "EXPORT_CSV", "EXPORT_ANALYTICS"],
            width=18,
        ).pack(side="left", padx=6)

        ttk.Button(fbar, text="Найти", command=self._refresh_audit_table).pack(side="left", padx=6)

        cols = ("id", "ts", "user", "action", "ent", "eid", "status", "old", "new", "details")
        self.tree_audit = ttk.Treeview(self.tab_audit, columns=cols, show="headings", height=20)
        headers = ["ID", "Дата и время", "Пользователь", "Действие", "Объект", "ID об.", "Результат", "Было", "Стало", "Описание"]
        widths = [40, 135, 100, 115, 75, 55, 75, 85, 85, 280]
        for c, h, w in zip(cols, headers, widths):
            self.tree_audit.heading(c, text=h)
            self.tree_audit.column(c, width=w, anchor="w" if c in ("details", "user") else "center")
        self.tree_audit.pack(fill="both", expand=True, padx=8, pady=6)

        self._refresh_audit_table()

    def _refresh_audit_table(self):
        logs = self.auth.search_audit_logs(
            username_query=self.var_audit_user.get(),
            action_filter=self.var_audit_action.get(),
        )
        for r in self.tree_audit.get_children():
            self.tree_audit.delete(r)
        for log in logs:
            self.tree_audit.insert("", "end", values=(
                log.log_id, log.timestamp, log.username, log.action, log.entity_type,
                log.entity_id, log.status, log.old_value, log.new_value, log.details
            ))


if __name__ == "__main__":
    app = WarehouseGUI()
    app.mainloop()

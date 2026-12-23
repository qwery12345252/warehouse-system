import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from app.database import Database
from app.auth_service import AuthService

class AnalyticsService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def query_products(
        self,
        search_text: str = "",
        category_id: Optional[int] = None,
        supplier_id: Optional[int] = None,
        stock_status: str = "ALL",
        archive_filter: str = "ACTIVE",
        min_price: Optional[Decimal] = None,
        max_price: Optional[Decimal] = None,
        sort_by: str = "id",
        sort_desc: bool = False,
    ) -> Dict[str, Any]:
        self.auth._require_auth()
        sql = """
            SELECT p.id, p.name, p.category_id, c.name AS category_name,
                   p.supplier_id, s.name AS supplier_name,
                   p.price, p.min_stock, p.quantity, p.is_deleted, p.archived_at
            FROM products p
            JOIN categories c ON p.category_id = c.id
            JOIN suppliers s ON p.supplier_id = s.id
            WHERE 1=1
        """
        params: List[Any] = []

        if archive_filter == "ACTIVE":
            sql += " AND p.is_deleted = 0"
        elif archive_filter == "ARCHIVED":
            sql += " AND p.is_deleted = 1"

        if search_text.strip():
            q = f"%{search_text.strip().lower()}%"
            sql += """
                AND (
                    LOWER(p.name) LIKE ?
                    OR LOWER(c.name) LIKE ?
                    OR LOWER(s.name) LIKE ?
                    OR CAST(p.id AS TEXT) LIKE ?
                )
            """
            params.extend([q, q, q, q])

        if category_id is not None:
            sql += " AND p.category_id = ?"
            params.append(category_id)

        if supplier_id is not None:
            sql += " AND p.supplier_id = ?"
            params.append(supplier_id)

        if stock_status == "DEFICIT":
            sql += " AND p.quantity < p.min_stock"
        elif stock_status == "NORMAL":
            sql += " AND p.quantity >= p.min_stock"
        elif stock_status == "ZERO":
            sql += " AND p.quantity = 0"

        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        items = []
        for r in rows:
            price = Decimal(r["price"])
            if min_price is not None and price < min_price:
                continue
            if max_price is not None and price > max_price:
                continue

            is_arch = bool(r["is_deleted"])
            status_label = "Дефицит" if r["quantity"] < r["min_stock"] else "В норме"
            items.append({
                "id": r["id"],
                "name": r["name"],
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "supplier_id": r["supplier_id"],
                "supplier_name": r["supplier_name"],
                "price": price,
                "min_stock": r["min_stock"],
                "quantity": r["quantity"],
                "is_archived": is_arch,
                "archived_at": r["archived_at"] or "-",
                "status": f"В архиве ({r['archived_at']})" if is_arch else status_label,
                "total_value": (price * Decimal(r["quantity"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            })

        allowed_sort = {"id", "name", "price", "quantity"}
        key_field = sort_by if sort_by in allowed_sort else "id"
        items.sort(
            key=lambda x: x[key_field].lower() if isinstance(x[key_field], str) else x[key_field],
            reverse=sort_desc,
        )

        return {
            "items": items,
            "count": len(items),
            "message": "Записи по заданным условиям не найдены." if not items else f"Найдено записей: {len(items)}",
        }

    def get_analytics_summary(self, date_from: str = "2000-01-01", date_to: str = "2099-12-31") -> Dict[str, Any]:
        self.auth._require_auth()
        start_ts = f"{date_from.strip()}T00:00:00"
        end_ts = f"{date_to.strip()}T23:59:59"

        with self.db.connect() as conn:
            products = conn.execute(
                """
                SELECT p.id, p.name, p.price, p.quantity, p.min_stock, c.name AS category_name
                FROM products p
                JOIN categories c ON p.category_id = c.id
                WHERE p.is_deleted = 0
                """
            ).fetchall()

            archived_count = conn.execute("SELECT COUNT(*) AS c FROM products WHERE is_deleted = 1").fetchone()["c"]

            movements = conn.execute(
                """
                SELECT m.product_id, p.name AS product_name, m.movement_type, m.amount, m.timestamp
                FROM stock_movements m
                JOIN products p ON m.product_id = p.id
                WHERE m.timestamp >= ? AND m.timestamp <= ?
                """,
                (start_ts, end_ts),
            ).fetchall()

        total_inventory_value = sum(
            (Decimal(p["price"]) * Decimal(p["quantity"]) for p in products), Decimal("0.00")
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        deficit_count = sum(1 for p in products if p["quantity"] < p["min_stock"])
        period_in = sum(m["amount"] for m in movements if m["movement_type"] == "in")
        period_out = sum(m["amount"] for m in movements if m["movement_type"] == "out")

        avg_price = (
            (sum((Decimal(p["price"]) for p in products), Decimal("0.00")) / Decimal(len(products)))
            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if products else Decimal("0.00")
        )

        product_stats: Dict[int, Dict[str, Any]] = {}
        for p in products:
            product_stats[p["id"]] = {
                "product_id": p["id"],
                "product_name": p["name"],
                "category_name": p["category_name"],
                "in_qty": 0,
                "out_qty": 0,
                "current_qty": p["quantity"],
                "total_value": (Decimal(p["price"]) * Decimal(p["quantity"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            }

        out_by_product: Dict[str, int] = {}
        for m in movements:
            pid = m["product_id"]
            if pid not in product_stats:
                product_stats[pid] = {
                    "product_id": pid,
                    "product_name": m["product_name"],
                    "category_name": "Архив",
                    "in_qty": 0,
                    "out_qty": 0,
                    "current_qty": 0,
                    "total_value": Decimal("0.00"),
                }
            if m["movement_type"] == "in":
                product_stats[pid]["in_qty"] += m["amount"]
            elif m["movement_type"] == "out":
                product_stats[pid]["out_qty"] += m["amount"]
                out_by_product[m["product_name"]] = out_by_product.get(m["product_name"], 0) + m["amount"]

        all_products_analytics = sorted(
            product_stats.values(),
            key=lambda x: (-x["out_qty"], x["product_id"]),
        )

        top_product = (
            max(out_by_product.items(), key=lambda x: x[1]) if out_by_product else ("Нет отгрузок", 0)
        )

        by_category: Dict[str, Dict[str, Any]] = {}
        for p in products:
            cat = p["category_name"]
            if cat not in by_category:
                by_category[cat] = {"category": cat, "sku_count": 0, "total_qty": 0, "total_value": Decimal("0.00")}
            by_category[cat]["sku_count"] += 1
            by_category[cat]["total_qty"] += p["quantity"]
            by_category[cat]["total_value"] = (
                by_category[cat]["total_value"] + Decimal(p["price"]) * Decimal(p["quantity"])
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return {
            "period": f"{date_from} — {date_to}",
            "total_sku": len(products),
            "archived_count": archived_count,
            "total_inventory_value": total_inventory_value,
            "deficit_count": deficit_count,
            "period_incoming_qty": period_in,
            "period_outgoing_qty": period_out,
            "average_price": avg_price,
            "top_demanded_product": f"{top_product[0]} ({top_product[1]} шт.)",
            "categories": list(by_category.values()),
            "all_products_analytics": all_products_analytics,
            "top_outgoing_map": dict(sorted(out_by_product.items(), key=lambda x: x[1], reverse=True)[:5]),
        }

    def generate_charts(self, date_from: str = "2000-01-01", date_to: str = "2099-12-31"):
        summary = self.get_analytics_summary(date_from, date_to)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5), dpi=100)
        fig.patch.set_facecolor("#F8FAFC")

        cats = summary["categories"]
        if cats and any(float(c["total_value"]) > 0 for c in cats):
            labels = [c["category"] for c in cats if float(c["total_value"]) > 0]
            values = [float(c["total_value"]) for c in cats if float(c["total_value"]) > 0]
            ax1.pie(values, labels=labels, autopct="%1.1f%%", startangle=140)
            ax1.set_title("Структура стоимости запасов по категориям", fontsize=10, fontweight="bold")
        else:
            ax1.text(0.5, 0.5, "Нет данных по запасам", ha="center", va="center")
            ax1.set_title("Структура стоимости запасов", fontsize=10)

        top_map = summary["top_outgoing_map"]
        if top_map:
            names = [n[:16] + "…" if len(n) > 16 else n for n in top_map.keys()]
            counts = list(top_map.values())
            bars = ax2.bar(names, counts, color="#2563EB")
            ax2.set_title(f"Топ-5 отгружаемых товаров ({summary['period']})", fontsize=10, fontweight="bold")
            ax2.set_ylabel("Списано, шт.")
            ax2.tick_params(axis="x", rotation=20)
            for bar in bars:
                h = bar.get_height()
                ax2.text(bar.get_x() + bar.get_width() / 2, h, f"{int(h)}", ha="center", va="bottom", fontsize=8)
        else:
            ax2.text(0.5, 0.5, "Нет списаний за выбранный период", ha="center", va="center")
            ax2.set_title("Топ-5 отгружаемых товаров", fontsize=10)

        plt.tight_layout()
        return fig

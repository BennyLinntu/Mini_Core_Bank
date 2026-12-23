"""Product parameters by date."""

from datetime import date
from decimal import Decimal

from bank.products.base import Product
from bank.storage.database import Conn


def effective(conn: Conn, product: Product, on: date) -> dict[str, Decimal]:
    """Defaults from code, replaced by the newest approved value for that date."""
    rows = conn.execute(
        "SELECT DISTINCT ON (name) name, value FROM product_parameters "
        "WHERE product_code = %s AND product_version = %s AND effective_from <= %s "
        "ORDER BY name, effective_from DESC",
        [product.code, product.version, on],
    )
    return {**product.defaults(), **{row["name"]: row["value"] for row in rows}}

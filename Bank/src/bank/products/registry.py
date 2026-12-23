"""Finds product versions. Accounts store a version, so old accounts keep old rules."""

from bank.domain.errors import NotFound
from bank.products.base import Product
from bank.products.everyday import EverydayV1
from bank.products.loan import PersonalLoanV1
from bank.products.savings import SavingsV1, SavingsV2

_ALL: tuple[Product, ...] = (EverydayV1(), SavingsV1(), SavingsV2(), PersonalLoanV1())
_BY_KEY = {(product.code, product.version): product for product in _ALL}


def all_products() -> tuple[Product, ...]:
    return _ALL


def get_product(code: str, version: int) -> Product:
    try:
        return _BY_KEY[code, version]
    except KeyError:
        raise NotFound(f"There is no product {code} version {version}.") from None


def latest_product(code: str) -> Product:
    versions = [product for product in _ALL if product.code == code]
    if not versions:
        raise NotFound(f"There is no product {code}.")
    return max(versions, key=lambda product: product.version)

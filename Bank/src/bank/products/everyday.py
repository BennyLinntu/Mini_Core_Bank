"""Everyday transaction account."""

from bank.domain.ledger import Category
from bank.domain.money import ZERO
from bank.products.base import PostingContext, Product, Rejection, insufficient_funds


class EverydayV1(Product):
    """No interest and no fees. May have an arranged overdraft, set per account."""

    code = "everyday"
    version = 1
    name = "Everyday account"
    category = Category.LIABILITY

    def before_posting(self, context: PostingContext) -> Rejection | None:
        after = context.balance + context.change
        if context.change < ZERO and after < -context.overdraft_limit:
            return insufficient_funds()
        return None

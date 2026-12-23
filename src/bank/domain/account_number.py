"""Account numbers with a check digit, so that a mistyped number is caught early."""

PREFIX = "MCB"


def _luhn_digit(digits: str) -> int:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 0:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return (10 - total % 10) % 10


def make_account_number(sequence: int) -> str:
    if not 0 < sequence < 1_000_000_000:
        raise ValueError("sequence is out of range")
    digits = f"{sequence:09d}"
    return f"{PREFIX}{digits}{_luhn_digit(digits)}"


def is_valid_account_number(number: str) -> bool:
    digits = number.removeprefix(PREFIX)
    return (
        number.startswith(PREFIX)
        and len(digits) == 10
        and digits.isascii()
        and digits.isdigit()
        and _luhn_digit(digits[:-1]) == int(digits[-1])
    )

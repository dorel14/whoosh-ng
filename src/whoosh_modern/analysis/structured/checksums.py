"""Check digits, written once for every identifier that uses them."""

from __future__ import annotations

__all__ = ["gs1_check_digit", "is_digits", "iso7064_mod97", "luhn_check_digit"]


def is_digits(text: str) -> bool:
    """Return whether ``text`` holds ASCII digits only, and at least one."""
    return text.isascii() and text.isdigit()


def gs1_check_digit(digits: str) -> int:
    """Return the GS1 modulo 10 digit that follows ``digits`` (GTIN, SSCC, GLN, ISBN-13).

    Args:
        digits: The digits before the check digit.
    """
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits)))
    return -total % 10


def luhn_check_digit(digits: str) -> int:
    """Return the Luhn digit that follows ``digits`` (payment cards, SIREN, IMEI).

    Args:
        digits: The digits before the check digit.
    """
    total = 0
    for i, d in enumerate(reversed(digits)):
        value = int(d) * (2 if i % 2 == 0 else 1)
        total += value - 9 if value > 9 else value
    return -total % 10


def iso7064_mod97(text: str) -> int:
    """Return ``text`` modulo 97, letters counting as 10 to 35 (IBAN gives 1).

    Args:
        text: Digits and ASCII letters.
    """
    return int("".join(str(int(char, 36)) for char in text)) % 97

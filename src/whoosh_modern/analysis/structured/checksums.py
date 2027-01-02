"""Check digits, written once for every identifier that uses them."""

from __future__ import annotations

__all__ = [
    "gs1_check_digit",
    "is_digits",
    "iso6346_check_digit",
    "iso7064_mod97",
    "luhn_check_digit",
]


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


#: Value of each character: letters follow the digits and skip the multiples of 11.
_ISO6346 = {
    char: value
    for char, value in zip(
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        (n for n in range(39) if n % 11 or not n),
        strict=True,
    )
}


def iso6346_check_digit(text: str) -> int:
    """Return the check digit of a container number, or of a customs declaration.

    Args:
        text: Digits and capitals, without the check digit.
    """
    return sum(_ISO6346[c] * 2**n for n, c in enumerate(text)) % 11 % 10

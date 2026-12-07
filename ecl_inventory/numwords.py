"""Amounts in words for invoices, e.g. 'Myanmar Kyats One Hundred Twenty Thousand Only'."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
         "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen",
         "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
_SCALES = ["", "Thousand", "Million", "Billion", "Trillion"]

CURRENCY_NAMES = {
    "MMK": ("Myanmar Kyats", "Pyas"),
    "USD": ("US Dollars", "Cents"),
    "THB": ("Thai Baht", "Satang"),
    "SGD": ("Singapore Dollars", "Cents"),
}


def _below_thousand(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} Hundred")
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else ""))
    elif n:
        parts.append(_ONES[n])
    return " ".join(parts)


def int_to_words(n: int) -> str:
    if n == 0:
        return "Zero"
    if n < 0:
        return "Minus " + int_to_words(-n)
    words = []
    scale = 0
    while n:
        chunk = n % 1000
        if chunk:
            if scale >= len(_SCALES):
                raise ValueError("Number too large")
            words.insert(0, (_below_thousand(chunk) + (f" {_SCALES[scale]}" if _SCALES[scale] else "")))
        n //= 1000
        scale += 1
    return " ".join(words)


def amount_in_words(amount: Decimal, currency: str = "MMK", decimals: int = 0) -> str:
    major_name, minor_name = CURRENCY_NAMES.get(currency.upper(), (currency.upper(), "Cents"))
    q = Decimal(1).scaleb(-decimals) if decimals else Decimal(1)
    amount = Decimal(amount).quantize(q, rounding=ROUND_HALF_UP)
    major = int(amount)
    text = f"{major_name} {int_to_words(major)}"
    if decimals:
        minor = int((amount - major) * (10 ** decimals))
        if minor:
            text += f" and {int_to_words(minor)} {minor_name}"
    return text + " Only"


# ---- Burmese ----------------------------------------------------------------------------------
_MY_DIGITS = ["", "တစ်", "နှစ်", "သုံး", "လေး", "ငါး", "ခြောက်", "ခုနစ်", "ရှစ်", "ကိုး"]
# Place names; the second form is used when more of the number follows (creaky tone),
# e.g. 1,250 = တစ်ထောင့်နှစ်ရာ့ငါးဆယ်.
_MY_PLACES = [(1_000_000, "သန်း", "သန်း"), (100_000, "သိန်း", "သိန်း"),
              (10_000, "သောင်း", "သောင်း"), (1_000, "ထောင်", "ထောင့်"),
              (100, "ရာ", "ရာ့"), (10, "ဆယ်", "ဆယ့်")]
_KUTE = 10_000_000                      # ကုဋေ (ten million)

MY_CURRENCY_NAMES = {
    "MMK": ("ကျပ်", "ပြား"),
    "USD": ("အမေရိကန်ဒေါ်လာ", "ဆင့်"),
    "THB": ("ထိုင်းဘတ်", "စတန်"),
    "SGD": ("စင်ကာပူဒေါ်လာ", "ဆင့်"),
}


def int_to_burmese(n: int) -> str:
    """Burmese number words: 250000 -> 'နှစ်သိန်းငါးသောင်း'."""
    if n == 0:
        return "သုည"
    if n < 0:
        return "အနုတ် " + int_to_burmese(-n)
    if n >= _KUTE:
        high, rest = divmod(n, _KUTE)
        return int_to_burmese(high) + "ကုဋေ" + (int_to_burmese(rest) if rest else "")
    parts = []
    for place, plain, joined in _MY_PLACES:
        d, n = divmod(n, place)
        if d:
            parts.append(_MY_DIGITS[d] + (joined if n else plain))
    if n:
        parts.append(_MY_DIGITS[n])
    return "".join(parts)


def amount_in_burmese(amount: Decimal, currency: str = "MMK", decimals: int = 0) -> str:
    """'ကျပ် နှစ်သိန်းငါးသောင်း တိတိ' (exactly two hundred and fifty thousand kyats)."""
    major_name, minor_name = MY_CURRENCY_NAMES.get(currency.upper(), (currency.upper(), ""))
    q = Decimal(1).scaleb(-decimals) if decimals else Decimal(1)
    amount = Decimal(amount).quantize(q, rounding=ROUND_HALF_UP)
    major = int(amount)
    text = f"{major_name} {int_to_burmese(major)}"
    if decimals:
        minor = int((amount - major) * (10 ** decimals))
        if minor:
            return f"{text} {minor_name} {int_to_burmese(minor)}"
    return text + " တိတိ"

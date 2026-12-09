"""Number: Laravel's number helpers, written in Python.

    Number.format(100000)                 # '100,000'
    Number.currency(1000, 'NGN')          # 'NGN 1,000.00'
    Number.fileSize(1024 * 1024)          # '1 MB'
    Number.forHumans(1_500_000)           # '1.5 million'
    Number.abbreviate(1_500_000)          # '1.5M'
    Number.ordinal(21)                    # '21st'
    Number.spell(102)                     # 'one hundred two'

Formatting is English (a comma between thousands, a dot before decimals).
"""

from __future__ import annotations

from typing import Any

_CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "NGN": "₦", "JPY": "¥", "INR": "₹", "GHS": "GH₵",
                     "KES": "KSh", "ZAR": "R", "CAD": "CA$", "AUD": "A$", "CNY": "CN¥"}
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10 ** 15, "quadrillion"), (10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")]
_ORDINAL_WORDS = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
                  "nine": "ninth", "twelve": "twelfth"}


class Number:
    _currency = "USD"

    @staticmethod
    def format(number: float, precision: int | None = None, maxPrecision: int | None = None) -> str:
        """Thousands separated, with exactly `precision` decimals or at most `maxPrecision`."""
        if precision is not None:
            return f"{number:,.{precision}f}"
        if maxPrecision is not None:
            text = f"{number:,.{maxPrecision}f}"
            return text.rstrip("0").rstrip(".") if "." in text else text
        if float(number).is_integer():
            return f"{int(number):,}"
        text = f"{number:,.15g}" if abs(number) < 1e15 else f"{number:,}"
        return text

    @staticmethod
    def percentage(number: float, precision: int = 0, maxPrecision: int | None = None) -> str:
        return Number.format(number, None if maxPrecision is not None else precision, maxPrecision) + "%"

    @classmethod
    def currency(cls, amount: float, currency: str | None = None, precision: int = 2) -> str:
        """Number.currency(1000) is '$1,000.00'; currencies without a symbol here print their code."""
        code = (currency or cls._currency).upper()
        symbol = _CURRENCY_SYMBOLS.get(code)
        formatted = f"{abs(amount):,.{precision}f}"
        sign = "-" if amount < 0 else ""
        return f"{sign}{symbol}{formatted}" if symbol else f"{sign}{code} {formatted}"

    @classmethod
    def useCurrency(cls, currency: str) -> None:
        """The currency Number.currency uses when none is given."""
        cls._currency = currency.upper()

    @classmethod
    def defaultCurrency(cls) -> str:
        return cls._currency

    @staticmethod
    def fileSize(bytes: float, precision: int = 0, maxPrecision: int | None = None) -> str:
        """Number.fileSize(1024) is '1 KB'."""
        units = ["B", "KB", "MB", "GB", "TB", "PB", "EB", "ZB", "YB"]
        size = float(bytes)
        index = 0
        while abs(size) >= 1024 and index < len(units) - 1:
            size /= 1024
            index += 1
        return f"{Number.format(size, None if maxPrecision is not None else precision, maxPrecision)} {units[index]}"

    @staticmethod
    def forHumans(number: float, precision: int = 0, maxPrecision: int | None = None, abbreviate: bool = False) -> str:
        """Number.forHumans(1500000, 1) is '1.5 million'."""
        units = [(10 ** 15, "quadrillion", "Q"), (10 ** 12, "trillion", "T"), (10 ** 9, "billion", "B"),
                 (10 ** 6, "million", "M"), (10 ** 3, "thousand", "K")]
        sign = "-" if number < 0 else ""
        value = abs(number)
        for size, word, letter in units:
            if value >= size:
                shown = Number.format(value / size, None if maxPrecision is not None else precision, maxPrecision)
                return f"{sign}{shown}{letter}" if abbreviate else f"{sign}{shown} {word}"
        return sign + Number.format(value, None if maxPrecision is not None else precision, maxPrecision)

    @staticmethod
    def abbreviate(number: float, precision: int = 0, maxPrecision: int | None = None) -> str:
        """Number.abbreviate(1500000, 1) is '1.5M'."""
        return Number.forHumans(number, precision, maxPrecision, abbreviate=True)

    @staticmethod
    def ordinal(number: int) -> str:
        """1st, 2nd, 3rd, 11th, 21st."""
        if 10 <= number % 100 <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
        return f"{number}{suffix}"

    @staticmethod
    def spell(number: int, after: int | None = None, until: int | None = None) -> str:
        """The number in words. With `after`, numbers up to it stay digits; with `until`, numbers from it do."""
        if (after is not None and number <= after) or (until is not None and number >= until):
            return Number.format(number)
        return _spellInteger(int(number))

    @staticmethod
    def spellOrdinal(number: int) -> str:
        """Number.spellOrdinal(21) is 'twenty-first'."""
        words = _spellInteger(int(number))
        head, separator, last = words.rpartition(" ")
        prefix, dash, final = last.rpartition("-")
        if final in _ORDINAL_WORDS:
            final = _ORDINAL_WORDS[final]
        elif final.endswith("y"):
            final = final[:-1] + "ieth"
        else:
            final += "th"
        return f"{head}{separator}{prefix}{dash}{final}"

    @staticmethod
    def clamp(number: float, minimum: float, maximum: float) -> float:
        return max(minimum, min(maximum, number))

    @staticmethod
    def pairs(to: int, by: int, offset: int = 1) -> list[list[int]]:
        """Ranges of `by` up to `to`: Number.pairs(25, 10) is [[1, 10], [11, 20], [21, 25]]."""
        result = []
        for start in range(0, to, by):
            result.append([start + offset, min(start + by, to)])
        return result

    @staticmethod
    def trim(number: float) -> int | float:
        """Drops a zero fraction: Number.trim(12.0) is 12, Number.trim(12.30) is 12.3."""
        return int(number) if float(number).is_integer() else float(number)

    @staticmethod
    def parseInt(value: Any) -> int | None:
        try:
            return int(str(value).replace(",", "").strip())
        except ValueError:
            return None

    @staticmethod
    def parseFloat(value: Any) -> float | None:
        try:
            return float(str(value).replace(",", "").strip())
        except ValueError:
            return None


def _spellInteger(number: int) -> str:
    if number < 0:
        return "minus " + _spellInteger(-number)
    if number < 20:
        return _ONES[number]
    if number < 100:
        tens, ones = divmod(number, 10)
        return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")
    if number < 1000:
        hundreds, rest = divmod(number, 100)
        return f"{_ONES[hundreds]} hundred" + (f" {_spellInteger(rest)}" if rest else "")
    for size, word in _SCALES:
        if number >= size:
            count, rest = divmod(number, size)
            return f"{_spellInteger(count)} {word}" + (f" {_spellInteger(rest)}" if rest else "")
    return str(number)

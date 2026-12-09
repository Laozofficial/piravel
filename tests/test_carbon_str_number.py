"""Carbon's methods are real methods, and Str, Number and the extra helpers match Laravel's."""

import pytest

from venom import (Carbon, Number, Str, dd, e, literal, object_get, once, secure_url, throw_if, throw_unless,
                   transform, when)
from venom.support.carbon import TUESDAY


def test_carbon_methods_are_real_methods():
    for name in ("addDays", "addDay", "subWeeks", "addMonthsWithOverflow", "addCenturies", "subMilliseconds"):
        assert name in vars(Carbon), name


def test_carbon_additions():
    moment = Carbon.parse("2026-12-09 10:31:20")   # a Wednesday
    assert moment.addWeekdays(3).toDateString() == "2026-12-14"
    assert moment.subWeekdays(3).toDateString() == "2026-12-04"
    assert moment.endOfHour().toTimeString() == "10:59:59"
    assert moment.nthOfMonth(2, TUESDAY).toDateString() == "2026-12-08"
    assert moment.nthOfMonth(6, TUESDAY) is None
    assert moment.roundHour().toDateTimeString() == "2026-12-09 11:00:00"
    assert moment.floorDay().toDateTimeString() == "2026-12-09 00:00:00"
    assert moment.ceilDay().toDateTimeString() == "2026-12-10 00:00:00"
    assert moment.diffInWeekdays(moment.addDays(7)) == 5
    assert moment.isSameWeek(moment.addDays(2)) and not moment.isSameWeek(moment.addDays(7))
    assert moment.startOfDay().isMidnight() and moment.setTime(12, 0).isNoon()
    assert moment.betweenExcluded(moment.subDay(), moment.addDay())
    assert not moment.betweenExcluded(moment, moment.addDay())
    assert moment.average(moment.addHours(2)).toTimeString() == "11:31:20"
    assert moment.toW3cString() == "2026-12-09T10:31:20+00:00"
    assert Carbon.createMidnightDate(2026, 1, 2).toDateTimeString() == "2026-01-02 00:00:00"


def test_new_str_methods():
    assert Str.numbers("(555) 123-4567") == "5551234567"
    assert Str.transliterate("Crème brûlée") == "Creme brulee"
    assert Str.doesntStartWith("venom", "py") and Str.doesntEndWith("venom", "py")
    assert Str.repeat("ab", 3) == "ababab"
    assert str(Str.of("app.Models.Post").classBasename()) == "Post"
    assert Str.of("2026-12-09").toDate().toDateString() == "2026-12-09"
    assert str(Str.of("venom").whenExactly("venom", lambda value: value.upper())) == "VENOM"
    assert str(Str.of("venom").whenIs("ven*", lambda value: value.append("!"))) == "venom!"


def test_number():
    assert Number.format(1234567.891, 2) == "1,234,567.89"
    assert Number.format(100000) == "100,000"
    assert Number.format(12.5000, maxPrecision=2) == "12.5"
    assert Number.percentage(12.345, 1) == "12.3%"
    assert Number.currency(1000) == "$1,000.00"
    assert Number.currency(-5, "XYZ") == "-XYZ 5.00"
    assert Number.fileSize(1024 * 1024) == "1 MB" and Number.fileSize(1536, 1) == "1.5 KB"
    assert Number.forHumans(1_500_000, 1) == "1.5 million" and Number.abbreviate(2500, 1) == "2.5K"
    assert [Number.ordinal(n) for n in (1, 2, 3, 11, 12, 13, 21, 102)] == \
        ["1st", "2nd", "3rd", "11th", "12th", "13th", "21st", "102nd"]
    assert Number.spell(1102) == "one thousand one hundred two"
    assert Number.spell(5, after=10) == "5"
    assert [Number.spellOrdinal(n) for n in (1, 12, 21, 40)] == ["first", "twelfth", "twenty-first", "fortieth"]
    assert Number.clamp(105, 0, 100) == 100
    assert Number.pairs(25, 10) == [[1, 10], [11, 20], [21, 25]]
    assert Number.trim(12.0) == 12 and Number.trim(12.30) == 12.3


def test_extra_helpers():
    assert e("<b>Venom</b>") == "&lt;b&gt;Venom&lt;/b&gt;"
    assert when(True, "yes", "no") == "yes" and when(0, "yes", lambda condition: "no") == "no"
    assert transform(5, lambda value: value * 2) == 10 and transform("", len, "blank") == "blank"
    assert literal(name="Venom").name == "Venom"
    assert object_get(literal(a=literal(b=3)), "a.b") == 3 and object_get(literal(), "missing", 7) == 7
    with pytest.raises(ValueError):
        throw_if(True, ValueError, "boom")
    with pytest.raises(PermissionError):
        throw_unless(False, PermissionError("no"))
    assert throw_if(False, ValueError) is False
    assert secure_url("/a").startswith("https://")


def test_once_remembers_per_call_site():
    calls = []

    def expensive():
        return once(lambda: calls.append(1) or len(calls))

    assert expensive() == 1 and expensive() == 1 and calls == [1]


def test_dd_outside_a_request_exits():
    with pytest.raises(SystemExit):
        dd({"a": 1})

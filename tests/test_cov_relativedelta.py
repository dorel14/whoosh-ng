"""Tests for whoosh.support.relativedelta."""

from datetime import date, datetime

import pytest

from whoosh.support.relativedelta import FR, MO, SU, TU, relativedelta, weekday


def test_weekday_call_eq_repr():
    assert MO(+2).n == 2
    assert MO(+2) == weekday(0, 2)
    assert MO != TU
    assert MO != "monday"
    assert MO(None) is MO
    assert repr(MO) == "MO"
    assert repr(FR(-1)) == "FR(-1)"


def test_add_months_clamps_day():
    assert date(2024, 1, 31) + relativedelta(months=1) == date(2024, 2, 29)
    assert date(2023, 1, 31) + relativedelta(months=1) == date(2023, 2, 28)
    assert date(2024, 12, 15) + relativedelta(months=2) == date(2025, 2, 15)
    assert date(2024, 1, 15) + relativedelta(months=-2) == date(2023, 11, 15)


def test_add_years_weeks_days():
    assert date(2020, 2, 29) + relativedelta(years=1) == date(2021, 2, 28)
    assert date(2024, 1, 1) + relativedelta(weeks=2, days=1) == date(2024, 1, 16)


def test_absolute_fields_replace():
    rd = relativedelta(year=2000, month=6, day=1, hour=9)
    assert datetime(2024, 1, 15, 22, 5) + rd == datetime(2000, 6, 1, 9, 5)


def test_time_units_promote_date_to_datetime():
    result = date(2024, 1, 1) + relativedelta(hours=5)
    assert result == datetime(2024, 1, 1, 5, 0)


def test_normalisation_carries_overflow():
    rd = relativedelta(seconds=3725, months=14)
    assert (rd.hours, rd.minutes, rd.seconds) == (1, 2, 5)
    assert (rd.years, rd.months) == (1, 2)
    neg = relativedelta(minutes=-90)
    assert (neg.hours, neg.minutes) == (-1, -30)
    rd = relativedelta(microseconds=2_500_000)
    assert (rd.seconds, rd.microseconds) == (2, 500_000)
    assert relativedelta(hours=49).days == 2


def test_weekday_next_and_previous():
    # 2024-01-10 is a Wednesday
    d = date(2024, 1, 10)
    assert d + relativedelta(weekday=MO) == date(2024, 1, 15)
    assert d + relativedelta(weekday=MO(-1)) == date(2024, 1, 8)
    assert d + relativedelta(weekday=MO(+2)) == date(2024, 1, 22)
    assert d + relativedelta(weekday=2) == d  # int 2 == WE
    assert date(2024, 1, 14) + relativedelta(weekday=SU) == date(2024, 1, 14)


def test_yearday_and_nlyearday():
    assert relativedelta(yearday=32).month == 2
    assert relativedelta(yearday=32).day == 1
    rd = relativedelta(yearday=60)
    assert rd.leapdays == -1
    assert (rd.month, rd.day) == (3, 1)
    assert date(2023, 1, 1) + relativedelta(nlyearday=366) == date(2023, 12, 31)
    with pytest.raises(ValueError, match="invalid year day"):
        relativedelta(yearday=367)


def test_leapdays_only_after_february_in_leap_year():
    rd = relativedelta(leapdays=1, month=3, day=1)
    assert date(2024, 1, 1) + rd == date(2024, 3, 2)
    assert date(2023, 1, 1) + rd == date(2023, 3, 1)


def test_diff_of_two_dates():
    rd = relativedelta(date(2024, 3, 15), date(2023, 1, 10))
    assert (rd.years, rd.months, rd.days) == (1, 2, 5)
    assert date(2023, 1, 10) + rd == date(2024, 3, 15)
    back = relativedelta(date(2023, 1, 10), date(2024, 3, 15))
    assert date(2024, 3, 15) + back == date(2023, 1, 10)


def test_diff_mixed_date_and_datetime():
    rd = relativedelta(datetime(2024, 1, 2, 3, 0), date(2024, 1, 1))
    assert (rd.days, rd.hours) == (1, 3)


def test_diff_type_error():
    with pytest.raises(TypeError):
        relativedelta("a", "b")


def test_radd_type_error():
    with pytest.raises(TypeError):
        relativedelta(days=1).__radd__("2024-01-01")


def test_rsub_subtracts_from_date():
    assert date(2024, 3, 31) - relativedelta(months=1) == date(2024, 2, 29)


def test_neg_mul_bool_eq():
    rd = relativedelta(years=1, months=2, days=3)
    neg = -rd
    assert (neg.years, neg.months, neg.days) == (-1, -2, -3)
    assert rd * 2 == relativedelta(years=2, months=4, days=6)
    assert bool(relativedelta()) is False
    assert bool(relativedelta(days=1)) is True
    assert bool(relativedelta(day=1)) is True
    assert bool(relativedelta(weekday=MO)) is True
    assert rd == relativedelta(years=1, months=2, days=3)
    assert rd != relativedelta(years=1)
    assert rd != 5
    assert relativedelta(weekday=MO) == relativedelta(weekday=MO(+1))
    assert relativedelta(weekday=MO) != relativedelta(weekday=MO(+2))
    assert relativedelta(weekday=MO) != relativedelta(weekday=TU)
    assert relativedelta(weekday=MO) != relativedelta()


def test_add_relativedeltas():
    total = relativedelta(months=1, days=2) + relativedelta(months=2, days=5, year=2000)
    assert (total.months, total.days, total.year) == (3, 7, 2000)
    with pytest.raises(TypeError):
        relativedelta() + 1
    with pytest.raises(TypeError):
        relativedelta() - 1


def test_repr_lists_only_set_fields():
    r = repr(relativedelta(years=1, days=-2, month=5, weekday=MO(+1)))
    assert r == "relativedelta(years=+1, days=-2, month=5, weekday=MO(+1))"
    assert repr(relativedelta()) == "relativedelta()"


@pytest.mark.xfail(strict=True, reason="BUG: __sub__ computes other - self instead of self - other")
def test_sub_relativedeltas_is_self_minus_other():
    result = relativedelta(months=5) - relativedelta(months=2)
    assert result.months == 3


@pytest.mark.xfail(
    strict=True, reason="BUG: only __div__ defined, so relativedelta / 2 raises TypeError on py3"
)
def test_truediv():
    assert (relativedelta(days=4) / 2).days == 2


@pytest.mark.xfail(
    strict=True,
    reason="BUG: __eq__ ignores microseconds (relativedelta(microseconds=1) == relativedelta())",
)
def test_eq_considers_microseconds():
    assert relativedelta(microseconds=1) != relativedelta()


@pytest.mark.xfail(
    strict=True, reason="BUG: __add__ sets microsecond=other.second or self.microsecond (typo)"
)
def test_add_keeps_microsecond():
    total = relativedelta(microsecond=5) + relativedelta(second=9)
    assert total.microsecond == 5

# type: ignore
"""Query parser and date parser regressions also fixed in the whoosh3 fork."""

from datetime import UTC, datetime

from whoosh import fields, qparser, query
from whoosh.qparser import dateparse
from whoosh.util import times

SCHEMA = fields.Schema(
    t=fields.TEXT,
    n=fields.NUMERIC,
    b=fields.BOOLEAN,
    d=fields.DATETIME,
)


def _parse(text, date=False):
    p = qparser.QueryParser("d" if date else "t", SCHEMA)
    if date:
        p.add_plugin(dateparse.DateParserPlugin(datetime(2020, 6, 15, tzinfo=UTC)))
    return p.parse(text)


def test_quoted_value_on_atomic_fields():
    assert _parse('n:"5"') == _parse("n:5")
    assert _parse('b:"true"') == _parse("b:true")
    assert isinstance(_parse('d:"2020-01-02"', True), query.Query)
    assert not isinstance(_parse('d:"2020-01-02"', True), query.Phrase)
    assert _parse('d:"2020-01-02"', True) == _parse("d:2020-01-02", True)


def test_char_class_before_trailing_star_stays_wildcard():
    q = _parse("[abc]*")
    assert isinstance(q, query.Wildcard)
    assert q.text == "[abc]*"


def test_to_inside_words_not_a_range_separator():
    q = _parse("t:[tomato TO zebra]")
    assert (q.start, q.end) == ("tomato", "zebra")
    q = _parse("t:[apple TO potato]")
    assert (q.start, q.end) == ("apple", "potato")
    q = _parse("t:[cat TO]")
    assert (q.start, q.end) == ("cat", None)
    q = _parse("t:[TO dog]")
    assert (q.start, q.end) == (None, "dog")


def test_consecutive_unknown_fields_keep_text():
    q = _parse("foo:baz:qux")
    assert [s.text for s in q.subqueries] == ["foo", "baz", "qux"]


def test_iso_dates_parse_through_full_english_parser():
    e = dateparse.English()
    base = datetime(2020, 6, 15, tzinfo=UTC)
    day = e.date_from("2023-05-17", base)
    assert (day.start, day.end) == (
        datetime(2023, 5, 17, tzinfo=UTC),
        datetime(2023, 5, 17, 23, 59, 59, 999999, tzinfo=UTC),
    )
    t = e.date_from("2023-05-17T14:30", base)
    assert t.start == datetime(2023, 5, 17, 14, 30, tzinfo=UTC)
    assert e.date_from("2020-01-02 03:04:05", base).start == datetime(
        2020, 1, 2, 3, 4, 5, tzinfo=UTC
    )


def test_iso_t_in_quoted_query():
    q = _parse('d:"2020-01-02T03:04:05"', True)
    assert q.startdate == datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC)


def test_month_precision_date_does_not_absorb_colon_time():
    e = dateparse.English()
    assert e.date_from("2026-08 15:00", datetime(2020, 6, 15, tzinfo=UTC)) is None


def test_disambiguated_without_basedate():
    assert times.adatetime(year=2020, month=1).disambiguated() is not None
    ts = times.timespan(times.adatetime(hour=10), times.adatetime(hour=11))
    assert ts.disambiguated() is not None


def test_date_plugin_time_range_without_basedate():
    p = qparser.QueryParser("d", SCHEMA)
    p.add_plugin(dateparse.DateParserPlugin())
    q = p.parse("d:[10:00 TO 11:00]")
    assert isinstance(q, query.DateRange)

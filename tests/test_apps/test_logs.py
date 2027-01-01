"""Tests for LogSearchApplication on synthetic log lines."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from whoosh_modern.apps import TEMPLATES, LogSearchApplication
from whoosh_modern.apps.logs import (
    FACETS,
    LOG_ANALYZER,
    LogFormat,
    date_range,
    parse_lines,
    parse_otlp,
)
from whoosh_modern.storage import FileStorage

SSH = [
    "Dec 10 06:55:46 LabSZ sshd[24200]: Failed password for root from 198.51.100.23 port 22 ssh2",
    "Dec 10 07:02:01 LabSZ sshd[24201]: Accepted password for alice from 10.0.0.5 port 22 ssh2",
    "Dec 11 08:00:00 other sshd[1]: Connection closed by 10.0.0.5 [preauth]",
]
APACHE = [
    "[Sun Dec 04 04:47:44 2005] [notice] workerEnv.init() ok /etc/httpd/conf/workers2.properties",
    "[Sun Dec 04 04:51:09 2005] [error] [client 1.2.3.4] File does not exist: /var/www/x.php",
]


def tokens(text: str) -> list[str]:
    return [t.text for t in LOG_ANALYZER(text)]


def ids(hits) -> list[str]:
    return [h["id"] for h in hits]


@pytest.fixture
def ssh(tmp_path: Path):
    built = LogSearchApplication.from_lines(
        [*SSH, "", "garbage line with 10.0.0.5"],
        "openssh",
        storage=FileStorage(str(tmp_path / "ix")),
    ).build()
    yield built
    built.close()


def test_registry() -> None:
    assert TEMPLATES["logs"] is LogSearchApplication


def test_parse_formats() -> None:
    ssh = list(parse_lines(SSH, "openssh", year=2015))
    assert ssh[0]["timestamp"] == datetime(2015, 12, 10, 6, 55, 46)
    assert (ssh[0]["host"], ssh[0]["component"], ssh[0]["level"]) == ("LabSZ", "sshd", "warning")
    assert ssh[1]["level"] == "info"
    apache = list(parse_lines(APACHE, "apache"))
    assert apache[0]["timestamp"] == datetime(2005, 12, 4, 4, 47, 44)
    assert apache[0]["level"] == "notice"
    assert (apache[1]["host"], apache[1]["level"]) == ("1.2.3.4", "error")
    assert apache[1]["raw"] == APACHE[1]


def test_unknown_line_kept_raw() -> None:
    (doc,) = parse_lines(["not a log line", ""], "openssh")
    assert doc["raw"] == doc["message"] == "not a log line"
    assert "timestamp" not in doc


def test_custom_format() -> None:
    import re

    fmt = LogFormat(
        re.compile(r"(?P<timestamp>\d{4}-\d\d-\d\d) (?P<level>\w+) (?P<message>.*)"), "%Y-%m-%d"
    )
    (doc,) = parse_lines(["2020-01-02 WARN disk full"], fmt)
    assert doc["timestamp"] == datetime(2020, 1, 2)
    assert doc["level"] == "WARN"


def test_tokenisation() -> None:
    assert tokens("from 198.51.100.23 port") == [
        "from",
        "198.51.100.23",
        "198",
        "51",
        "100",
        "23",
        "port",
    ]
    path = ["/var/log/httpd.conf", "var", "log", "httpd.conf", "httpd", "conf"]
    assert tokens("/var/log/httpd.conf") == path
    error = ["net::err_timed_out", "net", "err_timed_out", "err", "timed", "out"]
    assert tokens("net::ERR_TIMED_OUT") == error
    assert "10.0.0.1" in tokens("http://10.0.0.1:8080/cart")
    assert tokens("org.apache.Foo") == ["org.apache.foo", "org", "apache", "foo"]
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    assert tokens(uuid)[0] == uuid
    assert "e89b" in tokens(uuid)
    assert tokens("x" * 300 + "=root")[-1] == "root"  # too long for the cache
    assert tokens("user=root") == ["user=root", "user", "root"]
    assert tokens("sshd[24200]:") == ["sshd", "24200"]


def test_search_whole_and_parts(ssh: LogSearchApplication) -> None:
    assert ids(ssh.search("198.51.100.23")) == ["0"]
    assert ids(ssh.search("51")) == ["0"]
    assert set(ids(ssh.search("10.0.0.5"))) == {"1", "2", "4"}


def test_level_facets_and_date_range(ssh: LogSearchApplication) -> None:
    res = ssh.faceted_search("10.0.0.5", facets=FACETS)
    assert res.facets["level"] == {"info": 2}
    assert res.facets["host"] == {"LabSZ": 1, "other": 1}
    day = ssh.search(
        "password", filter=date_range(datetime(2015, 12, 10), datetime(2015, 12, 10, 23, 59))
    )
    assert sorted(ids(day)) == ["0", "1"]
    filtered = ssh.faceted_search("password", facets=["level"], filters={"level": "warning"})
    assert ids(filtered.hits) == ["0"]


def test_unknown_line_searchable(ssh: LogSearchApplication) -> None:
    assert "4" in ids(ssh.search("garbage"))


def test_key_value_keeps_inner_ip() -> None:
    assert "198.51.100.23" in tokens("rhost=198.51.100.23")  # ggignore (documentation IP, RFC 5737)


# -- OpenTelemetry --------------------------------------------------------------------

TRACE = "5b8efff798038103d269b633813fc60c"


def _attribute(key: str, **value: object) -> dict[str, object]:
    return {"key": key, "value": value}


def _otlp(records: list[dict[str, object]], service: str = "checkout") -> str:
    """One synthetic OTLP JSON line, shaped as the Collector's file exporter writes it."""
    resource = [_attribute("service.name", stringValue=service)]
    resource.append(_attribute("host.name", stringValue="node-1"))
    scope_logs = [{"scope": {"name": "main"}, "logRecords": records}]
    return json.dumps(
        {"resourceLogs": [{"resource": {"attributes": resource}, "scopeLogs": scope_logs}]}
    )


PLACED = {
    "timeUnixNano": "1798761600123456789",
    "severityNumber": 9,
    "severityText": "INFO",
    "body": {"stringValue": "Order placed: 7f3c, 2 distinct items"},
    "traceId": TRACE,
}
FAILED = {
    "observedTimeUnixNano": "1798761601000000000",
    "severityNumber": 17,
    "body": {"stringValue": "failed to charge card"},
    "attributes": [
        _attribute("exception.type", stringValue="PaymentError"),
        _attribute("exception.message", stringValue="card expired"),
        _attribute("{OriginalFormat}", stringValue="failed to charge {What}"),
    ],
}


def test_otlp_record_fields() -> None:
    placed, failed = parse_otlp([_otlp([PLACED, FAILED]), "", '{"resourceSpans": []}'])
    assert (placed["service"], placed["host"], placed["component"]) == (
        "checkout",
        "node-1",
        "main",
    )
    assert (placed["level"], placed["trace_id"]) == ("info", TRACE)
    assert placed["timestamp"] == datetime(2027, 1, 1, 0, 0, 0, 123456)
    assert json.loads(placed["raw"]) == PLACED
    assert "exception" not in placed
    assert failed["timestamp"] == datetime(2027, 1, 1, 0, 0, 1)  # observed time
    assert (failed["id"], failed["level"]) == ("1", "error")
    assert failed["exception"] == "PaymentError\ncard expired"
    assert failed["log_template"] == "failed to charge {What}"


@pytest.mark.parametrize(
    ("record", "level", "message"),
    [
        ({"severityNumber": 1, "body": {"stringValue": "a"}}, "trace", "a"),
        ({"severityNumber": 13, "body": {"intValue": "42"}}, "warning", "42"),
        ({"severityNumber": 24, "body": {"boolValue": True}}, "fatal", "true"),
        ({"severityText": "WARN", "eventName": "page_view"}, "warn", "page_view"),
        (
            {
                "severityNumber": 5,
                "body": {
                    "kvlistValue": {
                        "values": [
                            _attribute("ids", arrayValue={"values": [{"intValue": "1"}]}),
                        ]
                    }
                },
            },
            "debug",
            '{"ids": [1]}',
        ),
    ],
)
def test_otlp_severities_and_bodies(record: dict, level: str, message: str) -> None:
    (doc,) = parse_otlp([_otlp([record])])
    assert (doc["level"], doc["message"]) == (level, message)
    assert "timestamp" not in doc


@pytest.mark.parametrize("line", ["{cut", "[]", '{"resourceLogs": [1]}'])
def test_otlp_error_names_the_line(line: str) -> None:
    with pytest.raises(ValueError, match="line 2 is not OTLP JSON"):
        list(parse_otlp([_otlp([PLACED]), line]))


def test_otlp_attributes_are_searched_and_fill_the_message(tmp_path: Path) -> None:
    cart = {
        "body": {"stringValue": "GetCart called with userId={userId}, {missing}"},
        "attributes": [
            _attribute("userId", stringValue="u-42"),
            _attribute("url.path", stringValue="/api/cart"),
            _attribute("status", intValue="503"),
            _attribute("duration", doubleValue=12.5),
            _attribute("note", stringValue=""),
        ],
    }
    (doc,) = parse_otlp([_otlp([cart])])
    assert doc["message"] == "GetCart called with userId=u-42, {missing}"
    assert doc["log_template"] == "GetCart called with userId={userId}, {missing}"
    assert doc["attributes"] == "userId=u-42\nurl.path=/api/cart\nstatus=503"
    (failed,) = parse_otlp([_otlp([FAILED])])
    assert "attributes" not in failed  # the exception and the template have their own fields

    logs = tmp_path / "logs.json"
    logs.write_text(_otlp([PLACED, cart]), encoding="utf-8")
    app = LogSearchApplication.from_otlp(logs, storage=FileStorage(str(tmp_path / "ix"))).build()
    try:
        for query in ("/api/cart", "status=503", "u-42", "attributes:503"):
            assert ids(app.search(query)) == ["1"], query
    finally:
        app.close()


def test_search_otlp_logs(tmp_path: Path) -> None:
    logs = tmp_path / "logs.json"
    logs.write_text(
        _otlp([PLACED, FAILED]) + "\n" + _otlp([PLACED], service="email"), encoding="utf-8"
    )
    app = LogSearchApplication.from_otlp(logs, storage=FileStorage(str(tmp_path / "ix"))).build()
    try:
        assert ids(app.search("order placed")) == ["0", "2"]
        assert ids(app.search("exception:expired")) == ["1"]
        found = app.search(f"trace_id:{TRACE} service:email")
        assert ids(found) == ["2"]
        assert app.search("order", filter=date_range(start=datetime(2027, 1, 2))).is_empty()
    finally:
        app.close()

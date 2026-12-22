"""Tests for LogSearchApplication on synthetic log lines."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from whoosh_modern.apps import TEMPLATES, LogSearchApplication
from whoosh_modern.apps.logs import FACETS, LOG_ANALYZER, LogFormat, date_range, parse_lines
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
    assert tokens("/var/log/httpd.conf") == ["/var/log/httpd.conf", "var", "log", "httpd", "conf"]
    assert tokens("org.apache.Foo") == ["org.apache.foo", "org", "apache", "foo"]
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    assert tokens(uuid)[0] == uuid
    assert "e89b" in tokens(uuid)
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

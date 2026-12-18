"""Tests of the DSM-2 CSV features: options, types, checkpoints, get(id), bad lines."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from whoosh.fields import BOOLEAN, DATETIME, NUMERIC
from whoosh_modern.data_sources.capabilities import Capability, capabilities_of
from whoosh_modern.data_sources.checkpoint import Checkpoint, CheckpointStore, FileCheckpointStore
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.csv_options import CSVOptions
from whoosh_modern.data_sources.errors import ConnectorConfigError
from whoosh_modern.data_sources.fast_csv import FastCSVSource
from whoosh_modern.exceptions import DataSourceError


def _write(tmp: Path, text: str, name: str = "d.csv", encoding: str = "utf-8") -> str:
    path = tmp / name
    path.write_bytes(text.encode(encoding))
    return str(path)


GOOD = "id,title\n1,a\n2,b\n3,c\n"
BAD = "id,title\n1,a\n2\n3,c,extra\n4,d\n"


class TestOptions:
    def test_defaults_are_legacy(self) -> None:
        o = CSVOptions()
        assert o.has_header
        assert o.quotechar == '"'
        assert o.escapechar is None
        assert o.null_values == ()
        assert o.on_bad_line == "lenient"
        assert not o.infer_types

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"quotechar": "ab"},
            {"escapechar": "ab"},
            {"on_bad_line": "ignore"},
            {"discovery_sample_size": 0},
        ],
    )
    def test_invalid(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ConnectorConfigError):
            CSVOptions(**kwargs)

    def test_from_mapping_ignores_unknown_and_wraps_string(self) -> None:
        o = CSVOptions.from_mapping({"null_values": "NA", "other": 1, "date_format": None})
        assert o.null_values == ("NA",)
        assert o.date_format is None

    def test_no_header(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "1,a\n2,b\n"), options=CSVOptions(has_header=False))
        assert list(src.iter_documents()) == [
            {"column_1": "1", "column_2": "b".replace("b", "a")},
            {"column_1": "2", "column_2": "b"},
        ]
        assert src.document_count() == 2
        assert "column_1" in src.discover_schema()

    def test_quote_escape_and_nulls(self, tmp_path: Path) -> None:
        text = "id;t\n1;'a;b'\n2;x\\;y\n3;NULL\n"
        src = FastCSVSource(
            _write(tmp_path, text),
            delimiter=";",
            options=CSVOptions(quotechar="'", escapechar="\\", null_values=("NULL",)),
        )
        docs = list(src.iter_documents())
        assert [d["t"] for d in docs] == ["a;b", "x;y", None]

    def test_multiline_quoted_field(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, 'id,t\n1,"a\nb"\n2,c\n'), id_field="id")
        assert [d["t"] for d in src.iter_documents()] == ["a\nb", "c"]
        assert src.get(2) == {"id": "2", "t": "c"}

    def test_builder_wires_options(self, tmp_path: Path) -> None:
        cfg = DataSourceConfig(
            type="csv",
            path=_write(tmp_path, "1,a\n"),
            options={"has_header": False, "null_values": ["a"], "on_bad_line": "skip"},
        )
        src = cfg.create()
        assert isinstance(src, FastCSVSource)
        assert src.options.has_header is False
        assert src.options.on_bad_line == "skip"
        assert list(src.iter_documents()) == [{"column_1": "1", "column_2": None}]


class TestEdgeFiles:
    def test_empty_file(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, ""), id_field="id")
        assert list(src.iter_documents()) == []
        assert list(src.stream_batches()) == []
        assert src.document_count() == 0
        assert len(src.discover_schema().names()) == 0
        assert src.get(1) is None
        assert list(src.iter_changes(None)) == []

    def test_header_only(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "id,t\n"))
        assert list(src.iter_documents()) == []
        assert set(src.discover_schema().names()) == set()

    def test_blank_lines_skipped(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "\nid,t\n1,a\n\n2,b\n\n"))
        assert [d["id"] for d in src.iter_documents()] == ["1", "2"]

    def test_wrong_encoding(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id,t\n1,é\n", encoding="latin-1")
        src = FastCSVSource(path, encoding="utf-8")
        with pytest.raises(DataSourceError, match="decode"):
            list(src.iter_documents())
        assert not src.validate().ok
        assert [d["t"] for d in FastCSVSource(path, encoding="latin-1").iter_documents()] == ["é"]

    def test_utf8_bom_and_crlf(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id,t\r\n1,a\r\n2,b\r\n", encoding="utf-8-sig")
        src = FastCSVSource(path, encoding="utf-8-sig", id_field="id")
        assert [d["id"] for d in src.iter_documents()] == ["1", "2"]
        assert src.get("2") == {"id": "2", "t": "b"}

    def test_utf16_reads_but_has_no_offsets(self, tmp_path: Path) -> None:
        path = _write(tmp_path, GOOD, encoding="utf-16")
        src = FastCSVSource(path, encoding="utf-16", id_field="id")
        assert src.document_count() == 3
        assert Capability.CHECKPOINT not in capabilities_of(src)
        with pytest.raises(DataSourceError, match="ASCII-compatible"):
            list(src.scan_from())
        with pytest.raises(DataSourceError, match="ASCII-compatible"):
            src.get(1)

    def test_missing_column(self, tmp_path: Path) -> None:
        path = _write(tmp_path, GOOD)
        src = FastCSVSource(path, id_field="nope", incremental_field="nada")
        report = src.validate()
        assert {c.name for c in report.errors} == {"id_field_present", "incremental_field_present"}
        with pytest.raises(DataSourceError, match="not a column"):
            list(src.iter_changes(None))

    def test_duplicate_id(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "id,t\n1,a\n1,b\n2,c\n"), id_field="id")
        assert src.get(1) == {"id": "1", "t": "a"}
        assert src.duplicate_ids() == ["1"]

    def test_get_needs_id_field(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, GOOD))
        with pytest.raises(DataSourceError, match="id_field"):
            src.get(1)
        with pytest.raises(DataSourceError, match="id_field"):
            src.duplicate_ids()

    def test_get_follows_file_changes(self, tmp_path: Path) -> None:
        path = _write(tmp_path, GOOD)
        src = FastCSVSource(path, id_field="id")
        assert src.get(3) is not None
        assert src.get(4) is None
        with open(path, "a", encoding="utf-8") as f:
            f.write("4,d\n")
        assert src.get(4) == {"id": "4", "t" if False else "title": "d"}
        assert src.get(99) is None


class TestBadLines:
    def test_lenient_is_the_default_and_keeps_legacy_rows(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, BAD))
        assert list(src.iter_documents()) == [
            {"id": "1", "title": "a"},
            {"id": "2"},  # short row: only the fields present
            {"id": "3", "title": "c", "extra_1": "extra"},  # long row: extra cell kept
            {"id": "4", "title": "d"},
        ]
        assert src.document_count() == 4
        rep = src.bad_line_report()
        assert (rep.rows_read, rep.bad_count) == (4, 2)
        assert [b.line for b in rep.bad] == [3, 4]

    def test_long_row_getsextra_fields_in_order(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "id,t\n1,a,x,y\n2,b\n"), id_field="id")
        assert list(src.iter_documents()) == [
            {"id": "1", "t": "a", "extra_1": "x", "extra_2": "y"},
            {"id": "2", "t": "b"},
        ]
        assert src.bad_line_report().bad_count == 1
        assert src.get(1) == {"id": "1", "t": "a", "extra_1": "x", "extra_2": "y"}

    def test_short_row_has_only_present_columns(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "a,b,c\n1,2\n"))
        assert list(src.iter_documents()) == [{"a": "1", "b": "2"}]
        assert src.bad_line_report().bad_count == 1

    def test_extra_names_skip_header_columns(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "id,extra_1\n1,a,b,c\n"))
        assert list(src.iter_documents()) == [
            {"id": "1", "extra_1": "a", "extra_2": "b", "extra_3": "c"}
        ]

    def test_extra_cells_honour_null_values_and_changes(self, tmp_path: Path) -> None:
        src = FastCSVSource(
            _write(tmp_path, "id,u\n1,2024-01-01,NA\n2,2024-01-02,z\n"),
            incremental_field="u",
            options=CSVOptions(null_values=("NA",)),
        )
        assert [d.get("extra_1") for d in src.iter_changes(None)] == [None, "z"]

    def test_discovery_proposes_extra_fields(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "id,t\n1,a\n2,b,x,y\n"))
        assert set(src.discover_schema().names()) == {"id", "t", "extra_1", "extra_2"}
        strict = FastCSVSource(
            _write(tmp_path, "id,t\n1,a\n2,b,x\n", "s.csv"), options=CSVOptions(on_bad_line="skip")
        )
        assert set(strict.discover_schema().names()) == {"id", "t"}

    def test_lenient_tolerates_stray_quotes_like_before(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, 'id,t\n1,a\n2,"b"x\n'))
        assert [d["id"] for d in src.iter_documents()] == ["1", "2"]

    def test_error_mode(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, BAD), options=CSVOptions(on_bad_line="error"))
        with pytest.raises(DataSourceError, match="line 3.*expected 2 fields, got 1"):
            list(src.iter_documents())

    def test_skip_mode_counts(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, BAD), options=CSVOptions(on_bad_line="skip"))
        assert [d["id"] for d in src.iter_documents()] == ["1", "4"]
        rep = src.bad_line_report()
        assert (rep.rows_read, rep.bad_count, rep.bad) == (4, 2, [])

    def test_report_mode_lists(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, BAD), options=CSVOptions(on_bad_line="report"))
        assert sum(len(b) for b in src.stream_batches()) == 2
        rep = src.bad_line_report()
        assert [(b.line, b.raw) for b in rep.bad] == [(3, "2"), (4, "3,c,extra")]
        assert not rep.truncated
        assert json.dumps(rep.to_dict())

    def test_unparsable_quote(self, tmp_path: Path) -> None:
        text = 'id,t\n1,a\n2,"b"x\n3,c\n'
        src = FastCSVSource(_write(tmp_path, text), options=CSVOptions(on_bad_line="report"))
        assert [d["id"] for d in src.iter_documents()] == ["1", "3"]
        assert src.bad_line_report().bad[0].reason.startswith("cannot parse")
        with pytest.raises(DataSourceError, match="cannot parse"):
            list(
                FastCSVSource(
                    _write(tmp_path, text, "e.csv"), options=CSVOptions(on_bad_line="error")
                ).iter_documents()
            )

    def test_conversion_failure_is_a_bad_line(self, tmp_path: Path) -> None:
        text = "id,n\n1,10\n2,abc\n3,30\n"
        opts = CSVOptions(on_bad_line="report", infer_types=True, discovery_sample_size=1)
        src = FastCSVSource(_write(tmp_path, text), options=opts)
        assert [d["n"] for d in src.iter_documents()] == [10, 30]
        assert "cannot read 'abc' as int" in src.bad_line_report().bad[0].reason

    def test_report_is_capped(self, tmp_path: Path) -> None:
        text = "id,t\n" + "x\n" * 1100
        src = FastCSVSource(_write(tmp_path, text), options=CSVOptions(on_bad_line="report"))
        assert list(src.iter_documents()) == []
        rep = src.bad_line_report()
        assert rep.bad_count == 1100
        assert len(rep.bad) == 1000
        assert rep.truncated

    def test_count_and_sampling_ignore_bad_lines(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, BAD), options=CSVOptions(on_bad_line="skip"))
        assert src.document_count() == 2
        assert "id" in src.discover_schema()


class TestTypes:
    TEXT = (
        "id,price,qty,ok,day,ts,name,zip\n"
        "1,1.5,3,true,2024-01-02,2024-01-02T10:00:00,ann,007\n"
        "2,2,4,False,2024-02-03,2024-02-03 11:30:00,bob,010\n"
        "3,,5,TRUE,,,cat,\n"
    )

    def _src(self, tmp: Path, **kw: Any) -> FastCSVSource:
        return FastCSVSource(
            _write(tmp, self.TEXT),
            sample_size=100,
            options=CSVOptions(infer_types=True, **kw),
        )

    def test_kinds(self, tmp_path: Path) -> None:
        kinds = self._src(tmp_path).column_types()
        assert kinds == {
            "id": "int",
            "price": "float",
            "qty": "int",
            "ok": "bool",
            "day": "date",
            "ts": "datetime",
            "name": "str",
            "zip": "str",  # leading zeros are kept as text
        }

    def test_schema(self, tmp_path: Path) -> None:
        schema = self._src(tmp_path).discover_schema()
        assert isinstance(schema["qty"], NUMERIC)
        assert schema["qty"].numtype is int
        assert schema["price"].numtype is float
        assert isinstance(schema["ok"], BOOLEAN)
        assert isinstance(schema["day"], DATETIME)
        assert isinstance(schema["ts"], DATETIME)
        assert not isinstance(schema["name"], NUMERIC | DATETIME | BOOLEAN)

    def test_documents_are_converted(self, tmp_path: Path) -> None:
        docs = list(self._src(tmp_path).iter_documents())
        assert docs[0]["price"] == 1.5
        assert docs[0]["qty"] == 3
        assert docs[0]["ok"] is True
        assert docs[0]["day"] == datetime(2024, 1, 2)
        assert docs[1]["ts"] == datetime(2024, 2, 3, 11, 30)
        assert docs[2]["price"] is None
        assert docs[2]["day"] is None
        assert docs[0]["zip"] == "007"

    def test_off_by_default(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, self.TEXT), sample_size=100)
        assert next(iter(src.iter_documents()))["qty"] == "3"

    def test_date_format(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "d,t\n02/01/2024,02/01/2024 10:00\n")
        a = FastCSVSource(path, options=CSVOptions(infer_types=True, date_format="%d/%m/%Y"))
        assert a.column_types()["d"] == "date"
        assert next(iter(a.iter_documents()))["d"] == datetime(2024, 1, 2)
        b = FastCSVSource(path, options=CSVOptions(infer_types=True, date_format="%d/%m/%Y %H:%M"))
        assert b.column_types()["t"] == "datetime"

    def test_default_sample_size_is_unchanged_and_option_widens_it(self, tmp_path: Path) -> None:
        rows = "".join(f"{i},{i}\n" for i in range(1, 8)) + "8,x\n"
        path = _write(tmp_path, "id,v\n" + rows)
        narrow = FastCSVSource(path, options=CSVOptions(infer_types=True))
        assert narrow.sample_size == 5
        assert narrow.column_types()["v"] == "int"
        wide = FastCSVSource(path, options=CSVOptions(infer_types=True, discovery_sample_size=100))
        assert wide.column_types()["v"] == "str"

    def test_overrides_win(self, tmp_path: Path) -> None:
        from whoosh.fields import KEYWORD

        src = FastCSVSource(
            _write(tmp_path, self.TEXT),
            sample_size=100,
            overrides={"qty": KEYWORD},
            options=CSVOptions(infer_types=True),
        )
        assert isinstance(src.discover_schema()["qty"], KEYWORD)
        assert next(iter(src.iter_documents()))["qty"] == "3"  # not converted

    def test_empty_column_is_str(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "a,b\n1,\n2,\n"), options=CSVOptions(infer_types=True))
        assert src.column_types() == {"a": "int", "b": "str"}


class TestCheckpoint:
    def test_roundtrip_and_store(self, tmp_path: Path) -> None:
        store = FileCheckpointStore(tmp_path / "cp")
        assert isinstance(store, CheckpointStore)
        assert store.load("k") is None
        cp = Checkpoint(offset=10, line=3, cursor="2024-01-01", tie_break=3, extra={"head": "x"})
        store.save("a/b key", cp)
        assert store.load("a/b key") == cp
        store.save("a/b key", Checkpoint(offset=11))
        assert store.load("a/b key") == Checkpoint(offset=11)
        assert [p.suffix for p in (tmp_path / "cp").iterdir()] == [".json"]  # no temp file
        store.delete("a/b key")
        store.delete("a/b key")
        assert store.load("a/b key") is None

    def test_corrupt_and_bad_key(self, tmp_path: Path) -> None:
        store = FileCheckpointStore(tmp_path)
        (tmp_path / "k.json").write_text("[1]", encoding="utf-8")
        with pytest.raises(DataSourceError, match="Corrupt"):
            store.load("k")
        (tmp_path / "k.json").write_text("{nope", encoding="utf-8")
        with pytest.raises(DataSourceError, match="Corrupt"):
            store.load("k")
        with pytest.raises(DataSourceError):
            store.load("")

    def test_unserializable_checkpoint_keeps_old_file(self, tmp_path: Path) -> None:
        store = FileCheckpointStore(tmp_path)
        store.save("k", Checkpoint(offset=1))
        with pytest.raises(DataSourceError):
            store.save("k", Checkpoint(cursor=object()))
        assert store.load("k") == Checkpoint(offset=1)
        assert [p.name for p in tmp_path.iterdir()] == ["k.json"]

    def test_resume_after_interruption(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id,t\n" + "".join(f"{i},v{i}\n" for i in range(1, 11)))
        store = FileCheckpointStore(tmp_path / "cp")
        first = FastCSVSource(path)
        gen = first.scan_from(store=store, key="c", save_every=1)
        got = [next(gen)["id"] for _ in range(4)]
        gen.close()  # simulated interruption
        assert got == ["1", "2", "3", "4"]
        saved = store.load("c")
        assert saved is not None
        assert saved.line == 4
        assert saved.extra["head"]

        second = FastCSVSource(path)
        rest = [d["id"] for d in second.scan_from(store=store, key="c")]
        assert rest == ["4", "5", "6", "7", "8", "9", "10"]
        assert second.checkpoint is not None
        assert second.checkpoint.line == 11
        # once finished, a new run yields nothing; appended rows are picked up
        assert list(FastCSVSource(path).scan_from(store=store, key="c")) == []
        with open(path, "a", encoding="utf-8") as f:
            f.write("11,v11\n")
        assert [d["id"] for d in FastCSVSource(path).scan_from(store=store, key="c")] == ["11"]

    def test_resume_without_header(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "1,a\n2,b\n3,c\n")
        src = FastCSVSource(path, options=CSVOptions(has_header=False))
        gen = src.scan_from()
        next(gen)
        next(gen)  # the checkpoint now covers the first row
        cp = src.checkpoint
        gen.close()
        assert cp is not None
        rest = list(FastCSVSource(path, options=CSVOptions(has_header=False)).scan_from(cp))
        assert [d["column_1"] for d in rest] == ["2", "3"]

    def test_replaced_or_truncated_file_is_refused(self, tmp_path: Path) -> None:
        path = _write(tmp_path, GOOD)
        src = FastCSVSource(path)
        list(src.scan_from())
        cp = src.checkpoint
        assert cp is not None
        _write(tmp_path, "other,cols\n1,2\n")
        with pytest.raises(DataSourceError, match="does not match"):
            list(FastCSVSource(path).scan_from(cp))
        _write(tmp_path, "id\n")
        with pytest.raises(DataSourceError, match="does not match"):
            list(FastCSVSource(path).scan_from(Checkpoint(offset=999)))

    def test_bad_lines_do_not_stop_resume(self, tmp_path: Path) -> None:
        path = _write(tmp_path, BAD)
        src = FastCSVSource(path, options=CSVOptions(on_bad_line="skip"))
        gen = src.scan_from()
        assert next(gen)["id"] == "1"
        assert next(gen)["id"] == "4"  # the checkpoint now covers row 1
        cp = src.checkpoint
        gen.close()
        again = FastCSVSource(path, options=CSVOptions(on_bad_line="skip"))
        assert [d["id"] for d in again.scan_from(cp)] == ["4"]

    def test_capabilities(self, tmp_path: Path) -> None:
        caps = capabilities_of(FastCSVSource(_write(tmp_path, GOOD), incremental_field="id"))
        assert {Capability.CHECKPOINT, Capability.GET_BY_ID, Capability.INCREMENTAL} <= caps
        assert Capability.INCREMENTAL not in capabilities_of(FastCSVSource(_write(tmp_path, GOOD)))


class TestIncremental:
    LOG = "id,updated,v\n1,2024-01-01,a\n2,2024-01-03,b\n3,2024-01-03,c\n4,2024-01-02,d\n"

    def test_scalar_since_is_strict(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, self.LOG), incremental_field="updated")
        assert [d["id"] for d in src.iter_changes("2024-01-02")] == ["2", "3"]
        assert [d["id"] for d in src.iter_changes(datetime(2024, 1, 1))] == ["2", "3", "4"]
        assert [d["id"] for d in src.iter_changes(None)] == ["1", "2", "3", "4"]

    def test_equal_timestamps_are_not_lost(self, tmp_path: Path) -> None:
        path = _write(tmp_path, self.LOG)
        src = FastCSVSource(path, incremental_field="updated")
        # a first run that only took the first row of the 2024-01-03 tie
        first = src.iter_changes("2024-01-02")
        assert next(first)["id"] == "2"
        first.close()
        cp = Checkpoint(cursor="2024-01-03", tie_break=3)  # line of row 2
        assert [d["id"] for d in src.iter_changes(cp)] == ["3"]
        assert [d["id"] for d in src.iter_changes(("2024-01-03", 4))] == []

    def test_checkpoint_chains_runs_with_new_ties(self, tmp_path: Path) -> None:
        path = _write(tmp_path, self.LOG)
        store = FileCheckpointStore(tmp_path / "cp")
        src = FastCSVSource(path, incremental_field="updated")
        assert len(list(src.iter_changes(None, store=store, key="inc"))) == 4
        cp = store.load("inc")
        assert cp is not None
        assert cp.cursor == "2024-01-03"
        assert cp.tie_break == 4
        assert list(src.iter_changes(cp)) == []
        with open(path, "a", encoding="utf-8") as f:
            f.write("5,2024-01-03,e\n6,2024-01-04,f\n7,,g\n")
        assert [d["id"] for d in src.iter_changes(cp)] == ["5", "6"]
        assert src.checkpoint is not None
        assert src.checkpoint.cursor == "2024-01-04"

    def test_numeric_cursor_and_typed_documents(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id,ver\n1,9\n2,10\n3,11\n")
        src = FastCSVSource(path, incremental_field="ver", options=CSVOptions(infer_types=True))
        # numeric order, not text order ("9" > "10" as text)
        docs = list(src.iter_changes(9))
        assert [d["id"] for d in docs] == [2, 3]

    def test_no_incremental_field_yields_nothing(self, tmp_path: Path) -> None:
        assert list(FastCSVSource(_write(tmp_path, GOOD)).iter_changes("x")) == []

    def test_no_change_keeps_since_in_checkpoint(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, self.LOG), incremental_field="updated")
        assert list(src.iter_changes(("2024-01-05", 1))) == []
        assert src.checkpoint == Checkpoint(cursor="2024-01-05", tie_break=1)

    def test_bad_lines_skipped_in_incremental(self, tmp_path: Path) -> None:
        text = "id,updated\n1,2024-01-01\nbroken\n2,2024-01-02\n"
        src = FastCSVSource(
            _write(tmp_path, text),
            incremental_field="updated",
            options=CSVOptions(on_bad_line="report"),
        )
        assert [d["id"] for d in src.iter_changes(None)] == ["1", "2"]
        assert src.bad_line_report().bad_count == 1


class TestSeparators:
    FR = "id;prix;nom\n1;3,14;ann\n2;10;bob\n3;2,5;cat\n"

    @pytest.mark.parametrize("delim", [",", ";", "\t", "|"])
    def test_auto_detects_each_delimiter(self, tmp_path: Path, delim: str) -> None:
        rows = ["id", "name", "city"], ["1", "ann", "Paris"], ["2", "bob", "Lyon"]
        text = "".join(delim.join(r) + "\n" for r in rows)
        src = FastCSVSource(_write(tmp_path, text), delimiter="auto")
        assert [d["name"] for d in src.iter_documents()] == ["ann", "bob"]
        info = src.delimiter_info()
        assert info["delimiter"] == delim
        assert info["configured"] == "auto"
        assert info["method"] in ("sniffer", "consistency")
        assert not info["ambiguous"]
        meta = src.metadata()
        assert meta["delimiter"] == delim
        assert meta["delimiter_detected"] == delim

    def test_quoted_delimiters_do_not_fool_detection(self, tmp_path: Path) -> None:
        text = 'id;t\n1;"a,b,c,d"\n2;"e,f,g"\n3;h\n'
        src = FastCSVSource(_write(tmp_path, text), delimiter="auto")
        assert src.delimiter_info()["delimiter"] == ";"
        assert [d["t"] for d in src.iter_documents()] == ["a,b,c,d", "e,f,g", "h"]

    def test_ambiguous_sample_falls_back_to_comma(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "just one column\nanother line\n"), delimiter="auto")
        info = src.delimiter_info()
        assert info["delimiter"] == ","
        assert info["method"] == "fallback"
        assert info["ambiguous"]
        assert list(src.iter_documents()) == [{"just_one_column": "another line"}]

    def test_tie_between_candidates_is_ambiguous(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, "a,b;c\n1,2;3\n4,5;6\n"), delimiter="auto")
        assert src.delimiter_info()["ambiguous"]
        assert src.delimiter_info()["delimiter"] == ","

    def test_empty_file_auto(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, ""), delimiter="auto")
        assert src.delimiter_info()["ambiguous"]
        assert list(src.iter_documents()) == []

    def test_auto_is_redetected_when_file_changes(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "a;b\n1;2\n")
        src = FastCSVSource(path, delimiter="auto")
        assert src.delimiter_info()["delimiter"] == ";"
        _write(tmp_path, "a|b|c\n1|2|3\n4|5|6\n")
        assert src.delimiter_info()["delimiter"] == "|"

    def test_explicit_delimiter_is_kept(self, tmp_path: Path) -> None:
        src = FastCSVSource(_write(tmp_path, self.FR), delimiter=";")
        assert src.delimiter_info() == {
            "configured": ";",
            "delimiter": ";",
            "method": "configured",
            "ambiguous": False,
        }
        assert src.metadata()["delimiter_detected"] is None

    def test_invalid_delimiter(self) -> None:
        with pytest.raises(ConnectorConfigError):
            FastCSVSource("x.csv", delimiter=";;")

    def test_default_delimiter_is_still_comma(self, tmp_path: Path) -> None:
        assert FastCSVSource(_write(tmp_path, GOOD)).delimiter == ","

    @pytest.mark.parametrize("ext", [".tsv", ".TAB"])
    def test_tab_extension(self, tmp_path: Path, ext: str) -> None:
        path = _write(tmp_path, "id\tt\n1\ta,b\n", name="d" + ext)
        src = FastCSVSource(path)
        assert src.delimiter == "\t"
        assert list(src.iter_documents()) == [{"id": "1", "t": "a,b"}]
        # an explicit other delimiter wins over the extension
        assert FastCSVSource(path, delimiter=";").delimiter == ";"

    def test_tsv_connector_type(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id\tt\n1\tx\n", name="d.txt")
        src = DataSourceConfig(type="tsv", path=path).create()
        assert isinstance(src, FastCSVSource)
        assert src.delimiter == "\t"
        assert list(src.iter_documents()) == [{"id": "1", "t": "x"}]
        from whoosh_modern.data_sources.registry import get_registry

        assert get_registry().get("tsv").display_name == "TSV file"

    def test_csv_config_picks_tab_from_extension_and_auto(self, tmp_path: Path) -> None:
        tsv = _write(tmp_path, "id\tt\n1\tx\n", name="d.tsv")
        assert DataSourceConfig(type="csv", path=tsv).create().delimiter == "\t"
        fr = _write(tmp_path, self.FR)
        assert DataSourceConfig(type="csv", path=fr, delimiter="auto").create().delimiter == "auto"
        explicit = DataSourceConfig(type="csv", path=fr, delimiter=";").create()
        assert explicit.delimiter == ";"
        via_options = DataSourceConfig(type="tsv", path=fr, options={"delimiter": ";"}).create()
        assert via_options.delimiter == ";"

    def test_decimal_comma_types_and_values(self, tmp_path: Path) -> None:
        src = FastCSVSource(
            _write(tmp_path, self.FR),
            delimiter=";",
            options=CSVOptions(infer_types=True, decimal_separator=","),
        )
        assert src.column_types()["prix"] == "float"
        assert [d["prix"] for d in src.iter_documents()] == [3.14, 10.0, 2.5]
        assert src.discover_schema()["prix"].numtype is float

    def test_decimal_auto_follows_semicolon(self, tmp_path: Path) -> None:
        fr = FastCSVSource(
            _write(tmp_path, self.FR),
            delimiter="auto",
            options=CSVOptions(infer_types=True, decimal_separator="auto"),
        )
        assert [d["prix"] for d in fr.iter_documents()] == [3.14, 10.0, 2.5]
        en = FastCSVSource(
            _write(tmp_path, "id,prix\n1,3.14\n2,2\n", "en.csv"),
            delimiter="auto",
            options=CSVOptions(infer_types=True, decimal_separator="auto"),
        )
        assert [d["prix"] for d in en.iter_documents()] == [3.14, 2.0]

    def test_decimal_comma_rejects_dots_and_lists(self, tmp_path: Path) -> None:
        src = FastCSVSource(
            _write(tmp_path, "a;b;c\n1.5;1,2,3;x\n2.5;4;y\n"),
            delimiter=";",
            options=CSVOptions(infer_types=True, decimal_separator=","),
        )
        assert src.column_types() == {"a": "str", "b": "str", "c": "str"}

    def test_decimal_default_keeps_comma_text(self, tmp_path: Path) -> None:
        src = FastCSVSource(
            _write(tmp_path, self.FR), delimiter=";", options=CSVOptions(infer_types=True)
        )
        assert src.column_types()["prix"] == "str"

    def test_decimal_comma_in_incremental_cursor(self, tmp_path: Path) -> None:
        src = FastCSVSource(
            _write(tmp_path, "id;v\n1;9,5\n2;10,5\n3;11\n"),
            delimiter=";",
            incremental_field="v",
            options=CSVOptions(decimal_separator=","),
        )
        assert [d["id"] for d in src.iter_changes("10,0")] == ["2", "3"]

    def test_invalid_decimal_separator(self) -> None:
        with pytest.raises(ConnectorConfigError):
            CSVOptions(decimal_separator=";")

    def test_utf8_bom_is_transparent_with_plain_utf8(self, tmp_path: Path) -> None:
        raw = b"\xef\xbb\xbfid;t\n1;a\n2;b\n"
        path = tmp_path / "bom.csv"
        path.write_bytes(raw)
        src = FastCSVSource(str(path), delimiter="auto", id_field="id")
        assert src.delimiter_info()["delimiter"] == ";"
        assert list(src.iter_documents()) == [{"id": "1", "t": "a"}, {"id": "2", "t": "b"}]
        assert src.get(2) == {"id": "2", "t": "b"}
        headerless = tmp_path / "bom2.csv"
        headerless.write_bytes(b"\xef\xbb\xbf1,a\n")
        docs = FastCSVSource(str(headerless), options=CSVOptions(has_header=False))
        assert list(docs.iter_documents()) == [{"column_1": "1", "column_2": "a"}]
        assert src.validate().ok

    def test_cp1252_excel_export(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "id;ville\n1;Montr\u00e9al\n2;\u20ac\n", encoding="cp1252")
        src = FastCSVSource(path, delimiter="auto", encoding="cp1252")
        assert [d["ville"] for d in src.iter_documents()] == ["Montr\u00e9al", "\u20ac"]
        assert not FastCSVSource(path, encoding="utf-8").validate().ok

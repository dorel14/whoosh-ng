"""Identifiers from a source to an index: detection, report, mapping and sync."""

from __future__ import annotations

from pathlib import Path

import pytest

from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser
from whoosh_modern.analysis.structured import detect_identifier
from whoosh_modern.analysis.structured.checksums import gs1_check_digit
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import FieldMapping, FileDatasetStore, MappingError, MappingSpec
from whoosh_modern.datasets.mapping import component_field, identifier_field
from whoosh_modern.datasets.propose import file_ref, keep_choices, preview_source, propose_dataset
from whoosh_modern.discovery import Provenance, SchemaReport, analyze
from whoosh_modern.searching.parsing import parse_query
from whoosh_modern.sync import FileJobStore, SyncManager, open_source


def _ean(number: int, length: int = 12) -> str:
    digits = f"{number:0{length}d}"
    return f"{digits}{gs1_check_digit(digits)}"


EANS = [_ean(301762040000 + n) for n in range(30)]


@pytest.mark.parametrize(
    ("name", "values", "kind", "options"),
    [
        ("x", [f"u{n}@example.com" for n in range(9)], "email", {}),
        ("Mail", ["a@b.fr", "c@d.fr", "n/a"], "email", {}),
        ("x", ["a@b.fr", "c@d.fr", "n/a"], None, None),
        ("x", [f"https://example.com/{n}" for n in range(9)], "url", {}),
        ("x", ["www.a.fr", "www.b.fr"], "url", {}),
        ("SiteWeb", ["a.fr", "b.fr"], "url", {}),
        ("fichier", ["readme.md", "setup.py"], None, None),
        ("version", ["1.2", "1.3.1"], None, None),
        ("x", EANS, "gtin", {}),
        ("x", [int(e) for e in EANS], "gtin", {}),
        ("x", EANS[:3], None, None),  # too few values to tell from chance
        ("Code barre", EANS[:3], "gtin", {}),
        ("commande", [1000000000000 + n for n in range(30)], None, None),
        ("date", [20260101 + n for n in range(28)], None, None),
        ("Téléphone", ["02 31 11 22 33", "0612345678"], "phone", {"region": "FR"}),
        ("tel", ["+33231112233", "+32 2 555 12 12"], "phone", {}),
        ("zip", ["90210", "10001-1234"], "postal_code", {"country": "US"}),
        ("code_postal", ["14000", "1000", "75001", "13001"], "postal_code", {"country": "FR"}),
        ("CodePostal", ["SW1A 1AA", "M1 1AE"], "postal_code", {"country": "GB"}),
        ("montant", ["14000", "75001"], None, None),
        ("x", ["10.0.0.1", "10.0.0.2"], "ip", {}),
        ("x", ["6ba7b810-9dad-11d1-80b4-00c04fd430c8"], "uuid", {}),
        ("hotel", ["Ibis", "Novotel"], None, None),
        ("mail", [None, "", " "], None, None),
    ],
)
def test_detection(name: str, values: list, kind: str | None, options: dict | None) -> None:
    found = detect_identifier(values, name)
    assert (found and found.type, found and dict(found.options)) == (kind, options)


def test_detection_says_what_it_rests_on() -> None:
    mails = [f"u{n}@{'ab'[n % 2]}.fr" for n in range(9)]
    by_values, by_name = detect_identifier(mails), detect_identifier(["14000"], "cp")
    assert by_values is not None
    assert by_name is not None
    assert (by_values.named, by_values.facet) == (False, "domain")
    assert by_name.named
    alone = detect_identifier([f"a@site{n}.fr" for n in range(9)])
    assert alone is not None
    assert alone.facet is None  # one value per address: no use as a facet


def test_phone_is_skipped_without_its_package(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "phonenumbers", None)
    assert detect_identifier(["0612345678", "0231112233"], "tel") is None


CLIENTS = [
    f"C{n};{EANS[n]};{1000 if n == 7 else 14000 + n % 3:05d};06 12 34 56 {n:02d};"
    f"Jean.{n}@{'Acme.FR' if n % 2 else 'nordik.com'};{n}"
    for n in range(30)
]


@pytest.fixture
def clients(tmp_path: Path) -> Path:
    path = tmp_path / "clients.csv"
    path.write_text("\n".join(["ref;ean;cp;tel;mail;qte", *CLIENTS]), encoding="utf-8")
    return path


def test_from_a_file_to_a_search(clients: Path, tmp_path: Path) -> None:
    dataset = propose_dataset("clients", file_ref(clients))
    chosen = {f.target: (f.role, f.analyzer, f.component) for f in dataset.mapping.fields}
    assert chosen == {
        "ref": ("id", None, ""),
        "ean": ("text", "gtin", ""),
        "cp": ("text", "postal_code", ""),
        "tel": ("text", "phone", ""),
        "mail": ("text", "email", ""),
        "qte": ("numeric", None, ""),
        "cp_area": ("keyword", "postal_code", "area"),
        "mail_domain": ("keyword", "email", "domain"),
    }
    assert dataset.validate() == []
    assert MappingSpec.from_json(dataset.mapping.to_json()) == dataset.mapping
    store = FileDatasetStore(tmp_path / "datasets")
    store.save(dataset)
    index = RamStorage().create_index(dataset.build_schema())
    jobs, checkpoints = FileJobStore(tmp_path / "jobs"), FileCheckpointStore(tmp_path / "cp")
    run = SyncManager(store, index, jobs, checkpoints).run("clients", "full")
    assert (run.counters.created, run.counters.errors, run.counters.unreadable) == (30, 0, 0)
    with index.searcher() as searcher:
        assert searcher.document(ref="C7")["cp"] == "01000"  # the zero is kept
        assert searcher.document(ref="C3")["ean"] == EANS[3]  # text, not a number
        for field, text, count in (
            ("ean", f"0{EANS[3]}", 1),
            ("tel", '"+33 6 12 34 56 05"', 1),
            ("mail", "jean.3@acme.fr", 1),
            ("mail", "acme.fr", 15),
            ("cp", '"01 000"', 1),
        ):
            query = QueryParser(field, index.schema).parse(text)
            assert len(searcher.search(query, limit=None)) == count, text
        for text, count in (  # typed in a search box, without quotes
            ("06 12 34 56 05", 1),
            ("+33 6 12 34 56 05", 1),
            ("01 000", 1),
            ("06 12 34 56 99", 0),
            ("acme.fr", 15),
        ):
            found = searcher.search(parse_query(text, index.schema), limit=None)
            assert len(found) == count, text
        assert list(searcher.lexicon("mail_domain")) == [b"acme.fr", b"nordik.com"]


def test_report() -> None:
    report = analyze([{"ean": int(e), "cp": "14000"} for e in EANS])
    ean, code = report.fields
    assert (ean.normalized_type, ean.logical_type) == ("int", "gtin")
    assert ean.provenance["logical_type"] is Provenance.ESTIMATED
    assert code.provenance["logical_type"] is Provenance.INFERRED
    assert SchemaReport.from_dict(report.to_dict()) == report
    old = report.to_dict()
    for field in old["fields"]:
        del field["logical_type"], field["logical_options"], field["logical_facet"]
    assert SchemaReport.from_dict(old).fields[0].logical_type is None


def test_mapping_rules() -> None:
    plain = FieldMapping("mail")
    whole = identifier_field(plain, "email")
    assert set(plain.to_dict()) & {"analyzer_options", "component"} == set()
    assert component_field(whole, "domain", "d").whoosh_field().__class__.__name__ == "KEYWORD"
    for options, text in (
        ({"analyzer": "nope"}, "unknown analyzer"),
        ({"analyzer": "fr", "component": "x"}, "need a structured identifier"),
        ({"analyzer_options": {"region": "FR"}}, "need a structured identifier"),
        ({"analyzer": "gtin", "role": "numeric"}, "needs the role 'text'"),
    ):
        with pytest.raises(MappingError, match=text):
            FieldMapping("a", **options)
    wrong = FieldMapping("a", analyzer="phone", analyzer_options={"region": "XX"})
    with pytest.raises(MappingError, match="region must be"):
        wrong.whoosh_field()


def test_choices_survive_a_new_file(clients: Path) -> None:
    proposed = preview_source(file_ref(clients)).mapping
    fields = {f.target: f for f in proposed.fields}
    kept = MappingSpec(
        tuple(
            FieldMapping("ean", role="keyword") if f.target == "ean" else f
            for f in proposed.fields
            if f.target not in ("mail_domain", "tel")
        )
    )
    merged = {f.target: f for f in keep_choices(proposed, kept).fields}
    assert merged["ean"].role == "keyword"  # the choice of the user
    assert "mail_domain" not in merged  # the user did not want it
    assert merged["tel"] == fields["tel"]  # a column the dataset did not have
    again = keep_choices(proposed, proposed)
    assert [f.target for f in again.fields] == [f.target for f in proposed.fields]


def test_one_leading_zero_is_enough(tmp_path: Path) -> None:
    """The tolerance for odd values must not turn codes into numbers."""
    path = tmp_path / "a.csv"
    codes = [f"{14000 + n}" for n in range(40)]
    codes[5] = "01000"
    path.write_text("\n".join(["cp,qte", *(f"{c},{n}" for n, c in enumerate(codes))]))
    source = open_source(file_ref(path))
    assert source.column_types() == {"cp": "str", "qte": "int"}
    path.write_text("\n".join(["cp,qte", *(f"{14000 + n},{n}" for n in range(1500)), "01000,007"]))
    rows = [dict(row) for row in open_source(file_ref(path)).iter_documents()]
    assert rows[-1] == {"cp": "01000", "qte": "007"}  # past the sample: the text stays

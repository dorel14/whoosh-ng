"""Index the logs of the OpenTelemetry Demo with LogSearchApplication and run demo queries.

Usage: python examples/datasets/otel_demo/index_otel_logs.py --logs logs.json [--out DIR]
       [--studio] [--port 8080]

``logs.json`` is captured from a running demo: see README.md. Queries are our own, written
from the messages in the demo's source code; each has a regex that a matching message must
satisfy. The script reports, per query, the hits, the messages in the data that satisfy the
regex (the expected count), and the precision and recall of the search against them.
``--studio`` then opens Search Studio on the index (needs whoosh-ng-studio).

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import csv
import re
import tempfile
import time
from collections import Counter
from pathlib import Path

from whoosh_modern.apps import LogSearchApplication
from whoosh_modern.apps.logs import parse_otlp
from whoosh_modern.storage import FileStorage

QUERIES = Path(__file__).parent / "queries" / "demo_queries.tsv"


def report(app: LogSearchApplication, logs: Path) -> None:
    """Print the services, the levels and the result of each demo query."""
    with logs.open(encoding="utf-8") as lines:
        docs = [(d.get("service"), d.get("level"), d.get("message", "")) for d in parse_otlp(lines)]
    messages = [message for _, _, message in docs]
    print(f"records={len(docs)}")
    print("services", Counter(service for service, _, _ in docs).most_common())
    print("levels", Counter(level for _, level, _ in docs).most_common())
    print("query  hits  expected  precision  recall  ms")
    with QUERIES.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            check = re.compile(row["check"], re.I)
            expected = sum(bool(check.search(message)) for message in messages)
            start = time.perf_counter()
            hits = [h.get("message", "") for h in app.search(row["query"], limit=None)]
            ms = (time.perf_counter() - start) * 1000
            good = sum(bool(check.search(message)) for message in hits)
            precision = f"{good / len(hits):.3f}" if hits else "-"
            recall = f"{good / expected:.3f}" if expected else "-"
            print(f"{row['query']}  {len(hits)}  {expected}  {precision}  {recall}  {ms:.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", required=True, type=Path, help="OTLP JSON lines file")
    parser.add_argument("--out", type=Path, help="index directory (default: temporary)")
    parser.add_argument("--studio", action="store_true", help="open Search Studio on the index")
    parser.add_argument("--port", type=int, default=8080, help="Search Studio port")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        storage = FileStorage(str(args.out or Path(tmp) / "index"))
        app = LogSearchApplication.from_otlp(args.logs, storage=storage).build()
        report(app, args.logs)
        if args.studio:
            from whoosh_modern.searching.hub import SearchHub
            from whoosh_ng_studio import LocalBackend, Scenario, run

            hub = SearchHub()
            hub.register("otel-demo-logs", app)
            examples = [
                Scenario(
                    "Une erreur réseau", "ERR_CONNECTION_REFUSED", hint="Un code dans le message"
                ),
                Scenario("Toutes les erreurs", "level:error", hint="Filtre par niveau"),
                Scenario("Un service", "service:cart", hint="Les logs du panier"),
                Scenario("Une adresse d'API", "/api/cart", hint="Message et attributs"),
                Scenario("Les requêtes SQL", "SELECT", hint="Seulement dans les attributs"),
                Scenario("Les commandes", "Order placed", hint="Une étape de l'achat"),
            ]
            labels = {
                "message": "Message",
                "timestamp": "Date",
                "level": "Niveau",
                "service": "Service",
                "component": "Composant",
                "host": "Machine",
                "attributes": "Attributs",
                "exception": "Exception",
                "log_template": "Modèle de message",
                "trace_id": "Trace",
                "raw": "Enregistrement brut",
            }
            run(
                LocalBackend(hub),
                port=args.port,
                scenarios={"otel-demo-logs": examples},
                labels={"otel-demo-logs": labels},
            )
        app.close()


if __name__ == "__main__":
    main()

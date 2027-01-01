# OpenTelemetry Demo logs

Corpus for `LogSearchApplication`: the logs of the [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo) (Apache-2.0), an online shop of a dozen services in several languages, with a load generator that places orders.

The demo ships no log file: you run it, and its collector writes the logs. Each capture is different, so results are not comparable from one capture to another. No log is stored in this repository.

## Capture

Needs Docker, and memory for the demo (the limits of its base services add up to about 4 GB). Checked against the demo at commit `a062719f847b8875b3ca0ce4fdf9b83f7ec5adbc`.

```bash
git clone https://github.com/open-telemetry/opentelemetry-demo
cd opentelemetry-demo
export OTEL_COLLECTOR_CONFIG_EXTRAS=/path/to/whoosh-ng/examples/datasets/otel_demo/otelcol-logs-to-file.yml
docker compose -f compose.yaml up --detach
# let it run: 10 minutes give a first corpus
docker compose -f compose.yaml stop otel-collector
docker cp otel-collector:/var/lib/otelcol/logs.json logs.json
docker compose -f compose.yaml down
```

In PowerShell: `$env:OTEL_COLLECTOR_CONFIG_EXTRAS = "C:/path/to/.../otelcol-logs-to-file.yml"`. Stop the collector before the copy, so that the last line is whole.

## Index and search

```bash
python examples/datasets/otel_demo/index_otel_logs.py --logs logs.json --out otel-index --studio
```

`queries/demo_queries.tsv` is our own data: each query has a regex that a matching message must satisfy. There are no relevance judgments.

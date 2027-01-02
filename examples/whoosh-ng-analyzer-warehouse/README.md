# Example: an analyzer plugin for whoosh-ng

Warehouse locations such as `WH-01 A-123`, with a check digit for bins.

```bash
pip install ./examples/whoosh-ng-analyzer-warehouse
WHOOSH_NG_ANALYZER_PLUGINS=warehouse python my_app.py
```

See "Custom identifiers" in the documentation.

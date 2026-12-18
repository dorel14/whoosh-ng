"""Engine for building a ``DataSource`` from ``WhooshNGConfig.data_source``.

Author: dorel14
Version: 3.1.0
"""

from __future__ import annotations

from typing import Any

from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.data_sources import DataSource
from whoosh_modern.data_sources.config import DataSourceConfig
from whoosh_modern.data_sources.errors import ConnectorNotFound
from whoosh_modern.data_sources.registry import get_registry


class DataSourceEngine:
    """Build a ``DataSource`` from ``WhooshNGConfig.data_source``.

    Attributes:
        _config: The merged application configuration.
    """

    def __init__(self, config: WhooshNGConfig) -> None:
        """Initialize the engine with a merged configuration.

        Args:
            config: Merged Whoosh-NG configuration.
        """
        self._config = config

    def build(self) -> DataSource | None:
        """Build a DataSource from the configured data source.

        Returns:
            A DataSource instance, or ``None`` if no data source is configured.
        """
        ds_config = self._config.data_source
        if ds_config is None:
            return None
        return self._build_data_source(ds_config)

    def _build_data_source(self, ds_config: Any) -> DataSource:
        """Build a concrete DataSource from a DataSourceConfigModel.

        The model is turned into a
        :class:`~whoosh_modern.data_sources.config.DataSourceConfig` and
        built through the connector registry, so every registered type is
        supported, including third-party connectors.

        Args:
            ds_config: Data source configuration model.

        Returns:
            A DataSource instance.

        Raises:
            ConnectorNotFound: If the type is unknown.
            ConnectorConfigError: If a parameter required by the type is
                missing (both subclass :class:`ValueError`).
            ConnectorUnavailable: If an optional dependency is missing.
        """
        source_type = ds_config.type.lower()
        registry = get_registry()
        if not registry.has(source_type):
            available = tuple(registry.ids())
            raise ConnectorNotFound(
                f"Unsupported data source type: {source_type}. "
                f"Supported types: {', '.join(available)}",
                connector_id=source_type,
                available=available,
            )
        config = DataSourceConfig(
            type=source_type,
            path=ds_config.path,
            url=ds_config.url,
            query=ds_config.query,
            connection=ds_config.connection,
            incremental_field=ds_config.incremental_field,
            id_field=ds_config.id_field,
            delimiter=ds_config.delimiter,
            encoding=ds_config.encoding,
            document_path=ds_config.document_path,
            method=ds_config.method,
            headers=ds_config.headers or None,
            pagination=ds_config.pagination,
            page_size=ds_config.page_size,
            timeout=ds_config.timeout,
            options=dict(ds_config.options),
        )
        source: DataSource = registry.create(config)
        return source

"""Pluggable connector registry."""

from __future__ import annotations

import os
from typing import Any

from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, PageDocument, SearchHit
from industry_graph_mcp.connectors.enterprise_api import EnterpriseRegistryAPIConnector
from industry_graph_mcp.connectors.local_tabular import LocalTabularConnector
from industry_graph_mcp.connectors.open_web import OpenWebConnector


class ConnectorRegistry:
    """Holds active multi-source connectors for agents."""

    def __init__(
        self,
        open_web: DataConnector | None = None,
        local_tabular: LocalTabularConnector | None = None,
        enterprise_api: DataConnector | None = None,
    ) -> None:
        self.open_web = open_web or OpenWebConnector()
        self.local_tabular = local_tabular or LocalTabularConnector()
        self.enterprise_api = enterprise_api or EnterpriseRegistryAPIConnector()

    def status_all(self) -> list[dict[str, Any]]:
        bocha_ok = bool(os.environ.get("BOCHA_API_KEY", "").strip())
        tavily_ok = bool(os.environ.get("TAVILY_API_KEY", "").strip())
        return [
            self.open_web.status().to_dict(),
            self.local_tabular.status().to_dict(),
            self.enterprise_api.status().to_dict(),
            ConnectorStatus(
                name="bocha_web_search",
                kind="optional_search_api",
                configured=bocha_ok,
                active=bocha_ok,
                description="可选 Bocha 中文联网搜索 API（配置 BOCHA_API_KEY 即激活）",
                required_env=["BOCHA_API_KEY"],
            ).to_dict(),
            ConnectorStatus(
                name="tavily_search",
                kind="optional_search_api",
                configured=tavily_ok,
                active=tavily_ok,
                description="可选 Tavily 搜索 API（配置 TAVILY_API_KEY 即激活）",
                required_env=["TAVILY_API_KEY"],
            ).to_dict(),
        ]


__all__ = [
    "ConnectorRegistry",
    "ConnectorStatus",
    "DataConnector",
    "EnterpriseRegistryAPIConnector",
    "LocalTabularConnector",
    "OpenWebConnector",
    "PageDocument",
    "SearchHit",
]

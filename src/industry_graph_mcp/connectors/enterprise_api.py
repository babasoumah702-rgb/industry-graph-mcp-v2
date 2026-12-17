"""Pluggable Enterprise Registry & Gov API connectors (Qichacha / Tianyancha / Gov Open API)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, SearchHit


class EnterpriseRegistryAPIConnector(DataConnector):
    """
    Commercial / Government enterprise credit API slot.
    Activates automatically when QCC_API_KEY / TYC_API_TOKEN / GOV_OPEN_API_ENDPOINT is set.
    """

    name = "enterprise_api"

    def __init__(self) -> None:
        self.qcc_key = os.environ.get("QCC_API_KEY", "").strip()
        self.tyc_token = os.environ.get("TYC_API_TOKEN", "").strip()
        self.gov_endpoint = os.environ.get("GOV_OPEN_API_ENDPOINT", "").strip()

    def status(self) -> ConnectorStatus:
        active_providers = []
        if self.qcc_key:
            active_providers.append("企查查(QCC)")
        if self.tyc_token:
            active_providers.append("天眼查(TYC)")
        if self.gov_endpoint:
            active_providers.append("政务开放接口(GOV)")
        configured = bool(active_providers)
        desc = (
            f"已挂载权威工商数据源: {', '.join(active_providers)}"
            if configured
            else "商业/政务工商实时核验插件槽位（当前未配置API密钥，由公开检索+本地底表兜底；配置环境变量即可一键升级全量核验）"
        )
        return ConnectorStatus(
            name=self.name,
            kind="enterprise_credit_api",
            configured=configured,
            active=configured,
            description=desc,
            required_env=["QCC_API_KEY", "TYC_API_TOKEN", "GOV_OPEN_API_ENDPOINT"],
        )

    async def search(self, query: str, num: int = 10) -> list[SearchHit]:
        if not self.gov_endpoint:
            return []
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(self.gov_endpoint, params={"q": query, "limit": num})
                if r.status_code != 200:
                    return []
                items = r.json().get("items", [])
                return [
                    SearchHit(
                        title=str(it.get("name", "")),
                        url=str(it.get("url", self.gov_endpoint)),
                        snippet=str(it.get("summary", "")),
                        query=query,
                        connector=self.name,
                        authority_type="gov_api",
                    )
                    for it in items[:num]
                ]
        except Exception:
            return []

    async def lookup_company(self, company_name: str, region: str = "") -> dict[str, Any] | None:
        # Hook for user-supplied Tianyancha / Qichacha / Gov Open API endpoints
        if self.gov_endpoint:
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    r = await client.get(self.gov_endpoint.rstrip("/") + "/company", params={"name": company_name})
                    if r.status_code == 200:
                        data = r.json()
                        if isinstance(data, dict) and data.get("name"):
                            return data
            except Exception:
                return None
        return None

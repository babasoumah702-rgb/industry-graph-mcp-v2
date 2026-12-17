"""Pluggable connector abstractions for multi-source industry intelligence."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str
    query: str = ""
    connector: str = "open_web"
    authority_type: str = "web_search"
    engine: str = ""
    domain: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PageDocument:
    url: str
    title: str
    content: str
    status: int = 200
    strategy: str = "direct"
    error: str = ""


@dataclass
class ConnectorStatus:
    name: str
    kind: str
    configured: bool
    active: bool
    description: str
    required_env: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DataConnector(ABC):
    name: str = "base"

    @abstractmethod
    def status(self) -> ConnectorStatus:
        ...

    @abstractmethod
    async def search(self, query: str, num: int = 10) -> list[SearchHit]:
        ...

    async def fetch(self, url: str, max_chars: int = 10000) -> PageDocument:
        return PageDocument(url=url, title="", content="", status=0, error="not_implemented")

    async def lookup_company(self, company_name: str, region: str = "") -> dict[str, Any] | None:
        return None

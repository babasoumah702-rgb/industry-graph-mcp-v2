"""Local CSV / Excel tabular connector for user-owned survey tables & master registries."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from industry_graph_mcp.connectors.base import ConnectorStatus, DataConnector, SearchHit
from industry_graph_mcp.schema import normalize_props


class LocalTabularConnector(DataConnector):
    """Ingests arbitrary user-supplied CSV or XLSX tables cleanly into standardized records."""

    name = "local_tabular"

    def __init__(self) -> None:
        self._indexed: dict[str, dict[str, Any]] = {}

    def status(self) -> ConnectorStatus:
        return ConnectorStatus(
            name=self.name,
            kind="local_table",
            configured=True,
            active=True,
            description=f"本地 CSV/XLSX 调研底表与名录直连器（已索引 {len(self._indexed)} 家主体）",
            required_env=[],
        )

    def load_csv_text(self, csv_text: str, name_column: str = "企业名称") -> list[dict[str, Any]]:
        reader = csv.DictReader(io.StringIO(csv_text))
        rows: list[dict[str, Any]] = []
        for raw in reader:
            cleaned = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
            props = normalize_props(cleaned)
            name = str(props.get("name") or cleaned.get(name_column) or "").strip()
            if not name:
                continue
            props["name"] = name
            self._indexed[name] = props
            rows.append(props)
        return rows

    def load_file(self, path: str | Path, name_column: str = "企业名称") -> list[dict[str, Any]]:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Table not found: {p}")
        if p.suffix.lower() == ".csv":
            return self.load_csv_text(p.read_text(encoding="utf-8-sig", errors="replace"), name_column=name_column)
        if p.suffix.lower() in (".xlsx", ".xlsm"):
            import openpyxl

            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            headers = [str(h or "").strip() for h in next(it, ())]
            rows: list[dict[str, Any]] = []
            for vals in it:
                raw = {h: ("" if v is None else str(v).strip()) for h, v in zip(headers, vals) if h}
                props = normalize_props(raw)
                name = str(props.get("name") or raw.get(name_column) or "").strip()
                if not name:
                    continue
                props["name"] = name
                self._indexed[name] = props
                rows.append(props)
            return rows
        raise ValueError(f"Unsupported file format: {p.suffix}")

    async def search(self, query: str, num: int = 10) -> list[SearchHit]:
        q = (query or "").strip()
        hits: list[SearchHit] = []
        for name, props in self._indexed.items():
            if not q or q in name or q in str(props.get("core_tech", "")) or q in str(props.get("district", "")):
                hits.append(
                    SearchHit(
                        title=name,
                        url=f"local://master_table/{name}",
                        snippet=str(props.get("core_tech") or props.get("sub_industry") or ""),
                        query=query,
                        connector=self.name,
                        authority_type="local_master_db",
                    )
                )
                if len(hits) >= num:
                    break
        return hits

    async def lookup_company(self, company_name: str, region: str = "") -> dict[str, Any] | None:
        return self._indexed.get(company_name)

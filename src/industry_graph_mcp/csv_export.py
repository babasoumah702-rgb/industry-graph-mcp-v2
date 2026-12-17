"""Write company nodes of a scope to a standardized Chinese CSV (with optional Belnap audit columns)."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from industry_graph_mcp.config import data_dir
from industry_graph_mcp.schema import (
    EXTENDED_HEADERS,
    STANDARD_HEADERS,
    normalize_props,
    props_to_csv_row,
)


def csv_path_for_scope(scope: str) -> Path:
    safe = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", (scope or "default").strip()) or "default"
    folder = data_dir() / "csv"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{safe}.csv"


def export_scope_csv(
    store,
    scope: str,
    limit: int = 200000,
    include_epistemic: bool = True,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Export standardized 20-column Chinese CSV (plus optional epistemic verdict columns)."""
    nodes = store.query_nodes(label="Company", scope=scope, limit=limit)
    headers = EXTENDED_HEADERS if include_epistemic else STANDARD_HEADERS
    rows: list[dict[str, str]] = []
    for i, node in enumerate(nodes, 1):
        props = normalize_props(node.get("properties") or {})
        props.setdefault("name", props.get("name") or node.get("id") or "")
        rows.append(props_to_csv_row(i, props, include_epistemic=include_epistemic))

    path = out_path or csv_path_for_scope(scope)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    return {
        "csv": str(path),
        "companies": len(rows),
        "scope": scope,
        "columns": list(headers),
    }

"""SQLite heterogeneous GraphStore + field-level Belnap evidence ledger."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from industry_graph_mcp.graph.store import GraphStore


class SqliteStore(GraphStore):
    backend_name = "sqlite"

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._fallback_reason: str | None = None
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS nodes (
                id TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'default',
                labels TEXT NOT NULL DEFAULT '[]',
                properties TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL,
                PRIMARY KEY (id, scope)
            );
            CREATE TABLE IF NOT EXISTS edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'default',
                source_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                rel_type TEXT NOT NULL,
                properties TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL,
                UNIQUE(scope, source_id, target_id, rel_type)
            );
            CREATE TABLE IF NOT EXISTS evidence_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL DEFAULT 'default',
                entity_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                epistemic_state TEXT NOT NULL,
                canonical_value TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL DEFAULT 0.0,
                reason TEXT NOT NULL DEFAULT '',
                claims_json TEXT NOT NULL DEFAULT '[]',
                competing_json TEXT NOT NULL DEFAULT '[]',
                updated_at REAL NOT NULL,
                UNIQUE(scope, entity_id, field_name)
            );
            CREATE TABLE IF NOT EXISTS verification_runs (
                scope TEXT NOT NULL DEFAULT 'default',
                entity_id TEXT NOT NULL,
                overall_state TEXT NOT NULL,
                confidence_score REAL NOT NULL DEFAULT 0.0,
                t_count INTEGER NOT NULL DEFAULT 0,
                f_count INTEGER NOT NULL DEFAULT 0,
                bot_count INTEGER NOT NULL DEFAULT 0,
                top_count INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (scope, entity_id)
            );
            CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(source_id, scope);
            CREATE INDEX IF NOT EXISTS idx_edges_tgt ON edges(target_id, scope);
            CREATE INDEX IF NOT EXISTS idx_edges_type ON edges(rel_type, scope);
            CREATE INDEX IF NOT EXISTS idx_ev_entity ON evidence_ledger(scope, entity_id);
            """
        )
        self._conn.commit()

    def upsert_node(
        self,
        node_id: str,
        labels: list[str] | None = None,
        properties: dict[str, Any] | None = None,
        scope: str = "default",
    ) -> dict[str, Any]:
        labels = labels or ["Company"]
        properties = properties or {}
        existing = self.get_node(node_id, scope)
        if existing:
            merged_props = {**existing.get("properties", {}), **properties}
            merged_labels = sorted(set(existing.get("labels", []) + labels))
        else:
            merged_props = properties
            merged_labels = labels
        now = time.time()
        self._conn.execute(
            """
            INSERT INTO nodes(id, scope, labels, properties, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id, scope) DO UPDATE SET
              labels=excluded.labels,
              properties=excluded.properties,
              updated_at=excluded.updated_at
            """,
            (
                node_id,
                scope,
                json.dumps(merged_labels, ensure_ascii=False),
                json.dumps(merged_props, ensure_ascii=False),
                now,
            ),
        )
        self._conn.commit()
        return {"id": node_id, "scope": scope, "labels": merged_labels, "properties": merged_props}

    def add_relation(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        properties: dict[str, Any] | None = None,
        scope: str = "default",
    ) -> dict[str, Any]:
        properties = properties or {}
        if not self.get_node(source_id, scope):
            self.upsert_node(source_id, ["Entity"], {"name": source_id}, scope)
        if not self.get_node(target_id, scope):
            self.upsert_node(target_id, ["Entity"], {"name": target_id}, scope)
        now = time.time()
        cur = self._conn.execute(
            """
            INSERT INTO edges(scope, source_id, target_id, rel_type, properties, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(scope, source_id, target_id, rel_type) DO UPDATE SET
              properties=excluded.properties,
              updated_at=excluded.updated_at
            """,
            (scope, source_id, target_id, rel_type, json.dumps(properties, ensure_ascii=False), now),
        )
        self._conn.commit()
        return {
            "id": cur.lastrowid,
            "scope": scope,
            "source_id": source_id,
            "target_id": target_id,
            "rel_type": rel_type,
            "properties": properties,
        }

    def record_consensus_ledger(self, scope: str, consensus) -> None:
        """Persist field-level Belnap verdicts, claims, and competing conflicts."""
        now = time.time()
        for fname, v in consensus.field_verdicts.items():
            self._conn.execute(
                """
                INSERT INTO evidence_ledger(
                    scope, entity_id, field_name, epistemic_state, canonical_value,
                    confidence, reason, claims_json, competing_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(scope, entity_id, field_name) DO UPDATE SET
                    epistemic_state=excluded.epistemic_state,
                    canonical_value=excluded.canonical_value,
                    confidence=excluded.confidence,
                    reason=excluded.reason,
                    claims_json=excluded.claims_json,
                    competing_json=excluded.competing_json,
                    updated_at=excluded.updated_at
                """,
                (
                    scope,
                    consensus.company_name,
                    fname,
                    v.state,
                    v.canonical_value,
                    v.confidence,
                    v.reason,
                    json.dumps(v.claims, ensure_ascii=False),
                    json.dumps(v.competing_values, ensure_ascii=False),
                    now,
                ),
            )
        cnt = consensus.epistemic_counts
        self._conn.execute(
            """
            INSERT INTO verification_runs(
                scope, entity_id, overall_state, confidence_score,
                t_count, f_count, bot_count, top_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(scope, entity_id) DO UPDATE SET
                overall_state=excluded.overall_state,
                confidence_score=excluded.confidence_score,
                t_count=excluded.t_count,
                f_count=excluded.f_count,
                bot_count=excluded.bot_count,
                top_count=excluded.top_count,
                updated_at=excluded.updated_at
            """,
            (
                scope,
                consensus.company_name,
                consensus.overall_state,
                consensus.confidence_score,
                cnt.get("T", 0),
                cnt.get("F", 0),
                cnt.get("BOT", 0),
                cnt.get("TOP", 0),
                now,
            ),
        )
        self._conn.commit()

    def query_evidence(self, entity_id: str = "", scope: str = "") -> list[dict[str, Any]]:
        sql = "SELECT * FROM evidence_ledger WHERE 1=1"
        params: list[Any] = []
        if scope:
            sql += " AND scope=?"
            params.append(scope)
        if entity_id:
            sql += " AND entity_id=?"
            params.append(entity_id)
        sql += " ORDER BY entity_id, field_name"
        rows = self._conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "scope": r["scope"],
                    "entity_id": r["entity_id"],
                    "field_name": r["field_name"],
                    "epistemic_state": r["epistemic_state"],
                    "canonical_value": r["canonical_value"],
                    "confidence": r["confidence"],
                    "reason": r["reason"],
                    "claims": json.loads(r["claims_json"] or "[]"),
                    "competing_values": json.loads(r["competing_json"] or "[]"),
                }
            )
        return out

    def get_node(self, node_id: str, scope: str | None = None) -> dict[str, Any] | None:
        if scope:
            row = self._conn.execute("SELECT * FROM nodes WHERE id=? AND scope=?", (node_id, scope)).fetchone()
        else:
            row = self._conn.execute("SELECT * FROM nodes WHERE id=? ORDER BY updated_at DESC LIMIT 1", (node_id,)).fetchone()
        return self._row_to_node(row) if row else None

    def delete_node(self, node_id: str, scope: str | None = None) -> bool:
        if scope:
            cur = self._conn.execute("DELETE FROM nodes WHERE id=? AND scope=?", (node_id, scope))
            self._conn.execute("DELETE FROM edges WHERE scope=? AND (source_id=? OR target_id=?)", (scope, node_id, node_id))
            self._conn.execute("DELETE FROM evidence_ledger WHERE scope=? AND entity_id=?", (scope, node_id))
        else:
            cur = self._conn.execute("DELETE FROM nodes WHERE id=?", (node_id,))
            self._conn.execute("DELETE FROM edges WHERE source_id=? OR target_id=?", (node_id, node_id))
        self._conn.commit()
        return cur.rowcount > 0

    def delete_relation(
        self,
        source_id: str,
        target_id: str,
        rel_type: str | None = None,
        scope: str | None = None,
    ) -> int:
        sql = "DELETE FROM edges WHERE source_id=? AND target_id=?"
        params: list[Any] = [source_id, target_id]
        if rel_type:
            sql += " AND rel_type=?"
            params.append(rel_type)
        if scope:
            sql += " AND scope=?"
            params.append(scope)
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur.rowcount

    def query_nodes(
        self,
        label: str | None = None,
        scope: str | None = None,
        where: dict[str, Any] | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM nodes WHERE 1=1"
        params: list[Any] = []
        if scope:
            sql += " AND scope=?"
            params.append(scope)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(max(limit * 4 if (label or where) else limit, 200))
        rows = self._conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            node = self._row_to_node(r)
            if label and label not in node["labels"]:
                continue
            if where:
                props = node["properties"]
                if not all(str(props.get(k, "")) == str(v) or str(v) in str(props.get(k, "")) for k, v in where.items()):
                    continue
            out.append(node)
            if len(out) >= limit:
                break
        return out

    def query_relations(
        self,
        source_id: str | None = None,
        target_id: str | None = None,
        rel_type: str | None = None,
        scope: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM edges WHERE 1=1"
        params: list[Any] = []
        if scope:
            sql += " AND scope=?"
            params.append(scope)
        if source_id:
            sql += " AND source_id=?"
            params.append(source_id)
        if target_id:
            sql += " AND target_id=?"
            params.append(target_id)
        if rel_type:
            sql += " AND rel_type=?"
            params.append(rel_type)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [
            {
                "id": r["id"],
                "scope": r["scope"],
                "source_id": r["source_id"],
                "target_id": r["target_id"],
                "rel_type": r["rel_type"],
                "properties": json.loads(r["properties"] or "{}"),
            }
            for r in rows
        ]

    def stats(self, scope: str | None = None) -> dict[str, Any]:
        if scope:
            n = self._conn.execute("SELECT COUNT(*) FROM nodes WHERE scope=?", (scope,)).fetchone()[0]
            e = self._conn.execute("SELECT COUNT(*) FROM edges WHERE scope=?", (scope,)).fetchone()[0]
            ev = self._conn.execute("SELECT COUNT(*) FROM evidence_ledger WHERE scope=?", (scope,)).fetchone()[0]
        else:
            n = self._conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
            e = self._conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
            ev = self._conn.execute("SELECT COUNT(*) FROM evidence_ledger").fetchone()[0]
        return {
            "backend": "sqlite",
            "db_path": str(self.db_path),
            "nodes": n,
            "edges": e,
            "evidence_entries": ev,
            "fallback_reason": self._fallback_reason,
        }

    def export_graph(self, scope: str | None = None) -> dict[str, Any]:
        nodes = self.query_nodes(scope=scope, limit=100000)
        edges = self.query_relations(scope=scope, limit=200000)
        evidence = self.query_evidence(scope=scope or "")
        return {"scope": scope or "all", "nodes": nodes, "edges": edges, "evidence_ledger": evidence}

    def import_nodes_edges(
        self,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        scope: str = "default",
    ) -> dict[str, Any]:
        for nd in nodes:
            self.upsert_node(
                str(nd.get("id") or nd.get("name")),
                labels=nd.get("labels") or ["Entity"],
                properties=nd.get("properties") or {},
                scope=scope,
            )
        for ed in edges:
            self.add_relation(
                str(ed["source_id"]),
                str(ed["target_id"]),
                str(ed.get("rel_type") or "RELATED"),
                properties=ed.get("properties") or {},
                scope=scope,
            )
        return {"imported_nodes": len(nodes), "imported_edges": len(edges), "scope": scope}

    @staticmethod
    def _row_to_node(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "scope": row["scope"],
            "labels": json.loads(row["labels"] or "[]"),
            "properties": json.loads(row["properties"] or "{}"),
        }

    def close(self) -> None:
        self._conn.close()

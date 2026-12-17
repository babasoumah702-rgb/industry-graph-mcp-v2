"""Publication-grade 300-DPI matplotlib empirical charts & heterogeneous KG snapshot."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from industry_graph_mcp.graph.tree_builder import build_hierarchy_tree

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch


def _setup_cjk_font() -> None:
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


def render_v2_charts(store, scope: str, quant: dict[str, Any], assets_dir: Path) -> dict[str, Path]:
    """Generate 4 quantitative + knowledge-graph PNG charts at 300 DPI."""
    _setup_cjk_font()
    assets_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    # 1. Sub-industry & Value-chain structural chart
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=260)
    subs = quant["distributions"]["sub_industry"][:10]
    if subs:
        labels = [k for k, _ in reversed(subs)]
        vals = [v for _, v in reversed(subs)]
        colors = ["#94a3b8" if "BOT" in k or "待" in k else "#2563eb" for k in labels]
        ax1.barh(labels, vals, color=colors, edgecolor="#1e293b", linewidth=0.5)
        for idx, v in enumerate(vals):
            ax1.text(v + 0.15, idx, str(v), va="center", fontsize=9)
    ax1.set_title(f"(a) 细分赛道分布（HHI={quant['concentration']['sub_industry_hhi']}）", fontsize=11, fontweight="bold")
    ax1.set_xlabel("企业数量")
    ax1.grid(axis="x", alpha=0.25)

    sc = quant["supply_chain"]
    c_labels = ["上游核心部件", "中游制造/技术", "下游运营服务", "支撑服务", "未核验(BOT)"]
    c_vals = [sc["upstream"], sc["midstream"], sc["downstream"], sc["support"], sc["unverified_bot"]]
    c_cols = ["#0ea5e9", "#2563eb", "#10b981", "#8b5cf6", "#94a3b8"]
    bars = ax2.bar(c_labels, c_vals, color=c_cols, edgecolor="#1e293b", linewidth=0.5)
    for b, v in zip(bars, c_vals):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.15, str(v), ha="center", va="bottom", fontsize=9)
    ax2.set_title("(b) 产业链环节结构（明确剥离BOT未核验）", fontsize=11, fontweight="bold")
    ax2.set_ylabel("企业数量")
    ax2.tick_params(axis="x", rotation=18)
    ax2.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    p1 = assets_dir / "fig1_industry_and_chain.png"
    fig.savefig(p1, bbox_inches="tight")
    plt.close(fig)
    out["industry_chain"] = p1

    # 2. Belnap four-valued epistemic distribution + District spatial clustering
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=260)
    ep = quant["distributions"]["epistemic_overall"]
    e_labels = ["T 强印证", "BOT 待核验", "TOP 多源冲突", "F 风险/证伪"]
    e_vals = [ep.get("T", 0), ep.get("BOT", 0), ep.get("TOP", 0), ep.get("F", 0)]
    e_cols = ["#10b981", "#64748b", "#f59e0b", "#ef4444"]
    bars = ax1.bar(e_labels, e_vals, color=e_cols, edgecolor="#1e293b", linewidth=0.6)
    for b, v in zip(bars, e_vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.12, str(v), ha="center", va="bottom", fontsize=10, fontweight="bold")
    ax1.set_title("(a) Belnap 四值交叉印证企业分布", fontsize=11, fontweight="bold")
    ax1.set_ylabel("企业数量")
    ax1.grid(axis="y", alpha=0.25)

    dists = quant["distributions"]["district"][:10]
    if dists:
        dl = [k for k, _ in reversed(dists)]
        dv = [v for _, v in reversed(dists)]
        dc = ["#94a3b8" if "BOT" in k else "#0284c7" for k in dl]
        ax2.barh(dl, dv, color=dc, edgecolor="#1e293b", linewidth=0.5)
        for idx, v in enumerate(dv):
            ax2.text(v + 0.15, idx, str(v), va="center", fontsize=9)
    ax2.set_title(
        f"(b) 空间区县集聚（Gini={quant['concentration']['spatial_gini']}, CR3={quant['concentration']['spatial_cr3_pct']}%）",
        fontsize=11,
        fontweight="bold",
    )
    ax2.set_xlabel("企业数量")
    ax2.grid(axis="x", alpha=0.25)
    plt.tight_layout()
    p2 = assets_dir / "fig2_belnap_and_spatial.png"
    fig.savefig(p2, bbox_inches="tight")
    plt.close(fig)
    out["belnap_spatial"] = p2

    # 3. Multi-Community Starburst Force-Directed Knowledge Graph (White Canvas, Radial Clusters)
    graph_data = store.export_graph(scope)
    tree = build_hierarchy_tree(graph_data, scope=scope)
    nodes = graph_data.get("nodes") or []
    edges = graph_data.get("edges") or []
    fig, ax = plt.subplots(figsize=(13.5, 8.2), dpi=260, facecolor="#ffffff")
    ax.set_facecolor("#ffffff")

    if any(n.get("company_count", 0) > 0 for n in tree.get("children") or []) or nodes:
        palette = {
            "上游": ("#58d1a8", "#2f9674"),
            "中游": ("#e0a33b", "#b07618"),
            "下游": ("#c85a77", "#973650"),
            "BOT": ("#9b26c8", "#6c168d"),
            "SHARED": ("#ecd84b", "#bba51e"),
            "RISK": ("#ef4444", "#b91c1c"),
            "ROOT": ("#475569", "#1e293b"),
        }
        anchors = {
            "上游": (-4.2, 2.2),
            "中游": (2.2, 2.6),
            "下游": (-1.7, -2.1),
            "BOT": (1.8, -2.5),
            "SHARED": (5.8, 0.3),
            "ROOT": (-0.9, 0.2),
        }

        vis_nodes: list[dict[str, Any]] = []
        vis_edges: list[tuple[str, str, str, float]] = []
        by_id: dict[str, dict[str, Any]] = {}
        vis_companies: list[dict[str, Any]] = []

        def _add_nd(
            nid: str,
            name: str,
            lvl: int,
            comm: str,
            ax_x: float,
            ax_y: float,
            size: float,
            extra: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            anc = anchors.get(comm, (0.0, 0.0))
            rec = {
                "id": nid,
                "name": name,
                "level": lvl,
                "comm": comm,
                "x": ax_x,
                "y": ax_y,
                "vx": 0.0,
                "vy": 0.0,
                "anchor": anc,
                "size": size,
                **(extra or {}),
            }
            by_id[nid] = rec
            vis_nodes.append(rec)
            return rec

        root_rec = _add_nd(tree["id"], tree["name"], 0, "ROOT", -0.6, 0.4, 240.0)
        for st in tree.get("children") or []:
            sname = str(st.get("name") or "")
            comm = sname if sname in ("上游", "中游", "下游") else "BOT"
            st_cnt = int(st.get("company_count") or 0)
            if st_cnt == 0 and sname not in ("上游", "中游", "下游"):
                continue
            anc = anchors[comm]
            st_rec = _add_nd(st["id"], f"{sname}({st_cnt})", 1, comm, anc[0], anc[1], 190.0)
            vis_edges.append((root_rec["id"], st_rec["id"], "tree", 2.2))

            doms = [d for d in (st.get("children") or []) if d.get("company_count", 0) > 0]
            max_doms = 4 if comm == "BOT" else 3
            for d_i, dom in enumerate(doms[:max_doms]):
                ang_d = (d_i + 1) * 2.39996
                d_rec = _add_nd(
                    dom["id"],
                    str(dom.get("name") or ""),
                    2,
                    comm,
                    anc[0] + 0.95 * math.cos(ang_d),
                    anc[1] + 0.95 * math.sin(ang_d),
                    125.0,
                )
                vis_edges.append((st_rec["id"], d_rec["id"], "tree", 1.15))

                scens = dom.get("children") or []
                max_sc = 2 if comm != "BOT" else 1
                for s_i, sc in enumerate(scens[:max_sc]):
                    ang_s = (len(vis_nodes) + 1) * 2.39996
                    s_rec = _add_nd(
                        sc["id"],
                        str(sc.get("name") or ""),
                        3,
                        comm,
                        d_rec["x"] + 0.72 * math.cos(ang_s),
                        d_rec["y"] + 0.72 * math.sin(ang_s),
                        95.0,
                    )
                    vis_edges.append((d_rec["id"], s_rec["id"], "tree", 0.9))

                    comps = sc.get("children") or []
                    cap_c = 7 if comm != "BOT" else 5
                    for c_i, cp in enumerate(comps[:cap_c]):
                        ang_c = (len(vis_nodes) + c_i + 1) * 2.39996
                        c_rec = _add_nd(
                            cp["id"],
                            str(cp.get("name") or ""),
                            4,
                            comm,
                            s_rec["x"] + 0.65 * math.cos(ang_c),
                            s_rec["y"] + 0.65 * math.sin(ang_c),
                            75.0,
                            {"raw_children": cp.get("children") or []},
                        )
                        vis_edges.append((s_rec["id"], c_rec["id"], "tree", 0.75))
                        vis_companies.append(c_rec)

        # Shared L5 entities cluster on the right (yellow hub) bridging communities
        shared_seen: dict[str, dict[str, Any]] = {}
        for c_rec in vis_companies:
            for ent in c_rec.get("raw_children") or []:
                if ent.get("kind") != "Entity":
                    continue
                ekey = f"shared::{ent.get('raw_id') or ent.get('name')}"
                if ekey not in shared_seen and len(shared_seen) < 10:
                    e_comm = "RISK" if ent.get("entity_type") == "RiskEvent" else "SHARED"
                    ang_e = len(shared_seen) * 2.39996
                    ax_e = anchors["SHARED"][0] + 0.85 * math.cos(ang_e)
                    ay_e = anchors["SHARED"][1] + 0.85 * math.sin(ang_e)
                    e_rec = _add_nd(ekey, str(ent.get("name") or ""), 5, e_comm, ax_e, ay_e, 85.0)
                    shared_seen[ekey] = e_rec
                if ekey in shared_seen:
                    vis_edges.append((c_rec["id"], ekey, "cross", 1.45))

        # Deterministic 200-step force-directed relaxation
        n_v = len(vis_nodes)
        for it in range(200):
            cool = 1.0 - it / 220.0
            for i in range(n_v):
                a = vis_nodes[i]
                for j in range(i + 1, n_v):
                    b = vis_nodes[j]
                    dx = a["x"] - b["x"]
                    dy = a["y"] - b["y"]
                    d2 = dx * dx + dy * dy + 1e-4
                    dist = math.sqrt(d2)
                    min_d = 0.74 if a["comm"] == b["comm"] else 1.18
                    force = (0.068 / d2) + (max(0.0, min_d - dist) * 0.30)
                    fx = (dx / dist) * force
                    fy = (dy / dist) * force
                    a["vx"] += fx
                    a["vy"] += fy
                    b["vx"] -= fx
                    b["vy"] -= fy

            for src_id, tgt_id, ekind, target_len in vis_edges:
                a, b = by_id.get(src_id), by_id.get(tgt_id)
                if not a or not b:
                    continue
                dx = b["x"] - a["x"]
                dy = b["y"] - a["y"]
                dist = math.sqrt(dx * dx + dy * dy) or 1.0
                k = 0.08 if ekind == "tree" else 0.025
                f = (dist - target_len) * k
                fx, fy = (dx / dist) * f, (dy / dist) * f
                a["vx"] += fx
                a["vy"] += fy
                b["vx"] -= fx
                b["vy"] -= fy

            for nd in vis_nodes:
                gk = 0.09 if nd["level"] <= 1 else (0.045 if nd["level"] == 5 else 0.015)
                nd["vx"] += (nd["anchor"][0] - nd["x"]) * gk
                nd["vy"] += (nd["anchor"][1] - nd["y"]) * gk
                nd["vx"] *= 0.60
                nd["vy"] *= 0.60
                sp = math.hypot(nd["vx"], nd["vy"])
                max_sp = 0.22 * max(0.2, cool)
                if sp > max_sp:
                    nd["vx"] = (nd["vx"] / sp) * max_sp
                    nd["vy"] = (nd["vy"] / sp) * max_sp
                nd["x"] += nd["vx"]
                nd["y"] += nd["vy"]

        for src_id, tgt_id, ekind, _ in vis_edges:
            a, b = by_id.get(src_id), by_id.get(tgt_id)
            if not a or not b:
                continue
            ec = "#ef4444" if b.get("comm") == "RISK" else "#b0bac9"
            ax.plot([a["x"], b["x"]], [a["y"], b["y"]], color=ec, linewidth=0.85 if ekind == "tree" else 0.72, alpha=0.85, zorder=1)

        for nd in vis_nodes:
            fill_c, edge_c = palette.get(nd["comm"], palette["ROOT"])
            ax.scatter(nd["x"], nd["y"], s=nd["size"], color=fill_c, edgecolors=edge_c, linewidth=1.2, zorder=3)
            short_nm = str(nd["name"]).replace("有限责任公司", "").replace("股份有限公司", "").replace("有限公司", "")
            if len(short_nm) > 9:
                short_nm = short_nm[:8] + "…"
            ax.text(
                nd["x"],
                nd["y"] - 0.14,
                short_nm,
                fontsize=7.2 if nd["level"] <= 1 else 6.4,
                ha="center",
                va="top",
                color="#475569",
                fontweight="bold" if nd["level"] <= 1 else "normal",
                zorder=4,
            )

        xs_all = [nd["x"] for nd in vis_nodes]
        ys_all = [nd["y"] for nd in vis_nodes]
        ax.set_xlim(min(xs_all) - 1.0, max(xs_all) + 1.0)
        ax.set_ylim(min(ys_all) - 1.35, max(ys_all) + 0.75)

        # Legend handles
        legend_items = [
            plt.Line2D([0], [0], marker="o", color="w", label="上游星团", markerfacecolor="#58d1a8", markeredgecolor="#2f9674", markersize=8),
            plt.Line2D([0], [0], marker="o", color="w", label="中游星团", markerfacecolor="#e0a33b", markeredgecolor="#b07618", markersize=8),
            plt.Line2D([0], [0], marker="o", color="w", label="下游星团", markerfacecolor="#c85a77", markeredgecolor="#973650", markersize=8),
            plt.Line2D([0], [0], marker="o", color="w", label="待核验(BOT)星团", markerfacecolor="#9b26c8", markeredgecolor="#6c168d", markersize=8),
            plt.Line2D([0], [0], marker="o", color="w", label="共享区县/招标/专利", markerfacecolor="#ecd84b", markeredgecolor="#bba51e", markersize=8),
        ]
        ax.legend(handles=legend_items, loc="lower center", ncol=5, frameon=True, facecolor="#f8fafc", edgecolor="#cbd5e1", fontsize=8)
        ax.set_title(
            f"多社区星团力导向产业知识图谱（{len(nodes)} 节点 · {len(edges)} 边 · 含上/中/下游→领域→场景→企业→共享网络）",
            fontsize=11.5,
            fontweight="bold",
            color="#0f172a",
        )
    else:
        ax.text(0.5, 0.5, "暂无图谱数据", ha="center", va="center", fontsize=13)
    ax.axis("off")
    p3 = assets_dir / "fig3_heterogeneous_kg.png"
    fig.savefig(p3, bbox_inches="tight", pad_inches=0.25, facecolor="#ffffff")
    plt.close(fig)
    out["kg_snapshot"] = p3

    # 4. Application Scenarios + Founding Lifecycle Cohorts & Inferred Size (Clean White Multi-Panel)
    fig = plt.figure(figsize=(14.0, 5.4), dpi=260, facecolor="#ffffff")
    gs = fig.add_gridspec(2, 2, width_ratios=[1.35, 1.0], wspace=0.42, hspace=0.42)
    ax_sc = fig.add_subplot(gs[:, 0])
    ax_co = fig.add_subplot(gs[0, 1])
    ax_sz = fig.add_subplot(gs[1, 1])
    for _ax in (ax_sc, ax_co, ax_sz):
        _ax.set_facecolor("#ffffff")

    scens = (quant["distributions"].get("application_scenario") or [])[:10]
    if scens:
        sl = [k for k, _ in reversed(scens)]
        sv = [v for _, v in reversed(scens)]
        sc_cols = ["#9b26c8" if "BOT" in k or "待" in k else "#0f766e" for k in sl]
        ax_sc.barh(sl, sv, color=sc_cols, edgecolor="#334155", linewidth=0.5)
        for idx, v in enumerate(sv):
            ax_sc.text(v + max(sv) * 0.015 + 0.1, idx, str(v), va="center", fontsize=8.5, color="#0f172a")
        ax_sc.set_xlim(0, max(sv) * 1.15 + 1)
    ax_sc.set_title("(a) Top 10 应用场景企业分布（剥离待核验BOT）", fontsize=11, fontweight="bold", color="#0f172a")
    ax_sc.set_xlabel("企业数量")
    ax_sc.grid(axis="x", alpha=0.25)

    cohorts = quant["distributions"].get("founding_cohorts") or []
    if cohorts:
        cl = [k for k, _ in reversed(cohorts)]
        cv = [v for _, v in reversed(cohorts)]
        cc = ["#94a3b8" if "BOT" in k else "#e0a33b" for k in cl]
        ax_co.barh(cl, cv, color=cc, edgecolor="#334155", linewidth=0.5)
        for idx, v in enumerate(cv):
            ax_co.text(v + max(cv) * 0.02 + 0.1, idx, str(v), va="center", fontsize=8, color="#0f172a")
        ax_co.set_xlim(0, max(cv) * 1.18 + 1)
    ax_co.set_title("(b) 企业成立年份生命周期队列", fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_co.grid(axis="x", alpha=0.25)

    sz_map = {"large": "大型(推断)", "medium": "中型(推断)", "small": "小型(推断)", "micro": "微型(推断)", "unknown": "规模待核(BOT)"}
    sizes = quant["distributions"].get("size_class") or []
    if sizes:
        zl = [sz_map.get(k, k) for k, _ in reversed(sizes)]
        zv = [v for _, v in reversed(sizes)]
        zc = ["#cbd5e1" if "BOT" in lb or "待核" in lb else "#58d1a8" for lb in zl]
        ax_sz.barh(zl, zv, color=zc, edgecolor="#334155", linewidth=0.5)
        for idx, v in enumerate(zv):
            ax_sz.text(v + max(zv) * 0.02 + 0.1, idx, str(v), va="center", fontsize=8, color="#0f172a")
        ax_sz.set_xlim(0, max(zv) * 1.18 + 1)
    ax_sz.set_title("(c) 企业规模结构分布（启发式推断）", fontsize=10.5, fontweight="bold", color="#0f172a")
    ax_sz.set_xlabel("企业数量")
    ax_sz.grid(axis="x", alpha=0.25)

    p4 = assets_dir / "fig4_scenario_and_lifecycle.png"
    fig.savefig(p4, bbox_inches="tight", pad_inches=0.22, facecolor="#ffffff")
    plt.close(fig)
    out["scenario_and_lifecycle"] = p4
    return out

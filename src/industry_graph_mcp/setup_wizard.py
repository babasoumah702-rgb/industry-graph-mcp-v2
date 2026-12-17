"""One-shot interactive or non-interactive configuration wizard."""

from __future__ import annotations

import argparse
import json

from industry_graph_mcp.config import AppConfig, load_config, save_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Setup IndustryGraph-Nexus v2.0")
    parser.add_argument("-y", "--yes", action="store_true")
    parser.add_argument("--backend", choices=("sqlite", "neo4j"), default="sqlite")
    args = parser.parse_args()

    cfg = load_config() if not args.yes else AppConfig(graph_backend=args.backend)
    cfg.graph_backend = args.backend
    out = save_config(cfg)
    print(json.dumps({"saved": str(out), "backend": cfg.graph_backend}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

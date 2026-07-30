"""CLI for conservative polishing-artifact inventory and cleanup."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from abaqus_mcp_server.polishing_quality.cleanup import (
    apply_cleanup_plan,
    create_cleanup_plan,
    inventory_workspace,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("inventory", "plan"):
        child = subparsers.add_parser(command)
        child.add_argument("--workspace", required=True)
        child.add_argument("--recent-days", type=float, default=7.0)
    apply_parser = subparsers.add_parser("apply")
    apply_parser.add_argument("--plan", required=True)
    apply_parser.add_argument("--confirm-sha", required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "inventory":
        records = inventory_workspace(
            Path(args.workspace), recent_seconds=int(args.recent_days * 86400)
        )
        print(
            json.dumps(
                {
                    "records": len(records),
                    "bytes": sum(record.bytes for record in records),
                    "categories": {
                        category: sum(record.category == category for record in records)
                        for category in (
                            "KEEP",
                            "ARCHIVE_THEN_DELETE",
                            "DELETE_REBUILDABLE",
                            "MANUAL_REVIEW",
                        )
                    },
                },
                indent=2,
            )
        )
        return 0
    if args.command == "plan":
        workspace = Path(args.workspace).resolve()
        output = workspace / "cleanup_plans" / time.strftime("%Y%m%d-%H%M%S")
        result = create_cleanup_plan(
            workspace,
            output,
            recent_seconds=int(args.recent_days * 86400),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    result = apply_cleanup_plan(Path(args.plan), confirm_sha=args.confirm_sha)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

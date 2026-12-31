from __future__ import annotations

import argparse
import json
import os
import sys

import psycopg

from observability.audit_files import list_audit_files, read_audit_file, verify_worm_chain
from observability.databases import run_readonly_sql
from observability.harness_files import harness_stats, summarize_harness
from observability.investigating import investigate_task, investigate_trace
from observability.log_search import query_logs
from observability.sandbox_files import list_sandbox_files, list_sandbox_sessions, read_sandbox_file
from observability.settings import CONCLAVE_DATABASES
from observability.trace_tree import render_trace_tree


def _parse_harness_command(argv: list[str] | None, ap, sub) -> int:
    ha = sub.add_parser("harness", help="Pi Durable harness JSONL token/cost analytics")
    ha_s = ha.add_subparsers(dest="cmd", required=True)
    ha_s.add_parser("stats")
    ha_show = ha_s.add_parser("show")
    ha_show.add_argument("task_id")

    sb = sub.add_parser("sandbox", help="Sandbox session & path-jailed workspace inspector")
    sb_s = sb.add_subparsers(dest="cmd", required=True)
    sb_s.add_parser("sessions")
    sb_ls = sb_s.add_parser("ls")
    sb_ls.add_argument("sandbox_id")
    sb_cat = sb_s.add_parser("cat")
    sb_cat.add_argument("sandbox_id")
    sb_cat.add_argument("rel_path")

    sq = sub.add_parser("sql", help="Run a strictly read-only SQL query via conclave_observer")
    sq.add_argument("database", choices=CONCLAVE_DATABASES)
    sq.add_argument("query")
    sq.add_argument("--max-rows", type=int, default=250)

    sv = sub.add_parser("serve", help="Run the local Agent Plinko observability web UI on its own port")
    sv.add_argument("--host", default=os.environ.get("CONCLAVE_OBS_UI_HOST", "127.0.0.1"))
    sv.add_argument("--port", type=int, default=int(os.environ.get("CONCLAVE_OBS_UI_PORT", "8095")))

    args = ap.parse_args(argv)
    try:
        if args.group == "serve":
            from observability.server import serve

            serve(host=args.host, port=args.port)
            return 0
        if args.group == "trace":
            report = investigate_trace(args.trace_id, include_db=not args.no_db)
            if args.format == "tree":
                print(render_trace_tree(report))
            else:
                print(json.dumps(report, indent=2, allow_nan=False))
            return 0
        if args.group == "task":
            report = investigate_task(args.task_id)
            if args.format == "tree" and report["traces"]:
                print("\n\n".join(render_trace_tree(t) for t in report["traces"]))
            else:
                print(json.dumps(report, indent=2, allow_nan=False))
            return 0
        if args.group == "logs":
            out = query_logs(
                trace_id=args.trace_id,
                task_id=args.task_id,
                service=args.service,
                level=args.level,
                event=args.event,
                limit=args.limit,
            )
            print(json.dumps(out, indent=2, allow_nan=False))
            return 0
        if args.group == "audit":
            out = (
                verify_worm_chain()
                if args.cmd == "verify"
                else list_audit_files()
                if args.cmd == "list"
                else read_audit_file(args.rel_path, args.limit)
            )
            print(json.dumps(out, indent=2, allow_nan=False))
            return 0 if (args.cmd != "verify" or out["verified"]) else 1
        if args.group == "harness":
            out = harness_stats() if args.cmd == "stats" else summarize_harness(args.task_id)
        elif args.group == "sandbox":
            out = (
                list_sandbox_sessions()
                if args.cmd == "sessions"
                else list_sandbox_files(args.sandbox_id)
                if args.cmd == "ls"
                else read_sandbox_file(args.sandbox_id, args.rel_path)
            )
        else:
            out = run_readonly_sql(args.database, args.query, args.max_rows)
        print(json.dumps(out, indent=2, allow_nan=False))
        return 0
    except (ValueError, FileNotFoundError, psycopg.Error, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="conclave-obs",
        description="Unified W3C trace, structured log, WORM audit, harness, sandbox & read-only SQL inspector",
    )
    sub = ap.add_subparsers(dest="group", required=True)

    tr = sub.add_parser(
        "trace", help="Investigate one W3C trace_id across spans, structured logs, DB & harness"
    )
    tr.add_argument("trace_id", help="32-hex W3C trace_id, full traceparent, or AWS X-Ray trace ID")
    tr.add_argument("--format", choices=("json", "tree"), default="json")
    tr.add_argument("--no-db", action="store_true", help="skip PostgreSQL lookup")

    tk = sub.add_parser(
        "task", help="Resolve a task_id to its W3C trace(s), logs, DB records, and harness stats"
    )
    tk.add_argument("task_id")
    tk.add_argument("--format", choices=("json", "tree"), default="json")

    lg = sub.add_parser("logs", help="Query structured JSON logs across all local Conclave services")
    lg.add_argument("--trace-id", default=None)
    lg.add_argument("--task-id", default=None)
    lg.add_argument("--service", default=None)
    lg.add_argument("--level", default=None)
    lg.add_argument("--event", default=None)
    lg.add_argument("--limit", type=int, default=200)

    au = sub.add_parser("audit", help="WORM audit chain verifier & bundle inspector")
    au_s = au.add_subparsers(dest="cmd", required=True)
    au_s.add_parser("verify")
    au_s.add_parser("list")
    au_cat = au_s.add_parser("cat")
    au_cat.add_argument("rel_path")
    au_cat.add_argument("--limit", type=int, default=200)

    return _parse_harness_command(argv, ap, sub)


if __name__ == "__main__":
    sys.exit(main())

"""Offline-capable CLI for the MIKASA M1 control plane."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time

import uvicorn

from brain.api import create_app
from brain.auth import SyntheticLocalAuthAdapter
from brain.inference import LoopbackOllamaAdapter
from brain.orchestrator import handle_command
from brain.router import route_intent
from brain.scheduler import (
    SchedulerError,
    configure_connection,
    get_health,
    reconcile_unknown,
    trigger_stop,
)
from brain.storage import apply_migrations

_ROOT = Path(__file__).resolve().parents[1]
_SCHEMA_SQL = _ROOT / "reference" / "kit" / "contracts" / "schema.sql"
_MIGRATIONS_DIR = _ROOT / "migrations"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _open_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    configure_connection(conn)
    return conn


def _require_db_file(path: Path) -> Path:
    if not path.is_file():
        raise FileNotFoundError(f"database file not found: {path.name}")
    return path


def _cmd_init_db(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = _open_db(db_path)
    try:
        has_device = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='device'"
        ).fetchone()
        if has_device is None:
            conn.executescript(_SCHEMA_SQL.read_text(encoding="utf-8"))
        apply_migrations(conn, _MIGRATIONS_DIR)
        print(json.dumps({"initialized": True, "db": str(db_path)}))
        return 0
    finally:
        conn.close()


def _cmd_serve(args: argparse.Namespace) -> int:
    if args.host != "127.0.0.1":
        print("refusing to bind non-loopback host; only 127.0.0.1 is allowed", file=sys.stderr)
        return 2
    if not 1 <= args.port <= 65535:
        print("port must be in 1..65535", file=sys.stderr)
        return 2
    db_path = _require_db_file(Path(args.db))
    # Synthetic auth remains disabled by default in CLI serve.
    auth_port = SyntheticLocalAuthAdapter(allow_synthetic_auth=False)
    app = create_app(db_path=db_path, auth_port=auth_port)
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False, server_header=False)
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:
    conn = _open_db(_require_db_file(Path(args.db)))
    try:
        result = trigger_stop(conn, reason=args.reason, actor=args.actor, now_ms=_now_ms())
        print(json.dumps(result))
        return 0
    finally:
        conn.close()


def _cmd_health(args: argparse.Namespace) -> int:
    conn = _open_db(_require_db_file(Path(args.db)))
    try:
        print(json.dumps(get_health(conn)))
        return 0
    finally:
        conn.close()


def _cmd_route(args: argparse.Namespace) -> int:
    decision = route_intent(args.text)
    payload = {
        "intent": decision.intent,
        "op": decision.op,
        "confidence": decision.confidence,
        "reason": decision.reason,
        "requires_model": decision.requires_model,
        "blocked": decision.blocked,
        "slots": dict(decision.slots),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _cmd_reconcile(args: argparse.Namespace) -> int:
    conn = _open_db(_require_db_file(Path(args.db)))
    try:
        event_id, cursor = reconcile_unknown(
            conn,
            task_id=args.task,
            effect_id=args.effect,
            resolved_state=args.state,
            receipt_ref=args.receipt,
            now_ms=_now_ms(),
        )
        print(
            json.dumps(
                {
                    "task_id": args.task,
                    "effect_id": args.effect,
                    "state": args.state,
                    "event_id": event_id,
                    "cursor": cursor,
                }
            )
        )
        return 0
    finally:
        conn.close()


def _cmd_ask(args: argparse.Namespace) -> int:
    conn = _open_db(_require_db_file(Path(args.db))) if args.db else None
    try:
        provider = LoopbackOllamaAdapter(args.ollama_url) if args.use_ollama else None
        reply = handle_command(
            args.text,
            conn=conn,
            provider=provider,
            model=args.model,
        )
        print(
            json.dumps(
                {
                    "status": reply.status,
                    "intent": reply.intent,
                    "op": reply.op,
                    "used_model": reply.used_model,
                    "latency_ms": reply.latency_ms,
                    "memory_hits": reply.memory_hits,
                    "message": reply.message,
                    "data": dict(reply.data),
                },
                ensure_ascii=False,
            )
        )
        return 0
    finally:
        if conn is not None:
            conn.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mikasa-brain")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db")
    p_init.add_argument("--db", required=True)
    p_init.set_defaults(func=_cmd_init_db)

    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--db", required=True)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8080)
    p_serve.set_defaults(func=_cmd_serve)

    p_stop = sub.add_parser("stop")
    p_stop.add_argument("--db", required=True)
    p_stop.add_argument("--reason", required=True)
    p_stop.add_argument("--actor", required=True)
    p_stop.set_defaults(func=_cmd_stop)

    p_health = sub.add_parser("health")
    p_health.add_argument("--db", required=True)
    p_health.set_defaults(func=_cmd_health)

    p_route = sub.add_parser("route")
    p_route.add_argument("--text", required=True)
    p_route.set_defaults(func=_cmd_route)

    p_ask = sub.add_parser("ask")
    p_ask.add_argument("--text", required=True)
    p_ask.add_argument("--db", default=None)
    p_ask.add_argument("--use-ollama", action="store_true")
    p_ask.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    p_ask.add_argument("--model", default="mikasa-bench-qwen35-2b-gpu:latest")
    p_ask.set_defaults(func=_cmd_ask)

    p_rec = sub.add_parser("reconcile")
    p_rec.add_argument("--db", required=True)
    p_rec.add_argument("--task", required=True)
    p_rec.add_argument("--effect", required=True)
    p_rec.add_argument("--state", required=True, choices=("verified", "failed"))
    p_rec.add_argument("--receipt", default=None)
    p_rec.set_defaults(func=_cmd_reconcile)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, SchedulerError, ValueError, sqlite3.Error) as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

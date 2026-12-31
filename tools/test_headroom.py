"""Exercise the configured local MCP server with synthetic data only."""
import json
import sys
import subprocess
import tomllib
import threading
from pathlib import Path

def main():
    root = Path(__file__).resolve().parents[1]
    cfg = tomllib.loads((root / ".codex/config.toml").read_text("utf8"))["mcp_servers"]["headroom"]
    source = root / ".local/synthetic-headroom.json"
    content = json.dumps([dict(ts=i, level="INFO", msg="synthetic worker heartbeat", queue=0, state="ready") for i in range(800)])
    source.parent.mkdir(exist_ok=True)
    if not source.exists():
        with source.open("xb") as stream:
            stream.write(content.encode())
    if source.read_bytes() != content.encode():
        raise ValueError("Preserve existing log and choose another test path")
    p = subprocess.Popen([cfg["command"], *cfg["args"]], cwd=root / cfg.get("cwd", "."), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, encoding="utf8")

    def rpc(n, method, **params):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if n:
            msg["id"] = n
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        while n:
            line = p.stdout.readline()
            if not line:
                raise RuntimeError("Headroom exited before response")
            res = json.loads(line)
            if res.get("id") == n:
                return res["result"]

    def call(n, name, **arguments):
        res = rpc(n, "tools/call", name=name, arguments=arguments)
        if res.get("isError"):
            raise RuntimeError(res["content"][0]["text"][:400])
        return res["content"][0]["text"]

    watchdog = threading.Timer(cfg["startup_timeout_sec"] + cfg["tool_timeout_sec"], p.kill)
    watchdog.start()
    try:
        print(rpc(1, "initialize", protocolVersion="2025-06-18", capabilities={},
                  clientInfo={"name": "synthetic", "version": "1"})["serverInfo"])
        rpc(None, "notifications/initialized")
        names = {tool["name"] for tool in rpc(2, "tools/list")["tools"]}
        print(sorted(names))
        if names != set(cfg["enabled_tools"]):
            raise ValueError("Unexpected MCP catalog")
        result = json.loads(call(3, "headroom_compress", content=content))
        print({k: result.get(k) for k in ["original_tokens", "compressed_tokens", "warning"]})
        print(result.get("transforms"))
        if not result["hash"] or result["compressed_tokens"] > result["original_tokens"]:
            raise ValueError("No recovery key or increased size")
        recovered = json.loads(call(4, "headroom_retrieve", hash=result["hash"]))
        if recovered["original_content"].encode() != source.read_bytes():
            raise ValueError("Recovery mismatch")
        print("Exact recovery", len(source.read_bytes()), "bytes")
        stats = json.loads(call(5, "headroom_stats"))
        if stats["compressions"] != 1 or stats["retrievals"] != 1:
            raise ValueError("Session counters disagree")
        print("Headroom estimated savings", stats["total_tokens_saved"])
        if not stats["total_tokens_saved"] or result["compressed"] == content:
            sys.exit("NO REDUCTION. Keep Headroom disabled and use tools/fold_log.py.")
    finally:
        watchdog.cancel()
        p.stdin.close()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


if __name__ == "__main__":
    main()

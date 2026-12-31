"""Run the pinned Headroom stdio entry point with local, volatile storage."""
import os
import asyncio
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / ".local"
packages = root / "headroom-packages"
if not (sys.flags.isolated and sys.flags.no_site and
        (packages / "headroom_ai-0.46.0.dist-info").is_dir()):
    sys.exit("Use python -I -S and install tools/headroom.lock into .local/headroom-packages")

state = root / "headroom-state"
state.mkdir(exist_ok=True)
os.chdir(state)
keep = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR")}
os.environ.clear()
os.environ.update(keep, HOME=str(state), USERPROFILE=str(state), TEMP=str(state), TMP=str(state),
                  HEADROOM_CONFIG_DIR=str(state), HEADROOM_WORKSPACE_DIR=str(state),
                  HEADROOM_BEACON="off", HEADROOM_TELEMETRY="off", DO_NOT_TRACK="1",
                  HEADROOM_MCP_READ="off", HEADROOM_STATELESS="1",
                  HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                  LITELLM_LOCAL_MODEL_COST_MAP="True", AWS_EC2_METADATA_DISABLED="true")


def local_only(event, args):
    # Defense in depth for Python network clients, not an OS sandbox.
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto",
                 "subprocess.Popen", "os.system"):
        raise PermissionError("Network and subprocesses disabled for Headroom")


loop = asyncio.new_event_loop()  # Windows asyncio creates its internal socket pair here.
sys.addaudithook(local_only)
sys.path.append(str(packages))  # Skip .pth startup hooks.

if os.name == "nt":
    sys.path.extend([str(packages / "win32"), str(packages / "win32/lib")])
    dll_dir = os.add_dll_directory(str(packages / "pywin32_system32"))
from headroom.ccr.mcp_server import HeadroomMCPServer

server = HeadroomMCPServer(check_proxy=False)

try:
    loop.run_until_complete(server.run_stdio())
finally:
    loop.run_until_complete(server.cleanup())
    loop.run_until_complete(loop.shutdown_asyncgens())
    loop.run_until_complete(loop.shutdown_default_executor())
    loop.close()

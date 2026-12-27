"""First-use setup for the current agent. Requires only the Python standard library."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import venv

import baseline
from watch import SNAPSHOT_LOAD_TIMEOUT_SECONDS, acquire

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = ROOT / "build/code_graph"
NAME = "freak_graph"
# Exists while setup compiles the tools, which takes minutes. Without it, the
# setup lock means a download that is worth waiting for.
COMPILING = "setup.compiling"
# `claude mcp get` starts the registered server to report its health, which
# may belong to another checkout. Bound that check so a broken registration
# cannot hold the setup lock. Raise it if a healthy server takes longer to connect.
CLAUDE_STATUS_TIMEOUT_SECONDS = 30


def prepare():
    env = OUTPUT / "venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    requirements = HERE / "requirements.txt"
    # Check imports as well as distributions so a broken native wheel gets repaired.
    probe = """from importlib.metadata import version
import sys, tree_sitter, tree_sitter_c, tree_sitter_python
sys.exit(any(version(name) != pin for name, pin in
             (spec.split('==') for spec in sys.argv[1:])))
"""
    def ready():
        return python.is_file() and subprocess.run(
            [python, "-I", "-c", probe, *requirements.read_text().split()],
            stderr=subprocess.DEVNULL).returncode == 0

    if not ready():
        venv.EnvBuilder(with_pip=True).create(env)
        subprocess.run([python, "-I", "-m", "pip", "install", "--disable-pip-version-check", "-q",
                        "--force-reinstall", "-r", requirements], stdout=sys.stderr, check=True)
        if not ready():
            raise RuntimeError("Graph dependencies failed to load")

    return [str(python), "-u", str(OUTPUT / "watch.py")]


def query(command, arguments):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": NAME, "arguments": arguments}}
    result = subprocess.run(command, cwd=ROOT, input=(json.dumps(message) + "\n").encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=SNAPSHOT_LOAD_TIMEOUT_SECONDS)
    if result.returncode or not result.stdout:
        raise RuntimeError("Graph launcher failed: " + result.stderr.decode(errors="replace")[-500:])
    response = json.loads(result.stdout)
    if "error" in response:
        raise ValueError(response["error"]["message"])
    return response["result"]["content"][0]["text"]


def restore():
    """Set up from main's published tools and graph in seconds. Hold the setup lock."""
    if (OUTPUT / "graph.txt").exists() or not baseline.tools_available():
        return False
    try:
        with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp, ThreadPoolExecutor(1) as pool:
            tools = pool.submit(baseline.fetch_tools, Path(tmp))
            python = prepare()[0]
            tools.result()
            subprocess.run([python, "-E", "-s", "-u", HERE / "build.py", "--prebuilt", tmp], cwd=ROOT,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)
        return True
    except Exception as exc:
        # Optional acceleration. The local build needs none of this.
        print(f"Published graph unavailable ({exc}).", file=sys.stderr)
        return False


def ensure_build():
    if restore():
        command = prepare()
        return command, query(command, {"mode": "stats"})
    command = prepare()
    if (OUTPUT / "watch.py").is_file() and (OUTPUT / "graph.txt").is_file():
        refresh = subprocess.run([command[0], "-E", "-s", HERE / "watch.py", "--refresh"],
                                 cwd=ROOT, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if refresh.returncode:
            print("Refresh failed. Results may be stale:", refresh.stderr.decode(errors="replace")[-500:],
                  file=sys.stderr)
        try:
            return command, query(command, {"mode": "stats"})
        except (RuntimeError, ValueError, subprocess.TimeoutExpired):
            print("Existing graph failed its check. Rebuilding.", file=sys.stderr)
    if not shutil.which("clang"):
        raise RuntimeError("Clang is required for the initial code graph build")
    print("Building the FREAK graph for this checkout.", file=sys.stderr)
    compiling = OUTPUT / COMPILING
    compiling.touch()
    try:
        subprocess.run([command[0], "-E", "-s", "-u", HERE / "build.py", "--download-cache"], cwd=ROOT,
                       stdout=sys.stderr, check=True)
    finally:
        compiling.unlink(missing_ok=True)
    return command, query(command, {"mode": "stats"})


def antigravity(command):
    path = ROOT / ".agents/mcp_config.json"
    if path.resolve() != path:
        raise RuntimeError("Refusing to edit a linked workspace MCP config")
    for config in (Path.home() / ".gemini/config/mcp_config.json", path):
        original = config.read_bytes() if config.exists() else None
        data = json.loads(original) if original is not None else {}
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
            raise ValueError(f"Invalid MCP configuration in {config}")
        servers = data.setdefault("mcpServers", {})
        if NAME in servers:
            return f"Kept existing registration in {config}"
    if subprocess.check_output(["git", "ls-files", "--", ".agents/mcp_config.json"], cwd=ROOT):
        raise RuntimeError("Workspace MCP config is tracked. Keep machine paths local.")
    servers[NAME] = {"command": command[0], "args": command[1:]}
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        staged.chmod(0o600)
        if (path.read_bytes() if path.exists() else None) != original:
            raise RuntimeError("MCP configuration changed during setup")
        staged.replace(path)
    return f"Registered in {path}"


def register(client, command):
    if client == "local":
        return "Built without registering a client"
    if client == "antigravity":
        return antigravity(command)
    cli = shutil.which(client)
    if not cli:
        raise RuntimeError(f"{client} CLI is missing from PATH")
    if client == "codex":
        entries = json.loads(subprocess.check_output([cli, "mcp", "list", "--json"], cwd=ROOT))
        existing = next((entry for entry in entries if entry["name"] == NAME), None)
        if existing:
            if not existing["enabled"] or command[-1] not in existing["transport"].get("args", []):
                return "Kept existing Codex settings. Check the enabled state and checkout path."
            return "Already registered with Codex"
        options = []
    else:
        status = subprocess.run([cli, "mcp", "get", NAME], cwd=ROOT, capture_output=True,
                                timeout=CLAUDE_STATUS_TIMEOUT_SECONDS)
        if status.returncode == 0:
            return "Kept existing Claude Code registration"
        if b"no mcp server" not in (status.stdout + status.stderr).lower():
            raise RuntimeError("Could not check the Claude Code registration")
        options = ["--transport", "stdio", "--scope", "local"]
    subprocess.run([cli, "mcp", "add", *options, NAME, "--", *command], cwd=ROOT,
                   stdout=sys.stderr, check=True)
    return f"Registered with {client}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("codex", "claude", "antigravity", "local"),
                        help="client to register with, or local to only build the graph")
    parser.add_argument("--query", type=json.loads, help="freak_graph arguments as a JSON object")
    args = parser.parse_args()
    if args.query is not None and not isinstance(args.query, dict):
        parser.error("--query expects a JSON object")
    if sys.version_info < (3, 11) or not shutil.which("git"):
        parser.error("Git and Python 3.11+ are required")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    exit_code = 0
    with (OUTPUT / "setup.lock").open("a+b") as lock:
        while not acquire(lock):
            time.sleep(0.5)
        # A setup that was killed leaves its marker behind.
        (OUTPUT / COMPILING).unlink(missing_ok=True)
        command, stats = ensure_build()
        try:
            print(register(args.client, command), file=sys.stderr)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            print(f"Local graph ready. Registration failed: {exc}", file=sys.stderr)
            exit_code = 1
    print(stats if args.query is None else query(command, args.query))
    return exit_code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"freak_graph: {error}")

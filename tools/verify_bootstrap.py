"""Read-only bootstrap checks. Run at the trusted repository root."""
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import tomllib
import zipfile
from datetime import datetime
from graphlib import TopologicalSorter
from pathlib import Path

import yaml

from fold_log import fold

root = Path(__file__).resolve().parents[1]


def read(path):
    return (root / path).read_text(encoding="utf8")


def check(condition, what):
    if not condition:
        raise ValueError(what)


def sha(path):
    return hashlib.sha256((root / path).read_bytes()).hexdigest()


def codex(*args):
    return subprocess.run(["codex", *args], cwd=root, check=True, capture_output=True,
                          timeout=60, encoding="utf8").stdout


def select_host(requested):
    if requested != "auto":
        return requested
    if not shutil.which("codex"):
        return "copilot"
    try:
        subprocess.run(["codex", "--version"], cwd=root, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return "copilot"
    return "codex"


def verify_skill_mirror(source, mirror):
    source_files = {p.relative_to(source).as_posix(): p for p in source.rglob("*") if p.is_file()}
    mirror_files = {p.relative_to(mirror).as_posix(): p for p in mirror.rglob("*") if p.is_file()}
    check(source_files.keys() == mirror_files.keys(), "Copilot skill mirror file list")
    for relative, path in source_files.items():
        check(path.read_bytes() == mirror_files[relative].read_bytes(), relative)


def verify_copilot(root_path=root):
    instructions = root_path / ".github/copilot-instructions.md"
    check(instructions.is_file() and "AGENTS.md" in instructions.read_text(encoding="utf8"),
          "Copilot shared instructions")
    source = root_path / ".agents/skills"
    mirror = root_path / ".github/skills"
    verify_skill_mirror(source, mirror)
    skills = list(source.iterdir())
    check(len(skills) == 28 and len([p for p in skills if p.name.startswith("mikasa-")]) == 26,
          "Copilot skill count")


def sources():
    archive = "MIKASA_Engineering_Kit.zip"
    check(sha(archive) == "b9496fd0de28f942e9aa4895316ad33f7bea29dbc180b50730426a24d730584f", archive)
    html = "MIKASA_Engineering_Reference.html"
    check(sha(html) == "e3ee297c65b0842bc46232fcee837bdfff87cd7c4637967117b33aee1b37ced7", html)
    with zipfile.ZipFile(root / archive) as z:
        for name in z.namelist():
            check(z.read(name) == (root / "reference/kit" / name).read_bytes(), name)
    for name, item in json.loads(read("tools/skills.lock.json")).items():
        check(re.fullmatch("[a-f0-9]{40}", item["revision"]), name)
        folder = root / ".agents/skills" / name
        check({p.name: sha(p) for p in folder.iterdir()} == item["installed_sha256"], name)
    print("Originals, 14 extracted files and installed skill hashes OK")


def profiles(host):
    cfg = tomllib.loads(read(".codex/config.toml"))
    check(set(cfg) == {"agents", "mcp_servers"}, "Review changed project settings")
    check(cfg["agents"] == {"max_concurrent_threads_per_session": 3}, "Child limit")
    check(cfg["mcp_servers"]["headroom"]["enabled"] is False, "Headroom gate")
    if host == "codex":
        codex("app-server", "--strict-config", "--print-startup-config")
        prompt = codex("debug", "prompt-input")
    else:
        verify_copilot()
        prompt = None
    available = set()
    for path in (root / ".agents/skills").iterdir():
        name = path.name
        _, front, body = read(path / "SKILL.md").split("---", 2)
        metadata = yaml.safe_load(front)
        check(metadata["name"] == name and metadata["description"].strip() and body.strip(), name)
        if prompt is not None:
            check(name + "/SKILL.md" in prompt, name)
        check(name in read("docs/skills/SKILLS_REGISTRY.md"), name)
        available.add(name)
    check(len(available) == 28 and len([n for n in available if n.startswith("mikasa-")]) == 26,
          "Skill count")
    matrix = read("docs/agents/AGENT_SKILL_MATRIX.md")
    roles = set()
    for path in (root / ".codex/agents").glob("*.toml"):
        role = tomllib.loads(read(path))
        name = role["name"]
        check(set(role) == {"name", "description", "developer_instructions", "model",
                            "model_reasoning_effort"}, name)
        check(name == path.stem and name not in roles, name)
        if prompt is not None:
            check(name + ": {" in prompt and role["description"] in prompt, name)
        check(role["developer_instructions"].strip(), name)
        row = next(line for line in matrix.splitlines() if line.startswith("| " + name + " |"))
        skills = set(re.findall(r"mikasa-[a-z-]+", role["developer_instructions"]))
        check(skills and skills <= available and skills == set(re.findall(r"mikasa-[a-z-]+", row)), row)
        for report in ["AGENT_REGISTRY", "AGENT_RESPONSIBILITIES"]:
            check(name in read("docs/agents/" + report + ".md"), name)
        roles.add(name)
    check(len(roles) == 17, "Role count")
    if host == "codex":
        print("Strict Codex startup, 17 profiles, 28 skills, discovery and mapping OK")
    else:
        print("Copilot instructions and 28 mirrored skills OK; 17 canonical profiles and mappings OK")
        print("Codex runtime discovery and Copilot custom-agent discovery are not tested by this command")
    return roles


def records(roles):
    matrix = read("REQUIREMENTS_MATRIX.md")
    for f in range(1, 36):
        check(matrix.count(f"| F{f:02d} ") == 1, f)
    graph, states = {}, {}
    for line in read("docs/development/TASK_REGISTRY.md").splitlines():
        if not re.match(r"\| (B-|M0-|M1-)", line):
            continue
        fields = [x.strip() for x in line.strip("|").split("|")]
        check(len(fields) == 12 and all(fields), line)
        task, req, owner, state, stamp, deps, scope, skills, objective, accept, command, evidence = fields
        check(owner in roles | {"main"} and task not in graph, task)
        check(state in "PENDING READY IN_PROGRESS REVIEW TESTING VERIFIED BLOCKED".split(), task)
        check(datetime.fromisoformat(stamp).tzinfo is not None, stamp)
        check(state != "VERIFIED" or evidence != "-", task)
        graph[task] = [] if deps == "-" else deps.split(",")
        states[task] = state
    for task in TopologicalSorter(graph).static_order():
        check(task in states, task)
        if states[task] not in {"BLOCKED", "PENDING"}:
            check(all(states[d] == "VERIFIED" for d in graph[task]), task)
    check("M0-01" in graph and "M0-01" in read("NEXT_TASK.md") and
          "M0-01" in read("PROJECT_STATUS.md"), "Resumption")
    handoff_doc = read("docs/development/AGENT_HANDOFFS.md")
    template = re.search(r"One field per line.*?```text\n(.*?)```", handoff_doc, re.S)
    check(template is not None, "Handoff template")
    labels = re.findall(r"^([A-Z_]+):", template.group(1), re.M)
    handoffs = re.findall(r"\x60{3}text\n(.*?)\x60{3}", read("docs/development/PILOT.md"), re.S)
    check(len(labels) == 12 and len(handoffs) >= 3, "Pilot evidence")
    for handoff in handoffs:
        check(re.findall(r"^([A-Z_]+): .+", handoff, re.M) == labels, handoff)
    for handoff in re.findall(r"\x60{3}text\n(.*?)\x60{3}", handoff_doc, re.S):
        fields = re.findall(r"^([A-Z_]+):(.*)$", handoff, re.M)
        if any(value.strip() for _, value in fields):
            check([name for name, _ in fields] == labels and all(value.strip() for _, value in fields),
                  handoff)
    for path in [*root.glob("*.md"), *(root / "docs").rglob("*.md")]:
        for link in re.findall(r"\]\(([^)]+)\)", read(path)):
            if not link.startswith(("https://", "#")):
                check((path.parent / link.split("#")[0]).exists(), (path.name, link))
    print(f"{len(graph)} registry tasks, DAG, handoffs, 35 features, local links and resumption OK")


def controls():
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(read("reference/kit/contracts/schema.sql"))
        db.execute("INSERT INTO budget(month) VALUES ('2026-12')")
        for field in ("spent", "reserved"):
            try:
                db.execute(f"UPDATE budget SET {field}=1")
            except sqlite3.IntegrityError as exc:
                check(exc.sqlite_errorname == "SQLITE_CONSTRAINT_CHECK", exc)
            else:
                raise ValueError(field)
            check(db.execute("SELECT cap, spent, reserved FROM budget").fetchone() == (0, 0, 0), field)
    finally:
        db.close()
    line = b"synthetic worker ready\n"
    raw = line * 800 + b"distinct\n" + line
    view = b"".join(fold(raw.splitlines(True)))
    check(view == b"[x800] " + line + b"distinct\n" + line, "Fold changed distinct input")
    check(b"".join(fold([])) == b"" and b"".join(fold([b"\n"] * 2)) == b"\n\n", "Small logs")
    print(f"Zero-budget denials OK. Fallback display {len(raw)} to {len(view)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("auto", "codex", "copilot"), default="auto")
    host = select_host(parser.parse_args().host)
    print(f"Verification host: {host}")
    sources()
    controls()
    records(profiles(host))

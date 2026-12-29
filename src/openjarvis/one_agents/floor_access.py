"""Filesystem boundary for autonomous ONE launchers. No document reads for discovery."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def owned(head, root=ROOT):
    floors = root / "one-company" / "floors"
    paths = sorted(p for p in floors.iterdir() if p.name.startswith("floor_") and p.is_dir()) if floors.is_dir() else []
    if not paths or any(p.resolve() != p.absolute() or getattr(p, "is_junction", lambda: False)() for p in paths):
        raise RuntimeError("Missing or redirected floor directory")
    matches = [p for p in paths if (p / "head").is_dir() and any(h.name.casefold() == head.casefold()
                                      for h in (p / "head").iterdir() if h.is_dir())]
    if head.casefold() == 'olympus':
        matches = [p for p in paths if p.name == 'floor_ph_olympus']
    if len(matches) > 1:
        raise RuntimeError("Ambiguous floor head")
    return matches, [p for p in paths if p not in matches]


def read_roots(head, run_dir, root=ROOT):
    own, _ = owned(head, root)
    return (root / "src", run_dir, *own)


def check_path(path, head, root=ROOT):
    """Validate explicit launcher inputs before the CLI reads them outside its sandbox."""
    _, foreign = owned(head, root)
    for item in (Path(path).absolute(), Path(path).resolve()):
        if any(item.is_relative_to(d) for d in foreign + [root / "one-company" / ".git"]):
            raise PermissionError("Other floor input refused")
    return Path(path)


def scope(command, backend, head, root=ROOT):
    """Never allow a foreign floor as a workspace. Unknown heads get no floor."""
    own, foreign = owned(head, root)
    cmd = list(command)
    company = root / "one-company"
    for i in range(len(cmd)-2, 0, -1):
        if cmd[i] == "--add-dir" and Path(cmd[i+1]).resolve() == company.resolve():
            cmd[i:i+2] = [v for d in own for v in ("--add-dir", str(d))]
    denied = foreign + [company / ".git"]
    fs = {":root": "read", ":workspace_roots": {
        ".": "write", ".git": "read", ".agents": "read", ".codex": "read"},
        ":tmpdir": "write", ":slash_tmp": "write"}
    if backend == "codex" and "--sandbox" in cmd:
        i = cmd.index("--sandbox")
        if cmd[i+1] != "read-only":
            raise ValueError("Conflicting sandbox mode")
        del cmd[i:i+2]
        fs = {":root": "read"}
    for path in denied:
        fs[path.as_posix()] = "deny"
    def toml(v):
        if isinstance(v, dict):
            return "{" + ",".join(json.dumps(k)+"="+toml(x) for k,x in v.items()) + "}"
        return json.dumps(v)
    profile = "permissions.one_floor=" + toml({"filesystem": fs})
    if backend == "codex":
        if "--sandbox" in cmd or "-s" in cmd:
            raise ValueError("Legacy sandbox conflicts with floor boundary")
        if "--approve-for-me" in cmd:
            cmd.remove("--approve-for-me")
        return cmd[:2] + ["-c", profile, "-c", 'default_permissions="one_floor"',
                          "-c", 'approval_policy="never"', "-c", "features.prefer_mxc=true"] + cmd[2:]
    if backend == "claude":
        # Restrict native tools and shell subprocesses through the same OS sandbox.
        codex = Path.home()/"AppData/Local/Programs/OpenAI/Codex/bin/codex.exe"
        if not codex.exists():
            raise RuntimeError("Missing Windows sandbox launcher")
        rules = [f"{op}(//{p.drive[0]}/{p.as_posix()[3:]}/**)" for p in denied
                 for op in ("Read", "Edit")]
        return [str(codex), "sandbox", "-P", "one_floor", "-c", profile,
                "-c", "features.prefer_mxc=true", "--", cmd[0],
                "--settings", json.dumps({"permissions":{"deny":rules}}), *cmd[1:]]
    raise ValueError("Unrecognized agent backend")

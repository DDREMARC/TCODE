import hashlib
import re
import shlex
import shutil
from pathlib import Path

_PKG = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)

_SIMPLE = {
    ".js": "node", ".mjs": "node", ".cjs": "node", ".ts": "node",
    ".sh": "bash", ".bash": "bash", ".zsh": "zsh", ".fish": "fish",
    ".php": "php", ".rb": "ruby", ".lua": "lua", ".pl": "perl",
    ".go": "go run", ".kt": "kotlinc -script",
}


def _java(path: Path) -> str:
    try:
        m = _PKG.search(path.read_text(errors="replace")[:4000])
    except OSError:
        m = None
    pkg = m.group(1).split(".") if m else []
    src = path.parent
    for _ in pkg:
        src = src.parent
    proj = src.parent if src.name == "src" else src
    q = shlex.quote
    out = f"/tmp/tcode-java-{hashlib.md5(str(src).encode()).hexdigest()[:8]}"
    srcrel = src.relative_to(proj) if src != proj else Path(".")
    cp = "lib/*" if (proj / "lib").is_dir() else ""
    main = ".".join([*pkg, path.stem])
    javac_cp = f" -cp {q(cp)}" if cp else ""
    run_cp = q(out + (":" + cp if cp else ""))
    return (f"cd -- {q(str(proj))} && rm -rf {out} && mkdir -p {out} && "
            f"find {q(str(srcrel))} -name '*.java' > {out}/fuentes.txt && "
            f"javac -encoding UTF-8{javac_cp} -d {out} @{out}/fuentes.txt && "
            f"java -cp {run_cp} {main}")


def command(path: Path, root: Path | None) -> str | None:
    if path.suffix.lower() == ".java":
        return _java(path)
    cmd = _command(path, root)
    if cmd is None:
        return None
    base = root if root and path.is_relative_to(root) else path.parent
    return f"cd -- {shlex.quote(str(base))} && {cmd}"


def _command(path: Path, root: Path | None) -> str | None:
    base = root if root and path.is_relative_to(root) else path.parent
    rel = path.relative_to(base) if path.is_relative_to(base) else path
    f = shlex.quote(str(rel))
    ext = path.suffix.lower()
    if ext == ".py":
        uv = (base / "pyproject.toml").exists() and shutil.which("uv")
        return f"uv run {f}" if uv else f"python3 {f}"
    if ext in _SIMPLE:
        return f"{_SIMPLE[ext]} {f}"
    out = shlex.quote(f"/tmp/tcode-{path.stem}")
    if ext == ".c":
        return f"cc {f} -o {out} && {out}"
    if ext in (".cpp", ".cc", ".cxx"):
        return f"c++ {f} -o {out} && {out}"
    if ext == ".rs":
        if (base / "Cargo.toml").exists():
            return "cargo run"
        return f"rustc {f} -o {out} && {out}"
    if ext in (".html", ".htm", ".pdf", ".png", ".jpg", ".svg"):
        return f"xdg-open {f}"
    return None

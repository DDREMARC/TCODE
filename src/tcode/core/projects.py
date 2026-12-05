"""Núcleo de proyectos: recientes, carpetas locales, GitHub y clonado.

Usa `gh` (GitHub CLI) para la cuenta y `git` para cualquier otra URL
(GitLab, Bitbucket, Gitea...). Sin dependencias de la UI.
"""

import asyncio
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

BASE = Path.home() / "Proyectos"          # donde se clonan los proyectos
STATE = Path.home() / ".config" / "tcode" / "state.json"
MAX_RECENT = 12


# ---------- recientes ----------
def _load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def recent() -> list[Path]:
    out = []
    for p in _load().get("recent", []):
        path = Path(p)
        if path.is_dir():
            out.append(path)
    return out


def add_recent(path: Path) -> None:
    data = _load()
    items = [str(path)] + [p for p in data.get("recent", []) if p != str(path)]
    data["recent"] = items[:MAX_RECENT]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(data, indent=2))


def local_projects() -> list[Path]:
    """Carpetas dentro de ~/Proyectos."""
    if not BASE.is_dir():
        return []
    return sorted((p for p in BASE.iterdir() if p.is_dir() and not p.name.startswith(".")),
                  key=lambda p: p.name.lower())


def is_git(path: Path) -> bool:
    return (path / ".git").exists()


# ---------- procesos ----------
async def _run(*args: str, timeout: float = 30) -> tuple[int, str, str]:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", NO_COLOR="1")
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL, env=env)
    except FileNotFoundError:
        return 127, "", f"no está instalado: {args[0]}"
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, "", "tardó demasiado"
    return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")


# ---------- GitHub ----------
@dataclass
class Repo:
    full_name: str        # dueño/nombre
    description: str
    private: bool
    updated: str          # AAAA-MM-DD

    @property
    def name(self) -> str:
        return self.full_name.split("/", 1)[1]


async def github_user() -> str | None:
    """Usuario conectado en gh, o None."""
    code, out, _ = await _run("gh", "api", "user", "--jq", ".login", timeout=15)
    if code != 0:
        return None
    return out.strip() or None


async def github_repos(limit: int = 200) -> list[Repo]:
    code, out, err = await _run(
        "gh", "repo", "list", "--limit", str(limit),
        "--json", "nameWithOwner,description,isPrivate,updatedAt", timeout=40)
    if code != 0:
        raise RuntimeError(err.strip() or "no se pudo listar los repos")
    repos = [Repo(r["nameWithOwner"], r.get("description") or "", r["isPrivate"],
                  (r.get("updatedAt") or "")[:10]) for r in json.loads(out)]
    return sorted(repos, key=lambda r: r.updated, reverse=True)


LOGIN_CMD = ("gh auth login --hostname github.com --git-protocol https --web"
             " && gh auth setup-git && echo && echo '✔ Sesión iniciada. Vuelve con F2.'")
LOGOUT_CMD = "gh auth logout --hostname github.com"


# ---------- clonar ----------
def name_from_url(url: str) -> str:
    """https://gitlab.com/a/b.git -> b ; git@github.com:a/b.git -> b ; a/b -> b"""
    tail = re.split(r"[/:]", url.rstrip("/"))[-1]
    return re.sub(r"\.git$", "", tail) or "proyecto"


def is_short_github(src: str) -> bool:
    return bool(re.fullmatch(r"[\w.-]+/[\w.-]+", src))


async def clone(src: str, dest: Path | None = None) -> Path:
    """Clona `src` (dueño/repo de GitHub o cualquier URL git) en ~/Proyectos."""
    src = src.strip()
    if not src:
        raise RuntimeError("falta la URL")
    dest = dest or BASE / name_from_url(src)
    if dest.exists():
        if is_git(dest):
            return dest  # ya estaba descargado
        raise RuntimeError(f"ya existe {dest} y no es un repo git")
    BASE.mkdir(parents=True, exist_ok=True)
    if is_short_github(src):
        args = ("gh", "repo", "clone", src, str(dest))
    else:
        args = ("git", "clone", "--", src, str(dest))
    code, _, err = await _run(*args, timeout=600)
    if code != 0:
        msg = err.strip().splitlines()[-1] if err.strip() else "falló el clonado"
        if "Authentication" in err or "could not read Username" in err or "terminal prompts disabled" in err:
            msg += " · ¿repo privado? Inicia sesión primero"
        raise RuntimeError(msg)
    return dest

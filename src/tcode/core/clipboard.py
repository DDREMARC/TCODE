import shutil
import subprocess

_COPY = (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"])
_PASTE = (["wl-paste", "-n"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "-ob"])


def _pick(cmds):
    return next((c for c in cmds if shutil.which(c[0])), None)


def copy(text: str) -> bool:
    cmd = _pick(_COPY)
    if not cmd:
        return False
    try:
        r = subprocess.run(cmd, input=text.encode(), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=2)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def paste() -> str | None:
    cmd = _pick(_PASTE)
    if not cmd:
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode(errors="replace") if r.returncode == 0 else None

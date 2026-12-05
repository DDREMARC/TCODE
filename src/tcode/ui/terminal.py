"""Widget de terminal: dibuja la pantalla del PtySession y envía las teclas."""

import asyncio

from rich.style import Style
from rich.text import Text
from textual import events
from textual.message import Message
from textual.widget import Widget

from tcode.core import clipboard
from tcode.core.pty_session import PtySession

_NAMES = {"black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"}
_FIX = {"brown": "yellow", "bfightmagenta": "brightmagenta"}  # typos/nombres de pyte

# Modos de ratón (privados, desplazados 5 bits en pyte)
_MOUSE_ANY = {m << 5 for m in (9, 1000, 1002, 1003)}
_MOUSE_SGR = 1006 << 5


def _color(c: str) -> str | None:
    c = _FIX.get(c, c)
    if c == "default":
        return None
    if c in _NAMES:
        return c
    if c.startswith("bright"):
        base = _FIX.get(c[6:], c[6:])
        if base in _NAMES:
            return "bright_" + base
    if len(c) == 6:
        try:
            int(c, 16)
            return "#" + c
        except ValueError:
            return None
    return None


# Teclas especiales -> secuencias xterm
_KEYS = {
    "enter": b"\r", "tab": b"\t", "shift+tab": b"\x1b[Z", "escape": b"\x1b",
    "backspace": b"\x7f", "ctrl+backspace": b"\x08", "delete": b"\x1b[3~",
    "insert": b"\x1b[2~", "pageup": b"\x1b[5~", "pagedown": b"\x1b[6~",
    "ctrl+left": b"\x1b[1;5D", "ctrl+right": b"\x1b[1;5C",
    "ctrl+up": b"\x1b[1;5A", "ctrl+down": b"\x1b[1;5B",
    "shift+left": b"\x1b[1;2D", "shift+right": b"\x1b[1;2C",
    "shift+up": b"\x1b[1;2A", "shift+down": b"\x1b[1;2B",
    "ctrl+space": b"\x00", "ctrl+@": b"\x00",
    "f5": b"\x1b[15~", "f6": b"\x1b[17~", "f7": b"\x1b[18~", "f8": b"\x1b[19~",
    "f9": b"\x1b[20~", "f10": b"\x1b[21~", "f11": b"\x1b[23~", "f12": b"\x1b[24~",
}
# Flechas/Home/End: dependen del modo cursor (DECCKM)
_CURSOR = {"up": "A", "down": "B", "right": "C", "left": "D", "home": "H", "end": "F"}


def key_bytes(key: str, character: str | None, app_cursor: bool) -> bytes | None:
    if key in _CURSOR:
        return ("\x1bO" if app_cursor else "\x1b[").encode() + _CURSOR[key].encode()
    if key in _KEYS:
        return _KEYS[key]
    mods, _, base = key.rpartition("+")
    if mods == "ctrl" and len(base) == 1 and base.isalpha():
        return bytes([ord(base.lower()) - 96])
    if mods == "ctrl" and base in ("left_square_bracket", "backslash",
                                   "right_square_bracket", "circumflex_accent", "underscore"):
        return {"left_square_bracket": b"\x1b", "backslash": b"\x1c",
                "right_square_bracket": b"\x1d", "circumflex_accent": b"\x1e",
                "underscore": b"\x1f"}[base]
    if mods == "alt" or mods == "alt+shift":
        if character:
            return b"\x1b" + character.encode()
        if len(base) == 1:
            return b"\x1b" + (base.upper() if "shift" in mods else base).encode()
        inner = key_bytes(base, None, app_cursor)
        return b"\x1b" + inner if inner else None
    if character and (character.isprintable() or character in "\t\r"):
        return character.encode()
    if character and len(character) == 1 and ord(character) < 32:
        return character.encode()  # otros caracteres de control
    return None


_STYLES: dict[tuple, Style] = {}
_NL = Text("\n", no_wrap=True, overflow="crop", end="")


def _style(k: tuple) -> Style:
    st = _STYLES.get(k)
    if st is None:
        fg, bg, bold, it, und, strike, rev = k
        st = _STYLES[k] = Style(color=_color(fg), bgcolor=_color(bg), bold=bold, italic=it,
                                underline=und, strike=strike, reverse=rev)
    return st


class Terminal(Widget, can_focus=True):
    """Shell interactivo dentro de la app."""

    DEFAULT_CSS = """
    Terminal { background: $background; }
    """

    class Exited(Message):
        pass

    def __init__(self, cwd: str, **kw):
        super().__init__(**kw)
        self.cwd = cwd
        self.session: PtySession | None = None
        self.hist_offset = 0  # líneas de historial hacia arriba (0 = abajo del todo)
        self._rows: list[Text] = []
        self._cols = 0
        self._cur = (-1, -1)

    # ---------- ciclo de vida ----------
    def on_mount(self) -> None:
        self.start()

    def start(self) -> None:
        self.stop()
        w, h = max(self.size.width, 20), max(self.size.height, 5)
        self.session = PtySession(self.cwd, w, h)
        self.hist_offset = 0
        self._rows = []
        asyncio.get_running_loop().add_reader(self.session.fd, self._on_output)
        self.refresh()

    def stop(self) -> None:
        if self.session:
            try:
                asyncio.get_running_loop().remove_reader(self.session.fd)
            except (ValueError, OSError):
                pass
            self.session.close()
            self.session = None

    def on_unmount(self) -> None:
        self.stop()

    @property
    def alive(self) -> bool:
        return bool(self.session and self.session.alive)

    def _on_output(self) -> None:
        s = self.session
        if s and not s.read():
            asyncio.get_running_loop().remove_reader(s.fd)
            self.post_message(self.Exited())
        self.refresh()

    def on_resize(self, event: events.Resize) -> None:
        if self.session:
            self.session.resize(event.size.width, event.size.height)
            self.hist_offset = min(self.hist_offset, len(self.session.screen.scrollback))

    # ---------- entrada ----------
    def send(self, data: bytes) -> None:
        if self.session:
            if self.hist_offset:
                self.hist_offset = 0
                self.refresh()
            self.session.write(data)

    def on_key(self, event: events.Key) -> None:
        if not self.session:
            return
        if not self.alive:
            if event.key == "enter":
                self.start()
                event.stop()
            return
        if event.key != "ctrl+c" and self.screen.selections:
            self.screen.clear_selection()
        if event.key == "ctrl+c" and self.screen.selections:
            self.app.copy_to_clipboard(self.screen.get_selected_text() or "")
            self.screen.clear_selection()
        elif event.key == "ctrl+v":
            text = clipboard.paste()
            if text:
                self.hist_offset = 0
                self.session.paste(text)
        elif event.key in ("shift+pageup", "shift+pagedown"):
            self._scroll(self.size.height // 2 * (1 if event.key == "shift+pageup" else -1))
        else:
            data = key_bytes(event.key, event.character, self.session.app_cursor)
            if data is None:
                return
            self.send(data)
        event.stop()
        event.prevent_default()

    def on_paste(self, event: events.Paste) -> None:
        if self.alive:
            self.hist_offset = 0
            self.session.paste(event.text)
            event.stop()

    # ---------- ratón ----------
    def _mouse_mode(self) -> bool:
        return bool(self.session and _MOUSE_ANY & self.session.screen.mode)

    def _send_mouse(self, button: int, event: events.MouseEvent, release: bool = False) -> None:
        x, y = event.x + 1, event.y + 1
        if _MOUSE_SGR in self.session.screen.mode:
            self.session.write(f"\x1b[<{button};{x};{y}{'m' if release else 'M'}".encode())
        elif x < 223 and y < 223:
            b = 3 if release else button
            self.session.write(bytes([27, 91, 77, 32 + b, 32 + x, 32 + y]))

    def _wheel(self, up: bool, event: events.MouseEvent) -> None:
        if not self.alive:
            return
        if self._mouse_mode():
            self._send_mouse(64 if up else 65, event)
        elif self.session.screen.alt:
            # En vim/less la rueda manda flechas, como xterm
            seq = key_bytes("up" if up else "down", None, self.session.app_cursor)
            self.session.write(seq * 3)
        else:
            self._scroll(3 if up else -3)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._wheel(True, event)
        event.stop()

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._wheel(False, event)
        event.stop()

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.focus()
        if self.alive and self._mouse_mode():
            self._send_mouse(event.button - 1 if event.button else 0, event)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self.alive and self._mouse_mode():
            self._send_mouse(event.button - 1 if event.button else 0, event, release=True)

    def _scroll(self, n: int) -> None:
        if not self.session:
            return
        hist = len(self.session.screen.scrollback)
        self.hist_offset = max(0, min(hist, self.hist_offset + n))
        self.refresh()

    def get_selection(self, selection) -> tuple[str, str] | None:
        text = str(self._render())
        lines = selection.extract(text).split("\n")
        return "\n".join(l.rstrip() for l in lines), "\n"

    # ---------- dibujo ----------
    def _line(self, row, cols: int, default, cx: int) -> Text:
        is_list = isinstance(row, list)
        out = Text(end="")
        run, key = [], None
        for x in range(cols):
            if is_list:
                ch = row[x] if x < len(row) else default
            else:
                ch = row[x]
            if ch.data == "":
                continue
            k = (ch.fg, ch.bg, ch.bold, ch.italics, ch.underscore, ch.strikethrough,
                 ch.reverse or x == cx)
            if k != key and run:
                out.append("".join(run), _style(key))
                run = []
            key = k
            run.append(ch.data)
        if run:
            out.append("".join(run), _style(key))
        return out

    def render(self) -> Text:
        s = self.session
        if not s:
            return Text("")
        scr = s.screen
        cols, lines = scr.columns, scr.lines
        hist = scr.scrollback
        off = min(self.hist_offset, len(hist))
        show = self.has_focus and not scr.cursor.hidden and self.alive
        cur = (scr.cursor.x, scr.cursor.y + off) if show else (-1, -1)
        default = scr.default_char
        if off or len(self._rows) != lines or self._cols != cols:
            src = [hist[len(hist) - off + i] for i in range(min(off, lines))]
            src += [scr.buffer[y] for y in range(lines - len(src))]
            rows = [self._line(r, cols, default, cur[0] if y == cur[1] else -1)
                    for y, r in enumerate(src)]
            self._rows = [] if off else rows
            self._cols = cols
        else:
            dirty = {y for y in scr.dirty if y < lines}
            if cur != self._cur:
                dirty.update(y for y in (cur[1], self._cur[1]) if 0 <= y < lines)
            for y in dirty:
                self._rows[y] = self._line(scr.buffer[y], cols, default,
                                           cur[0] if y == cur[1] else -1)
            rows = self._rows
        scr.dirty.clear()
        self._cur = cur
        out = _NL.join(rows)
        if not self.alive:
            tag = "proceso terminado · Enter para reiniciar"
        elif off:
            tag = f"↑ historial {off}/{len(hist)} · rueda abajo o escribe para volver"
        else:
            tag = None
        if self.parent is not None and self.parent.border_subtitle != tag:
            self.parent.border_subtitle = tag
        return out

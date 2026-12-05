"""Núcleo de terminal: un shell en un PTY, emulado con pyte.

Sin dependencias de la UI. La UI llama a read()/write()/resize()
y lee `screen` para dibujar.
"""

import codecs
import collections
import fcntl
import os
import pty
import re
import signal
import struct
import termios

import pyte
from pyte import modes as mo

SCROLLBACK = 5000
ALT_MODES = {47, 1047, 1049}
DECCKM = 1 << 5               # flechas en modo aplicación (privado 1)
BRACKETED_PASTE = 2004 << 5   # modos privados van desplazados 5 bits

# Caracteres de ancho 0 que cortan el dibujo en pyte
_ZERO_WIDTH = re.compile("[​‌‍⁠︎️]")
# SGR con dos puntos (ESC[4:3m, ESC[38:2::r:g:bm) -> forma con punto y coma
_SGR = re.compile(r"\x1b\[([0-9;:]*:[0-9;:]*)m")

_STR_START = re.compile(r"\x1b[P_^X]")
_STR_END = re.compile(r"\x1b\\|\x07")


def _fix_sgr(m: re.Match) -> str:
    out = []
    for part in m.group(1).split(";"):
        if ":" not in part:
            out.append(part)
            continue
        sub = part.split(":")
        if sub[0] == "4":  # estilo de subrayado: 4:0 = quitar
            out.append("24" if sub[1:2] == ["0"] else "4")
        elif sub[0] in ("38", "48", "58") and sub[1:2] == ["2"]:
            rgb = [s for s in sub[2:] if s][-3:]
            out.append(";".join([sub[0], "2", *rgb]))
        else:
            out.append(";".join(s for s in sub if s))
    return "\x1b[" + ";".join(out) + "m"


class TermScreen(pyte.Screen):
    """Screen con arreglos: borrado limpio, pantalla alternativa e historial."""

    def __init__(self, columns: int, lines: int):
        super().__init__(columns, lines)
        self.scrollback: collections.deque = collections.deque(maxlen=SCROLLBACK)
        self.alt = False
        self._saved_main = None

    # Al borrar, pyte copia subrayado/tachado del cursor a todas las celdas.
    # Un borrado real solo conserva el color de fondo.
    def _clean(self, fn, *a, **kw):
        attrs = self.cursor.attrs
        self.cursor.attrs = self.default_char._replace(bg=attrs.bg)
        try:
            fn(*a, **kw)
        finally:
            self.cursor.attrs = attrs

    def erase_in_line(self, *a, **kw):
        self._clean(super().erase_in_line, *a, **kw)

    def erase_in_display(self, how=0, *a, **kw):
        if how == 3:
            self.scrollback.clear()
        self._clean(super().erase_in_display, how, *a, **kw)

    def erase_characters(self, *a, **kw):
        self._clean(super().erase_characters, *a, **kw)

    def insert_characters(self, *a, **kw):
        self._clean(super().insert_characters, *a, **kw)

    def delete_characters(self, *a, **kw):
        self._clean(super().delete_characters, *a, **kw)

    def insert_lines(self, *a, **kw):
        self._clean(super().insert_lines, *a, **kw)

    def delete_lines(self, *a, **kw):
        self._clean(super().delete_lines, *a, **kw)

    # Historial: guarda la línea que sale por arriba
    def index(self):
        top, bottom = self.margins or (0, self.lines - 1)
        if not self.alt and top == 0 and self.cursor.y == bottom:
            row = self.buffer[0]
            self.scrollback.append([row[x] for x in range(self.columns)])
        super().index()

    # Pantalla alternativa (vim, less, apps a pantalla completa)
    def set_mode(self, *modes, **kw):
        if kw.get("private") and ALT_MODES & set(modes) and not self.alt:
            self._saved_main = (
                {y: dict(self.buffer[y]) for y in range(self.lines)},
                self.cursor.x, self.cursor.y, self.cursor.attrs,
            )
            self.alt = True
            self._clean(super().erase_in_display, 2)
        super().set_mode(*modes, **kw)

    def reset_mode(self, *modes, **kw):
        super().reset_mode(*modes, **kw)
        if kw.get("private") and ALT_MODES & set(modes) and self.alt:
            self.alt = False
            if self._saved_main:
                rows, x, y, attrs = self._saved_main
                self._clean(super().erase_in_display, 2)
                for ry, row in rows.items():
                    if ry < self.lines:
                        line = self.buffer[ry]
                        for cx, ch in row.items():
                            if cx < self.columns:
                                line[cx] = ch
                self.cursor.x = min(x, self.columns - 1)
                self.cursor.y = min(y, self.lines - 1)
                self.cursor.attrs = attrs
                self._saved_main = None
            self.dirty.update(range(self.lines))

    def select_graphic_rendition(self, *attrs, **kw):
        try:
            super().select_graphic_rendition(*attrs, **kw)
        except (TypeError, ValueError, IndexError, KeyError):
            pass  # SGR raro: se ignora sin romper el resto


class PtySession:
    def __init__(self, cwd: str, cols: int = 80, rows: int = 24, shell: str | None = None):
        self.screen = TermScreen(cols, rows)
        # use_utf8=False: así pyte respeta ESC(0 (líneas DEC). Decodificamos nosotros.
        self.stream = pyte.Stream(self.screen)
        self.stream.use_utf8 = False
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.shell = shell or os.environ.get("SHELL", "/bin/bash")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:  # proceso hijo
            try:
                os.chdir(cwd)
                env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor",
                           COLUMNS=str(cols), LINES=str(rows))
                os.execvpe(self.shell, [self.shell], env)
            finally:
                os._exit(127)
        self._set_winsize(rows, cols)
        self.alive = True
        self._in_str = False
        self._pend = ""
        self.screen.write_process_input = lambda s: self.write(s.encode())

    # ---- modos que la UI necesita saber ----
    @property
    def app_cursor(self) -> bool:
        return DECCKM in self.screen.mode

    @property
    def busy(self) -> bool:
        try:
            return os.tcgetpgrp(self.fd) != self.pid
        except OSError:
            return False

    @property
    def bracketed_paste(self) -> bool:
        return BRACKETED_PASTE in self.screen.mode

    def _set_winsize(self, rows: int, cols: int) -> None:
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def read(self) -> bool:
        """Lee lo disponible del shell. False si el shell terminó."""
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            data = b""
        if not data:
            self.alive = False
            return False
        text = self._strip_strings(self._decoder.decode(data))
        text = _ZERO_WIDTH.sub("", text)
        if ":" in text:
            text = _SGR.sub(_fix_sgr, text)
        try:
            self.stream.feed(text)
        except Exception:
            # Secuencia que pyte no entiende: pyte ya reinicia su parser.
            # Solo evitamos que tumbe la terminal.
            pass
        return True

    def _strip_strings(self, text: str) -> str:
        text = self._pend + text
        self._pend = ""
        out = []
        i = 0
        while i < len(text):
            if self._in_str:
                m = _STR_END.search(text, i)
                if not m:
                    if text.endswith("\x1b"):
                        self._pend = "\x1b"
                    return "".join(out)
                i = m.end()
                self._in_str = False
            else:
                m = _STR_START.search(text, i)
                if not m:
                    rest = text[i:]
                    if rest.endswith("\x1b"):
                        self._pend = "\x1b"
                        rest = rest[:-1]
                    out.append(rest)
                    break
                out.append(text[i:m.start()])
                i = m.end()
                self._in_str = True
        return "".join(out)

    def write(self, data: bytes) -> None:
        if self.alive:
            try:
                os.write(self.fd, data)
            except OSError:
                self.alive = False

    def paste(self, text: str) -> None:
        data = text.encode()
        if self.bracketed_paste:
            data = b"\x1b[200~" + data + b"\x1b[201~"
        self.write(data)

    def resize(self, cols: int, rows: int) -> None:
        cols, rows = max(cols, 2), max(rows, 2)
        if (cols, rows) == (self.screen.columns, self.screen.lines):
            return
        self.screen.resize(rows, cols)
        if self.alive:
            self._set_winsize(rows, cols)
            try:
                os.kill(self.pid, signal.SIGWINCH)
            except ProcessLookupError:
                pass

    def close(self) -> None:
        if self.alive:
            try:
                os.kill(self.pid, signal.SIGHUP)
            except ProcessLookupError:
                pass
        try:
            os.close(self.fd)
        except OSError:
            pass
        try:
            os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            pass
        self.alive = False

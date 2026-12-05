"""TCode: editor tipo VS Code en la terminal."""

import hashlib
import shlex
import time
from dataclasses import replace
from pathlib import Path

from rich.style import Style
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.theme import Theme
from textual.widgets import (ContentSwitcher, DirectoryTree, Static, Tab, TabbedContent, TabPane,
                             Tabs, TextArea)
from textual.widgets.text_area import TextAreaTheme

from tcode.core import files
from tcode.core import projects as core_projects
from tcode.core import clipboard, runner
from tcode.ui.projects import ProjectsPanel
from tcode.ui.splitter import Splitter
from tcode.ui.terminal import Terminal

ACCENT = "#e8833a"

APP_THEME = Theme(
    name="tcode",
    primary=ACCENT,
    secondary="#7aa2c8",
    accent=ACCENT,
    background="#0a0a0a",
    surface="#0f0f0f",
    panel="#151515",
    foreground="#e4e4e4",
    success="#7ec27e",
    warning="#e0c060",
    error="#e06060",
    dark=True,
)

# Tema del editor: base vscode_dark con fondo negro
_base = TextAreaTheme.get_builtin_theme("vscode_dark")
EDITOR_THEME = replace(
    _base,
    name="tcode",
    base_style=Style(color="#e4e4e4", bgcolor="#0a0a0a"),
    gutter_style=Style(color="#555555", bgcolor="#0a0a0a"),
    cursor_line_style=Style(bgcolor="#151515"),
    cursor_line_gutter_style=Style(color=ACCENT, bgcolor="#151515"),
    selection_style=Style(bgcolor="#3a2a1c"),
)

HIDDEN = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".idea", "target"}

HELP = f"""\
[b {ACCENT}]TCode[/] · editor en terminal

[b]Proyectos[/]
  [b]F6[/]  gestor de proyectos: recientes, clonar, cuenta de GitHub
  Elige un proyecto y el explorador muestra solo sus archivos.

[b]Global[/]
  [b]F2[/]  archivos       [b]F3[/]  editor     [b]F4[/]  terminal
  [b]F5[/]  maximizar/restaurar terminal
  [b]F7[/]  ejecutar el archivo abierto en la terminal
  [b]F8[/]  terminal abajo / a la derecha
  La barra de arriba tiene botones para lo mismo: haz clic.
  [b]Ctrl+B[/]  mostrar/ocultar explorador
  [b]Ctrl+J[/]  mostrar/ocultar terminal
  [b]Ctrl+Q[/]  salir
  Arrastra las líneas entre paneles con el ratón para cambiar su tamaño.

[b]Editor[/]
  [b]Ctrl+S[/]  guardar      [b]Ctrl+W[/]  cerrar pestaña
  [b]Ctrl+Z / Ctrl+Y[/]  deshacer / rehacer
  Selección con Shift+flechas o con el ratón.

[b]Terminal[/]
  Las teclas Ctrl van al shell (Ctrl+C, Ctrl+D...). Usa F2/F3/F4 para salir.
  Rueda del ratón o Shift+PgUp para ver el historial.
  Copiar: selecciona con el ratón y se copia solo (o Ctrl+C con selección).
  Pegar: Ctrl+V o Ctrl+Shift+V.
"""


class Explorer(DirectoryTree):
    def filter_paths(self, paths):
        return [p for p in paths if p.name not in HIDDEN]


class Editor(TextArea):
    """TextArea que recuerda su archivo y si tiene cambios."""

    def __init__(self, path: Path, text: str):
        super().__init__(
            text,
            language=files.language_for(path),
            soft_wrap=False,
            tab_behavior="indent",
            show_line_numbers=True,
            id="ed-" + _pid(path),
        )
        self.path = path
        self.saved_text = text

    def on_mount(self) -> None:
        self.register_theme(EDITOR_THEME)
        self.theme = "tcode"
        self.indent_width = 4

    def action_paste(self) -> None:
        text = clipboard.paste()
        if text is not None:
            self.app._clipboard = text
        super().action_paste()

    @property
    def dirty(self) -> bool:
        return self.text != self.saved_text


def _pid(path: Path) -> str:
    return hashlib.md5(str(path).encode()).hexdigest()[:10]


class TCode(App):
    CSS_PATH = "app.tcss"
    TITLE = "TCode"

    BINDINGS = [
        Binding("ctrl+q", "quit_app", "Salir", priority=True),
        Binding("f1", "help", "Ayuda", priority=True),
        Binding("f2", "focus_explorer", "Explorador", priority=True),
        Binding("f3", "focus_editor", "Editor", priority=True),
        Binding("f4", "focus_terminal", "Terminal", priority=True),
        Binding("f5", "maximize_terminal", "Maximizar", priority=True),
        Binding("f6", "show_projects", "Proyectos", priority=True),
        Binding("f7", "run_file", "Ejecutar", priority=True),
        Binding("f8", "swap_layout", "Mover terminal", priority=True),
        Binding("ctrl+s", "save", "Guardar"),
        Binding("ctrl+w", "close_tab", "Cerrar", priority=True),
        Binding("ctrl+b", "toggle_explorer", "Explorador"),
        Binding("ctrl+j", "toggle_terminal", "Terminal"),
    ]

    def __init__(self, root: Path | None = None, open_path: Path | None = None):
        super().__init__()
        self.root: Path | None = root.resolve() if root else None
        self.open_path = open_path
        self._login_poll = None
        self._confirm: tuple[str, float] | None = None  # acción esperando 2.º intento

    def copy_to_clipboard(self, text: str) -> None:
        super().copy_to_clipboard(text)
        if text and clipboard.copy(text):
            self.notify("Copiado", timeout=1.5)

    def on_text_selected(self) -> None:
        text = self.screen.get_selected_text()
        if text and text.strip():
            self.copy_to_clipboard(text)

    # ---------- composición ----------
    def compose(self) -> ComposeResult:
        yield Static(id="header")
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Tabs(Tab("Proyectos", id="side-projects"), Tab("Archivos", id="side-files"),
                           id="sidetabs")
                with ContentSwitcher(initial="projects", id="sideswitch"):
                    yield ProjectsPanel(id="projects")
                    with Vertical(id="files"):
                        yield Static("[dim]Elige un proyecto en la pestaña Proyectos.[/]",
                                     id="no-project")
            yield Splitter("#sidebar", "x", minimum=12, before=True, id="split-x")
            with Vertical(id="main"):
                with TabbedContent(id="tabs"):
                    with TabPane("Inicio", id="welcome"):
                        yield Static(HELP, id="help")
                yield Splitter("#termbox", "y", minimum=3, id="split-y")
                with Vertical(id="termbox"):
                    yield Terminal(str(self.root or Path.home()), id="terminal")
        yield Static(id="status")

    def on_mount(self) -> None:
        self.register_theme(APP_THEME)
        self.theme = "tcode"
        self.query_one("#termbox").border_title = "Terminal"
        self.query_one("#main").border_title = "Editor"
        self._refresh_header()
        self._refresh_status()
        if self.root:
            self.open_project(self.root, cd=False)
            if self.open_path:
                self.open_file(self.open_path)
        else:
            self.action_show_projects()

    # ---------- proyectos ----------
    def _side(self, which: str) -> None:
        self.query_one("#sideswitch", ContentSwitcher).current = which
        self.query_one("#sidetabs", Tabs).active = "side-" + which
        sb = self.query_one("#sidebar")
        sb.border_title = self.root.name if (which == "files" and self.root) else None

    @on(Tabs.TabActivated, "#sidetabs")
    def _side_tab(self, event: Tabs.TabActivated) -> None:
        # Ignora eventos atrasados: si no es la pestaña activa ahora, no hace nada.
        # Sin esto, Proyectos y Archivos se cambian una a otra sin fin.
        if event.tab.id != self.query_one("#sidetabs", Tabs).active:
            return
        which = event.tab.id.removeprefix("side-")
        if self.query_one("#sideswitch", ContentSwitcher).current != which:
            self._side(which)

    def action_show_projects(self) -> None:
        sb = self.query_one("#sidebar")
        sb.display = True
        self.query_one("#split-x").display = True
        self._side("projects")
        self.query_one("#proj-list").focus()

    @on(ProjectsPanel.OpenProject)
    def _open_project_msg(self, event: ProjectsPanel.OpenProject) -> None:
        self.open_project(event.path)

    def open_project(self, path: Path, cd: bool = True) -> None:
        path = path.resolve()
        self.root = path
        core_projects.add_recent(path)
        ex = self.query("#explorer")
        if ex:
            ex.first().path = path  # reusar: DirectoryTree recarga solo
        else:
            box = self.query_one("#files")
            box.query("#no-project").remove()
            box.mount(Explorer(path, id="explorer"))
        self._side("files")
        self.call_after_refresh(lambda: self.query_one("#explorer").focus())
        # La terminal entra a la carpeta del proyecto
        t = self.query_one(Terminal)
        t.cwd = str(path)
        if cd and t.alive and not t.session.busy:
            t.send(f"cd -- {shlex.quote(str(path))}\r".encode())
        self.query_one(ProjectsPanel).reload()
        self._refresh_header()
        self._refresh_status()

    # ---------- cuenta de GitHub ----------
    @on(ProjectsPanel.Login)
    def _gh_login(self) -> None:
        self._run_in_terminal(core_projects.LOGIN_CMD)
        self.notify("Sigue los pasos en la terminal: copia el código y ábrelo en "
                    "github.com/login/device", timeout=10)
        self._watch_account()

    @on(ProjectsPanel.Logout)
    def _gh_logout(self) -> None:
        self._run_in_terminal(core_projects.LOGOUT_CMD)
        self._watch_account()

    def _run_in_terminal(self, cmd: str) -> None:
        self.action_focus_terminal()
        t = self.query_one(Terminal)
        if not t.alive:
            t.start()
        t.send(b"\x15" + cmd.encode() + b"\r")  # Ctrl+U limpia la línea antes

    def _watch_account(self) -> None:
        # Revisa la cuenta cada 3 s durante 5 min, hasta que cambie
        panel = self.query_one(ProjectsPanel)
        before = panel.user
        if self._login_poll:
            self._login_poll.stop()
        ticks = {"n": 0}

        async def tick() -> None:
            ticks["n"] += 1
            user = await core_projects.github_user()
            if user != before or ticks["n"] > 100:
                if self._login_poll:
                    self._login_poll.stop()
                    self._login_poll = None
                panel.check_account()
                if user and user != before:
                    self.notify(f"Conectado a GitHub como {user}")
                elif not user and before:
                    self.notify("Sesión de GitHub cerrada")

        self._login_poll = self.set_interval(3, tick)

    # ---------- utilidades ----------
    def _editors(self) -> list[Editor]:
        return list(self.query(Editor))

    def _current(self) -> Editor | None:
        pane = self.query_one("#tabs", TabbedContent).active_pane
        if pane is None:
            return None
        eds = pane.query(Editor)
        return eds.first() if eds else None

    def _label(self, ed: Editor) -> str:
        return ("● " if ed.dirty else "") + ed.path.name

    def _refresh_header(self) -> None:
        n = sum(e.dirty for e in self._editors())
        state = f"[{ACCENT}]{n} sin guardar[/]" if n else "[dim]listo[/]"
        root = self.root.name if self.root else "sin proyecto"
        side = self.query_one("#main").has_class("-side")
        btn = [("run_file", "▶ Ejecutar", "F7"), ("toggle_explorer", "Archivos", "^B"),
               ("focus_editor", "Editor", "F3"), ("toggle_terminal", "Terminal", "^J"),
               ("maximize_terminal", "Maximizar", "F5"),
               ("swap_layout", "Terminal abajo" if side else "Terminal derecha", "F8")]
        bar = "  ".join(f"[@click=app.{a}] {t} [/][dim]{k}[/]" for a, t, k in btn)
        self.query_one("#header", Static).update(
            f" [b {ACCENT}]TCODE[/] [dim]·[/] [b]{root}[/] [dim]·[/] {state}   {bar}"
        )

    def _refresh_status(self) -> None:
        ed = self._current()
        if ed is None:
            text = " [dim]Sin archivo abierto · F1 ayuda[/]"
        else:
            row, col = ed.cursor_location
            lang = ed.language or "texto"
            rel = (ed.path.relative_to(self.root)
                   if self.root and ed.path.is_relative_to(self.root) else ed.path)
            mod = f" [{ACCENT}]● modificado[/]" if ed.dirty else ""
            text = (f" [b]{rel}[/]{mod}   [dim]Ln[/] {row + 1}, [dim]Col[/] {col + 1}"
                    f"   [dim]{lang} · UTF-8 · 4 espacios[/]")
        keys = "[dim]F6 proyectos · F7 ejecutar · F8 mover terminal · ^S guardar · ^W cerrar · ^B/^J paneles · F1 ayuda · ^Q salir[/] "
        self.query_one("#status", Static).update(f"{text}\n{keys}")

    # ---------- abrir archivos ----------
    @on(DirectoryTree.FileSelected)
    def _open_selected(self, event: DirectoryTree.FileSelected) -> None:
        self.open_file(Path(event.path))

    def open_file(self, path: Path) -> None:
        path = path.resolve()
        tabs = self.query_one("#tabs", TabbedContent)
        pane_id = "p-" + _pid(path)
        if tabs.query(f"#{pane_id}"):
            tabs.active = pane_id
            self.query_one(f"#ed-{_pid(path)}", Editor).focus()
            return
        try:
            text = files.read_text(path)
        except files.FileError as e:
            self.notify(f"{path.name}: {e}", severity="error")
            return
        ed = Editor(path, text)
        tabs.add_pane(TabPane(path.name, ed, id=pane_id))
        tabs.active = pane_id
        self.call_after_refresh(ed.focus)
        self._refresh_header()

    # ---------- eventos del editor ----------
    @on(TextArea.Changed)
    def _changed(self, event: TextArea.Changed) -> None:
        ed = event.text_area
        if isinstance(ed, Editor):
            self.query_one("#tabs", TabbedContent).get_tab("p-" + _pid(ed.path)).label = self._label(ed)
            self._refresh_header()
            self._refresh_status()

    @on(TextArea.SelectionChanged)
    def _moved(self) -> None:
        self._refresh_status()

    @on(TabbedContent.TabActivated)
    def _tab_changed(self) -> None:
        self._refresh_status()
        ed = self._current()
        if ed and not isinstance(self.focused, Terminal):
            self.call_after_refresh(ed.focus)

    @on(DirectoryTree.NodeCollapsed)
    def _keep_root(self, event: DirectoryTree.NodeCollapsed) -> None:
        # La raíz siempre abierta
        if event.node is event.node.tree.root:
            event.node.expand()

    @on(Terminal.Exited)
    def _term_exit(self) -> None:
        self.notify("El shell terminó. Enter en la terminal para reiniciarlo.", severity="warning")

    # ---------- acciones ----------
    def _ask_twice(self, key: str, msg: str) -> bool:
        """True si la acción se repite antes de 3 s."""
        now = time.monotonic()
        if self._confirm and self._confirm[0] == key and now - self._confirm[1] < 3:
            self._confirm = None
            return True
        self._confirm = (key, now)
        self.notify(msg, severity="warning", timeout=3)
        return False

    def action_save(self) -> None:
        ed = self._current()
        if ed is None:
            return
        try:
            files.write_text(ed.path, ed.text)
        except files.FileError as e:
            self.notify(f"No se guardó: {e}", severity="error")
            return
        ed.saved_text = ed.text
        self.query_one("#tabs", TabbedContent).get_tab("p-" + _pid(ed.path)).label = self._label(ed)
        self.notify(f"Guardado {ed.path.name}")
        self._refresh_header()
        self._refresh_status()

    def action_close_tab(self) -> None:
        if isinstance(self.focused, Terminal):
            self.focused.send(b"\x17")  # Ctrl+W en el shell: borrar palabra
            return
        tabs = self.query_one("#tabs", TabbedContent)
        pane = tabs.active_pane
        if pane is None:
            return
        ed = self._current()
        if ed and ed.dirty and not self._ask_twice(
                "close", f"{ed.path.name} tiene cambios. Ctrl+W otra vez para cerrar sin guardar."):
            return
        tabs.remove_pane(pane.id)
        self.call_after_refresh(self.action_focus_editor)
        self.call_after_refresh(self._refresh_status)
        self.call_after_refresh(self._refresh_header)

    def action_quit_app(self) -> None:
        n = sum(e.dirty for e in self._editors())
        if n and not self._ask_twice("quit", f"{n} archivo(s) sin guardar. Ctrl+Q otra vez para salir."):
            return
        self.exit()

    def action_help(self) -> None:
        tabs = self.query_one("#tabs", TabbedContent)
        if not tabs.query("#welcome"):
            tabs.add_pane(TabPane("Inicio", Static(HELP, id="help"), id="welcome"))
        tabs.active = "welcome"

    def action_toggle_explorer(self) -> None:
        sb = self.query_one("#sidebar")
        sb.display = not sb.display
        self.query_one("#split-x").display = sb.display
        if sb.display:
            self._focus_side()
        elif self.focused is None:
            self._focus_fallback()

    def action_toggle_terminal(self) -> None:
        box = self.query_one("#termbox")
        if self.query_one("#tabs").has_class("-hidden"):
            self.action_maximize_terminal()  # salir de maximizado antes de ocultar
        box.display = not box.display
        self.query_one("#split-y").display = box.display
        t = box.query_one(Terminal)
        if box.display:
            if not t.alive:
                t.start()  # reinicia en el mismo widget: sin ids duplicados
            self.call_after_refresh(t.focus)
        else:
            self._focus_fallback()

    def action_maximize_terminal(self) -> None:
        tabs, box = self.query_one("#tabs"), self.query_one("#termbox")
        if not box.display:
            self.action_toggle_terminal()
            return
        maxed = tabs.toggle_class("-hidden").has_class("-hidden")
        box.set_class(maxed, "-max")
        # El divisor fija el tamaño en línea: hay que guardarlo y restaurarlo
        if maxed:
            self._term_size = (box.styles.width, box.styles.height)
            box.styles.width = box.styles.height = "1fr"
        else:
            box.styles.width, box.styles.height = getattr(self, "_term_size", (None, None))
        self.query_one("#split-y").display = not maxed
        if maxed:
            box.query_one(Terminal).focus()
        else:
            self._focus_fallback()

    def action_run_file(self) -> None:
        ed = self._current()
        if ed is None:
            self.notify("Abre un archivo para ejecutarlo.", severity="warning")
            return
        cmd = runner.command(ed.path, self.root)
        if cmd is None:
            self.notify(f"No sé cómo ejecutar {ed.path.suffix or ed.path.name}.", severity="warning")
            return
        if ed.dirty:
            self.action_save()
        t = self.query_one(Terminal)
        if t.alive and t.session.busy:
            self.notify("La terminal está ocupada con otro programa.", severity="warning")
            return
        self._run_in_terminal(cmd)
        self.call_after_refresh(ed.focus)

    def action_swap_layout(self) -> None:
        main, box = self.query_one("#main"), self.query_one("#termbox")
        if self.query_one("#tabs").has_class("-hidden"):
            self.action_maximize_terminal()
        side = main.toggle_class("-side").has_class("-side")
        box.styles.width = box.styles.height = None
        self.query_one("#split-y", Splitter).axis = "x" if side else "y"
        self._refresh_header()

    def _focus_fallback(self) -> None:
        ed = self._current()
        if ed:
            ed.focus()
        elif self.query_one("#sidebar").display:
            self._focus_side()

    def _focus_side(self) -> None:
        ex = self.query("#explorer")
        if ex and self.query_one("#sideswitch", ContentSwitcher).current == "files":
            ex.first().focus()
        else:
            self.query_one("#proj-list").focus()

    def action_focus_explorer(self) -> None:
        sb = self.query_one("#sidebar")
        sb.display = True
        self.query_one("#split-x").display = True
        if self.query("#explorer"):
            self._side("files")
        self._focus_side()

    def action_focus_editor(self) -> None:
        if self.query_one("#tabs").has_class("-hidden"):
            self.action_maximize_terminal()
        ed = self._current()
        if ed:
            ed.focus()

    def action_focus_terminal(self) -> None:
        box = self.query_one("#termbox")
        if not box.display:
            self.action_toggle_terminal()
        else:
            box.query_one(Terminal).focus()

"""UI del gestor de proyectos: lista, cuenta de GitHub y ventanas para clonar."""

from pathlib import Path

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from tcode.core import projects as core

HOME = str(Path.home())


def short(p: Path) -> str:
    return str(p).replace(HOME, "~", 1)


# ======================= panel lateral =======================
class ProjectsPanel(Vertical):
    """Lista de proyectos + cuenta. Emite OpenProject al elegir uno."""

    class OpenProject(Message):
        def __init__(self, path: Path):
            super().__init__()
            self.path = path

    class Login(Message):
        pass

    class Logout(Message):
        pass

    def compose(self) -> ComposeResult:
        with Vertical(id="account"):
            yield Static("[dim]GitHub: comprobando…[/]", id="gh-state")
            with Horizontal(id="gh-buttons"):
                yield Button("Entrar", id="gh-login", variant="primary")
                yield Button("Mis repos", id="gh-repos")
        with Horizontal(id="proj-actions"):
            yield Button("Clonar", id="clone-url")
            yield Button("Abrir", id="open-dir")
        yield OptionList(id="proj-list")

    def on_mount(self) -> None:
        self.user: str | None = None
        self.reload()
        self.check_account()

    # ---------- lista ----------
    def reload(self) -> None:
        ol = self.query_one("#proj-list", OptionList)
        ol.clear_options()
        seen: set[Path] = set()
        rec = core.recent()
        if rec:
            ol.add_option(Option("[b dim]RECIENTES[/]", disabled=True))
            for p in rec:
                seen.add(p)
                ol.add_option(self._opt(p))
        loc = [p for p in core.local_projects() if p not in seen]
        if loc:
            ol.add_option(Option("[b dim]LOCALES[/]", disabled=True))
            for p in loc:
                ol.add_option(self._opt(p))
        if not rec and not loc:
            ol.add_option(Option("[dim]Sin proyectos. Clona uno o abre una carpeta.[/]",
                                 disabled=True))

    def _opt(self, p: Path) -> Option:
        icon = "[#e8833a]⎇[/]" if core.is_git(p) else "[dim]▢[/]"
        # La ruta solo si no está en ~/Proyectos
        where = "" if p.parent == core.BASE else f"\n  [dim]{short(p.parent)[-26:]}[/]"
        return Option(f"{icon} [b]{p.name}[/]{where}", id=str(p))

    @on(OptionList.OptionSelected, "#proj-list")
    def _selected(self, event: OptionList.OptionSelected) -> None:
        if event.option.id:
            self.post_message(self.OpenProject(Path(event.option.id)))

    # ---------- cuenta ----------
    @work(exclusive=True, group="account")
    async def check_account(self) -> None:
        self.user = await core.github_user()
        st = self.query_one("#gh-state", Static)
        login = self.query_one("#gh-login", Button)
        if self.user:
            st.update(f"[#7ec27e]●[/] GitHub: [b]{self.user}[/]")
            login.label = "Salir"
            login.variant = "default"
        else:
            st.update("[dim]○ GitHub: sin sesión[/]")
            login.label = "Entrar"
            login.variant = "primary"
        self.query_one("#gh-repos", Button).disabled = not self.user

    @on(Button.Pressed, "#gh-login")
    def _login(self) -> None:
        self.post_message(self.Logout() if self.user else self.Login())

    @on(Button.Pressed, "#gh-repos")
    def _repos(self) -> None:
        self.app.push_screen(RepoPicker(), self._cloned)

    @on(Button.Pressed, "#clone-url")
    def _clone_url(self) -> None:
        self.app.push_screen(
            AskText("Clonar repositorio",
                    "URL de GitHub, GitLab, Bitbucket… o dueño/repo de GitHub",
                    "https://gitlab.com/usuario/proyecto.git"),
            self._clone_text)

    @on(Button.Pressed, "#open-dir")
    def _open_dir(self) -> None:
        self.app.push_screen(
            AskText("Abrir carpeta", "Ruta de la carpeta", "~/Proyectos/mi-proyecto",
                    value=short(core.BASE) + "/"),
            self._open_text)

    def _open_text(self, text: str | None) -> None:
        if not text:
            return
        p = Path(text).expanduser().resolve()
        if not p.is_dir():
            self.app.notify(f"No existe la carpeta {text}", severity="error")
            return
        self.post_message(self.OpenProject(p))

    def _clone_text(self, text: str | None) -> None:
        if text:
            self.do_clone(text)

    def _cloned(self, full_name: str | None) -> None:
        if full_name:
            self.do_clone(full_name)

    @work(group="clone")
    async def do_clone(self, src: str) -> None:
        name = core.name_from_url(src)
        self.app.notify(f"Descargando {name}…", timeout=4)
        try:
            dest = await core.clone(src)
        except RuntimeError as e:
            self.app.notify(f"No se pudo clonar {name}: {e}", severity="error", timeout=8)
            return
        self.app.notify(f"Listo: {short(dest)}")
        self.reload()
        self.post_message(self.OpenProject(dest))


# ======================= ventanas =======================
class AskText(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, title: str, label: str, placeholder: str, value: str = ""):
        super().__init__()
        self.t, self.label, self.ph, self.value = title, label, placeholder, value

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog") as d:
            d.border_title = self.t
            yield Static(self.label, classes="dialog-label")
            yield Input(value=self.value, placeholder=self.ph, id="ask-input")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Cancelar", id="cancel")
                yield Button("Aceptar", id="ok", variant="primary")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#ok")
    def _ok(self) -> None:
        self.dismiss(self.query_one(Input).value.strip() or None)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class RepoPicker(ModalScreen[str | None]):
    """Lista los repos de la cuenta de GitHub con filtro."""

    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog wide") as d:
            d.border_title = "Mis repos de GitHub"
            yield Input(placeholder="Filtrar…", id="filter")
            yield OptionList(Option("[dim]Cargando…[/]", disabled=True), id="repos")
            yield Static("[dim]Enter: descargar y abrir · Esc: cerrar · "
                         f"se guardan en {short(core.BASE)}[/]", classes="dialog-label")

    def on_mount(self) -> None:
        self.repos: list[core.Repo] = []
        self.query_one("#filter").focus()
        self.load()

    @work(exclusive=True)
    async def load(self) -> None:
        try:
            self.repos = await core.github_repos()
        except RuntimeError as e:
            ol = self.query_one("#repos", OptionList)
            ol.clear_options()
            ol.add_option(Option(f"[red]{e}[/]", disabled=True))
            return
        self._fill("")

    def _fill(self, text: str) -> None:
        ol = self.query_one("#repos", OptionList)
        ol.clear_options()
        text = text.lower()
        n = 0
        for r in self.repos:
            if text and text not in r.full_name.lower() and text not in r.description.lower():
                continue
            local = (core.BASE / r.name).exists()
            lock = " [dim]🔒[/]" if r.private else ""
            mark = " [#7ec27e]✔ descargado[/]" if local else ""
            desc = f"\n   [dim]{r.description[:70]}[/]" if r.description else ""
            ol.add_option(Option(f"[b]{r.full_name}[/]{lock}{mark}  [dim]{r.updated}[/]{desc}",
                                 id=r.full_name))
            n += 1
        if not n:
            ol.add_option(Option("[dim]Sin resultados[/]", disabled=True))

    @on(Input.Changed, "#filter")
    def _filter(self, event: Input.Changed) -> None:
        if self.repos:
            self._fill(event.value)

    @on(Input.Submitted, "#filter")
    def _first(self) -> None:
        ol = self.query_one("#repos", OptionList)
        for opt in ol.options:
            if opt.id:
                self.dismiss(opt.id)
                return

    def on_key(self, event) -> None:
        # Flecha abajo desde el filtro: pasar a la lista
        if event.key == "down" and self.focused is self.query_one("#filter"):
            self.query_one("#repos").focus()
            event.stop()

    @on(OptionList.OptionSelected, "#repos")
    def _pick(self, event: OptionList.OptionSelected) -> None:
        if event.option.id:
            self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)

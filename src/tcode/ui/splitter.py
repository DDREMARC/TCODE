"""Divisor que se arrastra con el ratón para cambiar el tamaño de un panel."""

from textual import events
from textual.widget import Widget


class Splitter(Widget):
    DEFAULT_CSS = """
    Splitter { background: $background; color: $primary; }
    Splitter.-x { width: 1; height: 1fr; }
    Splitter.-y { height: 1; width: 1fr; }
    """

    def __init__(self, target: str, axis: str, minimum: int = 3, before: bool = False, **kw):
        super().__init__(**kw)
        self.target = target
        self.minimum = minimum
        self.before = before
        self._drag = False
        self._hover = False
        self.axis = axis

    @property
    def axis(self) -> str:
        return self._axis

    @axis.setter
    def axis(self, value: str) -> None:
        self._axis = value
        self.set_class(value == "x", "-x")
        self.set_class(value == "y", "-y")
        self.refresh(layout=True)

    def render(self) -> str:
        if not (self._hover or self._drag):
            return ""
        if self._axis == "x":
            return "\n".join("│" for _ in range(self.size.height))
        return "─" * self.size.width

    def on_enter(self) -> None:
        self._hover = True
        self.refresh()

    def on_leave(self) -> None:
        self._hover = False
        self.refresh()

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self._drag = True
        self.capture_mouse()
        self.refresh()
        event.stop()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._drag:
            self._drag = False
            self.release_mouse()
            self.refresh()
            event.stop()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if not self._drag:
            return
        t = self.app.query_one(self.target)
        r, parent = t.region, self.parent.region
        if self._axis == "x":
            size = event.screen_x - r.x if self.before else r.right - event.screen_x - 1
            t.styles.width = max(self.minimum, min(size, parent.width - 20))
        else:
            size = event.screen_y - r.y if self.before else r.bottom - event.screen_y - 1
            t.styles.height = max(self.minimum, min(size, parent.height - 6))
        event.stop()

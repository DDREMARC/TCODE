import sys
from pathlib import Path


def main() -> None:
    from tcode.ui.app import TCode

    # Sin argumentos: abre el gestor de proyectos
    if len(sys.argv) < 2:
        app = TCode()
    else:
        target = Path(sys.argv[1]).expanduser()
        if target.is_file():
            app = TCode(target.parent, target)
        elif target.is_dir():
            app = TCode(target)
        else:
            sys.exit(f"tcode: no existe {target}")
    app.run()

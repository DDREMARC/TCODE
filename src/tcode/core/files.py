"""Núcleo de archivos: leer, guardar y detectar lenguaje.

Esta capa no importa nada de la UI. Se puede reescribir en Rust (PyO3)
manteniendo las mismas funciones.
"""

from pathlib import Path

# Extensión -> lenguaje de tree-sitter que entiende TextArea
LANGS = {
    ".py": "python", ".java": "java", ".js": "javascript", ".mjs": "javascript",
    ".ts": "javascript", ".json": "json", ".md": "markdown", ".html": "html",
    ".htm": "html", ".css": "css", ".sql": "sql", ".toml": "toml",
    ".yaml": "yaml", ".yml": "yaml", ".xml": "xml", ".sh": "bash",
    ".bash": "bash", ".zsh": "bash", ".fish": "bash", ".rs": "rust",
    ".go": "go", ".php": "html",
}

MAX_BYTES = 5 * 1024 * 1024  # no abrir archivos de más de 5 MiB


class FileError(Exception):
    pass


def language_for(path: Path) -> str | None:
    return LANGS.get(path.suffix.lower())


def read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_BYTES:
            raise FileError("archivo demasiado grande")
        data = path.read_bytes()
    except OSError as e:
        raise FileError(e.strerror or str(e)) from e
    if b"\x00" in data[:8192]:
        raise FileError("archivo binario")
    return data.decode("utf-8", errors="replace")


def write_text(path: Path, text: str) -> None:
    # Escribe a un temporal y renombra: no deja el archivo a medias
    tmp = path.with_name(f".{path.name}.tcode-tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        if path.exists():
            tmp.chmod(path.stat().st_mode)
        tmp.replace(path)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise FileError(e.strerror or str(e)) from e

# TCode

Editor de código para la terminal, inspirado en VS Code: explorador de archivos,
editor con resaltado de sintaxis y terminal integrada en una sola ventana.
Hecho con [Textual](https://textual.textualize.io/) y [pyte](https://github.com/selectel/pyte).

editor con resaltado de sintaxis y terminal integrada en una sola ventana.
Hecho con [Textual](https://textual.textualize.io/) y [pyte](https://github.com/selectel/pyte).

![captura](docs/captura.png)

## Requisitos

- Python 3.14 o superior
- [uv](https://docs.astral.sh/uv/)
- Linux o macOS. En Windows, usar WSL (ver abajo).
- Opcional, para copiar y pegar: `wl-clipboard` (Wayland) o `xclip` (X11)

## Instalación

### Linux

```bash
# 1. Instalar uv (si no lo tienes)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Clonar y probar
git clone https://github.com/TU_USUARIO/tcode.git
cd tcode
uv run tcode
```

Para tenerlo como comando en todo el sistema:

```bash
uv tool install .
tcode ~/mi-proyecto
```

Portapapeles:
- Arch / CachyOS: `sudo pacman -S wl-clipboard`
- Ubuntu / Debian: `sudo apt install wl-clipboard` (o `xclip` si usas X11)

### Windows (con WSL)

TCode necesita una terminal tipo Unix, así que en Windows se usa dentro de WSL.

1. Abre PowerShell como administrador e instala WSL con Ubuntu:
   ```powershell
   wsl --install
   ```
   Reinicia el equipo y crea tu usuario de Ubuntu cuando te lo pida.
2. Abre **Ubuntu** desde el menú Inicio y sigue los pasos de Linux de arriba.
3. Usa [Windows Terminal](https://aka.ms/terminal) para que los colores y el ratón se vean bien.

Tus archivos de Windows están en `/mnt/c/Users/TU_USUARIO/`.

## Uso

```bash
tcode                  # abre el gestor de proyectos
tcode ~/mi-proyecto    # abre una carpeta
tcode archivo.py       # abre un archivo
```

## Atajos

| Tecla    | Acción                          |
|----------|---------------------------------|
| F1       | Ayuda                           |
| F2 / F3 / F4 | Explorador / Editor / Terminal |
| F5       | Maximizar terminal              |
| F6       | Proyectos                       |
| F7       | Ejecutar el archivo actual      |
| F8       | Terminal abajo / a la derecha   |
| Ctrl+S   | Guardar                         |
| Ctrl+W   | Cerrar pestaña                  |
| Ctrl+B   | Mostrar/ocultar explorador      |
| Ctrl+J   | Mostrar/ocultar terminal        |
| Ctrl+Q   | Salir                           |

## Ejecutar con F7

Detecta el lenguaje por la extensión: Python (`uv run` si hay `pyproject.toml`),
Java (compila todo `src/` con `lib/*`), JavaScript/TypeScript, C, C++, Rust, Go,
PHP, Ruby, Lua, Perl, Kotlin y scripts de shell. El compilador o intérprete
de cada lenguaje tiene que estar instalado.

## Estado

Proyecto en desarrollo. Probado en CachyOS con fish y bash.
Si encuentras un error, abre un issue con tu sistema operativo y tu terminal.

Detalles antes de subirlo:
- Cambia TU_USUARIO por tu usuario de GitHub.
- La captura (docs/captura.png) todavía no existe: saca una o borra esa línea.
- Pide Python 3.14, que es muy nuevo y mucha gente no lo tiene. uv run lo descarga solo, pero si bajas el mínimo en pyproject.toml a 3.12, más gente podrá probarlo. No he comprobado si funciona en 3.12.
- La parte de WSL no la he probado. Lo de Linux sí corresponde a cómo lo usas tú

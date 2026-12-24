"""Reinicia un proceso al guardar un cambio. Solo para desarrollo.

    python -m ejemplo.recarga python -m ejemplo worker

Si el código nuevo no carga (un error de sintaxis o una definición incorrecta),
muestra el error y sigue corriendo la versión anterior.
"""
import signal
import subprocess
import sys
import time
from pathlib import Path

FOLDERS = ("central", "ejemplo")
SUFFIXES = {".py", ".html", ".css", ".js", ".woff2"}
CHECK = [sys.executable, "-c", "import ejemplo.simulador"]  # carga la central, los canales y las definiciones
RETRY_SECONDS = 3.0


def snapshot() -> dict[Path, int]:
    """Consulta los archivos: en un Mac, los avisos de cambio no siempre llegan al contenedor."""
    found = {}
    for folder in FOLDERS:
        for path in Path(folder).rglob("*"):
            try:
                if path.suffix in SUFFIXES:
                    found[path] = path.stat().st_mtime_ns
            except FileNotFoundError:  # algunos editores reemplazan el archivo al guardar
                pass
    return found


def loads() -> bool:
    result = subprocess.run(CHECK, capture_output=True, text=True)
    if result.returncode:
        print(result.stderr.strip(), file=sys.stderr)
        print("El cambio tiene un error: sigue corriendo la versión anterior", file=sys.stderr, flush=True)
    return result.returncode == 0


def stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main(command: list[str]) -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # `docker compose stop`
    seen = snapshot()
    process = subprocess.Popen(command)
    try:
        while True:
            time.sleep(0.5)
            current = snapshot()
            if current != seen:
                seen = current
                if loads():
                    print("Cambio detectado: reiniciando", flush=True)
                    stop(process)
                    process = subprocess.Popen(command)
            elif process.poll() is not None:  # se cayó, por ejemplo si se cortó la base
                time.sleep(RETRY_SECONDS)
                process = subprocess.Popen(command)
    finally:
        stop(process)


if __name__ == "__main__":
    main(sys.argv[1:])

"""El reinicio automático de desarrollo."""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
PROGRAM = "from central.saludo import TEXT; print(TEXT, flush=True); import time; time.sleep(60)"


def wait_for(output: Path, text: str) -> str:
    limit = time.monotonic() + 15
    while text not in output.read_text() and time.monotonic() < limit:
        time.sleep(0.1)
    assert text in output.read_text()
    return output.read_text()


def test_reinicia_al_guardar_y_no_con_un_error(tmp_path):
    for folder in ("central", "ejemplo"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "__init__.py").touch()
    (tmp_path / "ejemplo" / "recarga.py").write_text((ROOT / "ejemplo" / "recarga.py").read_text())
    (tmp_path / "ejemplo" / "simulador.py").write_text("import central.saludo")
    module, output = tmp_path / "central" / "saludo.py", tmp_path / "salida.txt"
    module.write_text("TEXT = 'uno'")
    with output.open("w") as file:
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "ejemplo.recarga", sys.executable, "-B", "-c", PROGRAM],
            cwd=tmp_path, stdout=file, stderr=file,
        )
    try:
        wait_for(output, "uno")
        module.write_text("TEXT = 'con error")
        assert "reiniciando" not in wait_for(output, "sigue corriendo la versión anterior")
        module.write_text("TEXT = 'dos'")
        wait_for(output, "dos")
    finally:
        process.terminate()
        assert process.wait(timeout=10) == 0

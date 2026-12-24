import os

# Base aparte: las pruebas borran las tablas
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/central_test"
)
os.environ["OUTBOX_DIR"] = ""
os.environ["EMAIL_PROVIDER"] = "fake"
os.environ["FAKE_LATENCY_SECONDS"] = "0"

from concurrent.futures import ThreadPoolExecutor  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402

from central import config, repository, worker  # noqa: E402
from central.definition import REGISTRY  # noqa: E402
from ejemplo import clima, directorio  # noqa: E402


@pytest.fixture
def conn():
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as connection:
        repository.create_schema(connection)
        clima.create_schema(connection)
        directorio.create_schema(connection)
        connection.execute("TRUNCATE channels, company_settings, notification_requests, surveys, people RESTART IDENTITY CASCADE")
        yield connection


@pytest.fixture
def work(conn):
    """Ejecuta un lote del worker."""
    with ThreadPoolExecutor(4) as pool:
        yield lambda: worker.run_once(conn, pool)


@pytest.fixture(autouse=True)
def clean_registry():
    """Cada prueba puede definir notificaciones sin afectar a las demás."""
    before = dict(REGISTRY)
    yield
    REGISTRY.clear()
    REGISTRY.update(before)

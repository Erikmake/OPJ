"""Configuración de pruebas.

Por defecto usa SQLite temporal. Para probar contra PostgreSQL real:
    TEST_DATABASE_URL=postgresql+psycopg://vb:vb@localhost/videobrain_test pytest
Las pruebas NUNCA publican contenido real: el modo de publicación se fuerza a "simulated".
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

TMP_ROOT = Path(os.environ.get("PYTEST_TMP", "/tmp")) / f"vb-tests-{os.getpid()}"
TMP_ROOT.mkdir(parents=True, exist_ok=True)

os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite:///{TMP_ROOT}/test.db"),
    "STORAGE_BACKEND": "local",
    "LOCAL_STORAGE_DIR": str(TMP_ROOT / "storage"),
    "API_ADMIN_TOKEN": "test-token",
    "URL_SIGNING_SECRET": "test-secret",
    "PUBLIC_BASE_URL": "http://testserver",
    "TRANSCRIPTION_PROVIDER": "fake",
    "EDITORIAL_PROVIDER": "heuristic",
    "PUBLISHING_MODE": "simulated",
})
from cryptography.fernet import Fernet  # noqa: E402

os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

from app import config  # noqa: E402
from app.database import session as db_session  # noqa: E402
from app.database.models import Base  # noqa: E402
from app.services import editorial, storage, transcription  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}


def reset_singletons() -> None:
    config.get_settings.cache_clear()
    db_session.get_engine.cache_clear()
    db_session.get_sessionmaker.cache_clear()
    storage.reset_storage()
    transcription._transcriber = None
    editorial._provider = None


@pytest.fixture(autouse=True)
def fresh_db():
    reset_singletons()
    # Render rápido en pruebas
    config.video_config()["output"]["preset"] = "ultrafast"
    config.video_config()["framing"]["sample_frames"] = 3
    engine = db_session.get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture
def db():
    s = db_session.get_sessionmaker()()
    yield s
    s.close()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


SEGMENTS = [
    (0.0, 4.5, "El error que más plata le cuesta a una pyme es no medir sus costos."),
    (4.5, 9.0, "Muchos emprendedores creen que vender más siempre es ganar más."),
    (9.0, 14.0, "Pero si tu margen es bajo, cada venta adicional te puede hundir."),
    (14.0, 19.5, "Lo primero que reviso en cualquier negocio es el flujo de caja."),
    (23.0, 28.0, "Después miro qué clientes realmente dejan rentabilidad."),
    (28.0, 33.0, "Y finalmente, qué gastos se pueden eliminar sin afectar la venta."),
    (33.0, 38.0, "Si haces eso cada mes, tu empresa va a estar mucho más sana."),
]


def make_video(path: Path, duration: float = 40.0, size: str = "1280x720", silence: tuple[float, float] = (20, 23),
               transcript: bool = True) -> Path:
    """Video sintético horizontal con tono de audio y un silencio en medio (para probar el recorte)."""
    a, b = silence
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration={duration}",
         "-f", "lavfi", "-i", f"aevalsrc=0.3*sin(2*PI*220*t)*not(between(t\\,{a}\\,{b})):s=48000:d={duration}",
         "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(path)],
        check=True, timeout=120,
    )
    if transcript:
        sidecar = path.with_name(path.name + ".transcript.json")
        sidecar.write_text(json.dumps({"language": "es", "segments": [
            {"start": s, "end": e, "text": t} for s, e, t in SEGMENTS]}), encoding="utf-8")
    return path


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("media") / "grabacion.mp4")


@pytest.fixture(autouse=True)
def _ass_engine_by_default():
    """Las pruebas usan los gráficos ASS (rápidos y sin Node); test_remotion.py activa Remotion donde lo necesita."""
    cfg = config.video_config()
    old = cfg.get("style", {}).get("engine")
    cfg.setdefault("style", {})["engine"] = "ass"
    yield
    cfg["style"]["engine"] = old

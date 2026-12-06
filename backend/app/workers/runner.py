"""Trabajador cloud: procesa la cola, publica lo programado, recolecta métricas y limpia archivos."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.database.session import get_sessionmaker
from app.services import queue
from app.services.analytics import collect_metrics
from app.services.learning import run_learning
from app.services.pipeline import process_recording
from app.services.publishing import check_publication, run_due_publications
from app.services.retention import cleanup

log = logging.getLogger("videobrain.worker")

HANDLERS = {
    "process_recording": process_recording,
    "collect_metrics": lambda db, p: collect_metrics(db, p),
    "check_publication": check_publication,
}


def tick(db: Session) -> int:
    """Una vuelta del trabajador: publicaciones vencidas + hasta 20 trabajos de la cola."""
    published = run_due_publications(db)
    n = queue.drain(db, HANDLERS, max_jobs=20)
    return n + len(published)


def run_forever(poll_seconds: int = 10) -> None:  # pragma: no cover - bucle infinito
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    maker = get_sessionmaker()
    last_daily = datetime.min.replace(tzinfo=timezone.utc)
    log.info("Trabajador iniciado")
    while True:
        with maker() as db:
            try:
                did = tick(db)
                if datetime.now(timezone.utc) - last_daily > timedelta(hours=24):
                    log.info("Limpieza: %s", cleanup(db))
                    run_learning(db)
                    db.commit()
                    last_daily = datetime.now(timezone.utc)
            except Exception:  # noqa: BLE001
                log.exception("Error en el ciclo del trabajador")
                db.rollback()
                did = 0
        if not did:
            time.sleep(poll_seconds)

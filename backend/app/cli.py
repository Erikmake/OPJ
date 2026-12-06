"""Línea de comandos de VideoBrain.

  python -m app.cli worker            # trabajador permanente
  python -m app.cli worker --once     # vacía la cola una vez y termina
  python -m app.cli process archivo1.mp4 archivo2.mov   # procesa archivos locales de punta a punta
  python -m app.cli cleanup [--dry-run]
  python -m app.cli learn
  python -m app.cli seed-demo         # crea cuentas simuladas de TikTok e Instagram
  python -m app.cli gen-key           # genera TOKEN_ENCRYPTION_KEY
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.database.models import Account, Clip, CostEvent, ProcessingRun, Recording
from app.database.session import get_sessionmaker
from app.services import queue
from app.services.learning import recommendations, run_learning
from app.services.retention import cleanup
from app.services.storage import get_storage
from app.workers.runner import HANDLERS, run_forever, tick


def cmd_process(files: list[str]) -> int:
    storage = get_storage()
    with get_sessionmaker()() as db:
        ids = []
        for f in files:
            path = Path(f)
            if not path.exists():
                print(f"No existe: {f}", file=sys.stderr)
                return 1
            rec = Recording(original_filename=path.name, status="uploaded")
            db.add(rec)
            db.flush()
            rec.storage_key = f"originals/{rec.id}{path.suffix.lower()}"
            storage.put_file(rec.storage_key, path)
            rec.file_size = path.stat().st_size
            queue.enqueue(db, "process_recording", {"recording_id": str(rec.id)}, dedupe_key=f"process:{rec.id}:1")
            ids.append(rec.id)
        db.commit()
        queue.drain(db, HANDLERS, max_jobs=len(ids) * 3)
        out = []
        for rid in ids:
            rec = db.get(Recording, rid)
            clips = db.scalars(select(Clip).where(Clip.recording_id == rid)).all()
            tokens = dict(db.execute(select(CostEvent.operation, func.sum(CostEvent.quantity))
                                     .where(CostEvent.recording_id == rid, CostEvent.service == "llm")
                                     .group_by(CostEvent.operation)).all())
            usd = db.scalar(select(func.coalesce(func.sum(CostEvent.estimated_cost_usd), 0.0))
                            .where(CostEvent.recording_id == rid)) or 0.0
            stages: dict[str, float] = {}
            for r in db.scalars(select(ProcessingRun).where(ProcessingRun.recording_id == rid)):
                if r.finished_at:
                    secs = (r.finished_at - r.started_at).total_seconds()
                    stages[r.stage] = round(stages.get(r.stage, 0) + secs, 1)
            out.append({"recording": rec.original_filename, "status": rec.status, "error": rec.error_message,
                        "duration_min": round((rec.duration or 0) / 60, 2),
                        "llm_tokens": {k: int(v) for k, v in tokens.items()},
                        "estimated_cost_usd": round(usd, 4), "stage_seconds": stages,
                        "clips": [{"id": str(c.id), "status": c.status, "duration": c.duration, "hook": c.hook,
                                   "file": c.storage_key, "qc_passed": (c.qc_report or {}).get("passed")}
                                  for c in clips]})
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_seed_demo() -> int:
    with get_sessionmaker()() as db:
        for platform, name in (("tiktok", "demo_tiktok"), ("instagram", "demo_instagram")):
            exists = db.scalar(select(Account).where(Account.platform == platform, Account.account_name == name))
            if not exists:
                db.add(Account(platform=platform, account_name=name, platform_account_id=f"sim-{platform}",
                               publish_method="assisted"))
        db.commit()
    print("Cuentas simuladas listas")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="videobrain")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker")
    w.add_argument("--once", action="store_true")
    p = sub.add_parser("process")
    p.add_argument("files", nargs="+")
    c = sub.add_parser("cleanup")
    c.add_argument("--dry-run", action="store_true")
    sub.add_parser("learn")
    sub.add_parser("seed-demo")
    sub.add_parser("gen-key")
    args = ap.parse_args(argv)

    if args.cmd == "worker":
        if args.once:
            with get_sessionmaker()() as db:
                print(f"Trabajos ejecutados: {tick(db)}")
            return 0
        run_forever()
    elif args.cmd == "process":
        return cmd_process(args.files)
    elif args.cmd == "cleanup":
        with get_sessionmaker()() as db:
            print(json.dumps(cleanup(db, dry_run=args.dry_run), indent=2))
            db.commit()
    elif args.cmd == "learn":
        with get_sessionmaker()() as db:
            run_learning(db)
            db.commit()
            print("\n".join(recommendations(db)) or "Aún no hay patrones con evidencia suficiente.")
    elif args.cmd == "seed-demo":
        return cmd_seed_demo()
    elif args.cmd == "gen-key":
        from cryptography.fernet import Fernet

        print(Fernet.generate_key().decode())
    return 0


if __name__ == "__main__":
    sys.exit(main())

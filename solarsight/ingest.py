"""Phase 2: Reproducible, idempotent ingestion from public OEDI PVDAQ S3."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from solarsight.config import (
    INGESTION_LOG_PATH,
    PVDAQ_S3_BASE,
    RAW_DIR,
    SYSTEM_2107_FILES,
    SYSTEM_9068_SAMPLE_FILES,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_log() -> dict[str, Any]:
    if INGESTION_LOG_PATH.exists():
        return json.loads(INGESTION_LOG_PATH.read_text(encoding="utf-8"))
    return {"ingestion_runs": [], "files": {}}


def _save_log(log: dict[str, Any]) -> None:
    INGESTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    INGESTION_LOG_PATH.write_text(json.dumps(log, indent=2), encoding="utf-8")


def _try_reuse_phase0(system_id: str, filename: str, dest: Path) -> bool:
    candidate = RAW_DIR / "phase0_audit" / system_id / filename
    if candidate.exists() and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidate, dest)
        return True
    return False


def download_s3_file(s3_uri: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["aws", "s3", "cp", "--no-sign-request", s3_uri, str(dest)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to download {s3_uri}: {res.stderr.strip()}")


def ingest_system(
    system_id: str,
    rel_files: list[str],
    force: bool = False,
) -> list[dict[str, Any]]:
    """Idempotently ingest files for a PVDAQ system into data/raw/<system_id>/."""
    log = _load_log()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_records: list[dict[str, Any]] = []

    for rel in rel_files:
        filename = Path(rel).name
        dest = RAW_DIR / system_id / filename
        s3_uri = f"{PVDAQ_S3_BASE}/{system_id}_OEDI/{rel}"

        if dest.exists() and not force:
            status = "skipped_existing"
        elif _try_reuse_phase0(system_id, filename, dest):
            status = "copied_from_phase0_cache"
        else:
            download_s3_file(s3_uri, dest)
            status = "downloaded"

        digest = sha256_file(dest)
        size_bytes = dest.stat().st_size
        record = {
            "ingestion_id": f"{run_id}_{system_id}",
            "system_id": system_id,
            "s3_uri": s3_uri,
            "local_path": str(dest.relative_to(RAW_DIR.parent.parent)).replace("\\", "/"),
            "filename": filename,
            "size_bytes": size_bytes,
            "sha256": digest,
            "status": status,
            "ingested_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        log["files"][f"{system_id}/{filename}"] = record
        run_records.append(record)

    log["ingestion_runs"].append(
        {
            "run_id": f"{run_id}_{system_id}",
            "system_id": system_id,
            "file_count": len(run_records),
            "total_bytes": sum(r["size_bytes"] for r in run_records),
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    )
    _save_log(log)
    return run_records


def ingest_all(force: bool = False) -> dict[str, list[dict[str, Any]]]:
    """Ingest full core dataset for 2107 and already-audited sample for 9068."""
    return {
        "2107": ingest_system("2107", SYSTEM_2107_FILES, force=force),
        "9068": ingest_system("9068", SYSTEM_9068_SAMPLE_FILES, force=force),
    }


if __name__ == "__main__":
    results = ingest_all()
    for sid, recs in results.items():
        total_mb = sum(r["size_bytes"] for r in recs) / (1024 * 1024)
        print(f"System {sid}: {len(recs)} files ({total_mb:.2f} MiB)")
        for r in recs:
            print(f"  [{r['status']}] {r['filename']} ({r['size_bytes']:,} bytes)")

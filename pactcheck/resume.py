"""Keep a finished check when the page is left (for example a shop link opened in the same tab).

The result is saved to this computer's temp folder under a random id that is put in the page
address (?case=…). Coming back to that address, with the browser's Back button, restores the
result. Nothing leaves the computer; files are deleted on "New check" and after a day.
"""

from __future__ import annotations

import json
import re
import secrets
import tempfile
import time
from pathlib import Path

from pydantic import TypeAdapter

from .schemas import CaseFacts, Finding

FOLDER = Path(tempfile.gettempdir()) / "pactcheck_cases"
MAX_AGE_SECONDS = 24 * 60 * 60
_FINDINGS = TypeAdapter(list[Finding])


def _path(case_id: str) -> Path | None:
    return FOLDER / f"{case_id}.json" if re.fullmatch(r"[A-Za-z0-9_-]{8,32}", case_id or "") else None


def save(state: dict, case_id: str | None = None) -> str:
    """Write the case; returns its id (reused when given, so one check keeps one file)."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    _prune()
    case_id = case_id if _path(case_id or "") else secrets.token_urlsafe(9)
    data = {
        "original": state["original"].model_dump(mode="json"),
        "current": state["current"].model_dump(mode="json"),
        "findings": _FINDINGS.dump_python(state["findings"], mode="json"),
        **{k: state.get(k) for k in ("origin", "offer_used", "bill_used", "warnings", "confidence", "example")},
    }
    _path(case_id).write_text(json.dumps(data), encoding="utf-8")
    return case_id


def load(case_id: str) -> dict | None:
    path = _path(case_id)
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["original"] = CaseFacts.model_validate(data["original"])
        data["current"] = CaseFacts.model_validate(data["current"])
        data["findings"] = _FINDINGS.validate_python(data["findings"])
        return data
    except Exception:  # a damaged or old-format file: start fresh rather than crash
        return None


def delete(case_id: str | None) -> None:
    path = _path(case_id or "")
    if path is not None:
        path.unlink(missing_ok=True)


def _prune() -> None:
    cutoff = time.time() - MAX_AGE_SECONDS
    for old in FOLDER.glob("*.json"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass

"""Opt-in, local SQLite persistence for synthetic case identifiers and typed edits."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from pydantic import JsonValue, ValidationError

from pactcheck.demo import Demo
from pactcheck.extraction import ReviewData
from pactcheck.schemas import Record


LOCAL_DB = Path(__file__).resolve().parents[1] / "pactcheck_demo.sqlite3"
FREE_TEXT_FIELDS = {"target", "description", "conditions"}
SAFE_FIELDS = {
    "kind", "amount", "currency", "tax_mode", "unit", "tax_rate", "discount_basis",
    "effective_start", "effective_end", "date_basis", "activation_date", "duration_months",
    "post_promo_amount", "post_promo_start", "post_promo_tax_rate", "minimum_subtotal", "outcome_due_date",
    "tax_amount", "period_start", "period_end", "order_date", "service_date", "product_subtotal", "prorated",
}


class StorageError(RuntimeError):
    """An operation could not be completed safely."""


class SavedDemoCase(Record):
    case_id: str
    scenario: Demo
    saved_at: datetime
    edits: dict[str, dict[str, JsonValue]]


def demo_snapshot(scenario: Demo, original: ReviewData, reviewed: ReviewData) -> SavedDemoCase:
    if original.mode != "demo" or reviewed.mode != "demo" or original.evidence != reviewed.evidence:
        raise StorageError("Only verified synthetic cases can be saved locally.")
    edits = {}
    original_rows = (*original.commitments, *original.charges)
    reviewed_rows = (*reviewed.commitments, *reviewed.charges)
    for before, after in zip(original_rows, reviewed_rows, strict=True):
        if before.model_dump(include=FREE_TEXT_FIELDS) != after.model_dump(include=FREE_TEXT_FIELDS):
            raise StorageError("Restore edited names or conditions before saving. Free-text edits stay in this session.")
        row_id = getattr(before, "promise_id", None) or before.item_id
        changed = {
            field: value for field, value in after.model_dump(mode="json", include=SAFE_FIELDS).items()
            if getattr(before, field) != getattr(after, field)
        }
        if changed:
            edits[row_id] = changed
    return SavedDemoCase(
        case_id=original.evidence[0].case_id, scenario=scenario,
        saved_at=datetime.now(timezone.utc), edits=edits,
    )


def validated_edits(case: SavedDemoCase, original: ReviewData) -> dict[str, dict[str, JsonValue]]:
    rows = {row.promise_id: row for row in original.commitments}
    rows.update({row.item_id: row for row in original.charges})
    edits = {}
    try:
        for row_id, changes in case.edits.items():
            if row_id not in rows or not changes.keys() <= SAFE_FIELDS:
                raise StorageError("The saved edits are incompatible with this demo.")
            record = rows[row_id]
            updated = type(record).model_validate({**record.model_dump(), **changes})
            edits[row_id] = updated.model_dump(mode="json", include=set(changes))
    except ValidationError:
        raise StorageError("The saved edits are incompatible with this demo.") from None
    return edits


class DemoStore:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=2)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS demo_cases (case_id TEXT PRIMARY KEY, saved_at TEXT NOT NULL, "
                "snapshot TEXT NOT NULL)"
            )
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def save(self, case: SavedDemoCase) -> None:
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    "INSERT INTO demo_cases (case_id, saved_at, snapshot) VALUES (?, ?, ?) "
                    "ON CONFLICT(case_id) DO UPDATE SET saved_at=excluded.saved_at, snapshot=excluded.snapshot",
                    (case.case_id, case.saved_at.isoformat(), case.model_dump_json()),
                )
        except sqlite3.Error:
            raise StorageError("The demo case could not be saved locally.") from None

    def list_cases(self) -> tuple[SavedDemoCase, ...]:
        try:
            with closing(self._connect()) as connection:
                rows = connection.execute("SELECT snapshot FROM demo_cases ORDER BY saved_at DESC, case_id")
                return tuple(SavedDemoCase.model_validate_json(row[0]) for row in rows)
        except (sqlite3.Error, ValidationError):
            raise StorageError("Saved demo cases could not be read.") from None

    def delete(self, case_id: str) -> bool:
        try:
            with closing(self._connect()) as connection, connection:
                result = connection.execute("DELETE FROM demo_cases WHERE case_id = ?", (case_id,))
                return result.rowcount == 1
        except sqlite3.Error:
            raise StorageError("The demo case could not be deleted.") from None

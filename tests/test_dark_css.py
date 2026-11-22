"""Dark mode must style every Streamlit part that keeps a light background of its own; otherwise dark mode's
light text lands on it and disappears (user-reported 22 Nov 2026: uploaded file names were invisible)."""

from pathlib import Path

DARK = (Path(__file__).parent.parent / "pactcheck" / "dark.css").read_text(encoding="utf-8")


def test_uploaded_file_chip_has_a_dark_background_and_light_name():
    assert '[data-testid="stFileChip"]' in DARK
    chip_rule = DARK[DARK.index('[data-testid="stFileChip"], [data-testid="stFileUploaderFile"] {'):]
    assert "background: var(--pc-grey-soft)" in chip_rule.split("}")[0]
    assert '[data-testid="stFileChipName"] { color: var(--pc-ink)' in DARK


def test_alerts_and_dropzone_stay_styled():
    for part in ("stFileUploaderDropzone", "stAlertContentWarning"):
        assert part in DARK

"""Smoke tests of the Streamlit page with the fake model (no API calls, no database)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from meal_prep.recipes import load_catalog

REPO_ROOT = Path(__file__).parent.parent.parent
APP = REPO_ROOT / "src" / "meal_prep" / "ui" / "app.py"
CORPUS = REPO_ROOT / "data" / "recipes"


def _app(monkeypatch: pytest.MonkeyPatch, fake: str) -> AppTest:
    monkeypatch.setenv("MEALPILOT_FAKE_LLM", fake)
    monkeypatch.setenv("MEALPILOT_DATA_DIR", str(CORPUS))
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def test_generate_shows_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(monkeypatch, "1")
    assert at.number_input[0].value == 7
    at.button[0].click().run()
    assert not at.exception and not at.error

    assert at.status[0].state == "complete"
    labels = [m.value for m in at.status[0].markdown]
    assert labels == ["Finding recipes", "Drafting plan", "Checking rules"]

    grid, summary = at.table
    plan = grid.value
    assert len(plan) == 7
    assert list(plan.columns) == ["Day", "Breakfast", "Lunch", "Dinner"]
    cells = [str(cell) for cell in plan[["Breakfast", "Lunch", "Dinner"]].to_numpy().ravel()]
    names = {r.name for r in load_catalog(CORPUS).recipes}
    assert {cell.removesuffix(" ❄") for cell in cells} <= names  # recipe names, not slugs
    assert any(cell.endswith("❄") for cell in cells)  # canned 7-day draft freezes late portions

    assert [s.value for s in at.subheader] == ["Your 7-day plan", "Cooking summary"]
    totals = summary.value
    assert list(totals.columns) == ["Recipe", "Cook portions", "Freeze portions"]
    assert totals["Cook portions"].sum() == 21
    assert totals["Freeze portions"].sum() == sum(cell.endswith("❄") for cell in cells)


def test_failed_generation_shows_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(monkeypatch, "fail")
    at.number_input[0].set_value(3)
    at.button[0].click().run()
    assert not at.exception

    assert at.status[0].state == "error"
    assert [e.value for e in at.error] == ["Couldn't build a valid plan"]
    assert not at.table
    retry = [b for b in at.button if b.label == "Try again"]
    assert len(retry) == 1

    retry[0].click().run()
    assert not at.exception
    assert [e.value for e in at.error] == ["Couldn't build a valid plan"]
    assert "Fixing 9 issues (round 2)" in [m.value for m in at.status[0].markdown]

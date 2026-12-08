import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "recipes"

Edit = Callable[[str, Callable[[dict[str, Any]], None]], None]


@pytest.fixture
def fixture_dir() -> Path:
    return FIXTURE_DIR


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A writable copy of the fixture catalog."""
    target = tmp_path / "recipes"
    shutil.copytree(FIXTURE_DIR, target)
    return target


@pytest.fixture
def edit(data_dir: Path) -> Edit:
    """Mutate one YAML file of the copied catalog in place: ``edit("recipes.yaml", fn)``."""

    def _edit(filename: str, mutate: Callable[[dict[str, Any]], None]) -> None:
        path = data_dir / filename
        content = yaml.safe_load(path.read_text())
        mutate(content)
        path.write_text(yaml.safe_dump(content, sort_keys=False))

    return _edit


@pytest.fixture
def valid_recipe() -> dict[str, Any]:
    return {
        "slug": "test-recipe",
        "name": "Test recipe",
        "description": "A recipe used in tests.",
        "meal_slots": ["lunch"],
        "category": "vegetarian_cooked",
        "servings": 2,
        "active_minutes": 20,
        "total_minutes": 25,
        "ingredients": [{"ingredient": "onion", "quantity": 1, "unit": "piece"}],
        "steps": ["Cook it."],
    }

import json
from pathlib import Path

import pytest

from meal_prep.cli import main

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "recipes"


def test_schema_prints_json_schema(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["recipes", "schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert "recipes" in schema["properties"]
    assert "Recipe" in schema["$defs"]


def test_validate_reports_errors_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["recipes", "validate", "--data-dir", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "recipes.yaml" in err and "ingredients.yaml" in err


def test_validate_fixture_dir_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["recipes", "validate", "--data-dir", str(FIXTURE_DIR)]) == 0
    assert "3 recipes" in capsys.readouterr().out


def test_seed_reports_catalog_errors_before_touching_db(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["recipes", "seed", "--data-dir", str(tmp_path)]) == 1
    assert "recipes.yaml" in capsys.readouterr().err

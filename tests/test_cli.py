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


PLAN_DIR = Path(__file__).parent / "fixtures" / "plans"


def test_plans_check_valid_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    plan = PLAN_DIR / "valid_3_days.json"
    assert main(["plans", "check", str(plan), "--data-dir", str(FIXTURE_DIR)]) == 0
    assert "OK — 3 days, 9 meals" in capsys.readouterr().out


def test_plans_check_example_week_with_default_data_dir(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_root = Path(__file__).parent.parent
    monkeypatch.chdir(repo_root)
    assert main(["plans", "check", "examples/plans/valid_week.json"]) == 0
    assert "OK — 7 days, 21 meals" in capsys.readouterr().out


def test_plans_check_invalid_exits_1_and_lists_all(capsys: pytest.CaptureFixture[str]) -> None:
    plan = PLAN_DIR / "invalid_mixed.json"
    assert main(["plans", "check", str(plan), "--data-dir", str(FIXTURE_DIR)]) == 1
    err = capsys.readouterr().err
    assert "9 violation(s)" in err
    codes = ("unknown_recipe", "wrong_slot", "no_vegetables", "not_fresh", "not_freezable")
    for code in (*codes, "single_day"):
        assert f"[{code}]" in err
    assert "day 3 dinner: unknown recipe 'chickpea-tagine'" in err


def test_plans_check_malformed_plan_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"days": 1, "meals": []}))
    assert main(["plans", "check", str(plan), "--data-dir", str(FIXTURE_DIR)]) == 1
    err = capsys.readouterr().err
    assert "day 1 breakfast: no meal planned" in err

    plan.write_text("{not json")
    assert main(["plans", "check", str(plan), "--data-dir", str(FIXTURE_DIR)]) == 1
    assert "1 error(s)" in capsys.readouterr().err


def test_plans_check_missing_file_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["plans", "check", str(tmp_path / "nope.json")]) == 1
    assert "cannot read" in capsys.readouterr().err


def test_plans_generate_fake_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["plans", "generate", "--days", "3", "--fake", "--data-dir", str(FIXTURE_DIR)]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert out.index("Finding recipes") < out.index("Drafting plan") < out.index("Checking rules")
    assert "Done" in out
    assert "overnight-oats" in out and "red-lentil-soup" in out


def test_plans_generate_without_fake_not_configured(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["plans", "generate", "--days", "3"]) == 1
    assert "real model not configured yet" in capsys.readouterr().err

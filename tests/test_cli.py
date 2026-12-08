import json
from pathlib import Path

import pytest

from meal_prep import cli
from meal_prep.agent import (
    CatalogSource,
    DraftRequest,
    FakePlanLLM,
    LLMUsage,
    PlanDraft,
    PlanLLMError,
    candidates_by_slot,
    canned_draft,
)
from meal_prep.cli import main
from meal_prep.config import Settings, get_settings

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


def _offline_real_llm(monkeypatch: pytest.MonkeyPatch, *drafts: PlanDraft) -> list[Settings]:
    """Replace the Claude factory with a scripted fake; returns the settings it was given."""
    seen: list[Settings] = []

    def factory(settings: Settings) -> FakePlanLLM:
        seen.append(settings)
        return FakePlanLLM(drafts)

    monkeypatch.setattr(cli, "_real_llm", factory)
    return seen


def _fixture_draft(days: int) -> PlanDraft:
    return canned_draft(days, candidates_by_slot(CatalogSource(FIXTURE_DIR)))


def test_plans_generate_real_uses_model_factory(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _offline_real_llm(monkeypatch, _fixture_draft(3))
    assert main(["plans", "generate", "--days", "3", "--data-dir", str(FIXTURE_DIR)]) == 0
    assert seen == [get_settings()]
    out = capsys.readouterr().out
    assert "Done" in out and "red-lentil-soup" in out


def test_plans_generate_real_model_error_exits_1(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Refusing:
        def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]:
            raise PlanLLMError("Claude declined to draft the plan")

    monkeypatch.setattr(cli, "_real_llm", lambda settings: Refusing())
    assert main(["plans", "generate", "--days", "3", "--data-dir", str(FIXTURE_DIR)]) == 1
    assert "model error: Claude declined to draft the plan" in capsys.readouterr().err


def test_plans_eval_reports_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = _fixture_draft(2)
    monkeypatch.setattr(cli, "_real_llm", lambda settings: FakePlanLLM([draft]))
    report = tmp_path / "eval.json"
    args = ["plans", "eval", "--days", "2", "--runs", "2", "--json", str(report)]
    assert main([*args, "--data-dir", str(FIXTURE_DIR)]) == 0
    out = capsys.readouterr().out
    assert "N=2 run 2: valid" in out
    assert "2/2 (100%)" in out
    data = json.loads(report.read_text())
    assert data["model"] == get_settings().PLAN_MODEL and data["runs"] == 2
    (row,) = data["by_days"]
    assert (row["days"], row["passed"], row["pass_rate"]) == (2, 2, 1.0)
    assert {"mean_repairs", "p50_seconds", "max_seconds", "cost_usd"} <= row.keys()


def test_plans_eval_rejects_bad_days(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["plans", "eval", "--days", "9"]) == 1
    assert "invalid days" in capsys.readouterr().err


def test_real_llm_uses_api_key_from_settings() -> None:
    from pydantic import SecretStr

    from meal_prep import cli
    from meal_prep.config import Settings

    llm = cli._real_llm(Settings(ANTHROPIC_API_KEY=SecretStr("sk-test-key")))
    assert llm._client is not None  # type: ignore[attr-defined]
    assert llm._client.api_key == "sk-test-key"  # type: ignore[attr-defined]


def test_real_llm_defers_to_sdk_without_key() -> None:
    from meal_prep import cli
    from meal_prep.config import Settings

    llm = cli._real_llm(Settings(ANTHROPIC_API_KEY=None))
    assert llm._client is None  # type: ignore[attr-defined]

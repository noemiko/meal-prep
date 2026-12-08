"""Command-line entry point: ``meal-prep``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from meal_prep.plans import MealPlan, check_plan
from meal_prep.recipes import (
    DEFAULT_DATA_DIR,
    Catalog,
    CatalogError,
    FastEmbedEmbedder,
    MealSlot,
    RecipeFile,
    load_catalog,
    search_recipes,
    sync_catalog,
)
from meal_prep.recipes.db import make_engine


def _load_or_report(data_dir: Path) -> Catalog | None:
    try:
        return load_catalog(data_dir)
    except CatalogError as exc:
        print(f"{data_dir}: {len(exc.errors)} error(s)", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return None


def _database_error(exc: OperationalError) -> int:
    print(f"database error: {exc.orig or exc}", file=sys.stderr)
    print("is the database running? try: docker compose up -d db", file=sys.stderr)
    return 1


def _validate(args: argparse.Namespace) -> int:
    data_dir: Path = args.data_dir
    catalog = _load_or_report(data_dir)
    if catalog is None:
        return 1
    print(
        f"{data_dir}: OK — {len(catalog.recipes)} recipes, "
        f"{len(catalog.ingredients)} ingredients, {len(catalog.keeping_rules)} keeping rules"
    )
    return 0


def _schema(args: argparse.Namespace) -> int:
    print(json.dumps(RecipeFile.model_json_schema(), indent=2))
    return 0


def _seed(args: argparse.Namespace) -> int:
    data_dir: Path = args.data_dir
    catalog = _load_or_report(data_dir)
    if catalog is None:
        return 1
    try:
        with Session(make_engine()) as session, session.begin():
            report = sync_catalog(session, catalog, FastEmbedEmbedder())
    except OperationalError as exc:
        return _database_error(exc)
    print(
        f"{data_dir}: synced — {report.inserted} inserted, {report.updated} updated, "
        f"{report.deleted} deleted, {report.unchanged} unchanged, {report.embedded} embedded"
    )
    return 0


def _search(args: argparse.Namespace) -> int:
    embedder = FastEmbedEmbedder() if args.query and args.query.strip() else None
    try:
        with Session(make_engine()) as session:
            hits = search_recipes(
                session,
                args.query,
                meal_slot=args.slot,
                min_fridge_days=args.min_fridge_days,
                freezable=args.freezable,
                require_vegetables=args.veg,
                limit=args.limit,
                embedder=embedder,
            )
    except OperationalError as exc:
        return _database_error(exc)
    if not hits:
        print("no matching recipes")
        return 0
    for hit in hits:
        r = hit.recipe
        score = "" if hit.score is None else f"[{hit.score:.3f}] "
        print(
            f"{score}{r.name} ({r.slug}) — {', '.join(r.meal_slots)}; "
            f"active {r.active_minutes} min, total {r.total_minutes} min; "
            f"keeps {r.fridge_days} day(s), {'freezable' if r.freezable else 'not freezable'}; "
            f"{'with' if r.has_vegetables else 'no'} vegetables"
        )
    return 0


def _check_plan(args: argparse.Namespace) -> int:
    plan_path: Path = args.plan
    try:
        plan = MealPlan.model_validate_json(plan_path.read_bytes())
    except OSError as exc:
        print(f"{plan_path}: cannot read: {exc.strerror or exc}", file=sys.stderr)
        return 1
    except ValidationError as exc:
        print(f"{plan_path}: {exc.error_count()} error(s)", file=sys.stderr)
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            print(f"  - {loc}: {err['msg']}" if loc else f"  - {err['msg']}", file=sys.stderr)
        return 1

    catalog = _load_or_report(args.data_dir)
    if catalog is None:
        return 1
    violations = check_plan(plan, {r.slug: r for r in catalog.recipes})
    if violations:
        print(f"{plan_path}: {len(violations)} violation(s)", file=sys.stderr)
        for violation in violations:
            print(f"  - [{violation.code}] {violation.message}", file=sys.stderr)
        return 1
    print(f"{plan_path}: OK — {plan.days} days, {len(plan.meals)} meals")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meal-prep")
    groups = parser.add_subparsers(dest="group", required=True)

    recipes = groups.add_parser("recipes", help="recipe knowledge base")
    commands = recipes.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="validate the recipe YAML files")
    validate.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"directory with the recipe YAML files (default: {DEFAULT_DATA_DIR})",
    )
    validate.set_defaults(handler=_validate)

    schema = commands.add_parser("schema", help="print the JSON Schema of recipes.yaml")
    schema.set_defaults(handler=_schema)

    seed = commands.add_parser("seed", help="sync the recipe YAML files into the database")
    seed.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"directory with the recipe YAML files (default: {DEFAULT_DATA_DIR})",
    )
    seed.set_defaults(handler=_seed)

    search = commands.add_parser("search", help="search recipes in the database")
    search.add_argument("query", nargs="?", help="free-text query; ranks by semantic similarity")
    search.add_argument("--slot", type=MealSlot, choices=list(MealSlot), help="meal slot")
    search.add_argument(
        "--min-fridge-days", type=int, help="keeps in the fridge at least this many days"
    )
    search.add_argument(
        "--freezable",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="only freezable (--freezable) or non-freezable (--no-freezable) recipes",
    )
    search.add_argument("--veg", action="store_true", help="only recipes with vegetables")
    search.add_argument("--limit", type=int, default=10, help="maximum results (default: 10)")
    search.set_defaults(handler=_search)

    plans = groups.add_parser("plans", help="meal plans")
    plan_commands = plans.add_subparsers(dest="command", required=True)

    check = plan_commands.add_parser("check", help="check a plan JSON file against the guardrails")
    check.add_argument("plan", type=Path, metavar="PLAN_JSON", help="plan JSON file")
    check.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"directory with the recipe YAML files (default: {DEFAULT_DATA_DIR})",
    )
    check.set_defaults(handler=_check_plan)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code: int = args.handler(args)
    return code


if __name__ == "__main__":
    sys.exit(main())

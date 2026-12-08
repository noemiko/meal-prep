"""Command-line entry point: ``meal-prep``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from meal_prep.recipes import DEFAULT_DATA_DIR, CatalogError, RecipeFile, load_catalog


def _validate(args: argparse.Namespace) -> int:
    data_dir: Path = args.data_dir
    try:
        catalog = load_catalog(data_dir)
    except CatalogError as exc:
        print(f"{data_dir}: {len(exc.errors)} error(s)", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(
        f"{data_dir}: OK — {len(catalog.recipes)} recipes, "
        f"{len(catalog.ingredients)} ingredients, {len(catalog.keeping_rules)} keeping rules"
    )
    return 0


def _schema(args: argparse.Namespace) -> int:
    print(json.dumps(RecipeFile.model_json_schema(), indent=2))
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

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code: int = args.handler(args)
    return code


if __name__ == "__main__":
    sys.exit(main())

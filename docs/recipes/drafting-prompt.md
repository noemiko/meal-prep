# Drafting new recipes

Recipes in `data/recipes/recipes.yaml` are drafted with an LLM using the prompt below, then reviewed by hand
with the checklist at the end. The YAML files are the source of truth; the database is rebuilt from them.

Before drafting, give the LLM these files as context:

- `docs/recipes/recipe.schema.json`: JSON Schema of `recipes.yaml`. Regenerate it after model changes with
  `uv run meal-prep recipes schema > docs/recipes/recipe.schema.json`.
- `data/recipes/ingredients.yaml`: the ingredient vocabulary (slugs, base units, grams per piece).
- `data/recipes/keeping_rules.yaml`: recipe category → how many days a cooked meal keeps, and whether it freezes.
- Optionally `data/recipes/recipes.yaml`, so it avoids duplicates and copies the style.

## Prompt

```text
You are drafting recipes for a meal-prep app. The user shops once a week and cooks in one batch
session, then eats breakfast, lunch and dinner from the fridge (or freezer) over the following days.

Write {N} new recipes for {MEAL SLOTS / THEME} as YAML items under the top-level `recipes:` list,
conforming exactly to the attached JSON Schema (recipe.schema.json). Output only YAML.

Rules:
1. Simple, everyday home cooking that a busy person would actually make. Common supermarket
   ingredients only.
2. `active_minutes` = hands-on time and must be <= 30. `total_minutes` = active plus passive time
   (simmering, baking, soaking, chilling) and must be >= active_minutes. Be honest: chopping, frying
   and assembling count as active time.
3. English only. `slug` is kebab-case and unique; `name` is short; `description` is one sentence.
4. Ingredients: every `ingredient` must be a slug from the attached ingredients.yaml. Use its
   `base_unit` (g, ml, tsp), or `piece` only when the entry has `grams_per_piece`. Use metric
   quantities sized for the stated `servings`. If an ingredient is missing from the vocabulary,
   list it separately at the end as a proposed vocabulary entry (slug, name, category, base_unit,
   grams_per_piece for countable items, pantry_staple for salt/oil/spices/sauces) instead of
   inventing a slug silently.
5. `category` must be one of the keys in keeping_rules.yaml and must describe how the cooked dish
   honestly keeps, not what it is called: any fish or seafood dish -> fish_dish; salads built on
   raw leaves -> leafy_salad; pasta/grain/noodle salads -> grain_salad; soups, stews, chilis ->
   soup_stew; cooked dishes whose main protein is poultry or meat -> poultry_dish / meat_dish;
   other cooked vegetarian mains -> vegetarian_cooked; egg-based dishes -> egg_dish; soaked
   breakfasts -> overnight_breakfast; baked or pan-cooked breakfast goods -> baked_breakfast;
   things assembled and eaten straight away -> no_cook_assembly.
6. Every lunch and dinner recipe includes at least one ingredient whose vocabulary category is
   `vegetable` (garlic and ginger do not count).
7. Prefer batch-friendly dishes: they reheat or eat cold well, scale to 3-6 servings, and ideally
   keep for several days or freeze. Note in the steps how to store or reheat when it matters.
8. `meal_slots` lists every slot the dish genuinely suits (breakfast, lunch, dinner).
9. Steps are short imperative sentences, 2-5 of them, with oven temperatures in °C and times in
   minutes.
10. `tags` are lowercase kebab-case words useful for search, e.g. batch-friendly,
    freezer-friendly, vegetarian, vegan, high-protein, one-pan, one-pot, no-cook, quick, lunchbox,
    oven, stir-fry, soup, pasta, cold.
```

## Review checklist

Review every drafted recipe before it is merged:

- [ ] **Times are realistic.** Active time includes all chopping and stirring; it is no more than 30 minutes and
      matches the steps. Total time includes oven, simmering and soaking time.
- [ ] **Quantities fit the servings.** Roughly 100–150 g raw meat or fish, 60–80 g dry pasta or rice, and at least
      80–150 g vegetables per lunch or dinner serving. Spices and oil are in proportion.
- [ ] **Category is honest about how it keeps.** Fish is `fish_dish` even when it is in a salad, leafy salads are
      `leafy_salad`, and a dish that goes soggy or unsafe sooner than its category's `fridge_days` gets a stricter
      category or is dropped.
- [ ] **Lunch and dinner include vegetables.** An ingredient from the `vegetable` category is used in a real amount.
- [ ] **Units and vocabulary.** Every slug exists in `ingredients.yaml` and every unit is allowed. New vocabulary
      entries have a sensible `base_unit`, `grams_per_piece` for countable items and `pantry_staple` for staples.
- [ ] **Steps can be followed.** Someone can cook the dish from the steps alone, in the order given.
- [ ] **You would actually cook it.**

Then run:

```bash
uv run meal-prep recipes validate            # schema, vocabulary, units, keeping rules
uv run pytest tests/recipes/test_corpus.py   # corpus size and coverage guards
uv run meal-prep recipes seed                # sync into the database
```

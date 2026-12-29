"""
Standalone photo recipe importer — called by the "Import Recipe from Photo"
GitHub Actions workflow.

The browser compresses a phone photo of a printed cookbook/magazine page,
uploads it to recipe_images/ via the GitHub Contents API, then dispatches this
workflow. This script sends the photo to the Gemini vision API (free tier,
no credit card), asks it to read the recipe and return it as structured
JSON, writes _recipes/<slug>.md, and renames the photo to match the slug.

Usage:
  python config/tools/importer/photo_import.py --image photo-import-123.jpg --tags "chicken quick" --untried true

Requires the GEMINI_API_KEY env var (GitHub Actions secret).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent  # config/tools/importer/photo_import.py → repo root
sys.path.insert(0, str(REPO_ROOT / "config" / "tools"))
from measurements import normalize_items, normalize_text  # noqa: E402
from notes import normalize_note_items  # noqa: E402
from recipe_frontmatter import render_recipe_markdown  # noqa: E402

# Recipe extraction models, best free-tier fit first. The Flash-Lite models
# support image and PDF input and have the largest free limits (15 RPM,
# 250K input TPM, 500 requests per day). Gemini 3.6 Flash is a last-resort
# fallback: it is smarter but the free tier allows only ~5 RPM / 20 per day.
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash"]
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Transient Gemini errors: retry the same model, then fall back to the next.
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3

PROMPT = """You are a recipe digitization assistant. A recipe document is attached: a photo of a printed cookbook or magazine page, or a PDF of a recipe web page or printed recipe. Read the recipe carefully and return ONLY valid JSON with exactly these fields:
- "title": the recipe name (string)
- "description": a short one-to-two sentence "what/why" description of the dish, written like a friendly cookbook intro (string)
- "yield": how many servings it makes, e.g. "4 servings" (string; use null if not stated)
- "prep_time": prep time as printed, e.g. "15 minutes" (string; use null if not stated)
- "cook_time": cook time as printed (string; use null if not stated)
- "total_time": total time as printed (string; use null if not stated)
- "notes": every recipe note, tip, storage instruction, substitution, and numbered note printed on the page, each as its own list item (array of strings); use [] only when no notes are present
- "tags": 2 to 4 short lowercase keywords (array of strings)
- "ingredients": each ingredient exactly as printed, one per list item, keeping quantities and units as written (array of strings); preserve section headings as strings beginning with "### "
- "directions": each numbered step as its own list item, cleaned of leading numbers and formatting but keeping all detail (array of strings); preserve section headings as strings beginning with "### "

Rules:
- Keep teaspoons, tablespoons and cups as written - do not convert them to millilitres. Convert pounds and ounces to rounded metric, fluid ounces to mL, and inches to cm. Convert Fahrenheit to Celsius, rounded to the nearest 5°C. Use Australian terms (for example coriander, not cilantro; yoghurt; plain flour; bicarbonate of soda; capsicum; spring onion; thickened cream) and write "salt" instead of "cooking salt" or "kosher salt". Do not include Fahrenheit or inches in the output.
- Ignore page furniture: page numbers, cookbook title, chapter headings, headers, footers, photo captions, decorative text, website/blog text. Do not ignore recipe notes or tips; capture them in the notes field.
- Keep sub-sections of the recipe as separate list items beginning with "### ", never as checkbox ingredients or numbered steps.
- Return raw JSON only — no markdown fences, no commentary."""


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[-\s]+", "-", text).strip("-")
    return text


def mime_for(path: Path) -> str:
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".pdf": "application/pdf",
    }.get(path.suffix.lower(), "image/jpeg")


def call_gemini(image_path: Path, api_key: str) -> dict:
    """Send the photo to Gemini vision and return the parsed JSON recipe."""
    image_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": PROMPT},
                    {"inline_data": {"mime_type": mime_for(image_path), "data": image_b64}},
                ]
            }
        ],
        "generationConfig": {"response_mime_type": "application/json", "temperature": 0.2},
    }
    last_error = None
    for model in GEMINI_MODELS:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                resp = requests.post(
                    API_URL.format(model=model), params={"key": api_key}, json=payload, timeout=120
                )
                resp.raise_for_status()
                data = resp.json()
                try:
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError, TypeError):
                    raise RuntimeError(f"Gemini returned no text: {json.dumps(data)[:500]}")
                text = text.strip()
                # Defensive: strip markdown code fences if the model adds them.
                if text.startswith("```"):
                    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
                    text = re.sub(r"\s*```$", "", text).strip()
                parsed = json.loads(text)
                if not isinstance(parsed, dict):
                    raise RuntimeError("Gemini response was not a JSON object")
                return parsed
            except requests.exceptions.HTTPError as e:
                last_error = e
                status = e.response.status_code if e.response is not None else None
                if status in TRANSIENT_STATUSES:
                    if attempt < MAX_ATTEMPTS:
                        wait = 4 * attempt
                        print(
                            f"Model {model} returned HTTP {status}; "
                            f"retrying in {wait}s (attempt {attempt}/{MAX_ATTEMPTS})…",
                            file=sys.stderr,
                        )
                        time.sleep(wait)
                        continue
                    print(
                        f"Model {model} still returned HTTP {status} after "
                        f"{MAX_ATTEMPTS} attempts; trying next model…",
                        file=sys.stderr,
                    )
                    break
                if status in (400, 404):
                    print(f"Model {model} failed (HTTP {status}); trying next model…", file=sys.stderr)
                    break
                raise
            except (requests.ConnectionError, requests.Timeout) as e:
                last_error = e
                if attempt < MAX_ATTEMPTS:
                    wait = 4 * attempt
                    print(
                        f"Model {model} network error: {e}; "
                        f"retrying in {wait}s (attempt {attempt}/{MAX_ATTEMPTS})…",
                        file=sys.stderr,
                    )
                    time.sleep(wait)
                    continue
                print(f"Model {model} network error: {e}; trying next model…", file=sys.stderr)
                break
            except (requests.RequestException, ValueError, RuntimeError) as e:
                last_error = e
                print(f"Model {model} failed: {e}", file=sys.stderr)
                break
    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")


def as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.splitlines() if v.strip()]
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def derive_times(data: dict) -> None:
    from time_utils import derive_times as _derive_times
    data.update(_derive_times(data))


def unique_slug(title: str) -> str:
    """Slug the title, appending -2, -3… if the recipe file already exists."""
    slug = slugify(title) or "recipe"
    recipes_dir = REPO_ROOT / "_recipes"
    candidate, n = slug, 2
    while (recipes_dir / f"{candidate}.md").exists():
        candidate = f"{slug}-{n}"
        n += 1
    return candidate


def main():
    parser = argparse.ArgumentParser(description="Import a recipe from a photo via Gemini vision")
    parser.add_argument("--image", required=True, help="photo filename inside recipe_images/")
    parser.add_argument("--tags", default="")
    parser.add_argument("--untried", default="true", choices=("true", "false"))
    args = parser.parse_args()
    untried = args.untried.lower() == "true"

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY env var is not set", file=sys.stderr)
        sys.exit(1)

    image_arg = args.image.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.(jpg|jpeg|png|webp)", image_arg):
        print(f"ERROR: invalid image filename: {args.image}", file=sys.stderr)
        sys.exit(1)
    image_path = REPO_ROOT / "recipe_images" / image_arg
    if not image_path.is_file():
        print(f"ERROR: photo not found at recipe_images/{image_arg}", file=sys.stderr)
        sys.exit(1)
    if image_path.stat().st_size > 19 * 1024 * 1024:
        print("ERROR: photo is too large (Gemini accepts up to 20 MB)", file=sys.stderr)
        sys.exit(1)

    print(f"Reading photo recipe_images/{image_arg} with Gemini vision…")
    try:
        data = call_gemini(image_path, api_key)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    title = normalize_text(str(data.get("title") or "").strip()) or "Untitled Recipe"
    derive_times(data)
    print(f"Read: {title}")

    ingredients = normalize_items(as_list(data.get("ingredients")))
    directions = normalize_items(as_list(data.get("directions")))
    notes = normalize_note_items(normalize_items(as_list(data.get("notes"))))
    if not ingredients or not directions:
        print("ERROR: Gemini did not return ingredients/directions; nothing to import", file=sys.stderr)
        sys.exit(1)

    slug = unique_slug(title)

    user_tags = [t.strip() for t in args.tags.split() if t.strip()]
    gemini_tags = [str(t).strip().lower() for t in as_list(data.get("tags"))]
    all_tags = sorted(set(gemini_tags + user_tags + ["to_check"]))

    # Rename the uploaded photo to match the recipe slug (the commit step
    # picks up the rename together with the new .md file).
    final_image = f"{slug}.jpg"
    final_image_path = REPO_ROOT / "recipe_images" / final_image
    if final_image_path != image_path:
        if final_image_path.exists():
            final_image_path.unlink()
        image_path.rename(final_image_path)
        print(f"Photo renamed: recipe_images/{final_image}")

    fm = {
        "date_added": date.today(),
        "layout": "recipe",
        "title": title,
        "image": final_image,
        "original_url": None,
        "tags": all_tags,
        "ingredients": ingredients,
        "directions": directions,
        "notes": notes,
    }
    if untried:
        fm["untried"] = True

    for key in ("description", "yield", "prep_time", "cook_time", "total_time"):
        value = str(data.get(key) or "").strip()
        if value:
            fm[key] = normalize_text(value) if key == "description" else value

    out_path = REPO_ROOT / "_recipes" / f"{slug}.md"
    out_path.write_text(render_recipe_markdown(fm), encoding="utf-8")
    print(f"Written: _recipes/{slug}.md")


if __name__ == "__main__":
    main()

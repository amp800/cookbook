"""
Standalone PDF recipe importer — called by the "Import Recipe from PDF" GitHub
Actions workflow.

The browser uploads a "print to PDF" file to recipe_images/ via the GitHub
Contents API, then dispatches this workflow. The PDF is sent to the Gemini API
(same model and prompt as photo import), which reads the recipe and returns
structured JSON. The script writes _recipes/<slug>.md; the workflow then
removes the temporary PDF.

Usage:
  python config/tools/importer/pdf_import.py --pdf pdf-import-123.pdf --tags "chicken quick" --untried true

Requires the GEMINI_API_KEY env var (GitHub Actions secret).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "config" / "tools"))
from measurements import normalize_items, normalize_text  # noqa: E402
from notes import normalize_note_items  # noqa: E402
from recipe_frontmatter import render_recipe_markdown  # noqa: E402
from photo_import import as_list, call_gemini, derive_times, unique_slug  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Import a recipe from a PDF via Gemini")
    parser.add_argument("--pdf", required=True, help="PDF filename inside recipe_images/")
    parser.add_argument("--tags", default="")
    parser.add_argument("--untried", default="true", choices=("true", "false"))
    args = parser.parse_args()
    untried = args.untried.lower() == "true"

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY env var is not set", file=sys.stderr)
        sys.exit(1)

    pdf_arg = args.pdf.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.pdf", pdf_arg):
        print(f"ERROR: invalid PDF filename: {args.pdf}", file=sys.stderr)
        sys.exit(1)
    pdf_path = REPO_ROOT / "recipe_images" / pdf_arg
    if not pdf_path.is_file():
        print(f"ERROR: PDF not found at recipe_images/{pdf_arg}", file=sys.stderr)
        sys.exit(1)
    pdf_size = pdf_path.stat().st_size
    if pdf_size == 0:
        print("ERROR: PDF is empty", file=sys.stderr)
        sys.exit(1)
    if pdf_size > 19 * 1024 * 1024:
        print("ERROR: PDF is too large (Gemini accepts up to 20 MB)", file=sys.stderr)
        sys.exit(1)

    print(f"Reading PDF recipe_images/{pdf_arg} with Gemini…")
    try:
        data = call_gemini(pdf_path, api_key)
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

    fm = {
        "date_added": date.today(),
        "layout": "recipe",
        "title": title,
        "image": "",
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

#!/usr/bin/env python3
"""Pre-push consistency checks for the static site (no API keys or private transcripts required).

    python3 scripts/check_site.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def page_name(clip_id: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", clip_id.lower()).strip("-")


def main() -> None:
    errors: list[str] = []

    # 1. Validate all JSON files in _data/
    data: dict[str, object] = {}
    for path in sorted((ROOT / "_data").glob("*.json")):
        try:
            data[path.stem] = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in _data/{path.name}: {exc}")

    # 2. Check _posts/ slugs, duplicates, episode_index, and OG images
    post_files = sorted((ROOT / "_posts").glob("*.md"))
    slugs: list[str] = []
    for path in post_files:
        match = re.match(r"\d{4}-\d{2}-\d{2}-(.+)\.md$", path.name)
        if match:
            slugs.append(match.group(1))
    seen: set[str] = set()
    dupes = sorted({slug for slug in slugs if slug in seen or seen.add(slug)})
    if dupes:
        errors.append(f"Duplicate post slugs: {dupes}")

    episode_index = data.get("episode_index")
    if isinstance(episode_index, list):
        index_slugs = {item["slug"] for item in episode_index if isinstance(item, dict) and "slug" in item}
        missing_in_index = sorted(set(slugs) - index_slugs)
        extra_in_index = sorted(index_slugs - set(slugs))
        if missing_in_index:
            errors.append(f"Posts missing from _data/episode_index.json (run build_site_data.py): {missing_in_index}")
        if extra_in_index:
            errors.append(f"Stale entries in _data/episode_index.json (run build_site_data.py): {extra_in_index}")

    for slug in slugs:
        if not (ROOT / "images" / "og" / f"{slug}.jpg").exists():
            errors.append(f"Missing episode OG image (run build_og_images.py): images/og/{slug}.jpg")

    # 3. Check _config.yml actors vs images/actors/s/ thumbnails
    config_text = (ROOT / "_config.yml").read_text(encoding="utf-8-sig")
    actor_images = sorted(set(re.findall(r"image_url:\s*/images/actors/(\S+)", config_text)))
    for img in actor_images:
        if not (ROOT / "images" / "actors" / img).exists():
            errors.append(f"Missing original actor image: images/actors/{img}")
        if not (ROOT / "images" / "actors" / "s" / img).exists():
            errors.append(f"Missing actor thumbnail (run build_actor_thumbs.py): images/actors/s/{img}")

    # 4. Check _guests/ pages match _data/guests.json
    guests_data = data.get("guests")
    if isinstance(guests_data, dict):
        for guest_id in guests_data:
            if not (ROOT / "_guests" / f"{guest_id}.md").exists():
                errors.append(f"Missing guest page (run build_site_data.py): _guests/{guest_id}.md")

    # 5. Ensure hidden chapter questions do not have published _clips/*.md pages
    chapter_questions = data.get("chapter_questions")
    if isinstance(chapter_questions, dict):
        for slug, questions in chapter_questions.items():
            if not isinstance(questions, list):
                continue
            for idx, question in enumerate(questions, 1):
                if isinstance(question, dict) and question.get("hidden"):
                    clip_file = ROOT / "_clips" / f"{page_name(f'{slug}.c{idx}')}.md"
                    if clip_file.exists():
                        errors.append(
                            f"Hidden question still has clip page (run build_clip_pages.py): {clip_file.relative_to(ROOT)}"
                        )

    if errors:
        print("Site consistency check failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)

    print(f"Site consistency check passed ({len(slugs)} posts, {len(actor_images)} actor images).")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate a private D1 import file from local proofread transcripts."""
from __future__ import annotations

import json
from pathlib import Path
import re
import secrets
from collections import Counter


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
TRANSCRIPTS = ROOT / "transcripts"
OUTPUT = HERE / "import.sql"
VECTOR_DOCUMENTS = HERE / "vector-documents.json"
AUDIO_MIGRATION = HERE / "audio-migration.sql"
METADATA_MIGRATION = HERE / "metadata-migration.sql"
BATCH_SIZE = 5
DICTIONARY_BATCH_SIZE = 20
CHUNK_CHARS = 800
SHORT_SEGMENT_TERMS = ("AI", "読書", "映画", "漫画", "音楽", "仕事", "旅行")


def quote(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\x00", "").replace("'", "''") + "'"


def chunks(segments: list[dict]):
    chunk = []
    for segment in segments:
        if chunk and (segment.get("part", 1) != chunk[0].get("part", 1)
                      or sum(len(item["text"]) for item in chunk) >= CHUNK_CHARS):
            yield chunk
            # Keep 1-segment overlap within the same audio part so topic transitions across boundaries stay searchable.
            overlap = [chunk[-1]] if len(chunk) > 1 and segment.get("part", 1) == chunk[0].get("part", 1) else []
            chunk = overlap
        chunk.append(segment)
    if chunk:
        yield chunk


def speaker_turns(chunk: list[dict], identities: dict) -> str:
    """Store each turn's codepoint length, confirmed name, and start time."""
    turns = []
    for segment in chunk:
        # Keep search chunks stable while retaining changes of voice inside an ASR segment.
        pieces = segment.get("speaker_segments") or [segment]
        if "".join(piece["text"] for piece in pieces) != segment["text"]:
            raise ValueError("speaker_segments must preserve the complete segment text")
        for index, piece in enumerate(pieces):
            identity = identities.get(piece.get("speaker"), {})
            name = identity.get("name") if identity.get("status") == "confirmed" else None
            turn = [len(piece["text"]), name, float(piece["start"])]
            if segment.get("speaker_segments"):
                # ASR segments are joined by a space; pieces within one segment are not.
                turn.append(1 if index == len(pieces) - 1 else 0)
            turns.append(turn)
    return json.dumps(turns, ensure_ascii=False, separators=(",", ":"))


def frontmatter(source: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}:\s*(.*)$", source, re.MULTILINE)
    return match.group(1).strip().strip('"') if match else ""


def parse_chapters(body: str) -> list[tuple[int, int, str]]:
    """Extract (part_1based, start_seconds, heading_title) from ## HH:MM:SS headings."""
    chapters: list[tuple[int, int, str]] = []
    part = 1
    for heading in re.findall(r"^##\s+(.+)$", body, re.MULTILINE):
        m = re.match(r"^(\d{1,2}):(\d{2}):(\d{2})\s+(.+)$", heading.strip())
        if not m:
            continue
        start = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if chapters and start < chapters[-1][1] and chapters[-1][0] == part:
            part += 1
        title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(4)).strip()
        chapters.append((part, start, title))
    return chapters


def chapter_at(chapters: list[tuple[int, int, str]], part: int, start: float) -> str:
    found = ""
    for ch_part, ch_start, ch_title in chapters:
        if ch_part == part and ch_start <= start:
            found = ch_title
    return found


def hms_to_seconds(value: str) -> int:
    parts = [int(p) for p in str(value).split(":") if p.isdigit()]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] if parts else 0


def headline_question_entries(source: str) -> list[dict]:
    front = source.split("---", 2)[1] if "---" in source else ""
    found: list[dict] = []
    current: dict = {}
    in_q = False
    for line in front.splitlines():
        if line.startswith("questions:"):
            in_q = True
            continue
        if in_q:
            if line and not line.startswith(" "):
                break
            if line.startswith("  - "):
                if current.get("text"):
                    found.append(current)
                current = {}
                kv = line[4:].split(":", 1)
                if len(kv) == 2:
                    current[kv[0].strip()] = kv[1].strip().strip("\"'")
            elif line.startswith("    "):
                kv = line.strip().split(":", 1)
                if len(kv) == 2:
                    current[kv[0].strip()] = kv[1].strip().strip("\"'")
    if current.get("text"):
        found.append(current)
    return found


def load_chapter_question_entries() -> dict[str, list[dict]]:
    path = ROOT / "_data" / "chapter_questions.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        slug: [q for q in qs if isinstance(q, dict) and not q.get("hidden") and q.get("text")]
        for slug, qs in raw.items()
    }


def clean_notes(body: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body)
    text = re.sub(r"https?://\S+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    cache_version = secrets.token_hex(16)
    manifest = json.loads((TRANSCRIPTS / "manifest.json").read_text(encoding="utf-8"))
    manifest_posts = {episode["post"] for episode in manifest["episodes"]}
    chapter_q_map = load_chapter_question_entries()
    rows = []
    segment_contexts = []
    question_documents = []
    segment_keys = set()
    episode_audio = {}
    episode_rows = []
    episode_vector_texts = {}
    for episode in manifest["episodes"]:
        path = TRANSCRIPTS / "proofread" / f"Ep{episode['id']}.json"
        if not path.exists():
            continue
        transcript = json.loads(path.read_text(encoding="utf-8"))
        post = (ROOT / episode["post"]).read_text(encoding="utf-8-sig")
        match = re.search(r"^audio_url:\s*(.+)$", post, re.MULTILINE)
        spotify_ids = [value.strip() for value in match.group(1).split(",")] if match else []
        assert spotify_ids, f"audio_url not found: {episode['post']}"
        episode_audio[episode["id"]] = spotify_ids
        slug = re.sub(r"^\d{4}-\d{2}-\d{2}-|\.md$", "", Path(episode["post"]).name)
        body = post.split("---", 2)[-1]
        chapters = parse_chapters(body)
        q_entries = headline_question_entries(post) + chapter_q_map.get(slug, [])
        questions = [q["text"] for q in q_entries]
        for q_idx, q in enumerate(q_entries, 1):
            question_documents.append({
                "id": f"q:{episode['id']}:{q_idx}",
                "text": f"{episode['title']} | {q['text']}",
                "metadata": {
                    "kind": "question",
                    "episode": episode["id"],
                    "part": int(q.get("part") or 1),
                    "start": hms_to_seconds(q.get("time", "0")),
                },
            })
        show_notes_with_q = (body + "\n" + "\n".join(questions)) if questions else body
        actor_block = re.search(r"^actor_ids:\s*\n((?:\s+- .+\n?)+)", post, re.MULTILINE)
        actors = ", ".join(re.findall(r"^\s+-\s+(.+)$", actor_block.group(1), re.MULTILINE)) if actor_block else ""
        episode_rows.append((
            episode["id"], episode["title"], slug, frontmatter(post, "description"),
            show_notes_with_q, episode["date"][:10], actors,
        ))
        episode_vector_texts[episode["id"]] = "\n".join(filter(None, [
            episode["title"],
            frontmatter(post, "description"),
            " / ".join(questions),
            clean_notes(body),
        ]))[:2000]
        for chunk_id, chunk in enumerate(chunks(transcript["segments"])):
            key = (episode["id"], chunk_id)
            assert key not in segment_keys, f"duplicate segment: {key}"
            segment_keys.add(key)
            identities = transcript.get("speaker_identities", {})
            names = []
            for piece in (piece for segment in chunk
                          for piece in (segment.get("speaker_segments") or [segment])):
                identity = identities.get(piece.get("speaker"), {})
                name = identity.get("name") if identity.get("status") == "confirmed" else None
                if name and name not in names:
                    names.append(name)
            speaker_name = " / ".join(names) if names else None
            part_num = int(chunk[0].get("part", 1))
            chunk_start = float(chunk[0]["start"])
            ch_title = chapter_at(chapters, part_num, chunk_start)
            chunk_text = " ".join(segment["text"] for segment in chunk)
            context_prefix = " | ".join(filter(None, [episode["title"], ch_title, speaker_name]))
            segment_contexts.append(f"{context_prefix}\n{chunk_text}" if context_prefix else chunk_text)
            rows.append((
                episode["id"], episode["title"], episode["post"],
                spotify_ids[min(part_num - 1, len(spotify_ids) - 1)],
                part_num, chunk_id,
                chunk_start, float(chunk[-1]["end"]),
                speaker_name,
                chunk_text,
                speaker_turns(chunk, identities),
            ))

    for post_path in sorted((ROOT / "_posts").glob("[0-9]*.md")):
        relative = post_path.relative_to(ROOT).as_posix()
        if relative in manifest_posts:
            continue
        post = post_path.read_text(encoding="utf-8-sig")
        slug = re.sub(r"^\d{4}-\d{2}-\d{2}-|\.md$", "", post_path.name)
        body = post.split("---", 2)[-1]
        q_entries = headline_question_entries(post) + chapter_q_map.get(slug, [])
        questions = [q["text"] for q in q_entries]
        show_notes_with_q = (body + "\n" + "\n".join(questions)) if questions else body
        actor_block = re.search(r"^actor_ids:\s*\n((?:\s+- .+\n?)+)", post, re.MULTILINE)
        actors = ", ".join(re.findall(r"^\s+-\s+(.+)$", actor_block.group(1), re.MULTILINE)) if actor_block else ""
        title = frontmatter(post, "title")
        desc = frontmatter(post, "description")
        episode_rows.append((
            slug, title, slug, desc,
            show_notes_with_q, frontmatter(post, "date")[:10], actors,
        ))
        episode_vector_texts[slug] = "\n".join(filter(None, [
            title, desc, " / ".join(questions), clean_notes(body),
        ]))[:2000]

    assert rows, "no proofread transcript segments found"
    assert len({row[0] for row in episode_rows}) == len(episode_rows), "duplicate episode id"

    with OUTPUT.open("w", encoding="utf-8", newline="\n") as output:
        output.write((HERE / "schema.sql").read_text(encoding="utf-8") + "\n")
        columns = "episode,title,post,spotify_id,part,segment_id,start,end,speaker,text,speaker_turns"
        for index in range(0, len(rows), BATCH_SIZE):
            values = ",\n".join("(" + ",".join(map(quote, row)) + ")" for row in rows[index:index + BATCH_SIZE])
            output.write(f"INSERT INTO segments ({columns}) VALUES\n{values};\n")
        output.write("INSERT OR IGNORE INTO episode_speakers (episode, speaker) SELECT DISTINCT episode, speaker FROM segments WHERE speaker IS NOT NULL;\n")
        for term in SHORT_SEGMENT_TERMS:
            pattern = f"%{term}%"
            output.write(
                "INSERT INTO short_segment_hits (term, ordinal, segment_rowid) "
                f"SELECT {quote(term)}, row_number() OVER (ORDER BY rowid), rowid "
                f"FROM (SELECT rowid FROM segments WHERE text LIKE {quote(pattern)} ORDER BY rowid LIMIT 200);\n"
            )
        output.write("INSERT INTO segments_fts(segments_fts) VALUES('rebuild');\n")
    with AUDIO_MIGRATION.open("w", encoding="utf-8", newline="\n") as output:
        output.write("ALTER TABLE segments ADD COLUMN spotify_id TEXT;\n")
        for episode, spotify_ids in episode_audio.items():
            for part, spotify_id in enumerate(spotify_ids, 1):
                output.write(
                    f"UPDATE segments SET spotify_id={quote(spotify_id)} "
                    f"WHERE episode={quote(episode)} AND part={part};\n"
                )
        output.write("SELECT count(*) AS missing_spotify_ids FROM segments WHERE spotify_id IS NULL;\n")
    aliases = []
    for line in (TRANSCRIPTS / "glossary.yml").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and ":" in line:
            term, replacement = line.split(":", 1)
            aliases.append((term.strip(), replacement.strip()))
    vocabulary = Counter(
        token.lower()
        for text in [*(row[9] for row in rows), *(" ".join((row[1], row[3], row[4])) for row in episode_rows)]
        for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+#-]{1,31}", text)
    )
    vocabulary_rows = [row for row in vocabulary.most_common() if row[1] >= 2]
    with METADATA_MIGRATION.open("w", encoding="utf-8", newline="\n") as output:
        output.write("DROP TABLE IF EXISTS episodes_fts;\nDROP TABLE IF EXISTS episodes;\nDROP TABLE IF EXISTS search_aliases;\nDROP TABLE IF EXISTS search_vocabulary;\n")
        output.write("CREATE TABLE episodes (id TEXT PRIMARY KEY,title TEXT NOT NULL,slug TEXT NOT NULL,description TEXT NOT NULL,show_notes TEXT NOT NULL,published_at TEXT NOT NULL,actors TEXT NOT NULL);\n")
        output.write("CREATE VIRTUAL TABLE episodes_fts USING fts5(title,description,show_notes,content='episodes',content_rowid='rowid',tokenize='trigram');\n")
        output.write("CREATE TABLE search_aliases (term TEXT NOT NULL,replacement TEXT NOT NULL);\n")
        output.write("CREATE TABLE search_vocabulary (term TEXT PRIMARY KEY,frequency INTEGER NOT NULL);\n")
        output.write("CREATE TABLE IF NOT EXISTS search_cache_version (id INTEGER PRIMARY KEY CHECK (id=1), version TEXT NOT NULL);\n")
        columns = "id,title,slug,description,show_notes,published_at,actors"
        for index in range(0, len(episode_rows), BATCH_SIZE):
            values = ",\n".join("(" + ",".join(map(quote, row)) + ")" for row in episode_rows[index:index + BATCH_SIZE])
            output.write(f"INSERT INTO episodes ({columns}) VALUES\n{values};\n")
        if aliases:
            for index in range(0, len(aliases), DICTIONARY_BATCH_SIZE):
                values = ",\n".join("(" + ",".join(map(quote, row)) + ")" for row in aliases[index:index + DICTIONARY_BATCH_SIZE])
                output.write(f"INSERT INTO search_aliases (term,replacement) VALUES\n{values};\n")
        for index in range(0, len(vocabulary_rows), DICTIONARY_BATCH_SIZE):
            values = ",\n".join("(" + ",".join(map(quote, row)) + ")" for row in vocabulary_rows[index:index + DICTIONARY_BATCH_SIZE])
            output.write(f"INSERT INTO search_vocabulary (term,frequency) VALUES\n{values};\n")
        # Metadata-only updates can build these indexes within the D1 free write budget.
        output.write("CREATE INDEX search_vocabulary_first_idx ON search_vocabulary(substr(term,1,1),length(term),frequency DESC);\n")
        output.write("CREATE INDEX search_vocabulary_last_idx ON search_vocabulary(substr(term,-1),length(term),frequency DESC);\n")
        output.write("INSERT INTO episodes_fts(episodes_fts) VALUES('rebuild');\n")
        output.write(
            "INSERT INTO search_cache_version (id,version) "
            f"VALUES (1,{quote(cache_version)}) ON CONFLICT(id) DO UPDATE SET version=excluded.version;\n"
        )
        output.write("SELECT count(*) AS episodes FROM episodes;\n")
    documents = [
        {"id": f"s:{row[0]}:{row[5]}", "text": ctx_text,
         "metadata": {"kind": "segment", "episode": row[0], "segment_id": row[5]}}
        for row, ctx_text in zip(rows, segment_contexts)
    ] + [
        {"id": f"e:{row[0]}", "text": episode_vector_texts[row[0]],
         "metadata": {"kind": "episode", "episode": row[0]}}
        for row in episode_rows
    ] + question_documents
    with OUTPUT.open("a", encoding="utf-8") as output:
        # Full imports already approach D1's 100k daily row-write allowance.
        # Build the vocabulary indexes separately after the next quota reset.
        metadata_sql = METADATA_MIGRATION.read_text(encoding="utf-8")
        metadata_sql = "\n".join(
            line for line in metadata_sql.splitlines()
            if not line.startswith("CREATE INDEX search_vocabulary_")
        ) + "\n"
        output.write(metadata_sql)
    VECTOR_DOCUMENTS.write_text(json.dumps(documents, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUTPUT.name}: {len(rows)} segments and {len(episode_rows)} episode metadata rows")


if __name__ == "__main__":
    main()

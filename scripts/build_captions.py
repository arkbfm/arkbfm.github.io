"""Write the listening feed's captions as a private D1 import, cloudflare-search/captions.sql.

The search Worker (cloudflare-search/worker.js, GET /api/captions) hands out one clip's lines at a time,
so the captions are never a set of static files anyone can download in one go. Only the talk inside
published questions' answer spans is written (headline questions in front matter, chapter questions in
_data/chapter_questions.json that are not hidden), so the transcript is never published whole and nothing
from a hidden question's span leaks unless another public answer covers it. The SQL holds transcript text:
it is gitignored like import.sql, never committed.

Transcript segments run about 30 seconds, too long to read along, so each is cut into short lines at
sentence ends, and long sentences at BudouX phrase boundaries (as podclip's burned-in subtitles do);
the segment's time is shared out by line length. Inside a line the phrases are joined with a zero-width
space, so the page (word-break: keep-all) wraps only between phrases, never mid-word; the files store it as "|"
(one byte instead of three).
Speakers come from the transcript's confirmed speaker_identities, shown with the performer's face: each
line takes whoever talks most during it, and "turns" marks every point where the voice changes, so
the face can switch mid-line.

    python scripts/build_captions.py        # needs: pip install budoux
    cd cloudflare-search; npx wrangler d1 execute arkbfm-search --remote --file=captions.sql
"""

import argparse
import bisect
import json
import re
import secrets
import sys
from pathlib import Path

import budoux

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_site_data import load_actors  # noqa: E402
from locate_questions import POSTS, ROOT, read_questions, split_front  # noqa: E402

OUTPUT = ROOT / "cloudflare-search" / "captions.sql"
TRANSCRIPTS = ROOT / "transcripts"
CHAPTER_QUESTIONS = ROOT / "_data" / "chapter_questions.json"
# A caption line holds at most this many characters (two lines on a phone), as in podclip.
LINE_CHARS = 26
# A leftover this short joins the line before it, unless that makes the line far too long.
TAIL_CHARS = 4
# Answers can start a few seconds before the question's time; keep a little lead-in.
MARGIN_SECONDS = 5
# A voice must talk this long to take over the speaking face (shorter turns are nods and laughs).
MIN_TURN_SECONDS = 0.7
# Past this many characters, a line closes after a phrase that ends a clause (the transcripts have
# few punctuation marks, so this is what keeps "…人も / いるかもしれない" from being cut mid-clause).
CLAUSE_CHARS = 13
CLAUSE_END = re.compile(r"(ね|よね|よ|な|けど|けれど|ので|から|って|です|ます|した|たら|ても|でしょう|じゃん)$")
# Marks where the page may wrap a line: between BudouX phrases (the page turns it into a zero-width space).
BREAK = "|"
PARSER = budoux.load_default_japanese_parser()
# D1 rows: each episode part's lines in buckets of this many seconds (the Worker reads only the buckets a
# clip touches), and one INSERT kept well under D1's 100 KB statement limit.
BUCKET_SECONDS = 300
STATEMENT_BYTES = 60_000


def seconds(value: str) -> int:
    return sum(int(part) * unit for part, unit in zip(value.split(":"), (3600, 60, 1)))


def phrases(text: str) -> list[str]:
    """BudouX phrases, minus the boundaries that would strand a bracket, a punctuation mark, or an
    English word after Japanese (the same rules as podclip's budoux_phrases)."""
    safe = []
    for phrase in PARSER.parse(text):
        if safe and (
            safe[-1][-1] in "『「（(【" or phrase[0] in "』」）)】、。，,.!?！？ー〜"
            or (re.search(r"[ぁ-んァ-ヶ一-龠]$", safe[-1]) and re.match(r"[A-Za-z]", phrase))
        ):
            safe[-1] += phrase
        else:
            safe.append(phrase)
    return safe


def split_lines(text: str) -> list[str]:
    """Short readable lines: sentence ends first, then BudouX phrases packed up to LINE_CHARS, closing
    early after a clause ending. Each line keeps BREAK between its phrases."""
    text = re.sub(r"\s+", " ", text.replace(BREAK, "｜")).strip()
    lines = []
    for sentence in re.findall(r"[^。！？!?]+[。！？!?]*", text):
        chunks, current = [], []
        for phrase in phrases(sentence.strip()):
            if current and len("".join(current) + phrase) > LINE_CHARS:
                chunks.append(current)
                current = [phrase]
            else:
                current.append(phrase)
            if len("".join(current)) > CLAUSE_CHARS and CLAUSE_END.search(phrase):
                chunks.append(current)
                current = []
        if current:
            if chunks and len("".join(current)) <= TAIL_CHARS and len("".join(chunks[-1] + current)) <= LINE_CHARS + TAIL_CHARS:
                chunks[-1] += current
            else:
                chunks.append(current)
        lines += [BREAK.join(part.strip() for part in chunk if part.strip()) for chunk in chunks]
    return [line for line in lines if line]


def spans_of(front: str, chapter_questions: list[dict]) -> list[tuple[int, int, int]]:
    """Merged (part, start, end) spans of the episode's published answers."""
    spans = []
    for question in read_questions(front):
        if question.get("time") and question.get("end"):
            spans.append((int(question.get("part") or 1) - 1, seconds(question["time"]), seconds(question["end"])))
    for question in chapter_questions:
        if not question.get("hidden"):
            spans.append((int(question.get("part") or 1) - 1, seconds(question["time"]), seconds(question["end"])))
    merged = []
    for part, start, end in sorted(spans):
        if merged and merged[-1][0] == part and start <= merged[-1][2] + MARGIN_SECONDS:
            merged[-1] = (part, merged[-1][1], max(merged[-1][2], end))
        else:
            merged.append((part, start, end))
    return merged


class Turns:
    """Who talks when, from the episode's diarization (transcripts/diarization/Ep<slug>.json).

    Transcript segments run 20-30 seconds and often hold both voices, so a caption line takes the
    speaker who talks most during the line itself; the segment's speaker is only the fallback. The
    labels go through the same part mapping the transcript was integrated with, so they match its
    reviewed speaker_identities. Used only when the diarization file is the one the transcript was
    integrated from."""

    def __init__(self, slug: str, transcript: dict):
        self.parts = {}
        meta = transcript.get("diarization") or {}
        path = TRANSCRIPTS / "diarization" / f"Ep{slug}.json"
        if not meta or not path.exists():
            return
        diarization = json.loads(path.read_text(encoding="utf-8"))
        if diarization.get("generated_at") != meta.get("generated_at"):
            return
        by_number = {int(part["part"]): part for part in diarization["parts"]}
        for raw_part, diar_part in meta.get("raw_to_diarization_part", {}).items():
            part = by_number.get(int(diar_part))
            if not part:
                continue
            turns = sorted(part.get("exclusive_turns") or part["regular_turns"], key=lambda turn: turn["start"])
            self.parts[int(raw_part) - 1] = {
                "turns": turns,
                "starts": [turn["start"] for turn in turns],
                "offset": float(meta.get("raw_part_time_offsets", {}).get(raw_part, 0.0)),
                "map": meta.get("part_speaker_maps", {}).get(str(diar_part), {}),
            }

    def speaker(self, part: int, start: float, end: float) -> str | None:
        """The (transcript) speaker label talking longest between start and end, or None."""
        info = self.parts.get(part)
        if not info:
            return None
        start, end = start + info["offset"], end + info["offset"]
        talk = {}
        index = max(0, bisect.bisect_right(info["starts"], start) - 1)
        # Turns are short, so a few before the line's start are enough to catch one overlapping it.
        for turn in info["turns"][max(0, index - 3):]:
            if turn["start"] >= end:
                break
            overlap = min(end, turn["end"]) - max(start, turn["start"])
            if overlap > 0:
                talk[turn["speaker"]] = talk.get(turn["speaker"], 0.0) + overlap
        if not talk:
            return None
        local = max(talk, key=talk.get)
        return info["map"].get(local, local)

    def changes(self, part: int, start: float, end: float) -> list[tuple[float, str]]:
        """(time, transcript speaker label) for each turn starting between start and end, in the part's
        own clock; turns shorter than MIN_TURN_SECONDS (a nod, a laugh) are left out."""
        info = self.parts.get(part)
        if not info:
            return []
        offset = info["offset"]
        index = max(0, bisect.bisect_right(info["starts"], start + offset) - 1)
        found = []
        for turn in info["turns"][index:]:
            if turn["start"] >= end + offset:
                break
            if turn["end"] - turn["start"] < MIN_TURN_SECONDS or turn["end"] <= start + offset:
                continue
            found.append((max(start, turn["start"] - offset), info["map"].get(turn["speaker"], turn["speaker"])))
        return found


def clips_of(slug: str, front: str, chapter_questions: list[dict]) -> list[tuple[str, int, int, int]]:
    """(id, part, start, end) of the episode's published clips, with the ids listen/clips.json gives them:
    "slug.N" for the Nth headline question in front matter, "slug.cN" for the Nth chapter question (hidden
    ones keep their number but are left out)."""
    clips = []
    for index, question in enumerate(read_questions(front), 1):
        if question.get("time") and question.get("end"):
            clips.append((f"{slug}.{index}", int(question.get("part") or 1) - 1,
                          seconds(question["time"]), seconds(question["end"])))
    for index, question in enumerate(chapter_questions, 1):
        if not question.get("hidden"):
            clips.append((f"{slug}.c{index}", int(question.get("part") or 1) - 1,
                          seconds(question["time"]), seconds(question["end"])))
    return clips


def quote(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\x00", "").replace("'", "''") + "'"


def packed(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def inserts(table: str, columns: str, rows: list[tuple]) -> list[str]:
    """Multi-row INSERTs, each under STATEMENT_BYTES."""
    statements, values, size = [], [], 0
    for row in rows:
        value = "(" + ",".join(quote(item) for item in row) + ")"
        if values and size + len(value.encode("utf-8")) > STATEMENT_BYTES:
            statements.append(f"INSERT INTO {table} ({columns}) VALUES\n" + ",\n".join(values) + ";")
            values, size = [], 0
        values.append(value)
        size += len(value.encode("utf-8"))
    if values:
        statements.append(f"INSERT INTO {table} ({columns}) VALUES\n" + ",\n".join(values) + ";")
    return statements


def buckets_of(slug: str, lines: list[list], turns: list[list]) -> list[tuple]:
    """(episode, part, bucket, lines, turns, carry) rows, one per BUCKET_SECONDS of a part that has captions.
    carry is the last voice change before the bucket, so a clip starting mid-talk still knows who talks."""
    rows = {}
    for line in lines:
        rows.setdefault((line[0], int(line[1] // BUCKET_SECONDS)), ([], []))[0].append(line)
    for turn in turns:
        rows.setdefault((turn[0], int(turn[1] // BUCKET_SECONDS)), ([], []))[1].append(turn)
    result = []
    for (part, bucket), (bucket_lines, bucket_turns) in sorted(rows.items()):
        earlier = [turn for turn in turns if turn[0] == part and turn[1] < bucket * BUCKET_SECONDS]
        result.append((slug, part, bucket, packed(bucket_lines), packed(bucket_turns),
                       packed(earlier[-1]) if earlier else None))
    return result


def merge_spans(spans: list[list[int]] | list[tuple[int, int]]) -> list[tuple[int, int]]:
    clean = sorted((int(a), int(b)) for a, b in spans if int(b) > int(a))
    if not clean:
        return []
    merged = [clean[0]]
    for a, b in clean[1:]:
        pa, pb = merged[-1]
        if a <= pb:
            if b > pb:
                merged[-1] = (pa, b)
        else:
            merged.append((a, b))
    return merged


def subtract_spans(total_len: int, excluded: list[list[int]] | list[tuple[int, int]]) -> list[tuple[int, int]]:
    if total_len <= 0:
        return []
    merged = merge_spans([(max(0, a), min(total_len, b)) for a, b in excluded])
    keep: list[tuple[int, int]] = []
    cur = 0
    for a, b in merged:
        if a > cur:
            keep.append((cur, a))
        if b > cur:
            cur = b
    if cur < total_len:
        keep.append((cur, total_len))
    return keep


def load_segments(slug: str, data: dict, *, hide_unclear: bool = False) -> tuple[list[dict], dict | None]:
    """Load speaker-aligned segments from transcripts/turns/Ep<slug>.json when available,
    falling back to proofread segments (and speaker_segments). When hide_unclear is True,
    unclear_spans portions (or unclear proofread segments in fallback) are excluded."""
    turns_path = TRANSCRIPTS / "turns" / f"Ep{slug}.json"
    if turns_path.exists():
        turns_data = json.loads(turns_path.read_text(encoding="utf-8"))
        segments: list[dict] = []
        for turn in turns_data.get("turns", []):
            text = turn.get("text") or ""
            if not text.strip():
                continue
            part = int(turn.get("part", 1))
            start, end = float(turn["start"]), float(turn["end"])
            speaker = turn.get("speaker")
            unclear = turn.get("unclear_spans") if hide_unclear else None
            if unclear:
                total_len = len(text)
                for r0, r1 in subtract_spans(total_len, unclear):
                    sub_text = text[r0:r1]
                    if not sub_text.strip():
                        continue
                    segments.append({
                        "part": part,
                        "start": start + (end - start) * (r0 / total_len),
                        "end": start + (end - start) * (r1 / total_len),
                        "speaker": speaker,
                        "text": sub_text,
                        "speaker_aligned": True,
                    })
            else:
                segments.append({
                    "part": part,
                    "start": start,
                    "end": end,
                    "speaker": speaker,
                    "text": text,
                    "speaker_aligned": True,
                })
        return segments, turns_data

    # Word-aligned speaker pieces have real speech times; older transcripts fall back
    # to the original ASR segment and the diarization overlap calculation below.
    segments = []
    for segment in data.get("segments", []):
        if hide_unclear and segment.get("quality_status") == "unclear":
            continue
        part = int(segment.get("part", 1))
        aligned = bool(segment.get("speaker_segments"))
        for piece in (segment.get("speaker_segments") or [segment]):
            segments.append(dict(piece, part=part, speaker_aligned=aligned))
    return segments, None


def build_episode_captions(
    slug: str,
    data: dict,
    spans: list[tuple[int, int, int]],
    actors: dict,
    *,
    hide_unclear: bool = False,
    margin: float = MARGIN_SECONDS,
) -> tuple[dict, list[list], list[list], bool]:
    """Build caption speakers, lines, and voice changes for one episode's spans."""
    identities = data.get("speaker_identities", {})
    turns = Turns(slug, data)
    speakers, keys = {}, {}

    def key_of(label: str | None) -> str | None:
        """The caption file's speaker key for a transcript label, or None when not a confirmed performer."""
        identity = identities.get(label or "", {})
        if identity.get("status") != "confirmed" or not identity.get("actor_id"):
            return None
        actor_id = identity["actor_id"]
        if actor_id not in keys:
            keys[actor_id] = f"s{len(keys)}"
            actor = actors.get(actor_id, {})
            speakers[keys[actor_id]] = [actor.get("name") or identity.get("name", ""), actor.get("image_url", ""),
                                        identity.get("role") == "host"]
        return keys[actor_id]

    segments, turns_data = load_segments(slug, data, hide_unclear=hide_unclear)
    lines = []
    for segment in segments:
        part = int(segment.get("part", 1)) - 1
        start, end = float(segment["start"]), float(segment["end"])
        if not any(p == part and start < high + margin and end > low - margin for p, low, high in spans):
            continue
        fallback = key_of(segment.get("speaker"))
        pieces = split_lines(segment.get("text", ""))
        length = sum(len(piece.replace(BREAK, "")) for piece in pieces) or 1
        at = start
        for piece in pieces:
            until = at + (end - start) * len(piece.replace(BREAK, "")) / length
            # Keep only lines inside an answer span; a segment can straddle a span's edge.
            if any(p == part and low - margin <= at < high for p, low, high in spans):
                speaker = (fallback if segment.get("speaker_aligned") else
                           key_of(turns.speaker(part, at, until)) or fallback) or ""
                lines.append([part, round(at, 1), speaker, piece])
            at = until

    if not lines:
        return {}, [], [], turns_data is not None

    # Where the voice changes, so the page can switch the speaking face mid-line: [part, time, speaker],
    # only when a different performer takes over.
    changes = []
    if turns.parts:
        for part, low, high in spans:
            previous = None
            for at, label in turns.changes(part, low - margin, high):
                key = key_of(label)
                if key and key != previous:
                    changes.append([part, round(at, 1), key])
                    previous = key
    elif turns_data is not None:
        raw_turns = sorted(
            turns_data.get("turns", []),
            key=lambda item: (int(item.get("part", 1)), float(item["start"])),
        )
        for part, low, high in spans:
            previous = None
            for item in raw_turns:
                if int(item.get("part", 1)) - 1 != part:
                    continue
                t_start, t_end = float(item["start"]), float(item["end"])
                if t_start >= high:
                    break
                if t_end - t_start < MIN_TURN_SECONDS or t_end <= low - margin:
                    continue
                key = key_of(item.get("speaker"))
                if key and key != previous:
                    changes.append([part, round(max(low - margin, t_start), 1), key])
                    previous = key

    # The Worker joins buckets in order and the page looks lines up by time: keep each part time-ordered.
    lines.sort(key=lambda line: (line[0], line[1]))
    changes.sort(key=lambda turn: (turn[0], turn[1]))
    return speakers, lines, changes, turns_data is not None


def main() -> None:
    parser = argparse.ArgumentParser(description="Build cloudflare-search/captions.sql from transcripts.")
    parser.add_argument("--hide-unclear", action="store_true",
                        help="Exclude unclear_spans text from generated captions (default: show as before).")
    parser.add_argument("--output", type=Path, default=OUTPUT,
                        help=f"Output SQL path (default: {OUTPUT.relative_to(ROOT).as_posix()}).")
    args = parser.parse_args()

    actors = load_actors()
    chapter_questions = json.loads(CHAPTER_QUESTIONS.read_text(encoding="utf-8"))
    clip_rows, speaker_rows, chunk_rows = [], [], []
    total = 0
    turns_episodes = 0
    for path in sorted(POSTS.glob("*.md")):
        match = re.match(r"\d{4}-\d{2}-\d{2}-(.+)\.md$", path.name)
        if not match:
            continue
        slug = match.group(1)
        transcript = TRANSCRIPTS / "proofread" / f"Ep{slug}.json"
        if not transcript.exists():
            continue
        front, _, _ = split_front(path.read_bytes().decode("utf-8"))
        spans = spans_of(front, chapter_questions.get(slug, []))
        if not spans:
            continue
        data = json.loads(transcript.read_text(encoding="utf-8"))
        speakers, lines, changes, used_turns = build_episode_captions(
            slug, data, spans, actors, hide_unclear=args.hide_unclear
        )
        if not lines:
            continue
        if used_turns:
            turns_episodes += 1
        clip_rows += [(clip_id, slug, part, start, end)
                      for clip_id, part, start, end in clips_of(slug, front, chapter_questions.get(slug, []))]
        speaker_rows.append((slug, packed(speakers)))
        chunk_rows += buckets_of(slug, lines, changes)
        total += len(lines)

    # Built into *_next tables and swapped in at the end, so the Worker never reads a half-written set.
    # WITHOUT ROWID makes each row a single write against D1's daily write quota.
    statements = [
        "DROP TABLE IF EXISTS caption_clips_next;",
        "DROP TABLE IF EXISTS caption_episodes_next;",
        "DROP TABLE IF EXISTS caption_chunks_next;",
        "CREATE TABLE caption_clips_next (id TEXT PRIMARY KEY, episode TEXT NOT NULL, part INTEGER NOT NULL, "
        "start REAL NOT NULL, end REAL NOT NULL) WITHOUT ROWID;",
        "CREATE TABLE caption_episodes_next (episode TEXT PRIMARY KEY, speakers TEXT NOT NULL) WITHOUT ROWID;",
        "CREATE TABLE caption_chunks_next (episode TEXT NOT NULL, part INTEGER NOT NULL, bucket INTEGER NOT NULL, "
        "lines TEXT NOT NULL, turns TEXT NOT NULL, carry TEXT, PRIMARY KEY (episode, part, bucket)) WITHOUT ROWID;",
        *inserts("caption_clips_next", "id,episode,part,start,end", clip_rows),
        *inserts("caption_episodes_next", "episode,speakers", speaker_rows),
        *inserts("caption_chunks_next", "episode,part,bucket,lines,turns,carry", chunk_rows),
        "DROP TABLE IF EXISTS caption_clips;",
        "DROP TABLE IF EXISTS caption_episodes;",
        "DROP TABLE IF EXISTS caption_chunks;",
        "ALTER TABLE caption_clips_next RENAME TO caption_clips;",
        "ALTER TABLE caption_episodes_next RENAME TO caption_episodes;",
        "ALTER TABLE caption_chunks_next RENAME TO caption_chunks;",
        # A new generation makes every data center stop serving the old captions from its edge cache.
        "CREATE TABLE IF NOT EXISTS caption_cache_version (id INTEGER PRIMARY KEY CHECK (id=1), version TEXT NOT NULL);",
        "INSERT INTO caption_cache_version (id,version) "
        f"VALUES (1,{quote(secrets.token_hex(16))}) ON CONFLICT(id) DO UPDATE SET version=excluded.version;",
    ]
    args.output.write_text("\n".join(statements) + "\n", encoding="utf-8", newline="\n")
    out_label = args.output.relative_to(ROOT).as_posix() if args.output.is_relative_to(ROOT) else str(args.output)
    print(f"{len(speaker_rows)} episodes ({turns_episodes} from turns/), {len(clip_rows)} clips, "
          f"{len(chunk_rows)} chunks, {total} caption lines, "
          f"{args.output.stat().st_size // 1024} KB -> {out_label}")


if __name__ == "__main__":
    main()

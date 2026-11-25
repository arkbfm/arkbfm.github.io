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
SA_ADJUDICATION = TRANSCRIPTS / "work" / "semantic-audit" / "adjudication" / "summary.json"
SA_EPISODES_DIR = TRANSCRIPTS / "work" / "semantic-audit" / "episodes"
_PUNCT_STRIP_RE = re.compile(r"[\s、。.,…・！？!?「」『』()（）\[\]【】]")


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
                      or sum(item.get("raw_len", len(item["text"])) for item in chunk) >= CHUNK_CHARS):
            yield chunk
            # Keep 1-segment overlap within the same audio part so topic transitions across boundaries stay searchable.
            overlap = [chunk[-1]] if len(chunk) > 1 and segment.get("part", 1) == chunk[0].get("part", 1) else []
            chunk = overlap
        chunk.append(segment)
    if chunk:
        yield chunk


def _merge_spans(spans: list[list[int]] | list[tuple[int, int]]) -> list[tuple[int, int]]:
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


def _subtract_spans(total_len: int, excluded: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if total_len <= 0:
        return []
    merged = _merge_spans([(max(0, a), min(total_len, b)) for a, b in excluded])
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


def load_unclear_phrase_excerpts() -> dict[tuple[str, int], list[str]]:
    """Load semantic-audit phrase excerpts for unclear segments (matching search_turns.db)."""
    excerpts: dict[tuple[str, int], list[str]] = {}
    if SA_ADJUDICATION.is_file():
        sa = json.loads(SA_ADJUDICATION.read_text(encoding="utf-8"))
        for item in sa.get("kept") or []:
            ex = str(item.get("excerpt") or "").strip()
            if ex:
                excerpts.setdefault((str(item["episode"]), int(item["id"])), []).append(ex)
    if SA_EPISODES_DIR.is_dir():
        for ep_path in sorted(SA_EPISODES_DIR.glob("Ep*.json")):
            eid = ep_path.stem[2:]
            data = json.loads(ep_path.read_text(encoding="utf-8"))
            for item in data.get("findings") or data.get("issues") or data.get("items") or []:
                ex = str(item.get("excerpt") or "").strip()
                if ex:
                    excerpts.setdefault((eid, int(item["id"])), []).append(ex)
    return excerpts


def find_phrase_excl_spans(
    seg_text: str,
    excerpts: list[str],
    pad: int = 10,
) -> tuple[list[tuple[int, int]], str]:
    """Locate suspicious phrase excerpt(s) in seg_text and pad by +/-10 chars."""
    n = len(seg_text)
    if not excerpts:
        return ([(0, n)] if n > 0 else []), "fallback_no_excerpt"

    raw_spans: list[tuple[int, int]] = []
    mode_used = ""
    unique_ex = list(dict.fromkeys(excerpts))
    for ex in unique_ex:
        idx = seg_text.find(ex)
        if idx >= 0:
            raw_spans.append((idx, idx + len(ex)))
            mode_used = "matched_exact"

    if not raw_spans:
        clean_chars: list[str] = []
        clean_to_orig: list[int] = []
        for idx, ch in enumerate(seg_text):
            if not _PUNCT_STRIP_RE.match(ch):
                clean_chars.append(ch)
                clean_to_orig.append(idx)
        clean_txt = "".join(clean_chars)
        for ex in unique_ex:
            for part in re.split(r"[…\.]{2,}|／|/", ex):
                p_clean = _PUNCT_STRIP_RE.sub("", part)
                if len(p_clean) < 3:
                    continue
                pos = clean_txt.find(p_clean)
                if pos >= 0:
                    o0 = clean_to_orig[pos]
                    o1 = clean_to_orig[pos + len(p_clean) - 1] + 1
                    raw_spans.append((o0, o1))
                    mode_used = "matched_fuzzy"

    if not raw_spans:
        return ([(0, n)] if n > 0 else []), "fallback_no_match"

    padded = [(max(0, a - pad), min(n, b + pad)) for a, b in raw_spans]
    return _merge_spans(padded), mode_used


def _clean_ranges_for_segment(
    episode_id: str,
    seg: dict,
    txt: str,
    excerpts_map: dict[tuple[str, int], list[str]],
    stats: dict | None,
) -> tuple[list[tuple[int, int]], bool]:
    if not txt:
        return [], False
    if seg.get("quality_status") != "unclear":
        return [(0, len(txt))], False
    excl_spans, status = find_phrase_excl_spans(
        txt, excerpts_map.get((str(episode_id), int(seg["id"])), []), pad=10
    )
    excl_chars = sum(b - a for a, b in excl_spans)
    if stats is not None:
        stats["phrase_status"][status] += 1
        stats["excluded_chars"] += excl_chars
    clean_ranges = _subtract_spans(len(txt), excl_spans)
    if not clean_ranges:
        if stats is not None:
            stats["excluded_segments_full"] += 1
        return [], True
    if excl_spans and stats is not None:
        stats["excluded_segments_partial"] += 1
    return clean_ranges, bool(excl_spans)


def _slice_legacy_unclear(seg: dict, clean_ranges: list[tuple[int, int]], txt: str) -> list[dict]:
    """Slice a legacy segment (without turns/) to clean_ranges, preserving speaker_segments if present."""
    src_pieces = seg.get("speaker_segments")
    if not src_pieces:
        st, en = float(seg["start"]), float(seg["end"])
        total = max(1, len(txt))
        return [
            {
                "start": st if r0 == 0 else round(st + (en - st) * (r0 / total), 3),
                "speaker": seg.get("speaker"),
                "text": txt[r0:r1],
                "gap": 1,
            }
            for r0, r1 in clean_ranges
            if txt[r0:r1]
        ]

    char_spk: list[str | None] = []
    char_st: list[float] = []
    char_en: list[float] = []
    char_off: list[int] = []
    char_tot: list[int] = []
    for piece in src_pieces:
        p_txt = str(piece.get("text") or "")
        p_len = len(p_txt)
        p_st = float(piece["start"])
        p_en = float(piece.get("end", seg["end"]))
        p_spk = piece.get("speaker")
        for k in range(p_len):
            char_spk.append(p_spk)
            char_st.append(p_st)
            char_en.append(p_en)
            char_off.append(k)
            char_tot.append(p_len)
    if len(char_spk) != len(txt):
        raise ValueError("speaker_segments must preserve the complete segment text")

    pieces: list[dict] = []
    for r0, r1 in clean_ranges:
        idx = r0
        while idx < r1:
            spk = char_spk[idx]
            end_idx = idx + 1
            while end_idx < r1 and char_spk[end_idx] == spk:
                end_idx += 1
            st0, en0, off0, tot0 = char_st[idx], char_en[idx], char_off[idx], char_tot[idx]
            run_start = st0 if off0 == 0 else round(st0 + (en0 - st0) * (off0 / max(1, tot0)), 3)
            pieces.append({"start": run_start, "speaker": spk, "text": txt[idx:end_idx], "gap": 0})
            idx = end_idx
        if pieces:
            pieces[-1]["gap"] = 1
    return pieces


def prepare_episode_segments(
    episode_id: str,
    transcript: dict,
    turns_doc: dict | None,
    excerpts_map: dict[tuple[str, int], list[str]],
    stats: dict | None = None,
) -> list[dict]:
    """Attach turns/-derived speaker_segments and exclude unclear_spans (phrase mode) per segment
    while preserving raw_len and segment boundaries so (episode, segment_id, start, end) never shift."""
    segs_all = transcript.get("segments") or []
    if turns_doc is None:
        prepared: list[dict] = []
        for seg in segs_all:
            if seg.get("quality_status") != "unclear":
                prepared.append(seg)
                continue
            raw_text = str(seg["text"])
            txt = raw_text.strip()
            clean_ranges, had_cut = _clean_ranges_for_segment(episode_id, seg, txt, excerpts_map, stats)
            clean_pieces = _slice_legacy_unclear(seg, clean_ranges, txt) if clean_ranges else []
            seg_text = "".join(
                p["text"] + (" " if p["gap"] == 1 and idx < len(clean_pieces) - 1 else "")
                for idx, p in enumerate(clean_pieces)
            )
            prepared.append({
                "part": int(seg.get("part", 1)),
                "start": float(seg["start"]),
                "end": float(seg["end"]),
                "raw_len": len(raw_text),
                "speaker": clean_pieces[0]["speaker"] if clean_pieces else None,
                "text": seg_text,
                "speaker_segments": clean_pieces,
                "had_unclear_cut": had_cut,
            })
        return prepared

    segs_by_part: dict[int, list[dict]] = {}
    for seg in segs_all:
        segs_by_part.setdefault(int(seg.get("part", 1)), []).append(seg)
    turns_by_part: dict[int, list[dict]] = {}
    for turn in turns_doc.get("turns") or []:
        turns_by_part.setdefault(int(turn.get("part", 1)), []).append(turn)
    parts_by_num = {int(pt["part"]): pt for pt in turns_doc.get("parts") or []}

    prepared = []
    for pnum, p_segs in segs_by_part.items():
        part_doc = parts_by_num.get(pnum, {})
        p_turns = turns_by_part.get(pnum, [])
        p_raw_lens = [len(str(s["text"])) for s in p_segs]
        p_texts = [str(s["text"]).strip() for s in p_segs]
        p_surface = "".join(p_texts)

        lead = part_doc.get("unassigned_leading") or ""
        trail = part_doc.get("unassigned_trailing") or ""
        reconstructed = lead + "".join(str(t.get("text") or "") for t in p_turns) + trail
        if reconstructed != p_surface:
            raise ValueError(f"turns/ character mismatch in Ep{episode_id} part {pnum}: {len(reconstructed)} != {len(p_surface)}")

        char_spk: list[str | None] = []
        char_st: list[float] = []
        char_en: list[float] = []
        char_off: list[int] = []
        char_tot: list[int] = []

        if lead:
            first_seg_st = float(p_segs[0]["start"]) if p_segs else 0.0
            first_turn_st = float(p_turns[0]["start"]) if p_turns else (float(p_segs[-1]["end"]) if p_segs else first_seg_st)
            st0, en0 = min(first_seg_st, first_turn_st), max(first_seg_st, first_turn_st)
            lead_len = len(lead)
            for k in range(lead_len):
                char_spk.append(None)
                char_st.append(st0)
                char_en.append(en0)
                char_off.append(k)
                char_tot.append(lead_len)

        for turn in p_turns:
            t_txt = str(turn.get("text") or "")
            t_len = len(t_txt)
            if t_len == 0:
                continue
            st0 = float(turn["start"])
            en0 = float(turn.get("end", st0))
            spk = turn.get("speaker")
            for k in range(t_len):
                char_spk.append(spk)
                char_st.append(st0)
                char_en.append(en0)
                char_off.append(k)
                char_tot.append(t_len)

        if trail:
            last_turn_en = float(p_turns[-1]["end"]) if p_turns else (float(p_segs[0]["start"]) if p_segs else 0.0)
            last_seg_en = float(p_segs[-1]["end"]) if p_segs else last_turn_en
            st0, en0 = min(last_turn_en, last_seg_en), max(last_turn_en, last_seg_en)
            trail_len = len(trail)
            for k in range(trail_len):
                char_spk.append(None)
                char_st.append(st0)
                char_en.append(en0)
                char_off.append(k)
                char_tot.append(trail_len)

        pos = 0
        for seg, txt, raw_len in zip(p_segs, p_texts, p_raw_lens):
            seg_len = len(txt)
            clean_ranges, had_cut = _clean_ranges_for_segment(episode_id, seg, txt, excerpts_map, stats)
            clean_pieces: list[dict] = []
            if clean_ranges:
                for r0, r1 in clean_ranges:
                    idx = r0
                    while idx < r1:
                        abs_idx = pos + idx
                        spk = char_spk[abs_idx]
                        end_idx = idx + 1
                        while end_idx < r1 and char_spk[pos + end_idx] == spk:
                            end_idx += 1
                        st0, en0, off0, tot0 = char_st[abs_idx], char_en[abs_idx], char_off[abs_idx], char_tot[abs_idx]
                        run_start = st0 if off0 == 0 else round(st0 + (en0 - st0) * (off0 / max(1, tot0)), 3)
                        clean_pieces.append({
                            "start": run_start,
                            "speaker": spk,
                            "text": txt[idx:end_idx],
                            "gap": 0,
                        })
                        idx = end_idx
                    clean_pieces[-1]["gap"] = 1
            seg_text = "".join(
                p["text"] + (" " if p["gap"] == 1 and idx < len(clean_pieces) - 1 else "")
                for idx, p in enumerate(clean_pieces)
            )
            prepared.append({
                "part": pnum,
                "start": float(seg["start"]),
                "end": float(seg["end"]),
                "raw_len": raw_len,
                "speaker": clean_pieces[0]["speaker"] if clean_pieces else None,
                "text": seg_text,
                "speaker_segments": clean_pieces,
                "had_unclear_cut": had_cut,
            })
            pos += seg_len
    return prepared


def speaker_turns(chunk: list[dict], identities: dict) -> str:
    """Store each turn's codepoint length, confirmed name, and start time."""
    turns = []
    for segment in chunk:
        # Keep search chunks stable while retaining changes of voice inside an ASR segment.
        pieces = segment.get("speaker_segments") or [segment]
        reconstructed = "".join(
            piece["text"] + (" " if piece.get("gap", 1 if index == len(pieces) - 1 else 0) == 1 and index < len(pieces) - 1 else "")
            for index, piece in enumerate(pieces)
        )
        if reconstructed != segment["text"]:
            raise ValueError("speaker_segments must preserve the complete segment text")
        for index, piece in enumerate(pieces):
            identity = identities.get(piece.get("speaker"), {})
            name = identity.get("name") if identity.get("status") == "confirmed" else None
            turn = [len(piece["text"]), name, float(piece["start"])]
            if segment.get("speaker_segments"):
                # ASR segments (and disconnected clean slices) are joined by a space; adjacent pieces are not.
                turn.append(piece.get("gap", 1 if index == len(pieces) - 1 else 0))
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
    excerpts_map = load_unclear_phrase_excerpts()
    unclear_stats = {
        "phrase_status": Counter(),
        "excluded_chars": 0,
        "excluded_segments_full": 0,
        "excluded_segments_partial": 0,
        "affected_chunk_rows": 0,
        "turns_episodes": 0,
    }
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
        turns_path = TRANSCRIPTS / "turns" / f"Ep{episode['id']}.json"
        turns_doc = json.loads(turns_path.read_text(encoding="utf-8")) if turns_path.exists() else None
        if turns_doc is not None:
            unclear_stats["turns_episodes"] += 1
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
        prepared_segments = prepare_episode_segments(
            episode["id"], transcript, turns_doc, excerpts_map, unclear_stats
        )
        for chunk_id, chunk in enumerate(chunks(prepared_segments)):
            key = (episode["id"], chunk_id)
            assert key not in segment_keys, f"duplicate segment: {key}"
            segment_keys.add(key)
            if any(segment.get("had_unclear_cut") for segment in chunk):
                unclear_stats["affected_chunk_rows"] += 1
            active = [segment for segment in chunk if segment["text"]]
            identities = transcript.get("speaker_identities", {})
            names = []
            for piece in (piece for segment in active
                          for piece in (segment.get("speaker_segments") or [segment])):
                identity = identities.get(piece.get("speaker"), {})
                name = identity.get("name") if identity.get("status") == "confirmed" else None
                if name and name not in names:
                    names.append(name)
            speaker_name = " / ".join(names) if names else None
            part_num = int(chunk[0].get("part", 1))
            chunk_start = float(chunk[0]["start"])
            ch_title = chapter_at(chapters, part_num, chunk_start)
            chunk_text = " ".join(segment["text"] for segment in active)
            context_prefix = " | ".join(filter(None, [episode["title"], ch_title, speaker_name]))
            segment_contexts.append(f"{context_prefix}\n{chunk_text}" if context_prefix else chunk_text)
            rows.append((
                episode["id"], episode["title"], episode["post"],
                spotify_ids[min(part_num - 1, len(spotify_ids) - 1)],
                part_num, chunk_id,
                chunk_start, float(chunk[-1]["end"]),
                speaker_name,
                chunk_text,
                speaker_turns(active, identities),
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
        if row[9]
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
    print(
        f"wrote {OUTPUT.name}: {len(rows)} segments ({unclear_stats['turns_episodes']} episodes from turns/) "
        f"and {len(episode_rows)} episode metadata rows; "
        f"excluded unclear: {unclear_stats['excluded_chars']} chars "
        f"(full_segs={unclear_stats['excluded_segments_full']}, "
        f"partial_segs={unclear_stats['excluded_segments_partial']}, "
        f"affected_rows={unclear_stats['affected_chunk_rows']}, "
        f"phrase_modes={dict(unclear_stats['phrase_status'])})"
    )


if __name__ == "__main__":
    main()

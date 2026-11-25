#!/usr/bin/env python3
"""Split cloudflare-search/import.sql into safe multi-day staged SQL files (import-day1.sql .. import-dayN.sql).

Every staging day before the final swap writes only to *_next tables, leaving live production search
tables untouched so a mid-import quota error never breaks search. The final day builds metadata *_next
tables, swaps all tables atomically at the end, and bumps search_cache_version.

    python3 cloudflare-search/build_staged_import.py
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
IMPORT_SQL = HERE / "import.sql"
METADATA_SQL = HERE / "metadata-migration.sql"
SHORT_SEGMENT_TERMS = ("AI", "読書", "映画", "漫画", "音楽", "仕事", "旅行")


def split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL text into statements on ';' outside single-quoted string literals."""
    statements: list[str] = []
    buf: list[str] = []
    in_str = False
    i = 0
    n = len(sql_text)
    while i < n:
        ch = sql_text[i]
        buf.append(ch)
        if ch == "'":
            if in_str and i + 1 < n and sql_text[i + 1] == "'":
                buf.append("'")
                i += 2
                continue
            in_str = not in_str
        elif ch == ";" and not in_str:
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def count_insert_rows(stmt: str) -> int:
    """Count tuple rows in a multi-row INSERT INTO ... VALUES (...) statement."""
    idx = stmt.find("VALUES\n")
    if idx < 0:
        return 1
    # Each row in build_import.py starts on a new line with '('.
    return stmt[idx + len("VALUES\n"):].count("\n(") + 1


def extract_rows_and_meta(import_text: str, metadata_text: str) -> dict:
    imp_stmts = split_sql_statements(import_text)
    meta_stmts = split_sql_statements(metadata_text)

    seg_inserts = [s for s in imp_stmts if s.startswith("INSERT INTO segments (")]
    total_segments = sum(count_insert_rows(s) for s in seg_inserts)

    ep_inserts = [s for s in meta_stmts if s.startswith("INSERT INTO episodes (")]
    alias_inserts = [s for s in meta_stmts if s.startswith("INSERT INTO search_aliases ")]
    vocab_inserts = [s for s in meta_stmts if s.startswith("INSERT INTO search_vocabulary ")]
    cache_stmts = [s for s in meta_stmts if s.startswith("INSERT INTO search_cache_version ")]

    total_episodes = sum(count_insert_rows(s) for s in ep_inserts)
    total_aliases = sum(count_insert_rows(s) for s in alias_inserts)
    total_vocab = sum(count_insert_rows(s) for s in vocab_inserts)

    return {
        "seg_inserts": seg_inserts,
        "total_segments": total_segments,
        "ep_inserts": ep_inserts,
        "alias_inserts": alias_inserts,
        "vocab_inserts": vocab_inserts,
        "cache_stmts": cache_stmts,
        "total_episodes": total_episodes,
        "total_aliases": total_aliases,
        "total_vocab": total_vocab,
    }


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_staged_files(
    *,
    import_path: Path = IMPORT_SQL,
    metadata_path: Path = METADATA_SQL,
    out_dir: Path = HERE,
    fts_days: int = 2,
    fts_batch_rows: int = 1000,
) -> list[dict]:
    if fts_days < 1:
        raise ValueError("--fts-days must be >= 1")
    data = extract_rows_and_meta(
        import_path.read_text(encoding="utf-8"),
        metadata_path.read_text(encoding="utf-8"),
    )
    total_seg = data["total_segments"]
    assert total_seg > 0, "no segment inserts found in import.sql"

    for old in out_dir.glob("import-day*.sql"):
        old.unlink()

    days: list[dict] = []

    # --- Day 1: segments_next + index + episode_speakers_next + short_segment_hits_next ---
    day1_lines = [
        "-- Stage 1 (live production tables untouched): segments_next + auxiliary *_next tables",
        f"-- Estimated D1 rows_written: ~{total_seg * 3 + 1200 * 2 + 1400 * 2:,} (segments x3 + speakers/short_hits)",
        "DROP TABLE IF EXISTS segments_fts_next;",
        "DROP TABLE IF EXISTS segments_next;",
        "DROP TABLE IF EXISTS episode_speakers_next;",
        "DROP TABLE IF EXISTS short_segment_hits_next;",
        "CREATE TABLE segments_next (",
        "  rowid INTEGER PRIMARY KEY,",
        "  episode TEXT NOT NULL,",
        "  title TEXT NOT NULL,",
        "  post TEXT NOT NULL,",
        "  spotify_id TEXT NOT NULL,",
        "  part INTEGER NOT NULL,",
        "  segment_id INTEGER NOT NULL,",
        "  start REAL NOT NULL,",
        "  end REAL NOT NULL,",
        "  speaker TEXT,",
        "  text TEXT NOT NULL,",
        "  speaker_turns TEXT,",
        "  UNIQUE (episode, segment_id)",
        ");",
        *[re.sub(r"^INSERT INTO segments \(", "INSERT INTO segments_next (", s, count=1) for s in data["seg_inserts"]],
        "CREATE INDEX segments_episode_idx_next ON segments_next (episode, part, start);",
        "CREATE TABLE episode_speakers_next (episode TEXT NOT NULL, speaker TEXT NOT NULL, PRIMARY KEY (episode, speaker));",
        "INSERT OR IGNORE INTO episode_speakers_next (episode, speaker) SELECT DISTINCT episode, speaker FROM segments_next WHERE speaker IS NOT NULL;",
        "CREATE TABLE short_segment_hits_next (term TEXT NOT NULL, ordinal INTEGER NOT NULL, segment_rowid INTEGER NOT NULL, PRIMARY KEY (term, ordinal));",
    ]
    for term in SHORT_SEGMENT_TERMS:
        pattern = quote(f"%{term}%")
        day1_lines.append(
            "INSERT INTO short_segment_hits_next (term, ordinal, segment_rowid) "
            f"SELECT {quote(term)}, row_number() OVER (ORDER BY rowid), rowid "
            f"FROM (SELECT rowid FROM segments_next WHERE text LIKE {pattern} ORDER BY rowid LIMIT 200);"
        )
    day1_lines.append("SELECT count(*) AS staged_segments FROM segments_next;")
    day1_path = out_dir / "import-day1.sql"
    day1_path.write_text("\n".join(day1_lines) + "\n", encoding="utf-8", newline="\n")
    days.append({
        "day": 1,
        "path": day1_path,
        "role": "segments_next + episode_speakers_next + short_segment_hits_next",
        "est_writes": total_seg * 3 + 1200 * 2 + 1333 * 2,
    })

    # --- Day 2 .. Day 1+fts_days: segments_fts_next in rowid ranges ---
    # Rowids in segments_next are 1..total_seg. Evenly partition across fts_days.
    step = (total_seg + fts_days - 1) // fts_days
    for d_idx in range(fts_days):
        lo = d_idx * step + 1
        hi = min(total_seg, (d_idx + 1) * step)
        if lo > total_seg:
            break
        day_num = 2 + d_idx
        est_fts = round(42000 * ((hi - lo + 1) / total_seg))
        lines = [
            f"-- Stage {day_num} (live production tables untouched): segments_fts_next rowid {lo}..{hi}",
            f"-- Estimated D1 rows_written: ~{est_fts:,} (FTS5 shadow table writes for {hi - lo + 1} segments)",
        ]
        if d_idx == 0:
            lines.append("DROP TABLE IF EXISTS segments_fts_next;")
            lines.append(
                "CREATE VIRTUAL TABLE segments_fts_next USING fts5("
                "text, content='segments', content_rowid='rowid', tokenize='trigram');"
            )
        cur = lo
        while cur <= hi:
            end_cur = min(hi, cur + fts_batch_rows - 1)
            lines.append(
                f"INSERT INTO segments_fts_next(rowid, text) "
                f"SELECT rowid, text FROM segments_next WHERE rowid BETWEEN {cur} AND {end_cur};"
            )
            cur = end_cur + 1
        lines.append(f"SELECT count(*) AS staged_fts_docs FROM segments_fts_next_docsize;")
        p = out_dir / f"import-day{day_num}.sql"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        days.append({
            "day": day_num,
            "path": p,
            "role": f"segments_fts_next rowids {lo}..{hi}",
            "est_writes": est_fts,
        })

    # --- Final Day: metadata *_next + vocabulary indexes + atomic swap + search_cache_version ---
    final_day = len(days) + 1
    est_meta = data["total_episodes"] * 2 + 2100 + data["total_aliases"] + data["total_vocab"] * 4 + 1
    final_lines = [
        f"-- Stage {final_day} (final): metadata *_next + vocabulary indexes + table swap + cache bump",
        f"-- Estimated D1 rows_written: ~{est_meta:,} (episodes + episodes_fts + aliases + vocabulary + 2 indexes + cache)",
        "DROP TABLE IF EXISTS episodes_fts_next;",
        "DROP TABLE IF EXISTS episodes_next;",
        "DROP TABLE IF EXISTS search_aliases_next;",
        "DROP TABLE IF EXISTS search_vocabulary_next;",
        "CREATE TABLE episodes_next (id TEXT PRIMARY KEY,title TEXT NOT NULL,slug TEXT NOT NULL,"
        "description TEXT NOT NULL,show_notes TEXT NOT NULL,published_at TEXT NOT NULL,actors TEXT NOT NULL);",
        "CREATE VIRTUAL TABLE episodes_fts_next USING fts5("
        "title,description,show_notes,content='episodes',content_rowid='rowid',tokenize='trigram');",
        "CREATE TABLE search_aliases_next (term TEXT NOT NULL,replacement TEXT NOT NULL);",
        "CREATE TABLE search_vocabulary_next (term TEXT PRIMARY KEY,frequency INTEGER NOT NULL);",
        "CREATE TABLE IF NOT EXISTS search_cache_version (id INTEGER PRIMARY KEY CHECK (id=1), version TEXT NOT NULL);",
        *[re.sub(r"^INSERT INTO episodes \(", "INSERT INTO episodes_next (", s, count=1) for s in data["ep_inserts"]],
        *[re.sub(r"^INSERT INTO search_aliases ", "INSERT INTO search_aliases_next ", s, count=1) for s in data["alias_inserts"]],
        *[re.sub(r"^INSERT INTO search_vocabulary ", "INSERT INTO search_vocabulary_next ", s, count=1) for s in data["vocab_inserts"]],
        "CREATE INDEX search_vocabulary_first_idx_next ON search_vocabulary_next(substr(term,1,1),length(term),frequency DESC);",
        "CREATE INDEX search_vocabulary_last_idx_next ON search_vocabulary_next(substr(term,-1),length(term),frequency DESC);",
        "INSERT INTO episodes_fts_next(rowid,title,description,show_notes) SELECT rowid,title,description,show_notes FROM episodes_next;",
        "DROP TABLE IF EXISTS segments_fts;",
        "DROP TABLE IF EXISTS segments;",
        "DROP TABLE IF EXISTS episode_speakers;",
        "DROP TABLE IF EXISTS short_segment_hits;",
        "DROP TABLE IF EXISTS episodes_fts;",
        "DROP TABLE IF EXISTS episodes;",
        "DROP TABLE IF EXISTS search_aliases;",
        "DROP TABLE IF EXISTS search_vocabulary;",
        "ALTER TABLE segments_next RENAME TO segments;",
        "ALTER TABLE segments_fts_next RENAME TO segments_fts;",
        "ALTER TABLE episode_speakers_next RENAME TO episode_speakers;",
        "ALTER TABLE short_segment_hits_next RENAME TO short_segment_hits;",
        "ALTER TABLE episodes_next RENAME TO episodes;",
        "ALTER TABLE episodes_fts_next RENAME TO episodes_fts;",
        "ALTER TABLE search_aliases_next RENAME TO search_aliases;",
        "ALTER TABLE search_vocabulary_next RENAME TO search_vocabulary;",
        *data["cache_stmts"],
        "SELECT (SELECT count(*) FROM segments) AS segments, (SELECT count(*) FROM episodes) AS episodes;",
    ]
    final_path = out_dir / f"import-day{final_day}.sql"
    final_path.write_text("\n".join(final_lines) + "\n", encoding="utf-8", newline="\n")
    days.append({
        "day": final_day,
        "path": final_path,
        "role": "metadata *_next + vocab indexes + swap + cache bump",
        "est_writes": est_meta,
    })
    return days


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fts-days", type=int, default=2,
                        help="Number of days to split segments_fts_next population across (default: 2).")
    parser.add_argument("--fts-batch-rows", type=int, default=1000,
                        help="Rows per FTS5 INSERT statement (default: 1000).")
    args = parser.parse_args()
    days = build_staged_files(fts_days=args.fts_days, fts_batch_rows=args.fts_batch_rows)
    for d in days:
        size_kb = d["path"].stat().st_size // 1024
        print(f"{d['path'].name}: ~{d['est_writes']:,} est writes, {size_kb:,} KB — {d['role']}")


if __name__ == "__main__":
    main()

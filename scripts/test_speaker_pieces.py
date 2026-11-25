"""Regression checks for multiple speakers inside a stable search segment."""
import importlib.util, json, tempfile, unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_import", ROOT / "cloudflare-search/build_import.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class SpeakerPiecesTests(unittest.TestCase):
    def setUp(self):
        self.identities = {
            "SPEAKER_00": {"status": "confirmed", "actor_id": "ark_B", "name": "あらB", "role": "host"},
            "SPEAKER_01": {"status": "confirmed", "actor_id": "xiPJ", "name": "ピジェ", "role": "guest"},
        }

    def test_preserves_codepoint_lengths_and_both_speakers(self):
        segment = {
            "start": 10,
            "end": 16,
            "text": "質問です。はい、答えです。",
            "speaker": "SPEAKER_01",
            "speaker_segments": [
                {"start": 10, "text": "質問です。", "speaker": "SPEAKER_00"},
                {"start": 12, "text": "はい、答えです。", "speaker": "SPEAKER_01"},
            ],
        }
        turns = json.loads(build.speaker_turns([segment], self.identities))
        self.assertEqual(turns, [[5, "あらB", 10.0, 0], [8, "ピジェ", 12.0, 1]])
        self.assertEqual(sum(row[0] for row in turns), len(segment["text"]))

    def test_legacy_and_unresolved(self):
        self.assertEqual(
            json.loads(build.speaker_turns([{"start": 1, "text": "はい", "speaker": None}], self.identities)),
            [[2, None, 1.0]],
        )

    def test_rejects_missing_or_changed_text(self):
        with self.assertRaises(ValueError):
            build.speaker_turns(
                [{"start": 0, "text": "原文", "speaker_segments": [{"start": 0, "text": "変更"}]}],
                self.identities,
            )

    def test_turns_and_phrase_unclear_exclusion(self):
        transcript = {
            "speaker_identities": self.identities,
            "segments": [
                {"id": 0, "part": 1, "start": 0.0, "end": 10.0, "speaker": "SPEAKER_00",
                 "text": "前置きです。ここが問題かも。後ろです。"},
                {"id": 1, "part": 1, "start": 10.0, "end": 20.0, "speaker": "SPEAKER_01",
                 "text": "前半の確かな発話ですね。ここは不明な謎の語句です。後半の確かな発話ですよ。",
                 "quality_status": "unclear"},
                {"id": 2, "part": 1, "start": 20.0, "end": 25.0, "speaker": "SPEAKER_00",
                 "text": "全部不明", "quality_status": "unclear"},
            ],
        }
        turns_doc = {
            "parts": [{"part": 1, "unassigned_leading": "", "unassigned_trailing": ""}],
            "turns": [
                {"part": 1, "speaker": "SPEAKER_00", "start": 0.5, "end": 4.0, "text": "前置きです。"},
                {"part": 1, "speaker": "SPEAKER_01", "start": 4.2, "end": 7.0, "text": "ここが問題かも。"},
                {"part": 1, "speaker": "SPEAKER_00", "start": 7.5, "end": 19.5,
                 "text": "後ろです。前半の確かな発話ですね。ここは不明な謎の語句です。後半の確かな発話ですよ。"},
                {"part": 1, "speaker": "SPEAKER_00", "start": 20.0, "end": 25.0, "text": "全部不明"},
            ],
        }
        excerpts = {("999", 1): ["謎の語句"]}
        stats = {
            "phrase_status": Counter(),
            "excluded_chars": 0,
            "excluded_segments_full": 0,
            "excluded_segments_partial": 0,
        }
        prepared = build.prepare_episode_segments("999", transcript, turns_doc, excerpts, stats)
        self.assertEqual(len(prepared), 3)
        self.assertEqual(stats["excluded_segments_full"], 1)
        self.assertEqual(stats["excluded_segments_partial"], 1)
        self.assertEqual(stats["phrase_status"]["matched_exact"], 1)

        # Segment 1 lost [18-10 : 22+10] = [8:32] ("確かな発話ですね。ここは不明な謎の語句です。後")
        self.assertEqual(prepared[1]["text"], "前半の確かな発話 話ですよ。")
        # Segment 2 was 100% excluded, so it stays as an empty placeholder preserving chunk boundaries.
        self.assertEqual(prepared[2]["text"], "")
        self.assertEqual(prepared[2]["raw_len"], 4)
        self.assertEqual(prepared[2]["start"], 20.0)
        self.assertEqual(prepared[2]["end"], 25.0)
        # Verify chunking boundaries match raw (non-excluded) segments identically.
        raw_chunks = list(build.chunks(transcript["segments"]))
        clean_chunks = list(build.chunks(prepared))
        self.assertEqual(len(clean_chunks), len(raw_chunks))
        self.assertEqual(
            [(c[0]["start"], c[-1]["end"]) for c in clean_chunks],
            [(c[0]["start"], c[-1]["end"]) for c in raw_chunks],
        )
        active = [s for s in prepared if s["text"]]
        chunk_text = " ".join(s["text"] for s in active)
        packed = json.loads(build.speaker_turns(active, self.identities))
        # Verify worker.js labeledExcerpt offset invariant: sum(len + gap) - 1 == len(chunk_text)
        self.assertEqual(sum(row[0] + row[3] for row in packed) - 1, len(chunk_text))
        self.assertTrue(all(row[0] > 0 for row in packed))
        self.assertEqual([row[1] for row in packed[:3]], ["あらB", "ピジェ", "あらB"])

        # Fully-unclear chunk emits empty text and "[]" speaker_turns without error.
        self.assertEqual(json.loads(build.speaker_turns([], self.identities)), [])


class CaptionsTurnsTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("budoux") is not None, "budoux not installed")
    def test_captions_turns_and_hide_unclear(self):
        c_spec = importlib.util.spec_from_file_location("build_captions", ROOT / "scripts/build_captions.py")
        captions = importlib.util.module_from_spec(c_spec)
        c_spec.loader.exec_module(captions)

        actors = {
            "ark_B": {"name": "あらB", "image_url": "/images/actors/ark_B.jpg"},
            "xiPJ": {"name": "ピジェ", "image_url": "/images/actors/xiPJ.jpg"},
        }
        data = {
            "speaker_identities": {
                "SPEAKER_00": {"status": "confirmed", "actor_id": "ark_B", "name": "あらB", "role": "host"},
                "SPEAKER_01": {"status": "confirmed", "actor_id": "xiPJ", "name": "ピジェ", "role": "guest"},
            },
            "segments": [
                {"id": 0, "part": 1, "start": 10.0, "end": 20.0, "speaker": "SPEAKER_00",
                 "text": "最初の話です。謎の部分です。最後の話です。"}
            ],
        }
        turns_doc = {
            "parts": [{"part": 1}],
            "turns": [
                {"part": 1, "start": 10.0, "end": 14.0, "speaker": "SPEAKER_00", "text": "最初の話です。"},
                {"part": 1, "start": 14.0, "end": 20.0, "speaker": "SPEAKER_01",
                 "text": "謎の部分です。最後の話です。", "unclear_spans": [[0, 7]]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            (tmp_root / "turns").mkdir()
            (tmp_root / "turns" / "Ep999.json").write_text(json.dumps(turns_doc), encoding="utf-8")
            old_transcripts = captions.TRANSCRIPTS
            captions.TRANSCRIPTS = tmp_root
            try:
                speakers_all, lines_all, _, used_turns = captions.build_episode_captions(
                    "999", data, [(0, 10, 30)], actors, hide_unclear=False
                )
                speakers_clean, lines_clean, _, _ = captions.build_episode_captions(
                    "999", data, [(0, 10, 30)], actors, hide_unclear=True
                )
            finally:
                captions.TRANSCRIPTS = old_transcripts

        self.assertTrue(used_turns)
        self.assertEqual([line[3].replace("|", "") for line in lines_all], ["最初の話です。", "謎の部分です。", "最後の話です。"])
        self.assertEqual([speakers_all[line[2]][0] for line in lines_all], ["あらB", "ピジェ", "ピジェ"])
        self.assertEqual([line[3].replace("|", "") for line in lines_clean], ["最初の話です。", "最後の話です。"])
        self.assertEqual([speakers_clean[line[2]][0] for line in lines_clean], ["あらB", "ピジェ"])
        self.assertAlmostEqual(lines_clean[1][1], 17.0, places=1)


if __name__ == "__main__":
    unittest.main()

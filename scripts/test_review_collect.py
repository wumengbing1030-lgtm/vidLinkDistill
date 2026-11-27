"""Regression checks for embedded captions and the shared playback timeline."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import guide
from guide_media import read, save


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class TrackCollectionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "out"
        self.media = self.base / "lesson.mkv"
        self.entry = dict(source=str(self.media), title="讲解")
        self.args = argparse.Namespace(rate=4, refresh=False, model="test", profile="lecture")

    def make_media(self, *args):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=blue:s=64x48:r=10:d=4", *args, "-c:v", "mpeg4",
                        "-threads", "1", str(self.media)], check=True)

    def test_embedded_captions_arrive_before_frames_and_are_reused(self):
        subtitle = self.base / "script.srt"
        subtitle.write_text("1\n00:00:00,200 --> 00:00:03,800\n独有数字 42\n", encoding="utf-8")
        self.make_media("-i", str(subtitle), "-map", "0:v", "-map", "1:s", "-c:s", "srt",
                        "-metadata:s:s:0", "language=zho")
        extract = guide.extract_frames

        def check_preview(*args, **kwargs):
            preview = read(next(self.root.rglob("preview.json")))
            self.assertEqual(preview["captions"][0]["text"], "独有数字 42")
            self.assertTrue(kwargs.get("lecture"))
            return extract(*args, **kwargs)

        with patch("guide.extract_frames", side_effect=check_preview):
            collected = guide.collect_episode(self.entry, self.root, self.args)
        self.assertEqual(collected["state"], "collected", collected["gaps"])
        evidence = read(collected["evidence"])
        row, = [r for r in evidence["records"] if r["kind"] == "S"]
        self.assertEqual((row["t"], row["end"]), (0.2, 3.8))
        self.assertIn("zho", row["track"])
        with patch("guide.embedded_captions", side_effect=AssertionError("reread subtitles")):
            cached = guide.collect_episode(self.entry, self.root, self.args)
        self.assertEqual(cached["state"], "cached")
        preview = read(next(self.root.rglob("preview.json")))
        self.assertEqual(preview["captions"][0]["text"], "独有数字 42")

    def test_bitmap_gap_keeps_readable_captions_and_frames(self):
        subtitle = self.base / "script.srt"
        subtitle.write_text("1\n00:00:00,000 --> 00:00:04,000\n第一轨\n", encoding="utf-8")
        self.make_media("-i", str(subtitle), "-map", "0:v", "-map", "1:s", "-c:s", "srt")
        original = guide.media_streams
        def add_bitmap(path):
            streams, duration, origin = original(path)
            return [*streams, dict(index=2, codec_type="subtitle", codec_name="hdmv_pgs_subtitle")], duration, origin
        with patch("guide.media_streams", side_effect=add_bitmap):
            collected = guide.collect_episode(self.entry, self.root, self.args)
        self.assertEqual(collected["state"], "partial")
        self.assertIn("位图", collected["gaps"][0])
        self.assertEqual({r["kind"] for r in read(collected["evidence"])["records"]}, {"S", "V"})

    def test_delayed_audio_reuses_old_relative_transcript(self):
        self.make_media("-itsoffset", "2", "-f", "lavfi", "-i", "sine=d=1:r=16000",
                        "-map", "0:v", "-map", "1:a", "-c:a", "pcm_s16le")
        content = guide.fingerprint(self.media, self.root)
        store = self.root / "cache" / content
        modelkey = guide.identity([self.args.model, content])[:16]
        save(store / f"speech-v2-{modelkey}.json", dict(rows=[dict(t=0., end=1., text="首句")]))
        old_settings = dict(version=guide.VERSION, rate=self.args.rate, model=self.args.model,
                            audio_hash=content, profile=self.args.profile)
        old_signature = guide.identity([old_settings, content, [], self.entry["title"]])
        box = self.root / "work" / guide.identity([self.entry["source"], [], []])[:20]
        save(box / "evidence.json", dict(signature=old_signature, gaps=[], records=[
            dict(id="A0001", kind="A", t=0., end=1., text="首句")]))
        with patch("guide.speech", side_effect=AssertionError("reran recognition")), \
             patch("guide_media.ocr_picture", return_value=[]):
            collected = guide.collect_episode(self.entry, self.root, self.args)
        self.assertEqual(collected["state"], "collected", collected["gaps"])
        records = read(collected["evidence"])["records"]
        row, = [r for r in records if r["kind"] == "A"]
        self.assertEqual((row["t"], row["end"]), (2., 3.))
        self.assertEqual(read(next(self.root.rglob("preview.json")))["speech"][0]["t"], 2.)

    def test_unchanged_legacy_edition_can_still_return_early(self):
        self.make_media()
        with patch("guide_media.ocr_picture", return_value=[]):
            collected = guide.collect_episode(self.entry, self.root, self.args)
        path = Path(collected["evidence"])
        evidence = read(path)
        content = guide.fingerprint(self.media, self.root)
        old_settings = dict(version=guide.VERSION, rate=self.args.rate, model=self.args.model,
                            audio_hash=content, profile=self.args.profile)
        self.assertEqual(evidence["signature"], guide.identity([old_settings, content, [], self.entry["title"]]))
        evidence["edition"] = "existing-handbook-edition"
        save(path, evidence)
        with patch("guide.extract_frames", side_effect=AssertionError("redecoded media")):
            self.assertEqual(guide.collect_episode(self.entry, self.root, self.args)["state"], "cached")
        self.assertEqual(read(path)["edition"], "existing-handbook-edition")


if __name__ == "__main__":
    unittest.main()

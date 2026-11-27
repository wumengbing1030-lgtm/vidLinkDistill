"""Regression checks for published episode status and chapter-local navigation."""
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from guide import collect_episode
from guide_media import lecture_sheets, read, save
from guide_render import build


class PublicationReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "run"
        self.root.mkdir()
        self.manual = self.root / "manual"
        self.episodes = []
        for number, color in enumerate(("red", "blue"), 1):
            picture = base / f"{number}.png"
            Image.new("RGB", (96, 48), color).save(picture)
            ep = dict(number=number, title=f"图例 {number}", source=str(picture))
            args = Namespace(refresh=False, cookies=None, model="test", rate=4, profile="detail")
            ep.update(collect_episode(ep, self.root, args))
            data = read(ep["evidence"])
            ref = [data["records"][0]["id"]]
            observation = dict(text=f"此集展示颜色 {color}", refs=ref)
            draft = dict(
                edition=data["edition"], goal="读出本集颜色", context="观察配色样本。",
                context_refs=ref, principles=[observation],
                steps=[
                    dict(title="找到色卡", refs=ref, screen=[observation], actions=["查看色卡。"],
                         checkpoint="已看到色块"),
                    dict(title="对照颜色", refs=ref, actions=["对照样本。"], checkpoint="颜色相符",
                         branches=[dict(when="颜色不符", to=1)]),
                ],
            )
            save(ep["guide"], draft)
            self.episodes.append(ep)
        self.save_series()

    def save_series(self):
        save(self.root / "series.json", dict(name="色卡教程", episodes=self.episodes))

    def test_missing_frame_marks_its_chapter_and_recovers_on_restore(self):
        self.assertEqual(build(self.root), 0)
        ep = self.episodes[0]
        frame = Path(read(ep["evidence"])["records"][0]["image"])
        saved = frame.read_bytes()
        frame.unlink()
        self.assertEqual(build(self.root), 2)
        for file in ("handbook.html", "handbook.md", "EP01.html", "EP01.md"):
            text = (self.manual / file).read_text()
            self.assertIn("原图缺失", text)
            self.assertIn("V0001", text)
        self.assertNotIn("原图缺失", (self.manual / "EP02.html").read_text())
        frame.write_bytes(saved)
        self.assertEqual(build(self.root), 0)
        self.assertIn("<image ", (self.manual / "EP01-route.svg").read_text())

    def test_invalid_draft_replaces_stale_outputs_and_keeps_other_episode(self):
        self.assertEqual(build(self.root), 0)
        initial = (self.manual / "handbook.html").read_text()
        self.assertIn('href="#e2-s1"', initial)
        self.assertIn('id="e2-s1"', initial)
        standalone = (self.manual / "EP02.html").read_text()
        self.assertIn('href="#e2-s1"', standalone)
        self.assertNotIn('href="#e1-s1"', standalone)
        self.assertTrue((self.manual / "EP02-route.svg").is_file())
        draft_file = self.episodes[1]["guide"]
        draft = read(draft_file)
        draft["steps"][0] = None
        save(draft_file, draft)
        self.assertEqual(build(self.root), 2)
        self.assertFalse((self.manual / "EP02-route.svg").exists())
        for filename in ("EP02.html", "EP02.md", "handbook.html", "handbook.md"):
            text = (self.manual / filename).read_text()
            self.assertIn("steps 第 1 项", text)
            self.assertNotIn("此集展示颜色 blue", text)
        self.assertIn("此集展示颜色 red", (self.manual / "handbook.html").read_text())

    def test_partial_manifest_and_missing_evidence_are_visible(self):
        episode = self.episodes[0]
        episode.update(state="partial", gaps=["字幕仍待补采"])
        self.save_series()
        self.assertEqual(build(self.root), 2)
        self.assertIn("字幕仍待补采", (self.manual / "EP01.md").read_text())
        Path(episode["evidence"]).unlink()
        self.assertEqual(build(self.root), 2)
        self.assertIn("缺少本集证据文件", (self.manual / "EP01.md").read_text())
        self.assertFalse((self.manual / "EP01-route.svg").exists())


class LectureSheetReuseTest(unittest.TestCase):
    def test_exact_hits_and_independent_page_rebuilds(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            rows = []
            for i in range(13):
                frame = folder / f"{i}.png"
                Image.new("RGB", (48, 32), (i * 12, 30, 50)).save(frame)
                rows.append(dict(t=float(i), image=str(frame)))
            with patch("guide_media.Image.open", wraps=Image.open) as decode:
                paths = lecture_sheets(rows, folder)
                self.assertEqual(decode.call_count, 13)
                decode.reset_mock()
                self.assertEqual(lecture_sheets(rows, folder), paths)
                decode.assert_not_called()

                original = Path(paths[1]).read_bytes()
                rows[-1]["t"] = 48.0
                lecture_sheets(rows, folder)
                self.assertEqual(decode.call_count, 1)
                self.assertNotEqual(Path(paths[1]).read_bytes(), original)
                decode.reset_mock()

                original = Path(paths[0]).read_bytes()
                Image.new("RGB", (48, 32), "green").save(rows[0]["image"])
                lecture_sheets(rows, folder)
                self.assertEqual(decode.call_count, 12)
                self.assertNotEqual(Path(paths[0]).read_bytes(), original)
                decode.reset_mock()

                Path(paths[1]).unlink()
                self.assertEqual(lecture_sheets(rows, folder), paths)
                self.assertTrue(Path(paths[1]).is_file())
                self.assertEqual(decode.call_count, 1)

    def test_untimed_attachment_and_unavailable_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = folder / "slide.png"
            Image.new("RGB", (48, 32), "orange").save(original)
            rows = [dict(image=str(original), id="V0001")]
            paths = lecture_sheets(rows, folder)
            self.assertEqual(len(paths), 1)
            (folder / "preview-sheets-v1.json").write_text("{")
            with patch("guide_media.save", side_effect=OSError("缓存索引只读")):
                self.assertEqual(lecture_sheets(rows, folder), paths)
            original.unlink()
            self.assertEqual(lecture_sheets(rows, folder), [])


if __name__ == "__main__":
    unittest.main()

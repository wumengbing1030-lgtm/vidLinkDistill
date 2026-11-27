"""Reader-facing regressions for evidence-linked actions and direct chat output."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from guide_copy import brief, opening_claims
from guide_media import save
from guide_render import validate


class ReaderCopyTest(unittest.TestCase):
    def setUp(self):
        self.rows = [{"kind":"S", "id":"S0001", "t":4, "text":"选三列"}]
        self.data = {"title":"导出列", "edition":"same", "records":self.rows, "gaps":[]}
        self.claim = {"text":"预览需要三列。", "refs":["S0001"]}
        self.guide = dict(edition="same", context="导出记录。", context_refs=["S0001"],
                          goal="设置导出列。", principles=[self.claim],
                          steps=[dict(title="检查预览", refs=["S0001"], spoken=[self.claim],
                                      actions=["核对列数。"], checkpoint="结果可读。")])

    def test_old_copy_and_new_citations(self):
        self.assertEqual(opening_claims(self.guide),[self.claim])
        g = deepcopy(self.guide)
        g["lead"] = [dict(text="先确认导出范围。", refs=["S0001"])]
        g["steps"][0]["actions"] = [dict(text="对照三列。", refs=["S0001"])]
        validate(g,self.data)
        self.assertEqual(opening_claims(g),g["lead"])
        for field in (g["lead"],g["steps"][0]["actions"]):
            previous = field[0]["refs"]
            field[0]["refs"] = ["S9999"]
            with self.assertRaises(ValueError):
                validate(g,self.data)
            field[0]["refs"] = previous

    def test_chat_contains_text_and_surfaces_partial(self):
        with TemporaryDirectory() as d:
            folder=Path(d)
            save(folder/"evidence.json",self.data)
            save(folder/"guide.json",self.guide)
            ep=dict(number=2,state="partial",gaps=["原音待补"],evidence=str(folder/"evidence.json"),
                    guide=str(folder/"guide.json"))
            save(folder/"series.json",{"episodes":[ep]})
            out=StringIO()
            with redirect_stdout(out):
                brief(folder,2)
            lines=out.getvalue().splitlines()
            self.assertEqual(lines[:2],["导出列","预览需要三列。"])
            self.assertIn("待核对 · 原音待补",lines)
            self.assertIn("核对列数。",lines)
            with self.assertRaises(ValueError):
                brief(folder,1)

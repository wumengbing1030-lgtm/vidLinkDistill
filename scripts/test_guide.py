"""Offline regression checks for evidence collection, recovery, merging and publication."""
import argparse
import copy
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import guide
from guide_media import read,save
from guide_render import build,validate
from guide_sources import flat_entries, local_entries


class ManualTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir=Path(self.temp.name)
        self.root=self.dir/"run"
        self.root.mkdir()
        self.args=argparse.Namespace(refresh=False,cookies=None,jobs=2,model="test",rate=4)
        self.sub=self.dir/"demo.zh.srt"
        self.sub.write_text("1\n00:00:00,000 --> 00:00:01,000\n字幕独有：选 3 列。",encoding="utf-8")

    def make_media(self):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("media fixture requires FFmpeg")
        p=self.dir/"demo.mp4"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=blue:s=96x64:r=8:d=1.5",
                        "-f","lavfi","-i","anullsrc=r=16000:cl=mono","-t","1.5","-threads","1",
                        "-c:v","mpeg4","-c:a","aac",str(p)],check=True)
        return local_entries([p,self.sub])[0]

    def test_nested_catalog_and_missing_item(self):
        tree=dict(entries=[dict(title="系列",entries=[dict(title="第一集",url="https://local.test/a"),None]),
                           dict(title="第三集",webpage_url="https://local.test/b")])
        rows=list(flat_entries(tree))
        self.assertEqual([r["title"] for r in rows],["第一集","不可访问条目 2","第三集"])
        self.assertIn("issue",rows[1])

    def test_stream_recovery_reuse_and_invalidation(self):
        ep=self.make_media()
        with patch("guide.speech",side_effect=RuntimeError("识别服务离线")),patch("guide_media.ocr_picture",return_value=["设置 17"]):
            partial=guide.collect_episode(ep,self.root,self.args)
        self.assertEqual(partial["state"],"partial")
        original=read(partial["evidence"])
        self.assertEqual({r["kind"] for r in original["records"]},{"S","V"})
        fake=[dict(t=0.,end=1.,text="口播独有：先锁定原始表。")]
        with patch("guide.speech",return_value=fake) as voice,patch("guide.extract_frames",side_effect=AssertionError("重复提取画面")):
            fixed=guide.collect_episode(ep,self.root,self.args)
            self.assertEqual(fixed["state"],"collected")
            self.assertEqual(guide.collect_episode(ep,self.root,self.args)["state"],"cached")
            ed=read(fixed["evidence"])
            self.assertEqual({r["kind"] for r in ed["records"]},{"S","V","A"})
            self.assertFalse(ed["gaps"])
            self.sub.write_text("1\n00:00:00,000 --> 00:00:01,000\n字幕改为选 4 列。",encoding="utf-8")
            changed=guide.collect_episode(ep,self.root,self.args)
            self.assertNotEqual(ed["edition"],read(changed["evidence"])["edition"])
            self.assertEqual(voice.call_count,1)

    def test_coverage_and_publication(self):
        data=dict(edition="test-v1",title="导出",source="demo.mp4",gaps=[],notices=[],
                  records=[dict(id="V0001",kind="V",t=0.,text="CSV"),
                           dict(id="S0001",kind="S",t=0.,text="选对编码"),
                           dict(id="A0001",kind="A",t=0.,text="核对原表行数")])
        words=dict(refs=["A0001","S0001"],text="核对原表行数和导出编码。")
        screen=dict(refs=["V0001"],text="格式栏显示 CSV。")
        g=dict(edition="test-v1",goal="输出名单",context="本片说明导出步骤。",
               context_refs=["S0001"],steps=[dict(title="选格式",actions=["选择 CSV"],refs=["V0001"],
               checkpoint="格式正确",screen=[screen],spoken=[words]),dict(title="复核名单",
               actions=["对照原表"],refs=["A0001"],checkpoint="行数一致",branches=[dict(when="有乱码",to=1)])],
               principles=[words])
        validate(g,data)
        bad=copy.deepcopy(g); bad["steps"][0]["screen"]=[]
        with self.assertRaises(ValueError):validate(bad,data)
        bad=copy.deepcopy(g); bad["edition"]="stale"
        with self.assertRaises(ValueError):validate(bad,data)
        bad=copy.deepcopy(g); bad["steps"][1]["branches"][0]["to"]=3
        with self.assertRaises(ValueError):validate(bad,data)
        save(self.root/"evidence.json",data);save(self.root/"guide.json",g)
        ep=dict(number=1,title="导出",state="collected",source="demo.mp4",evidence=str(self.root/"evidence.json"),guide=str(self.root/"guide.json"))
        series=dict(name="工作坊",episodes=[ep])
        save(self.root/"series.json",series)
        self.assertEqual(build(self.root),0)
        result=(self.root/"manual"/"handbook.html").read_text()
        self.assertIn('href="#e1-s1"><text',result)
        ET.parse(self.root/"manual"/"EP01-route.svg")
        series["episodes"].append(dict(number=2,title="未公开",source="",state="failed",gaps=["平台缺项"]))
        save(self.root/"series.json",series)
        self.assertEqual(build(self.root),2)
        self.assertIn("平台缺项",(self.root/"manual"/"handbook.html").read_text())
        self.assertTrue((self.root/"manual"/"EP01.html").is_file())


if __name__=="__main__":
    unittest.main()


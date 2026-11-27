"""Protect the fast public-share path and lecture/detail selection."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from guide_media import extract_frames, read
from guide_rednote import page_assets, single_page
from guide_sources import enumerate_url
from PIL import Image


class FastLectureTest(unittest.TestCase):
    def test_original_caption_and_public_url_kinds(self):
        english='https://media.rednotecdn.com/en.srt?t=x&k=y'
        native='https://media.rednotecdn.com/zh.srt?t=x&k=y'
        payload={'subtitles':{'en-US':[{'url':english}],'source':[{'url':native}],'zh-CN':[{'url':native}]}}
        html='<meta property="og:video" content="https://media.rednotecdn.com/x.mp4">'
        _,video,tracks=page_assets(html+json.dumps(json.dumps(payload)))
        self.assertTrue(video)
        self.assertEqual(tracks,[native,english])
        self.assertTrue(single_page('https://www.rednote.com/discovery/item/'+'a'*24))
        self.assertFalse(single_page('https://www.rednote.com/user/profile/'+'a'*24))
        with patch('guide_rednote.public_page',return_value=('课堂','video',[])):
            self.assertEqual(enumerate_url('https://xhslink.cn/o/abc','auto',None)[0]['title'],'课堂')

    def test_lecture_keeps_short_scene_and_last_frame_without_ocr(self):
        frames=[(n/2,Image.new('RGB',(64,48),'white' if n==5 else 'black')) for n in range(19)]
        with tempfile.TemporaryDirectory() as box, patch('guide_media.sampled_frames',return_value=frames), patch('guide_media.ocr_picture',side_effect=AssertionError):
            rows,_=extract_frames('clip',Path(box),lecture=True)
        times=[r['t'] for r in rows]
        self.assertIn(2.5,times)
        self.assertIn(3.0,times)
        self.assertEqual([times[0],times[-1]],[0,9])
        self.assertLess(len(times),len(frames))

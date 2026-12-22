"""配布した実際の見本を、端末にも Windows OCR にも依存せずに照合する。"""

import unittest
from unittest.mock import patch

import numpy as np

import fgo_tutorial as tutorial
import target
from tools.tutorial_assets import KEYS, REGIONS


class BundledSampleTests(unittest.TestCase):
    def setUp(self):
        # ダウンロード後に利用者が追加した画像を検査対象に混ぜない。
        with_empty_paths = target.SAMPLE_DIR / "_unused"
        self.enterContext(patch.multiple(target, TEMPLATE_DIR=with_empty_paths / "template",
                                         SCREEN_DIR=with_empty_paths / "screens"))
        self.d = target.open_device()
        self.buttons = tutorial.load_buttons(self.d)

    def frame(self, name):
        return self.d.template(target.tutorial_pair(KEYS[name])[1])

    def test_all_pairs_match_at_the_registered_regions(self):
        self.assertEqual(len(self.buttons), 29)
        for name, key in KEYS.items():
            with self.subTest(name=name):
                path, source = target.tutorial_pair(key)
                self.assertTrue(source.is_relative_to(target.SAMPLE_DIR))
                x, y, w, h = REGIONS[name]
                frame = self.frame(name)
                self.assertEqual(frame.shape[:2], (720, 1280))
                np.testing.assert_array_equal(frame[y:y+h, x:x+w], self.d.template(path))

    def test_battle_and_stop(self):
        for name, expected in (("03_attack", "Attack"), ("04_cards", "カード 1"),
                               ("Excalibur", "宝具"), ("EnemyTarget", "敵の中央枠"),
                               ("stop", "停止用の見本を検出")):
            with self.subTest(name=name):
                action = tutorial.decide(self.d, self.frame(name), self.buttons, [], set())
                self.assertEqual(action.name, expected)

    def test_summon_markers_and_result(self):
        tutorial.validate_summon_templates(self.d)
        for name in tutorial.SUMMON_ACTIONS:
            with self.subTest(name=name):
                self.assertTrue(tutorial.summon_marker(self.d, self.frame(name), name))
        self.assertTrue(tutorial.summon_result(self.d, self.frame("SummonResult")))
        self.assertFalse(tutorial.summon_result(self.d, self.frame("SummonConfirm")))

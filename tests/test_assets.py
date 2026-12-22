"""保存名、切り出し、端末接続前の停止条件を合成画像で確認する。"""

import io
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from muplay import TemplateError
from muplay.vision import imread_u

import fgo_tutorial as tutorial
import target
from tools import cut, match_check
from tools.images import save_png
from tools.tutorial_assets import GROUPS, KEYS, REGIONS


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).resolve().parent / f".tmp-{uuid4().hex}"
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)
        self.enterContext(patch.multiple(target, TEMPLATE_DIR=self.folder / "template",
                                         SCREEN_DIR=self.folder / "screens",
                                         SAMPLE_DIR=self.folder / "samples"))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))

    def test_unique_names_and_valid_regions(self):
        self.assertEqual(sum(map(len, GROUPS.values())), len(KEYS))
        self.assertEqual(len(KEYS), 32)
        self.assertEqual(tutorial.SUMMON_AREAS.keys(), tutorial.SUMMON_ACTIONS.keys())
        for x, y, w, h in REGIONS.values():
            self.assertTrue(0 <= x < x + w <= 1280 and 0 <= y < y + h <= 720)

    def test_earlier_capture_names_point_to_same_pair(self):
        for old, new in (("battle/attack", "02_battle/03_attack"),
                         ("practice/Loading", "01_start/Loading"),
                         ("fgo/tutorial/stop", "06_summon/stop")):
            self.assertEqual(target.template(old), target.TEMPLATE_DIR / f"fgo/tutorial/{new}.png")
            self.assertEqual(target.screen(old), target.SCREEN_DIR / f"fgo/tutorial/{new}-screen.png")
        self.assertEqual(target.template("practice/start"), target.TEMPLATE_DIR / "practice/start.png")

    def test_auto_cut_reproduces_crop_and_full_frame(self):
        img = np.random.default_rng(17).integers(0, 256, (720, 1280, 3), dtype=np.uint8)
        source = self.folder / "input.png"
        save_png(source, img)
        with patch("sys.argv", ["cut", "Summon11", "--auto", "--file", str(source)]):
            cut.main()
        key = KEYS["Summon11"]
        self.assertTrue(np.array_equal(imread_u(target.screen(key)), img))
        self.assertTrue(np.array_equal(imread_u(target.template(key)), img[330:385, 686:916]))

    def test_local_pair_never_silently_mixes_with_bundled_files(self):
        key = KEYS["01_skip"]
        folder = target.SAMPLE_DIR / "01_start"
        folder.mkdir(parents=True)
        pair = folder / "01_skip.png", folder / "01_skip-screen.png"
        for path in pair:
            path.touch()
        self.assertEqual(target.tutorial_pair(key), pair)
        local = target.template(key), target.screen(key)
        local[0].parent.mkdir(parents=True)
        local[0].touch()
        self.assertEqual(target.tutorial_pair(key), local)
        with self.assertRaisesRegex(TemplateError, "元画面"):
            tutorial.load_buttons(target.open_device())

    def test_auto_cut_rejects_wrong_resolution_before_writing(self):
        with patch("sys.argv", ["cut", "01_skip", "--auto"]), \
                patch.object(cut, "get_frame", return_value=np.zeros((300, 400, 3), np.uint8)), \
                self.assertRaisesRegex(SystemExit, "1280"):
            cut.main()
        self.assertFalse(target.SCREEN_DIR.exists())
        self.assertFalse(target.TEMPLATE_DIR.exists())

    def test_missing_full_frame_is_reported(self):
        save_png(target.template(KEYS["01_skip"]), np.zeros((20, 30, 3), np.uint8))
        tutorial.show_assets()
        self.assertIn("01_skip　不足 元画面", self.out.getvalue())
        with self.assertRaisesRegex(TemplateError, "01_skip-screen.png"):
            tutorial.load_buttons(target.open_device())

    def test_demo_and_inventory_do_not_open_device(self):
        with patch.object(tutorial, "open_device") as device, patch.object(tutorial, "ocr") as ocr:
            for mode in ("--demo", "--assets"):
                with patch("sys.argv", ["tutorial", mode]):
                    tutorial.main()
            device.assert_not_called()
            ocr.assert_not_called()
        for label in ("SKIP (1140, 70)", "暗転 待機", "停止", "0/32"):
            self.assertIn(label, self.out.getvalue())

    def test_run_needs_stop_and_summon_samples_before_connection(self):
        with patch.object(tutorial, "open_device") as device, \
                patch.object(tutorial, "load_buttons") as buttons:
            for options, names, reason in (([], [], "stop"), (["--summon"], ["stop"], "見本")):
                buttons.return_value = [tutorial.Button(n, Path(), Path(), (0, 0, 1, 1)) for n in names]
                with patch("sys.argv", ["tutorial", "--run", *options]), \
                        self.assertLogs(tutorial.log, "ERROR") as logs, self.assertRaises(SystemExit):
                    tutorial.main()
                self.assertIn(reason, logs.output[0])
            device.return_value.__enter__.assert_not_called()

    def test_match_check_excludes_result_records(self):
        img = np.random.default_rng(8).integers(0, 256, (120, 220, 3), dtype=np.uint8)
        record = target.result_dir() / "summon11-example.png"
        save_png(record, img)
        sample = target.template(KEYS["01_skip"])
        save_png(sample, img[10:35, 60:110])
        hits = match_check.rank_matches(img, target.TEMPLATE_DIR, target.THRESHOLD)
        self.assertEqual([path for path, _ in hits], [sample])
        self.assertTrue(record.exists())

import io
import shutil
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch
from uuid import uuid4

import cv2
import numpy as np
from muplay import Device, MuplayError, OperationTimeout, TemplateError
from muplay.vision import imread_u

import fgo_tutorial as tutorial
import target
from tools.images import save_png


def png(frame):
    return cv2.imencode(".png", frame)[1].tobytes()


class TutorialTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).resolve().parent / f".tmp-{uuid4().hex}"
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)
        self.enterContext(patch.multiple(target, TEMPLATE_DIR=self.folder / "template",
                                         SCREEN_DIR=self.folder / "screens",
                                         SAMPLE_DIR=self.folder / "samples"))
        self.enterContext(patch.object(tutorial, "POLL_INTERVAL", 0))
        self.adb = Mock(path="offline")
        self.adb.screen_size.return_value = (320, 180)
        self.adb.current_activity.return_value = tutorial.PACKAGE + "/.Main"
        self.device = Device(serial="offline", adb=self.adb, threshold=target.THRESHOLD)
        # 実際の FGO 画像や端末は使わず、見本と元画面の組を生成する。
        rng = np.random.default_rng(18)
        self.frames = {}
        for name, x, y in [("01_skip", 292, 16), ("02_skip_yes", 218, 117),
                           ("03_attack", 273, 135), ("04_cards", 275, 167),
                           ("05_next", 282, 158), ("stop", 160, 140)]:
            frame = rng.integers(0, 256, (180, 320, 3), dtype=np.uint8)
            self.frames[name] = frame
            save_png(target.screen("fgo/tutorial/" + name), frame)
            save_png(target.template("fgo/tutorial/" + name), frame[y-10:y+10, x-18:x+18])

    def run_frames(self, names, lines=None):
        self.adb.screencap.side_effect = [png(self.frames[name]) for name in names]
        with patch.object(tutorial, "read_text", return_value=lines or []):
            tutorial.run_tutorial(self.device, tutorial.load_buttons(self.device), self.folder, 10)

    def test_single_tutorial_stops_before_summon(self):
        # 各タップは候補2枚＋直前の再撮影1枚。最後の画面には入力しない。
        route = ["01_skip", "02_skip_yes", "03_attack"] + ["04_cards"] * 3 + ["05_next"]
        self.run_frames([name for name in route for _ in range(3)] + ["stop"])
        self.assertEqual(self.adb.tap.call_args_list, [
            call(292, 16), call(218, 117), call(284, 152),
            call(32, 114), call(96, 114), call(160, 114), call(282, 158),
        ])
        self.assertTrue(np.array_equal(imread_u(self.folder / "before-summon.png"), self.frames["stop"]))
        self.adb.clear.assert_not_called()
        self.adb.input_text.assert_not_called()

    def test_stop_marker_beats_action_and_ocr(self):
        self.frames["stop"][6:26, 274:310] = self.frames["01_skip"][6:26, 274:310]
        self.run_frames(["stop"], [("SKIP", 292, 16)])
        self.adb.tap.assert_not_called()

    def test_summon_text_preempts_button(self):
        self.run_frames(["01_skip"], [(tutorial.normalize("１１ 回 召 喚"), 160, 140)])
        self.adb.tap.assert_not_called()

    def test_screen_changed_during_ocr(self):
        self.run_frames(["01_skip", "01_skip", "stop", "stop"])
        self.adb.tap.assert_not_called()

    def test_stop_marker_on_last_frame_even_when_old_button_remains(self):
        self.frames["stop"][:40, 240:] = self.frames["01_skip"][:40, 240:]
        self.run_frames(["01_skip", "01_skip", "stop", "stop"])
        self.adb.tap.assert_not_called()

    def test_main_menu_guide_stops_before_summon(self):
        frame = self.frames["04_cards"].copy()
        frame[145:, 245:] = 0
        self.frames["MainMenuGuide"] = frame
        save_png(target.screen("fgo/tutorial/MainMenuGuide"), frame)
        save_png(target.template("fgo/tutorial/MainMenuGuide"), frame[78:97, 80:240])
        self.run_frames(["MainMenuGuide"] * 3 + ["stop"])
        self.adb.tap.assert_called_once_with(296, 163)
        self.assertTrue((self.folder / "before-summon.png").is_file())

    def test_other_app_before_tap(self):
        self.adb.current_activity.side_effect = [tutorial.PACKAGE + "/.Main"] * 4 + [tutorial.PACKAGE + ".x/.Main"]
        with self.assertRaisesRegex(MuplayError, "最前面"):
            self.run_frames(["03_attack"] * 3)
        self.adb.tap.assert_not_called()

    def test_stuck_button_does_not_repeat(self):
        self.run_frames(["01_skip"] * 6 + ["stop"])
        self.adb.tap.assert_called_once_with(292, 16)

    def test_skip_text_with_bright_transparent_background(self):
        frame = self.frames["01_skip"]
        patch_image = frame[6:26, 274:310]
        letters = np.random.default_rng(14).random(patch_image.shape[:2]) < .3
        patch_image[:] = 10
        patch_image[letters] = 255
        save_png(target.screen("fgo/tutorial/01_skip"), frame)
        save_png(target.template("fgo/tutorial/01_skip"), patch_image)
        buttons = tutorial.load_buttons(self.device)
        patch_image[~letters] = np.random.default_rng(33).integers(135, 254, ((~letters).sum(), 3))
        self.assertFalse(self.device.match_on(frame, target.template("fgo/tutorial/01_skip")).found)
        self.assertEqual(tutorial.decide(self.device, frame, buttons, [], set()).name, "SKIP")
        patch_image[:] = 255
        self.assertIsNone(tutorial.decide(self.device, frame, buttons, [], set()))

    def test_overlay_discards_dimmed_button(self):
        frame = self.frames["03_attack"] // 3
        # 相関係数はほぼ1でも、暗転している Attack は押さない。
        self.assertTrue(self.device.match_on(frame, target.template("fgo/tutorial/03_attack")).found)
        buttons = tutorial.load_buttons(self.device)
        self.assertIsNone(tutorial.decide(self.device, frame, buttons, [], set()))

    def test_attack_ignores_moving_text_and_checks_static_rim_before_tap(self):
        frame = self.frames["03_attack"]
        save_png(target.template("fgo/tutorial/03_attack"), frame[145:159, 266:302])
        buttons = tutorial.load_buttons(self.device)
        animated = frame.copy()
        animated[145:158, 264:304] = 0
        self.assertFalse(self.device.match_on(animated, target.template("fgo/tutorial/03_attack")).found)
        action = tutorial.decide(self.device, animated, buttons, [], set())
        self.assertEqual(action, tutorial.Action("Attack", (284, 152)))
        self.adb.screencap.return_value = png(frame)
        self.assertTrue(tutorial.unchanged(self.device, animated, action, buttons))
        changed = animated.copy()
        changed[159:171, 262:305] = 0
        self.assertIsNone(tutorial.decide(self.device, changed, buttons, [], set()))
        self.adb.screencap.return_value = png(changed)
        self.assertFalse(tutorial.unchanged(self.device, animated, action, buttons))

    def test_battle_points_for_all_five_columns_and_special(self):
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[:] = 130
        for i, x in enumerate([128, 384, 640, 896, 1152]):
            self.assertEqual(tutorial.choose_card(frame, [i], set()).point, (x, 454))
        self.assertEqual(tutorial.battle_action(frame, "Attack").point, (1136, 609))
        self.assertEqual(tutorial.battle_action(frame, "宝具").point, (410, 250))
        with patch.dict(target.BATTLE_POINTS, {"カード 2": (400, 490)}):
            self.assertEqual(tutorial.choose_card(frame, [1], set()).point, (400, 490))

    def test_special_uses_guide_without_a_cutout_or_moving_card_art(self):
        frame = self.frames["04_cards"].copy()
        save_png(target.screen("fgo/tutorial/Excalibur"), frame)
        buttons = tutorial.load_buttons(self.device)
        animated = frame.copy()
        animated[20:93, 75:142] = 0
        action = tutorial.decide(self.device, animated, buttons, [], set())
        self.assertEqual(action, tutorial.Action("宝具", (102, 62)))
        self.adb.screencap.return_value = png(frame)
        self.assertTrue(tutorial.unchanged(self.device, animated, action, buttons))
        animated[31:60, 165:282] = 0
        self.adb.screencap.return_value = png(animated)
        self.assertFalse(tutorial.unchanged(self.device, frame, action, buttons))

    def test_reward_and_summon_have_different_outcomes(self):
        frame = self.frames["05_next"]
        with patch.object(tutorial, "find_buttons", return_value={"PleaseTouch01": (160, 160)}):
            def decide(word):
                return tutorial.decide(self.device, frame, [], [(word, 160, 130)], set())
            self.assertEqual(decide("聖晶石1GET").name, "クエスト報酬")
            self.assertIsNone(decide("聖晶石召喚").point)
            self.assertIsNone(decide("聖晶石1GET11回召喚").point)

    def test_reward_text_appears_before_the_touch_prompt(self):
        frame = self.frames["05_next"]
        lines = [("聖晶石1GET", 160, 118), ("凶骨1GET", 160, 128), ("ピュアプリズム2GET", 160, 138)]
        with patch.object(tutorial, "find_buttons", return_value={}):
            self.assertIsNone(tutorial.decide(self.device, frame, [], lines, set()))
            self.assertIsNone(tutorial.decide(self.device, frame, [], lines[:1], set()).point)
            banner = lines + [("11回召喚", 160, 141)]
            self.assertIsNone(tutorial.decide(self.device, frame, [], banner, set()).point)
        with patch.object(tutorial, "find_buttons", return_value={"PleaseTouch01": (160, 162)}):
            self.assertEqual(tutorial.decide(self.device, frame, [], lines, set()).name, "クエスト報酬")

    def test_name_is_optional_and_must_match_before_confirmation(self):
        frame = self.frames["02_skip_yes"]
        with patch.object(tutorial, "find_buttons", return_value={"NameEntry": (195, 90)}):
            self.assertIsNone(tutorial.decide(self.device, frame, [], [], set()))
        with patch.object(tutorial, "find_buttons", return_value={"NameEntry_decide_yes": (210, 141)}):
            def confirm(word, previous):
                return tutorial.decide(self.device, frame, [], [(word, 150, 80)], set(),
                                       tutorial.Action(previous), "abc")
            self.assertIsNone(confirm("名前ABCX", "名前決定"))
            self.assertIsNone(confirm("名前ABC", "SKIP"))
            self.assertEqual(confirm("名前ABC", "名前決定").name, "名前確認")

    def test_section_and_skill_taps_use_guided_locations(self):
        frame = self.frames["01_skip"]
        for markers, expected in [
            ({"Section1_1", "X-A"}, (225, 46)),
            ({"Section_2-1", "X-B"}, (225, 46)),
            ({"Skill_1_2"}, (41, 146)),
            ({"SkillChose", "SkillDecide"}, (160, 106)),
            ({"EnemyTarget", "03_attack"}, (74, 80)),
        ]:
            with self.subTest(markers=markers), patch.object(
                    tutorial, "find_buttons", return_value=dict.fromkeys(markers, (15, 15))):
                self.assertEqual(tutorial.decide(self.device, frame, [], [], set()).point, expected)

    def test_skill_uses_fixed_points_and_rejects_a_different_dialog(self):
        names = ["Skill_1_2", "SkillDecide", "SkillChose"]
        rng = np.random.default_rng(22)
        for name in names:
            self.frames[name] = rng.integers(0, 256, (180, 320, 3), dtype=np.uint8)
            save_png(target.screen("fgo/tutorial/" + name), self.frames[name])
        custom = {"スキル": (156, 568), "スキル決定": (856, 420), "スキル対象": (648, 416)}
        with patch.dict(target.BATTLE_POINTS, custom):
            buttons = tutorial.load_buttons(self.device)
            action = tutorial.decide(self.device, self.frames["Skill_1_2"], buttons, [], set())
            self.adb.screencap.return_value = png(self.frames["SkillChose"])
            self.assertFalse(tutorial.unchanged(self.device, self.frames["Skill_1_2"], action, buttons))
            self.run_frames([name for name in names for _ in range(3)] + ["stop"])
            self.assertEqual(self.adb.tap.call_args_list, [call(39, 142), call(214, 105), call(162, 104)])

    def test_only_highlighted_cards_under_arrows(self):
        frame = self.frames["04_cards"].copy()
        arrow = self.frames["01_skip"][30:46, 100:126]
        for x in (32, 160, 224, 288):
            frame[64:80, x-13:x+13] = arrow
        # 左端だけが暗い。残りの明るい3列が押される。
        frame[98:158, 0:64] //= 4
        save_png(target.screen("fgo/tutorial/card_arrow"), frame)
        save_png(target.template("fgo/tutorial/card_arrow"), arrow)
        buttons = tutorial.load_buttons(self.device)
        chosen = set()
        last = tutorial.Action("Attack", (284, 152))
        for x in (160, 224, 288):
            last = tutorial.decide(self.device, frame, buttons, [], chosen, last)
            self.assertEqual(last.point, (x, 114))
            chosen.add(last.name)
        self.assertIsNone(tutorial.decide(self.device, frame, buttons, [], chosen, last))
        # 矢印が消えた場合は「戻る」だけでカードを推測しない。
        self.assertIsNone(tutorial.decide(self.device, self.frames["04_cards"], buttons, [], set(), last))
        self.assertEqual(self.adb.mock_calls, [])

    def test_moving_card_rechecks_shadow_and_selection_screen(self):
        frame = self.frames["04_cards"]
        buttons = tutorial.load_buttons(self.device)
        action = tutorial.Action("カード 1", (32, 114))
        moved = frame.copy()
        moved[93:152, 11:53] = 225
        self.adb.screencap.return_value = png(moved)
        self.assertTrue(tutorial.unchanged(self.device, frame, action, buttons))
        moved[93:152, 11:53] //= 5
        self.adb.screencap.return_value = png(moved)
        self.assertFalse(tutorial.unchanged(self.device, frame, action, buttons))
        # 別画面に切り替わると、同じ位置に同じ絵が残っていてもタップしない。
        other = self.frames["stop"].copy()
        other[93:133, 11:53] = frame[93:133, 11:53]
        self.adb.screencap.return_value = png(other)
        self.assertFalse(tutorial.unchanged(self.device, frame, action, buttons))

    def test_two_or_three_touch_labels_when_arrows_are_obscured(self):
        source = self.frames["04_cards"]
        save_png(target.screen("fgo/tutorial/card_arrow"), source)
        save_png(target.template("fgo/tutorial/card_arrow"), source[65:85, 19:49])
        arrow = next(b for b in tutorial.load_buttons(self.device) if b.name == "card_arrow")
        frame = self.frames["05_next"].copy()
        for i, x in enumerate([19, 82, 144]):
            frame[68:78, x:x+32] = source[52:62, 19:51]
            columns = tutorial.card_columns(self.device, frame, arrow)
            self.assertEqual(columns, set(range(i + 1)) if i else set())

    def test_battle_prompt_precedes_cards_and_then_allows_free_selection(self):
        frame = self.frames["04_cards"]
        buttons = tutorial.load_buttons(self.device)
        attack = tutorial.Action("Attack", (284, 152))
        found = {"04_cards": (275, 167), "PleaseTouch00": (160, 162)}
        with patch.object(tutorial, "find_buttons", return_value=found):
            prompt = tutorial.decide(self.device, frame, buttons, [], set(), attack)
            self.assertEqual(prompt, tutorial.Action("戦闘の説明", (160, 162)))
            found.pop("PleaseTouch00")
            card = tutorial.decide(self.device, frame, buttons, [("CRITICAL", 70, 100)], set(), prompt)
            self.assertEqual(card.name, "カード 1")

    def test_title_and_loading_image_locations(self):
        for name, y in (("TouchScreen", 135), ("PleaseTouch", 166)):
            frame = self.frames["01_skip" if y == 135 else "05_next"]
            save_png(target.screen("practice/" + name), frame)
            save_png(target.template("practice/" + name), frame[y-9:y+9, 120:200])
        buttons = tutorial.load_buttons(self.device)
        for name, y in (("TouchScreen", 135), ("PleaseTouch", 166)):
            frame = imread_u(target.screen("practice/" + name))
            action = tutorial.decide(self.device, frame, [b for b in buttons if b.name == name], [], set())
            self.assertEqual(action.point, (160, y))

    def test_unknown_screen_waits_and_times_out(self):
        self.adb.screencap.return_value = png(self.frames["04_cards"])
        with patch.object(tutorial, "read_text", return_value=[]), self.assertRaises(OperationTimeout):
            tutorial.run_tutorial(self.device, tutorial.load_buttons(self.device), self.folder, .04)
        self.adb.tap.assert_not_called()
        self.assertTrue((self.folder / "error/timeout.png").is_file())

    def test_ocr_without_templates(self):
        def action(*lines):
            return tutorial.decide(self.device, self.frames["01_skip"], [], lines, set())
        self.assertIsNone(action(("はい", 215, 120)))
        self.assertIsNone(action(("SKIP", 165, 105)))
        self.assertIsNone(action(("SKIP", 292, 16), ("次へ", 282, 158)))
        self.assertIsNone(action(("ATTACK", 275, 129)))
        self.assertEqual(action(("SKIP", 292, 16)).point, (292, 16))
        self.assertEqual(action(("イベントをスキップしますか", 160, 57), ("はい", 215, 120)).point, (215, 120))
        self.assertEqual(action(("BATTLE1", 235, 12), ("ATTACK", 275, 129)).point, (284, 152))
        self.assertIsNone(action(("次へ", 282, 158), ("11回召喚", 123, 104)).point)
        self.assertEqual(self.adb.mock_calls, [])

    def test_ocr_only_uses_fixed_battle_point_even_when_label_moves(self):
        frame = self.frames["03_attack"]
        self.adb.screencap.return_value = png(frame)
        first = [("BATTLE", 210, 20), ("ATTACK", 290, 133)]
        second = [("BATTLE", 210, 20), ("ATTACK", 264, 150)]
        action = tutorial.decide(self.device, frame, [], first, set())
        with patch.object(tutorial, "read_text", return_value=second):
            self.assertTrue(tutorial.unchanged(self.device, frame, action))
        with patch.object(tutorial, "read_text", return_value=[("召喚", 141, 135)]):
            self.assertFalse(tutorial.unchanged(self.device, frame, action))

    def test_unusable_template_rejected_offline(self):
        save_png(target.template("fgo/tutorial/01_skip"), np.zeros((22, 50, 3), np.uint8))
        with self.assertRaisesRegex(TemplateError, "切り出し"):
            tutorial.load_buttons(self.device)
        self.assertEqual(self.adb.mock_calls, [])

    def test_file_mode_never_connects(self):
        args = ["tutorial", "--file", str(target.screen("fgo/tutorial/stop"))]
        with patch.object(tutorial, "open_device", return_value=self.device), patch.object(sys, "argv", args), \
                patch.object(tutorial, "read_text", return_value=[]), redirect_stdout(io.StringIO()) as out:
            tutorial.main()
        self.assertIn("停止", out.getvalue())
        self.assertEqual(self.adb.mock_calls, [])


class StartupTests(unittest.TestCase):
    terms = [("利用規約同意確認", 640, 133), ("利用規約", 640, 447),
             ("同意しない", 443, 562), ("同意する", 837, 563)]
    update = [("データ更新", 640, 133), ("ダウンロードサイズ139GB", 640, 338),
              ("キャンセル", 443, 562), ("データ更新開始", 837, 563)]

    def setUp(self):
        self.frame = np.zeros((720, 1280, 3), np.uint8)
        for x in (443, 837):
            self.frame[536:590, x-120:x+120] = 225
            self.frame[545:578, x-80:x+80:5] = 15
        self.d = Mock()
        self.d.app_current.return_value = tutorial.PACKAGE + "/.Main"

    def test_terms_require_explicit_opt_in_and_both_labels(self):
        def choose(lines, agree=False):
            return tutorial.decide(self.d, self.frame, [], lines, set(), agree_terms=agree)
        self.assertIsNone(choose(self.terms))
        self.assertEqual(choose(self.terms, True), tutorial.AGREE_TERMS)
        self.assertIsNone(choose(self.terms[:-1], True))
        self.assertIsNone(choose(self.terms[:2] + [("同意しない", 837, 563),
                                                   ("同意する", 443, 562)], True))
        self.assertIsNone(choose(self.terms + [("CONNECTING", 1090, 680)], True))

    def test_update_requires_size_title_cancel_and_start_on_visible_buttons(self):
        self.assertEqual(tutorial.startup_action(self.frame, self.update), tutorial.UPDATE_DATA)
        for i in range(len(self.update)):
            self.assertIsNone(tutorial.startup_action(self.frame, self.update[:i]+self.update[i+1:]))
        self.assertIsNone(tutorial.startup_action(self.frame // 3, self.update))
        self.assertIsNone(tutorial.startup_action(self.frame[:360], self.update))

    def test_ocr_rechecks_missing_buttons_and_tolerates_dropped_diacritics(self):
        rows = [("テタ更新", 640, 133), ("ダウンロドサイズ139GB", 640, 338)]
        with patch("tools.fgo_vision.ocr", side_effect=[
                rows, [("キャンセル", 124, 28)], [("テータ更新開始", 124, 28)], []]):
            actual = tutorial.read_text(self.frame)
        self.assertEqual(tutorial.startup_action(self.frame, actual), tutorial.UPDATE_DATA)

    def test_communication_indicator_blocks_other_visible_actions(self):
        for word in ("CONNECTING", "CONNECT1NG", "CONNECTLNG", "ダウンロード中", "ダウンロド中"):
            with self.subTest(word=word):
                lines = [(word, 1100, 675), ("SKIP", 1197, 40)]
                self.assertIsNone(tutorial.decide(self.d, self.frame, [], lines, set()))
                self.assertIsNone(tutorial.startup_action(self.frame, self.update + lines))

    def test_connection_wait_has_a_limit(self):
        self.d.screenshot.return_value = self.frame
        with patch.object(tutorial, "read_text", return_value=[("CONNECTING", 1100, 675)]), \
                patch.object(tutorial.time, "sleep"), patch.object(tutorial, "save_png"), \
                patch.object(tutorial.time, "monotonic", side_effect=[0, 1, 902]), \
                self.assertRaises(OperationTimeout):
            tutorial.run_tutorial(self.d, [], Path(), 120)
        self.d.tap.assert_not_called()

    def test_changed_dialog_is_not_tapped(self):
        fresh = self.frame.copy()
        fresh[325:346, 700:725] = 255
        self.d.screenshot.return_value = fresh
        self.assertFalse(tutorial.unchanged(self.d, self.frame, tutorial.UPDATE_DATA))
        fresh = self.frame.copy()
        cv2.putText(fresh, "CONNECTING", (968, 680), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        self.d.screenshot.return_value = fresh
        self.assertFalse(tutorial.unchanged(self.d, self.frame, tutorial.UPDATE_DATA))
        self.d.tap.assert_not_called()

    def test_busy_screen_cancels_candidates_and_excludes_download_from_timeout(self):
        busy = [("ダウンロード中", 80, 640), ("CONNECTING", 1100, 675)]
        self.d.screenshot.return_value = self.frame
        # 待機の直前と直後の候補を「2回連続」と数えない。模擬通信は150秒。
        frames = [self.update, self.update + busy, self.update, [("召喚", 640, 333)]]
        with patch.object(tutorial, "read_text", side_effect=frames), \
                patch.object(tutorial.time, "sleep"), patch.object(tutorial, "save_png"), \
                patch.object(tutorial.time, "monotonic", side_effect=[0, 1, 2, 2, 152, 152]):
            tutorial.run_tutorial(self.d, [], Path(), 120, summon=True)
        self.d.tap.assert_not_called()

    def test_terms_only_once_in_one_run(self):
        self.d.screenshot.return_value = self.frame
        frames = [self.terms, self.terms, self.update, self.update,
                  self.terms, self.terms, [("召喚", 640, 333)]]
        with patch.object(tutorial, "read_text", side_effect=frames), \
                patch.object(tutorial.time, "sleep"), patch.object(tutorial, "save_png"):
            tutorial.run_tutorial(self.d, [], Path(), 120, agree_terms=True)
        self.assertEqual(self.d.tap.call_args_list, [call(837, 563), call(837, 563)])


class SummonTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).resolve().parent / f".tmp-{uuid4().hex}"
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree, self.folder)
        self.enterContext(patch.multiple(target, TEMPLATE_DIR=self.folder / "template",
                                         SCREEN_DIR=self.folder / "screens",
                                         SAMPLE_DIR=self.folder / "samples"))
        self.enterContext(patch.object(tutorial, "POLL_INTERVAL", 0))
        self.device = Mock()
        self.device.app_current.return_value = tutorial.PACKAGE + "/.Main"
        self.device.template.side_effect = imread_u
        self.images = {}
        rng = np.random.default_rng(11)
        for name, (x, y, w, h) in tutorial.SUMMON_AREAS.items():
            f = np.full((720, 1280, 3), 24, np.uint8)
            if name == "SummonResult":
                f[165:565] = rng.integers(0, 110, f[165:565].shape, dtype=np.uint8)
            sample = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
            f[y:y+h, x:x+w] = sample
            self.images[name] = f
            save_png(target.template("fgo/tutorial/" + name), sample)
        self.lines = {
            "stop": [("召喚へ移動してください", 652, 340)],
            "Summon11": [("11回召喚", 640, 559), ("消費聖晶石30", 650, 636)],
            "SummonConfirm": [("チュートリアル召喚", 640, 108),
                              ("聖晶石を30個使用して11回召喚します", 632, 173),
                              ("召喚を実行しますか", 638, 200),
                              ("有償分0個無償分32個", 640, 304),
                              ("有償分0個無償分2個", 640, 383)],
        }
        self.images["animation"] = np.zeros((720, 1280, 3), np.uint8)
        for y in (50, 400):
            self.images["animation"][y:y+60] = (255, 240, 0)
        self.results = target.TEMPLATE_DIR / "tutorial" / "result"

    def replay(self, names, *, summon=True):
        self.device.screenshot.side_effect = [self.images[name] for name in names]
        texts = {id(self.images[name]): words for name, words in self.lines.items()}
        with patch.object(tutorial, "read_text", side_effect=lambda f: texts.get(id(f), [])):
            return tutorial.run_tutorial(self.device, [], self.folder, 15, summon=summon)

    def test_one_draw_waits_for_all_eleven_and_saves_only_the_final_frame(self):
        partial = self.images["SummonResult"].copy()
        partial[380:552, 930:1100] = 0
        self.images["partial"] = partial
        saved = self.replay(["stop"] * 4 + ["Summon11"] * 4 + ["SummonConfirm"] * 5
                            + ["animation"] * 2 + ["partial"] * 2 + ["SummonResult"] * 2)
        self.assertEqual(self.device.tap.call_args_list, [
            call(640, 606), call(640, 559), call(837, 591), call(48, 320)])
        self.assertEqual(list(self.results.glob("*.png")), [saved])
        self.assertTrue(np.array_equal(imread_u(saved), self.images["SummonResult"]))

    def test_animation_transition_does_not_tap_result(self):
        self.replay(["Summon11"] * 3 + ["SummonConfirm"] * 3
                    + ["animation", "SummonResult", "SummonResult", "SummonResult"])
        self.assertEqual(self.device.tap.call_args_list, [call(640, 559), call(837, 591)])

    def test_default_and_unrelated_banners_never_draw(self):
        self.replay(["stop"], summon=False)
        self.replay(["SummonConfirm"])  # 途中の決定画面からは始めない
        self.images["other"] = np.zeros_like(self.images["Summon11"])
        self.lines["other"] = self.lines["Summon11"]
        self.replay(["other"])
        self.device.tap.assert_not_called()
        self.assertFalse(self.results.exists())

    def test_wrong_price_paid_quartz_or_non_tutorial_rejected(self):
        dialog = self.images["SummonConfirm"]
        for old, new in [("チュートリアル", "ピックアップ"), ("30個使用", "31個使用"),
                         ("11回", "1回"), ("有償分0個無償分32個", "有償分1個無償分31個"),
                         ("無償分2個", "無償分3個"), ("無償分32個", "読取失敗")]:
            with self.subTest(replacement=new):
                lines = [(s.replace(old, new), x, y) for s, x, y in self.lines["SummonConfirm"]]
                self.assertIsNone(tutorial.summon_confirmation(self.device, dialog, lines))
        self.device.tap.assert_not_called()

    def test_confirmation_disappears_before_tap(self):
        with self.assertRaisesRegex(MuplayError, "切り替わり"):
            self.replay(["Summon11"] * 3 + ["SummonConfirm"] * 2 + ["stop"])
        self.device.tap.assert_called_once_with(640, 559)

    def test_balance_change_on_last_frame_blocks_confirmation(self):
        changed = self.images["SummonConfirm"].copy()
        changed[295:310, 730:740] = 255
        self.images["changed"] = changed
        with self.assertRaisesRegex(MuplayError, "切り替わり"):
            self.replay(["Summon11"] * 3 + ["SummonConfirm"] * 2 + ["changed"])
        self.device.tap.assert_called_once_with(640, 559)

    def test_result_timeout_does_not_retry_or_save_an_animation(self):
        # 遷移しない確認画面を想定。決定後にもう一度表示されても押さない。
        with patch.object(tutorial.time, "monotonic", side_effect=[0, 1, 1, 2, 2, 55]):
            with self.assertRaises(OperationTimeout):
                self.replay(["Summon11"] * 3 + ["SummonConfirm"] * 4)
        self.assertEqual(self.device.tap.call_args_list, [call(640, 559), call(837, 591)])
        self.assertEqual(list(self.results.iterdir()), [])
        self.assertTrue((self.folder / "error/timeout.png").is_file())

    def test_missing_result_marker_prevents_spending(self):
        with patch.object(target, "TEMPLATE_DIR", self.folder / "missing"):
            with self.assertRaisesRegex(MuplayError, "見本"):
                tutorial.run_summon(self.device, self.images["Summon11"], tutorial.SUMMON_11,
                                    self.folder, 15)
        self.device.tap.assert_not_called()

    def test_result_name_collision_cannot_overwrite_existing_png(self):
        with patch.object(tutorial, "timestamp", return_value="fixed"):
            saved = tutorial.save_summon_result(self.images["SummonResult"])
            with self.assertRaises(FileExistsError):
                tutorial.save_summon_result(self.images["animation"])
        self.assertTrue(np.array_equal(imread_u(saved), self.images["SummonResult"]))

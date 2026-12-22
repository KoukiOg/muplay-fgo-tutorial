"""muplay 基本編①　日本版FGOのチュートリアルを進め、指定時は11連の結果まで保存する。"""

import argparse
import logging
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from muplay import Device, MuplayError, OperationTimeout, ScreenUnreadableError, setup_logging
from muplay.vision import imread_u

import target
from target import BATTLE_POINTS, ROOT, RUN_DIR, open_device, timestamp
from tools.fgo_vision import (STOP_WORDS, Button, card_columns, find_buttons, load_buttons, normalize,
                              ocr, read_text)
from tools.images import save_png
from tools.tutorial_assets import KEYS, STATE_REGIONS, SUMMON_AREAS

PACKAGE = "com.aniplex.fategrandorder"
POLL_INTERVAL = 0.4
GUIDED_ACTIONS = {
    "SkillChose": "スキル対象",
    "SkillDecide": "スキル決定",
    "Skill_1_2": "スキル",
    "EnemyTarget": "敵の中央枠",
}
log = logging.getLogger("muplay.tutorial")


@dataclass(frozen=True)
class Action:
    name: str
    point: tuple[int, int] | None = None  # 座標がないときは保存して停止


SUMMON_MENU = Action("召喚メニュー", (640, 606))
AGREE_TERMS = Action("利用規約に同意", (837, 563))
UPDATE_DATA = Action("データ更新開始", (837, 563))
SUMMON_11 = Action("チュートリアル11連", (640, 559))
SUMMON_CONFIRM = Action("チュートリアル11連の決定", (837, 591))
SUMMON_RESULT = Action("11連結果の保存")
SUMMON_ACTIONS = {
    "stop": SUMMON_MENU,
    "Summon11": SUMMON_11,
    "SummonConfirm": SUMMON_CONFIRM,
    "SummonResult": SUMMON_RESULT,
}


def communicating(lines):
    return any(re.search(r"CONNECT[I1L]NG|ダウンロ[ー一]?ド中", word) for word, _, _ in lines)


def startup_action(frame, lines, *, agree_terms=False):
    """初回起動のダイアログを見出し・左右の文言・ボタンの明暗で識別する。"""
    if frame.shape[:2] != (720, 1280) or communicating(lines):
        return None

    def label(text, x, y):
        return any(word == text and abs(cx-x) <= 20 and abs(cy-y) <= 14
                   for word, cx, cy in lines)

    for x in (443, 837):
        area = frame[541:584, x-105:x+105]
        if (area.min(axis=2) >= 180).mean() < .45 or (area.max(axis=2) < 75).mean() < .04:
            return None
    if (agree_terms and label("利用規約同意確認", 640, 133) and label("利用規約", 640, 447)
            and label("同意しない", 443, 562) and label("同意する", 837, 563)):
        return AGREE_TERMS
    if (label("データ更新", 640, 133) and label("キャンセル", 443, 562)
            and label("データ更新開始", 837, 563)
            and any("ダウンロードサイズ" in word and 300 < y < 380 for word, _, y in lines)):
        return UPDATE_DATA
    return None


def summon_marker(d, frame, name):
    """1280×720で撮った案内部分を同じ位置で照合する。暗転した背後のボタンは除外する。"""
    path, _ = target.tutorial_pair(KEYS[name])
    if not path.is_file() or frame.shape[:2] != (720, 1280):
        return False
    sample = d.template(path)
    x, y, w, h = SUMMON_AREAS[name]
    patch = frame[y:y+h, x:x+w]
    return (patch.shape == sample.shape and cv2.absdiff(patch, sample).mean() < 12
            and cv2.matchTemplate(patch, sample, cv2.TM_CCOEFF_NORMED)[0, 0] >= .95)


def summon_entry(d, frame, lines):
    """召喚の文字だけで進めず、チュートリアルの案内と専用バナーを確認する。"""
    if communicating(lines):
        return None
    if (any("召喚へ移動" in word for word, _, _ in lines)
            and summon_marker(d, frame, "stop")):
        return SUMMON_MENU
    if (any(word == "11回召喚" and 580 < x < 700 and 530 < y < 585 for word, x, y in lines)
            and any(word == "消費聖晶石30" and 565 < x < 735 and 615 < y < 655 for word, x, y in lines)
            and summon_marker(d, frame, "Summon11")):
        return SUMMON_11
    return None


def summon_confirmation(d, frame, lines):
    """専用の確認画面で、消費内訳が無償石30個だけの場合に限り決定できる。"""
    if communicating(lines) or not summon_marker(d, frame, "SummonConfirm"):
        return None

    def row(y):
        words = [word for word, cx, cy in lines if 570 < cx < 710 and abs(cy-y) <= 9]
        return words[0] if len(words) == 1 else ""

    if (row(108) != "チュートリアル召喚"
            or row(173) != "聖晶石を30個使用して11回召喚します"
            or row(200) != "召喚を実行しますか"):
        return None
    balance = r"有償分([0-9]+)個無償分([0-9]+)個"
    before = re.fullmatch(balance, row(304))
    after = re.fullmatch(balance, row(383))
    if (before and after and before[1] == after[1]
            and int(before[2]) - int(after[2]) == 30):
        return SUMMON_CONFIRM
    return None


def tap_summon_once(d, frame, action, recognize):
    """候補を再判定し、ボタンや確認内容が変わったら押さない。タップの再送はしない。"""
    require_fgo(d)
    second = d.screenshot()
    if recognize(d, second, read_text(second)) != action:
        raise MuplayError("召喚の確認内容が変わりました。タップせずに停止します")
    require_fgo(d)
    fresh = d.screenshot()
    require_fgo(d)
    x, y = action.point
    areas = [np.s_[y-18:y+18, x-45:x+45]]
    if action == SUMMON_CONFIRM:
        areas.extend(np.s_[row-12:row+12, 405:875] for row in (108, 173, 200, 304, 383))
    elif action == SUMMON_11:
        areas.extend((np.s_[330:385, 686:916], np.s_[620:655, 560:740]))
    else:
        areas.append(np.s_[315:361, 408:892])
    if fresh.shape != frame.shape or second.shape != frame.shape:
        raise MuplayError("召喚の画面が切り替わりました。タップせずに停止します")
    for prev in (frame, second):
        for area in areas:
            delta = cv2.absdiff(prev[area], fresh[area])
            # 確認時の個数は1桁の変化も見逃さないようにする。
            if delta.mean() >= 12 or (action == SUMMON_CONFIRM and delta.max() > 45):
                raise MuplayError("召喚の画面が切り替わりました。タップせずに停止します")
    log.info("タップ　%s　%s", action.name, action.point)
    d.tap(*action.point)


def summon_animation(frame):
    """カードの外側で、上と下に走る水色の光の輪が左右とも見えるか。"""
    if frame.shape[:2] != (720, 1280):
        return False
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    light = cv2.inRange(hsv, (84, 66, 170), (105, 255, 255))
    return all(light[30:185, x:x+375].mean() > 255 * .18
               and light[355:530, x:x+375].mean() > 255 * .10
               for x in (0, 905))


def skip_summon_animation(d, frame):
    if not summon_animation(frame) or summon_marker(d, frame, "SummonResult"):
        return False
    require_fgo(d)
    try:
        fresh = d.screenshot()
    except ScreenUnreadableError:
        return False
    require_fgo(d)
    if not summon_animation(fresh) or summon_marker(d, fresh, "SummonResult"):
        return False
    d.tap(48, 320)  # 結果のカードや「閉じる」と重ならない左端の余白
    log.info("召喚演出をスキップ")
    return True


def summon_result(d, frame):
    """「聖晶石消費ボーナス」と上段6枠・下段5枠の絵柄がすべて出ているか。"""
    if not summon_marker(d, frame, "SummonResult"):
        return False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    rows = ((246, (171, 359, 546, 733, 920, 1108)),
            (456, (264, 452, 640, 827, 1014)))
    return all(gray[y-58:y+58, x-64:x+64].std() > 6 for y, xs in rows for x in xs)


def save_summon_result(frame):
    """切り出しや色補正をせず、日時別の全画面 PNG を新規作成する。"""
    folder = target.result_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"summon11-{timestamp()}.png"
    ok, encoded = cv2.imencode(".png", frame)
    if not ok:
        raise ValueError("召喚結果を PNG に変換できません")
    with path.open("xb") as out:
        out.write(encoded.tobytes())
    log.info("11連結果を保存しました　%s", path)
    return path


def summon_frames(d, folder, timeout, waiting_for):
    """召喚中は通常のチュートリアル操作に戻らず、次の画面だけを待つ。"""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL)
        require_fgo(d)
        try:
            last = d.screenshot()
        except ScreenUnreadableError:
            continue
        require_fgo(d)
        yield last
    if last is not None:
        save_png(folder / "error" / "timeout.png", last)
    raise OperationTimeout(f"{waiting_for}を確認できないため停止しました。召喚の再試行はしません")


def validate_summon_templates(d):
    """決定後に結果の見本がないと分かることを防ぐ。"""
    for name, (_, _, w, h) in SUMMON_AREAS.items():
        path, _ = target.tutorial_pair(KEYS[name])
        image = d.template(path) if path.is_file() else None
        if (image is None or image.shape[:2] != (h, w)
                or cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).std() < 5):
            raise MuplayError(f"11連に必要な見本を確認してください　{path}")


def run_summon(d, frame, entry, folder, timeout):
    """案内 → 11回召喚 → 決定 → 結果の順に一度だけ進む。"""
    if entry not in (SUMMON_MENU, SUMMON_11):
        raise MuplayError("チュートリアルの案内か11回召喚の画面から開始してください")
    validate_summon_templates(d)
    target.result_dir().mkdir(parents=True, exist_ok=True)
    save_png(folder / "before-summon.png", frame)
    tap_summon_once(d, frame, entry, summon_entry)
    if entry == SUMMON_MENU:
        for banner in summon_frames(d, folder, timeout, "チュートリアル11連"):
            if summon_entry(d, banner, read_text(banner)) == SUMMON_11:
                tap_summon_once(d, banner, SUMMON_11, summon_entry)
                break
    for dialog in summon_frames(d, folder, timeout, "無償石30個の確認画面"):
        if summon_confirmation(d, dialog, read_text(dialog)) == SUMMON_CONFIRM:
            tap_summon_once(d, dialog, SUMMON_CONFIRM, summon_confirmation)
            break

    # 初入手時の紹介が長いので、結果待ちには通常の3倍の時間を確保する。
    previous = None
    for current in summon_frames(d, folder, timeout * 3, "11枚の召喚結果"):
        if summon_result(d, current):
            cards = current[165:563, 90:1190]
            if previous is not None and cv2.absdiff(cards, previous).mean() < 8:
                return save_summon_result(current)
            previous = cards.copy()
        else:
            previous = None
            skip_summon_animation(d, current)


def battle_action(frame, name):
    """戦闘中は動く画像や OCR の中心を使わず、全ターン共通の座標を使う。"""
    h, w = frame.shape[:2]
    x, y = BATTLE_POINTS[name]
    px, py = round(x*w/1280), round(y*h/720)
    if not (0 <= px < w and 0 <= py < h):
        raise ValueError(f"BATTLE_POINTS の {name} が画面外です　{(x, y)}")
    return Action(name, (px, py))


def choose_card(frame, columns, selected):
    """矢印のある列を左から選ぶ。暗転しているカードと選択済みの列は除外。"""
    h, w = frame.shape[:2]
    light = [frame[int(.57*h):int(.84*h), int((i+.2)*w/5):int((i+.8)*w/5)].mean()
             for i in range(5)]
    for i in sorted(columns):
        name = f"カード {i + 1}"
        if name not in selected and light[i] > max(light) * .5:
            return battle_action(frame, name)
    return None


def decide(d, frame, buttons, lines, selected, last=None, player=None, *, agree_terms=False):
    """召喚の停止判定、前面の案内、通常の進行ボタンの順に調べる。"""
    h, w = frame.shape[:2]
    text = "".join(word for word, _, _ in lines)
    if communicating(lines):
        return None
    if any(word in text for word in STOP_WORDS):
        return Action("召喚に関する文字を検出")
    if "利用規約" in text or "データ更新" in text:
        return startup_action(frame, lines, agree_terms=agree_terms)
    found = find_buttons(d, frame, buttons)
    if "stop" in found:
        return Action("停止用の見本を検出")
    # クエスト報酬の「聖晶石×1 GET!」でも聖晶石の文字が出る。
    reward = "PleaseTouch01" in found and "GET" in text
    if not reward and ("聖晶石" in text or "呼符" in text):
        # 報酬が先に表示され、タッチ案内がまだ発光中のフレームでは何も押さない。
        # 召喚の文言・停止用見本は上で優先済み。次の画面で案内を改めて確認する。
        rows = [word for word, x, y in lines
                if .4*w < x < .6*w and .6*h < y < .85*h and word.endswith("GET")]
        if len(rows) >= 2 and any(re.fullmatch(r"聖晶石[0-9]+GET", word) for word in rows):
            return None
        return Action("召喚アイテムの表示を検出")
    if "Loading" in found or "LOADING" in text:
        return None
    prior = last.name if last else ""
    skip_dialog = "スキップしますか" in text or "SKIPしますか" in text
    if "02_skip_yes" in found:
        if skip_dialog:
            return Action("スキップ確認", found["02_skip_yes"])
        if prior == "SKIP":
            original = next(b.source for b in buttons if b.name == "02_skip_yes")
            if d.match_on(frame, original).found:
                return Action("スキップ確認", found["02_skip_yes"])
        return None
    if "NameEntry_decide_yes" in found:
        if player and prior == "名前決定" and any(
                word == "名前" + normalize(player) for word, _, _ in lines):
            return Action("名前確認", found["NameEntry_decide_yes"])
        return None
    if "NameEntry" in found:
        return Action("名前入力", found["NameEntry"]) if player else None
    if "NameEntry_decide" in found or "ネームエントリー" in text:
        if player and prior == "名前入力" and "NameEntry_decide" in found:
            if any(word == normalize(player) for word, x, y in lines if .4*h < y < .6*h):
                return Action("名前決定", found["NameEntry_decide"])
        return None

    # 広く切り出した画面や誘導矢印は、中心ではなく案内先を押す。
    def at(label, x, y):
        return Action(label, (round(x*w/1280), round(y*h/720)))

    for marker, name in GUIDED_ACTIONS.items():
        if marker in found:
            if marker == "SkillDecide" and prior != "スキル" and "スキル使用" not in text:
                return None
            return battle_action(frame, name)
    if "Section1_1" in found or "Section_2-1" in found:
        return at("第1節" if "Section1_1" in found else "第2節", 900, 185)
    if "X-A" in found:
        return at("X-A", 640, 398)
    if "X-B" in found:
        return at("X-B", 640, 430)
    if "MainMenuGuide" in found:
        return at("メインメニューの案内", 1186, 652)
    if "BattleHighSpeed" in found and "04_cards" in found:
        return Action("バトル高速化", found["BattleHighSpeed"])
    in_cards = prior in ("Attack", "バトル高速化", "戦闘の説明", "宝具") or prior.startswith("カード ")
    if "04_cards" in found:
        # 自由選択へ移る前の説明では「戻る」が背後に残っている。
        prompt = found.get("PleaseTouch00") or found.get("PleaseTouch01")
        if prompt:
            return Action("戦闘の説明", prompt)
        if len(selected) >= 3:
            return None
        if "Excalibur" in found and "宝具" not in selected:
            return battle_action(frame, "宝具")
        arrow = next((b for b in buttons if b.name == "card_arrow"), None)
        columns = card_columns(d, frame, arrow) if arrow else set()
        if columns and (in_cards or len(columns) >= 3):
            return choose_card(frame, columns, selected)
        normal_battle = ("BATTLE" in text or "TURN" in text or "CRITICAL" in text)
        if in_cards and not columns and "宝具" not in selected and (not arrow or normal_battle):
            return choose_card(frame, range(5), selected)
        return None
    if "Result" in found:
        if "Earn_EXP" in found:
            return at("獲得EXP", 640, 647)
        if "Kizuna_with_Servant" in found and "PleaseTouch00" in found:
            return Action("絆の結果", found["PleaseTouch00"])
        return None
    if "PleaseTouch01" in found or "PleaseTouch00" in found:
        return at("クエスト報酬", 640, 647)

    matches = []
    for name, (x, y) in found.items():
        if name == "TouchScreen" and .35 * w < x < .65 * w and .6 * h < y < .85 * h:
            matches.append(Action("Touch Screen", (x, y)))
        elif name == "PleaseTouch" and .35 * w < x < .65 * w and y > .85 * h:
            matches.append(Action("画面をタッチしてください", (x, y)))
        elif name == "01_skip" and not skip_dialog and x > .75 * w and y < .2 * h:
            matches.append(Action("SKIP", (x, y)))
        elif name == "03_attack":
            matches.append(battle_action(frame, "Attack"))
        elif name == "05_next" and x > .65 * w and y > .7 * h:
            matches.append(Action("次へ", (x, y)))
    if matches:
        return matches[0] if len(matches) == 1 else None

    # 「はい」だけでは押さない。スキップ確認の文面も同じ画面に必要。
    battle = any(label in text for label in ("BATTLE", "TURN", "ENEMY", "CRITICAL", "コマンドカード"))
    cards = set()
    for word, x, y in lines:
        if skip_dialog:
            if word == "はい" and x > w * 0.5 and y > h * 0.45:
                matches.append(Action("スキップ確認", (x, y)))
        elif word == "TOUCHSCREEN" and .35 * w < x < .65 * w and .6 * h < y < .85 * h:
            matches.append(Action("Touch Screen", (x, y)))
        elif word == "画面をタッチしてください" and .35 * w < x < .65 * w and y > .85 * h:
            matches.append(Action(word, (x, y)))
        elif word in ("SKIP", "スキップ") and x > w * 0.75 and y < h * 0.2:
            matches.append(Action("SKIP", (x, y)))
        elif word in ("次へ", "次ヘ", "NEXT") and x > w * 0.65 and y > h * 0.7:
            matches.append(Action("次へ", (x, y)))
        elif battle and word == "ATTACK" and x > w * 0.7 and y > h * 0.6:
            matches.append(battle_action(frame, "Attack"))
        elif battle and word in ("BUSTER", "ARTS", "QUICK") and y > h * 0.55 and 0 <= x < w:
            cards.add(x * 5 // w)
    if in_cards and len(cards) >= 3 and not matches and len(selected) < 3:
        return choose_card(frame, cards, selected)
    return matches[0] if len(matches) == 1 else None


def require_fgo(d):
    if d.app_current().partition("/")[0] != PACKAGE:
        raise MuplayError("日本版FGOが最前面にありません。操作を中止します")


def same_button(first, second):
    return (first is not None and second is not None and first.name == second.name
            and first.point is not None and second.point is not None
            and all(abs(a - b) <= 8 for a, b in zip(first.point, second.point)))


def inspect_summon(d, frame, lines):
    """保存画像とプレビュー用。確認画面から直接11連を実行することはない。"""
    if summon_result(d, frame):
        return SUMMON_RESULT
    return summon_entry(d, frame, lines) or summon_confirmation(d, frame, lines)


def summon_samples(d):
    validate_summon_templates(d)
    for name, expected in SUMMON_ACTIONS.items():
        key = KEYS[name]
        button = Button(name, *target.tutorial_pair(key), SUMMON_AREAS[name])
        if not button.source.is_file():
            raise MuplayError(f"11連の元画面がありません　{button.source}")
        frame = d.template(button.source)
        if inspect_summon(d, frame, read_text(frame)) != expected:
            raise MuplayError(f"11連の見本を確認できません　{button.source}")
        print(name, expected.name, expected.point or "保存して終了", flush=True)
        yield button, frame.shape[1::-1], [expected]


def report_rows(d, buttons, player, summon=False):
    """元画面ごとの診断。同じ画像上でカードを選ぶ順も確認できる。"""
    for button in buttons:
        if summon and button.name == "stop":
            continue  # 同じ案内を11連の最初の画面として掲載する
        frame = d.template(button.source)
        lines = read_text(frame)
        actions, selected = [], set()
        previous = None
        for _ in range(3):
            action = decide(d, frame, buttons, lines, selected, previous, player)
            if action is None:
                break
            actions.append(action)
            if not (action.name == "宝具" or action.name.startswith("カード ")):
                break
            selected.add(action.name)
            previous = action
        print(button.name, " → ".join(a.name for a in actions) or "待機・手動操作", flush=True)
        yield button, frame.shape[1::-1], actions
    if summon:
        yield from summon_samples(d)


def unchanged(d, frame, action, buttons=(), selected=(), last=None):
    """OCR 中に画面が切り替わっていたら、古い位置を押さない。"""
    try:
        fresh = d.screenshot()
    except ScreenUnreadableError:
        return False
    require_fgo(d)
    if fresh.shape != frame.shape:
        return False
    if action in (AGREE_TERMS, UPDATE_DATA):
        # 案内文やダウンロードサイズが変わった場合も、いったん候補を取り消す。
        # 直前に右下へ CONNECTING が出たときも候補を取り消す。
        for roi in (np.s_[85:610, 185:1095], np.s_[625:720, 870:1280]):
            delta = cv2.absdiff(frame[roi], fresh[roi])
            if delta.mean() > 3 or (delta.max(axis=2) > 60).sum() > 80:
                return False
        return True
    if action.name in BATTLE_POINTS:
        # 動く文字や絵柄は比較しない。直前にも同じ戦闘画面であることを確認する。
        marker = "03_attack" if action.name == "Attack" else "04_cards"
        if action.name not in GUIDED_ACTIONS.values() and not any(b.name == marker for b in buttons):
            # 対応する見本がなく OCR で選んだ候補は、同じ判定を再度通す。
            checked = decide(d, fresh, buttons, read_text(fresh), selected, last)
            require_fgo(d)
            return same_button(action, checked)
        found = find_buttons(d, fresh, buttons)
        if {"stop", "Loading", "PleaseTouch00", "PleaseTouch01", "BattleHighSpeed"} & found.keys():
            return False
        for marker, name in GUIDED_ACTIONS.items():
            if marker in found:
                return action.name == name
        if action.name in GUIDED_ACTIONS.values():
            return False
        if action.name == "Attack":
            return "03_attack" in found and "04_cards" not in found
        if "04_cards" not in found:
            return False
        if action.name == "宝具":
            return "Excalibur" in found
        if "Excalibur" in found and "宝具" not in selected:
            return False
        column = int(action.name.split()[-1]) - 1
        return choose_card(fresh, [column], selected) == action
    if any(b.name == "stop" and d.match_on(fresh, b.path).found for b in buttons):
        return False
    x, y = action.point
    area = np.s_[max(0, y - 22):y + 22, max(0, x - 48):x + 48]
    return cv2.absdiff(frame[area], fresh[area]).mean() < 12


def run_tutorial(d: Device, buttons, folder: Path, timeout: int, player=None, *, summon=False,
                 agree_terms=False):
    """1回だけ進行。2枚続けて確認したボタンを1回押し、不明な画面は手動操作を待つ。"""
    previous = last_tap = None
    selected = set()
    deadline = time.monotonic() + timeout
    waiting = False
    busy_since = None
    while True:
        require_fgo(d)
        try:
            frame = d.screenshot()
        except ScreenUnreadableError:
            frame = None  # ロード中の暗転ではタップしない
        lines = [] if frame is None else read_text(frame)
        if communicating(lines):
            if busy_since is None:
                busy_since = time.monotonic()
                log.info("通信・ダウンロード中のため待機します")
            previous = None
            if time.monotonic() - busy_since >= max(timeout, 900):
                save_png(folder / "error" / "timeout.png", frame)
                raise OperationTimeout("通信・ダウンロード待ちが上限に達しました")
            time.sleep(POLL_INTERVAL)
            continue
        if busy_since is not None:
            deadline += time.monotonic() - busy_since
            busy_since = None
        if summon and frame is not None:
            entry = summon_entry(d, frame, lines)
            if entry is not None:
                require_fgo(d)
                return run_summon(d, frame, entry, folder, timeout)
        action = None if frame is None else decide(d, frame, buttons, lines, selected, last_tap,
                                                   player, agree_terms=agree_terms)
        require_fgo(d)
        if action and action.point is None:
            path = folder / "before-summon.png"
            save_png(path, frame)
            log.info("%s。タップせずに終了しました　%s", action.name, path)
            return
        if time.monotonic() >= deadline:
            if frame is not None:
                save_png(folder / "error" / "timeout.png", frame)
            raise OperationTimeout(f"{timeout} 秒間進行できなかったため停止しました")
        if (same_button(action, previous) and not same_button(action, last_tap)
                and unchanged(d, frame, action, buttons, selected, last_tap)):
            log.info("タップ　%s　%s", action.name, action.point)
            d.tap(*action.point)
            if action == AGREE_TERMS:
                agree_terms = False
            if action.name == "名前入力":
                time.sleep(.8)
                require_fgo(d)
                d.ensure_connected().input_text(player, adbkeyboard=False)
                require_fgo(d)
                d.key("KEYCODE_ENTER")
            if action.name.startswith("カード ") or action.name == "宝具":
                selected.add(action.name)
            else:
                selected.clear()
            previous, last_tap = None, action
            deadline = time.monotonic() + timeout
            waiting = False
        else:
            if (not action or same_button(action, last_tap)) and not waiting:
                log.info("待機中。入力や選択が必要な場面は端末で進めてください")
                waiting = True
            previous = action
        time.sleep(POLL_INTERVAL)


def show_assets():
    """撮影済みの組と、撮影・切り出しが必要なファイルを一覧にする。"""
    ready = 0
    for name, key in KEYS.items():
        missing = []
        crop, source = target.tutorial_pair(key)
        if not source.is_file():
            missing.append("元画面")
        if name not in STATE_REGIONS and not crop.is_file():
            missing.append("切り抜き")
        if missing:
            status = "不足 " + "・".join(missing)
        else:
            status = "同梱" if source.is_relative_to(target.SAMPLE_DIR) else "手元"
            if name in STATE_REGIONS:
                status += "（元画面を使用）"
            ready += 1
        print(f"{key}　{status}")
    print(f"登録済み {ready}/{len(KEYS)}　1280×720 の撮影例　python tools/cut.py 01_skip --auto")


def skip_sample():
    """ゲーム画像に依存しない OCR・照合用の見本。"""
    frame = np.full((130, 450, 3), 255, np.uint8)
    cv2.putText(frame, "SKIP", (35, 90), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 4, cv2.LINE_AA)
    return frame


def run_demo():
    """合成画像で実際の照合・判断処理を試す。端末と OCR は使わない。"""
    frame = np.full((720, 1280, 3), 32, np.uint8)
    frame[20:120, 1030:1250] = skip_sample()[15:115, :220]
    button = Button("01_skip", Path("skip.png"), Path("screen.png"), (1030, 20, 220, 100))
    images = {button.path: frame[20:120, 1030:1250], button.source: frame}
    demo = SimpleNamespace(template=images.__getitem__, threshold=target.THRESHOLD)
    for label, image, lines in (
        ("通常", frame, []),
        ("暗転", frame // 3, []),
        ("召喚の表示", frame, [("召喚", 640, 360)]),
    ):
        action = decide(demo, image, [button], lines, set())
        if action is None:
            print(label, "待機")
        else:
            print(label, action.name, action.point or "停止")
    print("デモ終了（合成画像のみ・端末接続・タップなし）")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="合成画像で判定を実演（端末・OCR・見本不要）")
    modes.add_argument("--assets", action="store_true", help="撮影名と不足しているファイルを一覧表示")
    modes.add_argument("--check", action="store_true", help="端末に接続せず OCR と見本を点検（既定）")
    modes.add_argument("--report", action="store_true", help="見本の範囲とタップ候補を HTML に出力（端末不要）")
    modes.add_argument("--file", type=Path, help="保存した画面の判断を表示（端末不要）")
    modes.add_argument("--preview", action="store_true", help="端末の画面を1枚判定（タップなし）")
    modes.add_argument("--run", action="store_true", help="日本版FGOでチュートリアルを1回進める")
    parser.add_argument("--summon", action="store_true",
                        help="--run と併用でチュートリアル11連を1回実施し結果を保存（無償石30個）")
    parser.add_argument("--agree-terms", action="store_true",
                        help="利用規約に同意する場合のみ指定。--run 時に「同意する」を1回押す")
    parser.add_argument("--timeout", type=int, default=120, help="次の操作を待つ秒数（既定120）")
    parser.add_argument("--name", help="自動入力する主人公名（半角英数字1～12文字、既定は手動）")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout は1以上で指定してください")
    if args.name is not None and not re.fullmatch(r"[a-zA-Z0-9]{1,12}", args.name):
        parser.error("--name は半角英数字1～12文字で指定してください。日本語は端末で入力できます")
    try:
        if args.assets:
            show_assets()
            return
        if args.demo:
            run_demo()
            return
        d = open_device()
        buttons = load_buttons(d)
        if args.run and not any(b.name == "stop" for b in buttons):
            raise MuplayError("召喚前に停止する見本 stop が必要です。--assets で保存先を確認してください")
        if args.report and not buttons:
            raise MuplayError("登録済みの見本がありません。--assets で撮影名を確認してください")
        if args.report:
            from tools.tutorial_report import write_report
            print("保存先", write_report(report_rows(d, buttons, args.name, args.summon)))
            return
        if args.run:
            if args.summon:
                # 端末へ接続する前に案内・バナー・確認・結果をすべて再現できるか調べる。
                list(summon_samples(d))
            folder = RUN_DIR / f"tutorial-{timestamp()}"
            folder.mkdir(parents=True)
            setup_logging(file=folder / "run.log", force=True)
            log.info("保存先 %s　中断は Ctrl+C", folder)
            with d:
                run_tutorial(d, buttons, folder, args.timeout, args.name, summon=args.summon,
                             agree_terms=args.agree_terms)
            return
        if args.preview:
            with d:
                require_fgo(d)
                frame = d.screenshot()
                require_fgo(d)
        elif args.file:
            frame = imread_u(args.file)
        else:
            if not any(word == "SKIP" for word, _, _ in ocr(skip_sample())):
                raise MuplayError("日本語 OCR でテスト画像の SKIP を読み取れませんでした")
            print(f"日本語 OCR OK　通常進行用の見本 {len(buttons)} 枚（端末接続・タップなし）")
            if not buttons:
                print("--assets で撮影名を確認できます。画像なしで試すには --demo を指定してください")
            for button in buttons:
                print(button.path.relative_to(ROOT), "位置と大きさ", *button.roi)
            if args.summon:
                list(summon_samples(d))
            return
        lines = read_text(frame)
        if communicating(lines):
            print("通信・ダウンロード中のため待機します（タップなし）")
            return
        action = inspect_summon(d, frame, lines) if args.summon else None
        if action is None:
            action = decide(d, frame, buttons, lines, set(), player=args.name,
                            agree_terms=args.agree_terms)
        if action is None:
            print("手動操作を待ちます（タップなし）")
        elif action == SUMMON_RESULT:
            print("11枚の結果一覧を検出（保存・タップなし）")
        elif action == SUMMON_CONFIRM:
            print("無償石30個の確認画面。直前に専用の11連を選択した場合のみ決定（タップなし）")
        elif action.point is None:
            print(action.name, "停止（タップなし）")
        else:
            print("候補", action.name, action.point, "（タップなし）")
    except (MuplayError, OSError, ValueError, cv2.error, subprocess.TimeoutExpired) as exc:
        log.error("%s", exc)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        log.info("中断しました")
        raise SystemExit(130)


if __name__ == "__main__":
    main()

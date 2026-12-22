"""FGOチュートリアルで使う画像の照合と日本語の文字認識。"""

import json
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from muplay import Device, MuplayError, TemplateError
from muplay.vision import match_multi, match_template

import target
from target import ROOT
from tools.tutorial_assets import KEYS, REGIONS, STATE_REGIONS, SUMMON_AREAS

OCR_SCRIPT = ROOT / "tools" / "read_screen.ps1"
STOP_WORDS = ("召喚", "召換", "回召", "11回", "11連", "SUMMON")
# 停止の見本は先に判定する。11連専用の3枚は通常の進行には使わない。
NAMES = ("stop", *(name for name in KEYS if name not in SUMMON_AREAS))


@dataclass(frozen=True)
class Button:
    name: str
    path: Path
    source: Path
    roi: tuple[int, int, int, int]


def ocr(frame):
    """Windows の日本語 OCR に PNG を渡す。画像も認識結果もネットには送らない。"""
    ok, data = cv2.imencode(".png", frame)
    if not ok:
        raise ValueError("画面を PNG に変換できません")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(OCR_SCRIPT)],
        input=data.tobytes(), capture_output=True, timeout=15,
    )
    if result.returncode:
        raise MuplayError("日本語 OCR を実行できません。Windows の日本語の文字認識を確認してください。"
                          + result.stderr.decode("utf-8", "replace").strip())
    lines = json.loads(result.stdout.decode("utf-8-sig"))
    return [(normalize(row["text"]), row["x"], row["y"]) for row in lines]


def read_text(frame):
    """小さい画像は拡大し、認識座標は元画像のピクセルに戻す。"""
    h, w = frame.shape[:2]
    scale = max(1, 1280 / w)
    if scale > 1:
        frame = cv2.resize(frame, (1280, round(h * scale)), interpolation=cv2.INTER_CUBIC)
    lines = ocr(frame)
    # 「データ」「ロード」の濁点・長音を OCR が落とすことがある。
    if frame.shape[:2] == (720, 1280) and any(
            re.fullmatch(r"[デテ][ー一]?タ更新", word) and abs(y-133) <= 14
            for word, _, y in lines):
        # 白いボタンの文字が全画面の読み取りで抜けたときは、ボタンの内側だけ読む。
        for x in (319, 713):
            if not any(abs(cx-x-124) <= 20 and abs(cy-563) <= 14 for _, cx, cy in lines):
                lines.extend((word, cx+x, cy+535) for word, cx, cy in ocr(frame[535:592, x:x+247]))
        lines = [(re.sub(r"^[デテ][ー一]?タ更新", "データ更新", word)
                  .replace("ダウンロドサイズ", "ダウンロードサイズ"), x, y)
                 for word, x, y in lines]
    # ゲームの背景に埋もれやすい右上・右下の白文字だけを別途読む。
    if not any(key in word for word, _, _ in lines for key in (*STOP_WORDS, "SKIP", "ATTACK")):
        rh, rw = frame.shape[:2]
        mask = 255 - cv2.inRange(frame, (165, 165, 165), (255, 255, 255))
        top = mask[:int(rh * .2), int(rw * .7):]
        bottom = mask[int(rh * .55):int(rh * .95), int(rw * .6):]
        strip = np.full((len(top) + len(bottom) + 90, bottom.shape[1] + 60), 255, np.uint8)
        strip[30:30 + len(top), 30:30 + top.shape[1]] = top
        strip[-30 - len(bottom):-30, 30:-30] = bottom
        for word, x, y in ocr(strip):
            if word == "SKIP" and 30 <= y < 30 + len(top):
                lines.append((word, x - 30 + int(rw * .7), y - 30))
            if word == "ATTACK" and y >= 60 + len(top):
                lines.append((word, x - 30 + int(rw * .6), y - 60 - len(top) + int(rh * .55)))
    return [(text, round(x / scale), round(y / scale)) for text, x, y in lines]


def normalize(text):
    text = unicodedata.normalize("NFKC", text).upper()
    return "".join(c for c in text if c.isalnum())


def load_buttons(d: Device) -> list[Button]:
    """戦闘の固定部分は元画面から、それ以外は切り出した見本から読み込む。"""
    buttons = []
    shape = None
    for name in NAMES:
        key = KEYS[name]
        crop, source = target.tutorial_pair(key)
        path = source if name in STATE_REGIONS else crop
        if not path.is_file():
            continue
        if not source.is_file():
            raise TemplateError(f"見本に対応する元画面がありません　{source}")
        frame = d.template(source)
        if shape is not None and frame.shape != shape:
            raise TemplateError(f"元画面の解像度をそろえてください　{source.name}")
        shape = frame.shape
        if name in STATE_REGIONS:
            h, w = frame.shape[:2]
            x, y, bw, bh = STATE_REGIONS[name]
            roi = (round(x*w/1280), round(y*h/720), round(bw*w/1280), round(bh*h/720))
            x, y, bw, bh = roi
            if min(bw, bh) < 1 or cv2.cvtColor(frame[y:y+bh, x:x+bw], cv2.COLOR_BGR2GRAY).std() < 5:
                raise TemplateError(f"画面判定に使う文字や枠が確認できません　{source.name}")
            buttons.append(Button(name, source, source, roi))
            continue
        image = d.template(path)
        if min(image.shape[:2]) < 12 or cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).std() < 5:
            raise TemplateError(f"文字やマークを含めて切り出してください　{path.name}")
        hits = match_multi(frame, image, threshold=d.threshold, max_count=2)
        if not hits or (name != "card_arrow" and len(hits) != 1):
            raise TemplateError(f"元画面で位置を1か所に特定できません　{path.name}")
        hit = hits[0]
        roi = (hit.x, hit.y, hit.width, hit.height)
        if name in ("Section1_1", "Section_2-1") and hit.width > frame.shape[1] * .9:
            # 元の画像は残し、開催期間や点滅する NEXT を除いた節番号だけを使う。
            h, w = frame.shape[:2]
            x, y, bw, bh = REGIONS[name]
            roi = (round(x*w/1280), round(y*h/720), round(bw*w/1280), round(bh*h/720))
        buttons.append(Button(name, path, source, roi))
    return buttons


def card_columns(d, frame, arrow):
    """指示された列を調べる。光に重なる矢印は、その上の Touch でも確認できる。"""
    h, w = frame.shape[:2]
    guide = d.template(arrow.source)
    caption = guide[round(210*h/720):round(250*h/720), round(76*w/1280):round(204*w/1280)]
    if caption.std() > 5:
        captions = match_multi(frame, caption, roi=(0, int(h*.25), w, int(h*.26)),
                               threshold=d.threshold)
        # 宝具と同時に選ぶ場合は2列。元画面の一部分が偶然1か所だけ一致しても使わない。
        columns = {hit.center()[0] * 5 // w for hit in captions}
        if len(columns) in (2, 3):
            return columns
    area = (0, int(h * .28), w, int(h * .4))
    icon = d.template(arrow.path)
    hits = match_multi(frame, icon, roi=area, threshold=d.threshold)
    white = cv2.inRange(icon, (215, 185, 160), (255, 255, 255))
    if white.std() > 5:
        mask = cv2.inRange(frame, (215, 185, 160), (255, 255, 255))
        hits += match_multi(mask, white, roi=area, threshold=d.threshold)
    columns = set()
    for hit in hits:
        x, _ = hit.center()
        column = x * 5 // w
        if abs(x - (column + .5) * w / 5) < w * .05:
            columns.add(column)
    return columns


def find_buttons(d, frame, buttons):
    """画面上の候補を返す。半透明のダイアログの下でも相関が高いため明るさも比べる。"""
    h, w = frame.shape[:2]
    found = {}
    for button in buttons:
        if d.template(button.source).shape[:2] != (h, w):
            raise TemplateError(f"見本と端末の解像度が異なります　{button.path.name}")
        name = button.name
        if name == "stop":
            if d.match_on(frame, button.path).found:
                return {"stop": None}
            continue
        if name == "card_arrow":
            continue
        roi = button.roi
        image = d.template(button.path)
        if name in STATE_REGIONS or (name in ("Section1_1", "Section_2-1") and image.shape[1] > .9 * w):
            x, y, bw, bh = roi
            image = d.template(button.source)[y:y+bh, x:x+bw]
        hit = match_template(frame, image, roi=roi, threshold=d.threshold)
        if name == "01_skip" and not hit.found:
            # 半透明の SKIP に明るい背景が透ける場合は白文字だけで照合する。
            white = (255, 255, 255)
            mask = cv2.inRange(image, white, white)
            if mask.std() > 5:
                hit = match_template(cv2.inRange(frame, white, white), mask,
                                     roi=roi, threshold=d.threshold)
        if hit.found:
            patch = frame[hit.y:hit.y+hit.height, hit.x:hit.x+hit.width]
            if patch.mean() >= .65 * image.mean():
                found[name] = hit.center()
    return found

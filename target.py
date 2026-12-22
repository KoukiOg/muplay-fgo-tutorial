"""周回と画像ツールで共用する接続設定と保存先。"""

import os
from datetime import datetime
from pathlib import Path

from muplay import Device

from tools.tutorial_assets import canonical_key

ROOT = Path(__file__).resolve().parent
TEMPLATE_DIR = ROOT / "template"
SCREEN_DIR = ROOT / "screens"
SAMPLE_DIR = ROOT / "samples"
CALIB_DIR = ROOT / "calib"
RUN_DIR = ROOT / "runs"

_serial_file = ROOT / ".muplay-serial"
SERIAL = os.getenv("MUPLAY_SERIAL") or (
    _serial_file.read_text(encoding="utf-8-sig").strip() if _serial_file.is_file() else None)
THRESHOLD = 0.95

# 日本版FGOの戦闘でタップする位置。1280×720基準、カードは左から順に指定。
BATTLE_POINTS = {
    "Attack": (1136, 609),
    "カード 1": (128, 454),
    "カード 2": (384, 454),
    "カード 3": (640, 454),
    "カード 4": (896, 454),
    "カード 5": (1152, 454),
    "宝具": (410, 250),  # チュートリアルのエクスカリバー
    "スキル": (163, 582),  # 左端の味方の第2スキル
    "スキル決定": (852, 423),
    "スキル対象": (640, 425),  # 味方が1人のときの中央
    "敵の中央枠": (296, 320),  # 敵の3枠のうち中央。第2節では中央と右に敵がいる。
}


def template(name: str) -> Path:
    return TEMPLATE_DIR / f"{canonical_key(name)}.png"


def screen(name: str) -> Path:
    return SCREEN_DIR / f"{canonical_key(name)}-screen.png"


def tutorial_pair(key: str) -> tuple[Path, Path]:
    """撮り直したどちらか一方でもあれば、同梱版と混ぜずに手元の組を使う。"""
    crop, source = template(key), screen(key)
    if crop.is_file() or source.is_file():
        return crop, source
    group = SAMPLE_DIR / canonical_key(key).removeprefix("fgo/tutorial/")
    sample = group.with_suffix(".png")
    reference = group.with_name(group.name + "-screen.png")
    if sample.is_file() or reference.is_file():
        return sample, reference
    return crop, source


def result_dir() -> Path:
    return TEMPLATE_DIR / "tutorial" / "result"


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def open_device() -> Device:
    # with に入るまで接続を遅らせる。保存済み画像の照合には adb も不要。
    local = ROOT / "platform-tools" / "adb.exe"
    return Device(serial=SERIAL, adb=local if local.is_file() else None,
                  base_dir=TEMPLATE_DIR, threshold=THRESHOLD)

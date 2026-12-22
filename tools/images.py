"""切り出し・照合ツール共通の画像入出力。"""

import argparse
import re
from pathlib import Path

import cv2
from muplay.vision import imread_u

from target import open_device


def image_key(value: str) -> str:
    """保存先の下にある名前だけを受け付ける。日本語・階層名も使用可。"""
    parts = value.replace("\\", "/").split("/")
    for part in parts:
        if not re.fullmatch(r"[\w+-]+", part) or Path(part).is_reserved():
            raise argparse.ArgumentTypeError("拡張子を除く名前を指定してください（例　battle/攻撃）")
    return "/".join(parts)


def get_frame(file: Path | None):
    if file is not None:
        return imread_u(file)
    with open_device() as d:
        return d.screenshot()


def save_png(path: Path, image) -> None:
    ok, data = cv2.imencode(".png", image)
    if not ok:
        raise ValueError(f"PNG に変換できません　{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.tobytes())

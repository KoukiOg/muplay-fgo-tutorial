import argparse
import sys
from pathlib import Path

import cv2
from muplay import MuplayError

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from target import screen, template
from tools.images import get_frame, image_key, save_png
from tools.tutorial_assets import KEYS, REGIONS, canonical_key


def select_roi(image):
    height, width = image.shape[:2]
    scale = min(1, 960 / width, 540 / height)
    preview = cv2.resize(image, None, fx=scale, fy=scale)
    try:
        x, y, w, h = cv2.selectROI("Select button", preview, False, False)
    finally:
        cv2.destroyAllWindows()
    if not w or not h:
        raise ValueError("選択を取り消しました")

    # プレビューの寸法は整数に丸められるため、実際の縦横比で元に戻す。
    sx, sy = width / preview.shape[1], height / preview.shape[0]
    left, top = round(x * sx), round(y * sy)
    return left, top, round((x + w) * sx) - left, round((y + h) * sy) - top


def crop_image(image, roi):
    x, y, w, h = roi
    height, width = image.shape[:2]
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
        raise ValueError(f"選択範囲が元画面 {width}x{height} の外にあります")
    crop = image[y:y + h, x:x + w]
    if min(w, h) < 12 or cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).std() < 5:
        raise ValueError("文字やマークを含めて、もう少し広く選択してください")
    return crop


def main():
    parser = argparse.ArgumentParser(description="ボタンの見本と切り出し元の画面を保存します")
    parser.add_argument("name", type=image_key, help="例　start、back、battle/攻撃（拡張子なし）")
    parser.add_argument("-f", "--file", type=Path, help="端末の代わりに保存済みの画面を使用")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--roi", type=int, nargs=4, metavar=("X", "Y", "W", "H"),
                       help="元画像での左上座標・幅・高さを指定して選択画面を省略")
    modes.add_argument("--auto", action="store_true", help="FGOの登録範囲を使用（1280×720）")
    modes.add_argument("--full", action="store_true", help="全画面のみ保存")
    parser.add_argument("--overwrite", action="store_true", help="同名の見本と元画面を更新")
    args = parser.parse_args()
    if args.auto and args.name in KEYS:
        name = KEYS[args.name]
    else:
        name = canonical_key(args.name if "/" in args.name else f"practice/{args.name}")
    if args.auto and name not in KEYS.values():
        parser.error("--auto の対象は fgo_tutorial.py --assets で確認してください")
    out, source = template(name), screen(name)
    if not args.overwrite and (out.exists() or source.exists()):
        parser.error(f"{name} は保存済みです。更新する場合は --overwrite を付けてください")

    try:
        image = get_frame(args.file)
        if args.full:
            save_png(source, image)
            print("元画面", source)
            return
        if args.auto:
            if image.shape[:2] != (720, 1280):
                raise ValueError("--auto には1280×720の元画面を使用してください")
            roi = REGIONS[name.split("/")[-1]]
        else:
            roi = args.roi or select_roi(image)
        crop = crop_image(image, roi)
        # 取り消し・範囲エラー時には、元画面も変更しない。
        save_png(source, image)
        save_png(out, crop)
    except (MuplayError, OSError, ValueError, cv2.error) as exc:
        raise SystemExit(str(exc)) from exc
    print("元画面", source)
    print("見本", out, "範囲", *roi)


if __name__ == "__main__":
    main()

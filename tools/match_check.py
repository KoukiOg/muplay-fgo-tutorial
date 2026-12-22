"""現在の画面または保存済み画像から、近い見本を探す。タップはしない。"""

import argparse
import sys
from pathlib import Path

import cv2
from muplay import MuplayError, TemplateError
from muplay.vision import imread_u, match_template

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from target import CALIB_DIR, SAMPLE_DIR, TEMPLATE_DIR, THRESHOLD, result_dir, timestamp
from tools.images import get_frame, image_key, save_png


def rank_matches(frame, folder: Path, threshold: float):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    results = []
    records = result_dir().resolve()
    for path in sorted(folder.rglob("*")):
        if path.suffix.lower() != ".png" or not path.is_file():
            continue
        if path.is_relative_to(SAMPLE_DIR) and path.stem.endswith("-screen"):
            continue  # 同梱の検証用画面と見本は同じフォルダにある
        if path.resolve().is_relative_to(records):
            continue  # 11連の記録は照合用の見本から除く
        try:
            button = cv2.cvtColor(imread_u(path), cv2.COLOR_BGR2GRAY)
            if button.std() == 0:
                raise ValueError("単色のため判定できません")
            hit = match_template(gray, button, threshold=threshold)
        except (OSError, ValueError, TemplateError, cv2.error) as exc:
            print(f"除外 {path}　{exc}", file=sys.stderr)
            continue
        results.append((path, hit))
    if not results:
        raise ValueError(f"照合できる PNG がありません　{folder}")
    return sorted(results, key=lambda row: row[1].score, reverse=True)


def annotate(frame, rows):
    image = frame.copy()
    for rank, (_, hit) in enumerate(rows, 1):
        color = (45, 180, 25) if hit.found else (50, 60, 220)
        x, y = hit.x, hit.y
        cv2.rectangle(image, (x, y), (x + hit.width - 1, y + hit.height - 1), color, 2)
        # 番号はターミナルの順位。日本語のファイル名も文字化けさせない。
        cv2.putText(image, f"#{rank} {hit.score:.3f}", (x, max(20, y - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-f", "--file", type=Path, help="端末の代わりに保存済みの画面を使用")
    parser.add_argument("-g", "--group", type=image_key, help="template 内の対象フォルダ（既定は全体）")
    parser.add_argument("--samples", action="store_true", help="同梱の切り抜きから検索する")
    parser.add_argument("-n", "--top", type=int, default=10, help="表示件数（既定は10）")
    parser.add_argument("-t", "--threshold", type=float, default=THRESHOLD, help="一致とする最低スコア")
    parser.add_argument("-s", "--save", action="store_true", help="上位の位置を描いた画面を calib に保存")
    args = parser.parse_args()
    if args.top < 1 or not 0 <= args.threshold <= 1:
        parser.error("--top は1以上、--threshold は0〜1で指定してください")
    base = SAMPLE_DIR if args.samples else TEMPLATE_DIR
    folder = base / (args.group or "")
    if not folder.is_dir():
        parser.error(f"フォルダがありません　{folder}")
    try:
        frame = get_frame(args.file)
        results = rank_matches(frame, folder, args.threshold)
        rows = results[:args.top]
        print(f"{frame.shape[1]}x{frame.shape[0]}　閾値 {args.threshold:.3f}　"
              f"一致 {sum(hit.found for _, hit in results)}/{len(results)} 件")
        for rank, (path, hit) in enumerate(rows, 1):
            mark = "HIT" if hit.found else "   "
            print(f"{rank:3} {mark} {hit.score:.3f}　{path.relative_to(base)}　中心 {hit.center()}")
        if args.save:
            out = CALIB_DIR / f"match-{timestamp()}.png"
            save_png(out, annotate(frame, rows))
            print("保存先", out)
    except (MuplayError, OSError, ValueError, cv2.error) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()

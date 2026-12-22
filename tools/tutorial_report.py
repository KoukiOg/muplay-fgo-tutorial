"""元画像への相対リンクと、見本の範囲・操作位置だけをローカルHTMLに書く。"""

from html import escape
from pathlib import Path

from target import CALIB_DIR, ROOT, SAMPLE_DIR, tutorial_pair
from tools.tutorial_assets import KEYS


def write_report(rows) -> Path:
    cards = []
    groups = {}
    for number, (button, size, actions) in enumerate(rows, 1):
        width, height = size
        x, y, w, h = button.roi
        labels, points = [], []
        for step, action in enumerate(actions, 1):
            label = escape(action.name)
            if action.point:
                px, py = action.point
                points.append(f'<b style="left:{px/width:.3%};top:{py/height:.3%}">{step}</b>')
                label += f' <code>({px}, {py})</code>'
            labels.append(label)
        source = escape(button.source.relative_to(ROOT).as_posix())
        group = escape(button.source.parent.name)
        groups[group] = groups.get(group, 0) + 1
        name = escape(button.name)
        crop, _ = tutorial_pair(KEYS[button.name])
        link = (f'<a href="../{escape(crop.relative_to(ROOT).as_posix())}" target="_blank" '
                'rel="noopener">切り抜き</a>' if crop.is_file() else "")
        note = "　同梱の検証用画面" if button.source.is_relative_to(SAMPLE_DIR) else "　手元の元画面"
        cards.append(f"""
        <article data-group="{group}">
          <h2><span>{number:02}</span> {group} / {name} {link}</h2>
          <a class="screen" href="../{source}" target="_blank" rel="noopener" title="元画像を開く">
            <img src="../{source}" alt="{name} の元画面" width="{width}" height="{height}" loading="lazy">
            <i style="left:{x/width:.3%};top:{y/height:.3%};width:{w/width:.3%};height:{h/height:.3%}"></i>
            {''.join(points)}
          </a>
          <p>{' → '.join(labels) or '待機・手動操作'}</p>
          <p><small>照合範囲　左 {x}　上 {y}　幅 {w}　高さ {h}{note}</small></p>
        </article>""")
    options = "".join(f'<option value="{g}">{g}（{n}）</option>' for g, n in sorted(groups.items()))
    page = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>muplay 基本編① | チュートリアルの画像点検</title>
<style>
body{font:15px/1.65 "Yu Gothic UI",sans-serif;color:#152e42;background:#edf2f6;margin:0 auto;padding:24px;max-width:1480px}
header{padding:8px 0 16px}h1{font-size:clamp(22px,3vw,32px);margin:4px 0}
small,span{color:#007361;font-weight:700}label{margin-right:16px}input{accent-color:#007361}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,490px),1fr));gap:20px;margin-top:14px}
article{background:white;border-radius:10px;overflow:hidden;border:1px solid #cddae4}
h2,p{margin:10px 14px;font-size:15px}span{padding-right:8px}code{font-size:13px}
.screen,img{display:block;width:100%;height:auto}.screen{position:relative}
select{padding:6px 12px;border:1px solid #8fa6b5;border-radius:6px;font:inherit}
h2 a{float:right;color:#00665c}h2{overflow-wrap:anywhere}
i,b{position:absolute;box-sizing:border-box;pointer-events:none;box-shadow:0 0 0 1px #162536}
i{border:2px solid #ffcb49}b{background:#05e4bb;color:#071e25;border-radius:50%;width:24px;line-height:24px;text-align:center;transform:translate(-50%,-50%)}
#areas:not(:checked)~section i,#points:not(:checked)~section b{display:none}
</style>
<header><small>muplay　基本編①　／　日本版FGO</small><h1>見本の範囲とタップ候補</h1>
保存済みの画面ごとに判定しました。画像をクリックすると元の大きさで開きます。端末は操作しません。</header>
<label>場面 <select id="group"><option value="">すべて（""" + str(len(cards)) + """）</option>""" + options + """</select></label>
<input id="areas" type="checkbox" checked><label for="areas">黄色の照合範囲</label>
<input id="points" type="checkbox" checked><label for="points">緑のタップ順</label>
<section>""" + "".join(cards) + """</section>
<script>
const group = document.getElementById('group')
function filterImages() {
    for (const card of document.querySelectorAll('article')) {
        card.hidden = group.value !== '' && card.dataset.group !== group.value
    }
}
group.addEventListener('change', filterImages)
filterImages()
</script></html>"""
    CALIB_DIR.mkdir(exist_ok=True)
    path = CALIB_DIR / "tutorial-check.html"
    path.write_text(page, encoding="utf-8")
    return path

# muplay 基本編①　FGO チュートリアル

[muplay](https://github.com/KoukiOg/muplay) を使って、日本版FGOの画面から次の操作を判定する Python サンプルです。画像照合と文字認識を組み合わせ、戦闘中の動くボタンは固定座標で扱います。

**最初は `--demo` で試せます。** ゲーム画像、端末、ADB、Windows の文字認識は不要です。公開ファイルにゲームのスクリーンショットや個人のプレイ記録は含めていません。

## デモを動かす

Windows の PowerShell と Python 3.12 での手順です。

```powershell
git clone https://github.com/KoukiOg/muplay-fgo-tutorial.git
Set-Location muplay-fgo-tutorial
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\fgo_tutorial.py --demo
```

合成した画像を実際の判定関数に渡します。通常のボタン、暗転中のボタン、召喚の文字がある画面で判断が変わります。

```text
通常 SKIP (1140, 70)
暗転 待機
召喚の表示 召喚に関する文字を検出 停止
デモ終了（合成画像のみ・端末接続・タップなし）
```

自動テストも合成画像と模擬端末で実行できます。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

## 自分の画面で試す

実画面の判定には Windows の日本語 OCR と Windows PowerShell、端末からの撮影には ADB と MuMuPlayer を使います。基準解像度は 1280×720 です。接続先は `$env:MUPLAY_SERIAL` に設定できます。端末での使用前にゲームの利用規約を確認してください。

1. `--assets` で撮影名と不足している画像を確認します。
2. [撮影と点検の手順](docs/fgo_tutorial.md) に沿い、自分の元画面から見本を作ります。たとえば `01_skip` は右上に SKIP が表示された画面を使います。
3. `--check` で見本の位置と OCR を点検します。`--report` で作成する `calib/tutorial-check.html` には、照合範囲とタップ候補を重ねて表示します。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --assets
.\.venv\Scripts\python.exe .\tools\cut.py 01_skip --auto --file .\my-screen.png
.\.venv\Scripts\python.exe .\fgo_tutorial.py --check
.\.venv\Scripts\python.exe .\fgo_tutorial.py --report
```

`my-screen.png` は手元のスクリーンショットに置き換えてください。`--preview` では接続した端末を1回撮影し、タップ候補を表示します。

## 実行時の注意

- `--run` が端末を操作します。停止用の見本 `stop` が必要です。通常は召喚前に停止します。画像や文字の認識には誤りがあり得ます。実行中は画面を確認し、中断するときは Ctrl+C を押してください。
- **`--run --summon` は無償聖晶石30個を消費します。** 専用の4組の画像が必要です。チュートリアル11連を1回実施し、11枚がそろった結果を `template/tutorial/result/` に保存して終了します。自動で再試行しません。
- 引き継ぎナンバーの発行、データの初期化、繰り返し実行は行いません。撮影画像・記録・接続設定はローカルに保管してください。

## コードの読み方

| 確認したい処理 | ファイル |
|---|---|
| 候補の選択、タップ前の再確認、11連と結果保存 | [fgo_tutorial.py](fgo_tutorial.py) |
| 戦闘のタップ座標と端末設定 | [target.py](target.py) |
| 撮影名、保管場所、切り出し範囲 | [tools/tutorial_assets.py](tools/tutorial_assets.py) |
| 画像照合と日本語 OCR | [tools/fgo_vision.py](tools/fgo_vision.py) |
| 模擬端末で停止条件を確認する例 | [tests/test_fgo_tutorial.py](tests/test_fgo_tutorial.py) |

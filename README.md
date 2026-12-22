# muplay 基本編①　FGO チュートリアル

> [!IMPORTANT]
> **FGOの利用規約を必ず読んでください。自動で同意した場合も、あとで必ず読むこと。**
>
> 通常は「利用規約同意確認」で待機します。内容を確認し、本人が同意する場合だけ `--agree-terms` を指定してください。`--run` と併用すると、右側の「同意する」を1回押します。
>
> **初回の `--run` ではゲームデータのダウンロードが始まります。** 大容量になる場合があります。通信環境と空き容量を確認してください。

[muplay](https://github.com/KoukiOg/muplay) を使って、日本版FGOの画面から次の操作を判定する Python サンプルです。画像照合と文字認識を組み合わせ、戦闘中の動くボタンは固定座標で扱います。

**日本版FGOの画面から切り出した32枚の見本と、対応する32枚の検証用画面を[同梱](samples/)しています。** ダウンロード後すぐに画像照合を試せます。撮影や実機操作は不要です。

## 同梱画像を試す

Windows の PowerShell での手順です。Python は 3.12 と 3.14 で動作を確認しています。以下は 3.12 の例で、3.14 を使う場合は `py -3.12` を `py -3.14` に置き換えてください。

```powershell
git clone https://github.com/KoukiOg/muplay-fgo-tutorial.git
Set-Location muplay-fgo-tutorial
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\fgo_tutorial.py --assets
.\.venv\Scripts\python.exe .\tools\match_check.py --samples --file .\samples\02_battle\03_attack-screen.png --top 1
```

登録済みが `32/32`、照合の1位が `03_attack.png` になれば成功です。ここまでは ADB も OCR も使いません。タップ位置は照合範囲と別に [target.py](target.py) で指定します。

Windows の日本語 OCR が使える場合は、次のコマンドで判定と一覧表示まで試せます。いずれも端末に接続しません。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --file .\samples\02_battle\03_attack-screen.png
.\.venv\Scripts\python.exe .\fgo_tutorial.py --check --summon
.\.venv\Scripts\python.exe .\fgo_tutorial.py --report --summon
```

最初のコマンドは `候補 Attack (1136, 609)` を表示します。`--report` が作る `calib/tutorial-check.html` を開くと、場面ごとの照合範囲とタップ候補を確認できます。

### 収録画像について

| 例 | 内容 |
|---|---|
| [カード選択の見本](samples/02_battle/04_cards.png) | 実画面の右下にある「戻る」の切り抜き |
| [カード選択の検証用画面](samples/02_battle/04_cards-screen.png) | 「戻る」と選択指示を元の位置に配置した1280×720のテスト画像 |
| [召喚結果の検証用画面](samples/06_summon/SummonResult-screen.png) | 11枠の表示を検査するため、絵柄の位置に番号を配置したテスト画像 |

撮影時の全画面、入力した名前、実際の召喚結果は収録していません。検証用画面の背景やカードはテスト用です。実際の端末では演出や表示の違いがあるため、操作前に `--preview` で候補を確認してください。

## 合成画像のデモとテスト

`--demo` では合成した画像を判定関数に渡します。通常のボタン、暗転中のボタン、召喚の文字がある画面で判断が変わります。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --demo
```

```text
通常 SKIP (1140, 70)
暗転 待機
召喚の表示 召喚に関する文字を検出 停止
デモ終了（合成画像のみ・端末接続・タップなし）
```

自動テストは同梱画像、合成画像、模擬端末を使用します。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

## 自分の画面で試す

実画面の判定には Windows の日本語 OCR と Windows PowerShell、端末からの撮影には ADB と MuMuPlayer を使います。基準解像度は 1280×720 です。接続先は `$env:MUPLAY_SERIAL` に設定できます。端末での使用前にゲームの利用規約を確認してください。

同梱の見本が自分の画面と合わないときは、[撮影と点検の手順](docs/fgo_tutorial.md) に沿って該当する組だけを差し替えられます。`cut.py` は手元の `template/` と `screens/` に保存し、スクリプトは同じ撮影名の手元の組を優先します。`samples/` はそのまま残ります。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --assets
.\.venv\Scripts\python.exe .\tools\cut.py 01_skip --auto --file .\my-screen.png
.\.venv\Scripts\python.exe .\fgo_tutorial.py --check
.\.venv\Scripts\python.exe .\fgo_tutorial.py --report
```

`my-screen.png` は手元のスクリーンショットに置き換えてください。`--preview` では接続した端末を1回撮影し、タップ候補を表示します。

## 実行時の注意

初期化直後は「データ更新」の見出し、ダウンロードサイズ、左右のボタンを確認して「データ更新開始」を押します。`CONNECTING` や「ダウンロード中」が表示されている間はタップを保留します。利用規約は画面で確認できます。

以下は、本人が規約に同意し、召喚前まで進める場合の例です。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --run --agree-terms
```

- `--run` が端末を操作します。停止用の見本 `stop` が必要です。通常は召喚前に停止します。画像や文字の認識には誤りがあり得ます。実行中は画面を確認し、中断するときは Ctrl+C を押してください。
- **`--run --summon` は無償聖晶石30個を消費します。** 召喚判定用の4組も同梱しています。チュートリアル11連を1回実施し、11枚がそろった結果を `template/tutorial/result/` に保存して終了します。自動で再試行しません。
- 引き継ぎナンバーの発行、データの初期化、繰り返し実行は行いません。撮影画像・記録・接続設定はローカルに保管してください。

## コードの読み方

| 確認したい処理 | ファイル |
|---|---|
| 候補の選択、タップ前の再確認、11連と結果保存 | [fgo_tutorial.py](fgo_tutorial.py) |
| 戦闘のタップ座標と端末設定 | [target.py](target.py) |
| 撮影名、保管場所、切り出し範囲 | [tools/tutorial_assets.py](tools/tutorial_assets.py) |
| 画像照合と日本語 OCR | [tools/fgo_vision.py](tools/fgo_vision.py) |
| 模擬端末で停止条件を確認する例 | [tests/test_fgo_tutorial.py](tests/test_fgo_tutorial.py) |

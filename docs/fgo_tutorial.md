# muplay 基本編①　FGOのチュートリアルと11連結果の保存

日本版FGOの表示を [fgo_tutorial.py](../fgo_tutorial.py) で判定するサンプルです。**実機を操作するのは `--run` を指定したときだけです。** `--run` 単独では召喚前に停止します。引き継ぎナンバーの発行、データ初期化、周回は行いません。

## 画像なしで試す

プロジェクト直下の PowerShell で実行します。合成した SKIP ボタンに対し、通常は座標を表示し、暗転中は待機し、召喚の文字を与えると停止します。デモは端末・ゲーム画像・OCR を使いません。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --demo
.\.venv\Scripts\python.exe .\fgo_tutorial.py --assets
```

`--assets` は撮影名と画像の有無を表示します。「同梱」は公開版の `samples/`、「手元」は `template/` と `screens/` から読み込みます。画像ファイルの内容は `--check` で検査します。

## 公開版の画像で試す

GitHub 版は全32組を同梱しています。例として `samples/02_battle/03_attack.png` は照合用の切り抜き、`03_attack-screen.png` は切り抜きを画面内の所定位置に置いた検証用画像です。戦闘のカードや召喚結果の枠は番号で表現しています。

```powershell
.\.venv\Scripts\python.exe .\tools\match_check.py --samples --file .\samples\02_battle\03_attack-screen.png --top 1
.\.venv\Scripts\python.exe .\fgo_tutorial.py --file .\samples\02_battle\03_attack-screen.png
.\.venv\Scripts\python.exe .\fgo_tutorial.py --report --summon
```

同じ撮影名の画像を手元に保存すると、その組だけ手元の画像を優先します。片方が欠けた場合、同梱画像とは混ぜません。戦闘の固定部分を元画面から直接判定する5種類では切り抜きを省略できます。

## 画面を撮る

端末を使うときは MuMuPlayer の ADB 接続先を確認し、PowerShell の `$env:MUPLAY_SERIAL` またはプロジェクト直下の `.muplay-serial` に設定します。環境変数が優先されます。画面の解像度は 1280×720 で統一します。

自動進行を止め、撮影したい画面が表示されたときに対応する1行を実行します。例では1行目が端末からの撮影、2行目が保存済み画像からの切り出しです。`--auto` では [登録済みの範囲](../tools/tutorial_assets.py) を使います。チュートリアルの影が付いた状態で撮影できます。

```powershell
.\.venv\Scripts\python.exe .\tools\cut.py 04_cards --auto
.\.venv\Scripts\python.exe .\tools\cut.py card_arrow --auto --file .\card-arrow-source.png
```

`04_cards` の場合、見本を `template/fgo/tutorial/02_battle/04_cards.png`、元画面を `screens/fgo/tutorial/02_battle/04_cards-screen.png` に保存します。`card-arrow-source.png` は左端のカードに青い矢印が出ている自分の画像に置き換えます。撮り直すときだけ `--overwrite` を付けます。見本には静止部分を使うため、元画面も残します。

### 場面ごとの撮影名

表の撮影名を `python tools/cut.py 撮影名 --auto` の「撮影名」に入れます。自動切り出しは画面の種類を検証しないので、撮影後に点検してください。

| 保存先 | 撮影名 | 画面の目印 |
|---|---|---|
| `01_start` | `TouchScreen`、`Loading`、`PleaseTouch` | タイトル、ロード、下中央のタッチ案内 |
| `01_start` | `01_skip`、`02_skip_yes` | 右上の SKIP と確認ボタン |
| `02_battle` | `03_attack`、`04_cards`、`card_arrow` | Attack 下部の縁、右下の「戻る」、左端のカードの青い矢印 |
| `02_battle` | `Excalibur`、`BattleHighSpeed`、`EnemyTarget` | 宝具の説明、戦闘速度、敵の切り替え案内 |
| `02_battle` | `Skill_1_2`、`SkillDecide`、`SkillChose` | スキルの説明、使用確認、対象の選択 |
| `03_name` | `NameEntry`、`NameEntry_decide`、`NameEntry_decide_yes` | 名前の入力、決定、確認 |
| `04_quest` | `X-A`、`Section1_1`、`X-B`、`Section_2-1` | マップとクエスト欄 |
| `04_quest` | `MainMenuGuide` | メニューをタッチする案内 |
| `05_reward` | `Result`、`Kizuna_with_Servant`、`Earn_EXP` | リザルト、絆、獲得 EXP |
| `05_reward` | `PleaseTouch00`、`05_next`、`PleaseTouch01` | 絆画面のタッチ案内、次へ、クエスト報酬 |
| `06_summon` | `stop` | 召喚へ移動する案内。通常実行でも停止判定に必要 |
| `06_summon` | `Summon11`、`SummonConfirm`、`SummonResult` | 専用バナー、決定、結果の「聖晶石消費ボーナス」 |

`--run --summon` は `06_summon` の4組を端末接続前に検査します。実際の召喚を行わずに動作を確認する場合は `--check --summon` や自動テストを使ってください。

### 手で囲む場合とペイントを使う場合

従来の `fgo/tutorial/04_cards`、`battle/attack`、`TouchScreen` などの撮影名も新しいフォルダに対応しています。範囲を手で選ぶ場合は `fgo/tutorial/撮影名` を指定し、Enter で決定、C で取り消します。全画面だけを保存するには `--full` を使います。

```powershell
.\.venv\Scripts\python.exe .\tools\cut.py fgo/tutorial/04_cards
.\.venv\Scripts\python.exe .\tools\cut.py fgo/tutorial/Section1_1 --full
```

ペイントで `screens/fgo/tutorial/04_quest/Section1_1-screen.png` を開き、「第1節」の文字を選択してトリミングします。画像のサイズを変更せず、PNG で `template/fgo/tutorial/04_quest/Section1_1.png` に名前を付けて保存します。元画面はそのまま残してください。見本がほぼ全画面の場合、節番号だけに照合範囲を絞ります。

## タップなしで点検する

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --check
.\.venv\Scripts\python.exe .\fgo_tutorial.py --report
.\.venv\Scripts\python.exe .\fgo_tutorial.py --file .\screens\fgo\tutorial\02_battle\04_cards-screen.png
.\.venv\Scripts\python.exe .\fgo_tutorial.py --preview
```

- `--check` は Windows の日本語 OCR で合成した SKIP を読み、登録済みの見本と元画面を照合します。引数なしでも同じです。
- `--report` は元画面を個別に判定し、`calib/tutorial-check.html` を作ります。場面を絞り込んで、黄色の照合範囲や緑のタップ順を点検できます。元画面と切り抜きへのリンクは手元のフォルダを参照します。
- `--file` は指定したファイルを判定します。ここまで端末は不要です。
- `--preview` は端末の画面を1枚だけ判定します。直前の操作が条件の場面では単独判定が待機になる場合があります。

上記に `--summon` を加えると11連の判定も確認できます。たとえば `--report --summon` では、4組の召喚用画像を含む最大32画面を表示します。

## 戦闘中のタップ座標

Attack、通常カード5枚、宝具とスキルの操作は [target.py](../target.py) の `BATTLE_POINTS` でまとめて管理します。全ターンで同じ座標を使います。基準は1280×720、原点は画面の左上で、Xは右、Yは下に増えます。

| 操作 | X | Y |
|---|---:|---:|
| Attack | 1136 | 609 |
| カード 1（左端） | 128 | 454 |
| カード 2 | 384 | 454 |
| カード 3 | 640 | 454 |
| カード 4 | 896 | 454 |
| カード 5（右端） | 1152 | 454 |
| 宝具（エクスカリバー） | 410 | 250 |
| スキル（左端の味方の第2スキル） | 163 | 582 |
| スキル決定 | 852 | 423 |
| スキル対象（味方1人のときの中央） | 640 | 425 |
| 敵の中央枠（第2節のターゲット切替） | 296 | 320 |

敵の位置は左・中央・右の3枠で数えます。第2節のターゲット切替では左枠が空き、中央枠と右枠に敵がいます。矢印が指す中央枠を選びます。

座標を直すときは `BATTLE_POINTS` の値を変更し、`--report` の緑の印を確認します。座標は画面サイズに合わせて換算します。画面判定に使う見本と端末の解像度はそろえてください。

黄色の枠は画面を判定する場所です。Attack はボタン下部の縁、カード選択は右下の「戻る」、宝具は右側の「NPゲージ」の説明で判定します。動く文字や絵柄を切り直す必要はありません。カードに矢印が付く場面では、明るく表示された対象の列を選びます。自由選択前の「画面をタッチしてください」が出たら、その案内を先に閉じます。

スキルの操作では、中央の説明文、「スキル使用」、「対象を選択してください」をそれぞれ確認します。チュートリアルの第2スキルと味方1人の場面が対象です。矢印が動いてもタップする場所は変わりません。これらの画面と Attack、宝具では `screens` 内の元の全画面を使うので、残しておいてください。

## 召喚前まで進める

> [!IMPORTANT]
> **FGOの利用規約を必ず読んでください。自動で同意した場合も、あとで必ず読むこと。**
>
> 「利用規約同意確認」は既定で手動です。本人が内容を確認して同意する場合だけ、`--run` に `--agree-terms` を加えます。見出しと左右のボタンの文言・位置・明暗を確認し、右側の「同意する」を1回だけ押します。

初回の `--run` は「データ更新開始」を自動で押します。大容量のダウンロードに備え、通信環境と空き容量を確認してください。`CONNECTING` や「ダウンロード中」を検出するとタップ候補を破棄し、通信が終わってから画面を再判定します。通常の待機時間に通信中の時間は含めません。連続した通信待ちの上限は15分と `--timeout` の長い方です。

日本版FGOのチュートリアルを前面に出し、端末を見ながら実行します。SKIP を検出するとストーリーをスキップするので、読みたい場合は手動で読み終えてから開始してください。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --run
```

名前は手動で入力し、確認まで済ませてください。自動入力する場合は `--run --name abc` のように半角英数字1～12文字を指定します。性別は画面で選択されている設定のままです。入力した名前を画面で読み取れないときは手動操作を待ちます。

同じ候補が2回続いたら、タップ直前にもう一度撮影します。戦闘では画面の種類と対象の列を、通常のボタンではタップ位置の周辺を再確認します。選択したカードは実行中だけ記憶します。カード選択の途中で中断した場合は、そのターンを手動で終えてから再開してください。

入力や未登録の指示で待機したら、その部分は手動で進めてください。停止は Ctrl+C です。端末で別のアプリが前面に出た場合や、次のタップまで120秒経過した場合も終了します。待ち時間は `--timeout 300` のように変更できます。

召喚関連の文字や `stop.png` が見つかると、タップを止めて `runs/tutorial-日時/before-summon.png` を保存します。説明文に召喚関連の語が含まれると早めに止まる場合があります。画像や文字の読み取りには誤りがあり得るので、召喚の案内が見えたら、停止したことを確認してください。実行ログは同じ場所の `run.log`、時間切れで最後の画面が読めた場合は `error/timeout.png` に残ります。

## チュートリアル11連を1回実行する

**`--run --summon` は無償聖晶石30個を消費します。** 1280×720 のチュートリアルで、召喚メニューに移動する案内、または「チュートリアル」と書かれた11回召喚の画面からも開始できます。主人公名を手動で入力する場合は `--name abc` を省きます。

```powershell
.\.venv\Scripts\python.exe .\fgo_tutorial.py --run --summon --name abc
```

1. 専用バナーの「11回召喚」「消費 聖晶石 30」を確認します。決定はスクリプトがこのバナーを押した場合に限ります。
2. 確認画面のタイトル、回数、消費数、召喚前後の内訳を読みます。無償分だけが30個減ると確認できた場合に1回だけ決定します。
3. 召喚演出の青い光の輪を検出したときに画面の余白をタッチして演出を進めます。
4. 上段6枚と下段5枚が揃い、表示が安定したら、全画面を `template\tutorial\result\summon11-日時.png` に保存して終了します。チュートリアルの影や案内も写ります。「閉じる」は押しません。

召喚を確定した後は、結果の表示に `--timeout` の3倍（既定360秒）まで待ちます。時間切れや通信エラーが起きても、召喚は再試行しません。`--run` だけなら、これまでどおり召喚前に停止します。

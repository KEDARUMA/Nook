# Argonaut

NASにため込んだ画像や動画を効率よく整理するファイルマネージャー。

## プロジェクトの目的

- 同一の画像・動画を検出して重複を削除し、似ている画像・動画はまとめて確認して不要なものを削除できる
- 見本の画像・動画から似たファイルを探し、分類に合わせて複数のタグをまとめて付けられる
- 画像・動画のプレビューから、その場で移動、コピー、タグ編集ができる
- デスクトップでもスマホでも、同じように検索・閲覧・整理ができる
- 数万件を超えるファイルでも効率よく閲覧・分類できるよう、台帳から一覧を表示し、更新分だけを反映する

### 特徴

- 動画ビュワー、コミックビュワーを搭載
- タグで絞り込んだ動画を連続再生・ランダム再生
- RAG登録した画像・動画を内容に関する言葉で検索
- 検索結果や類似グループをURLで共有
- Eventトリマーで、見本に一致した動画の指定区間を再エンコードせずに一括削除

内容検索・類似検索には事前のRAG登録が必要。初回登録後は、更新があったフォルダーを確認し、変更分を登録する。

RAG本体はUbuntu上で動き、Windows側ではWSL 2の構築と起動を行う。RAG本体のLinux移植は比較的容易と見込んでいるが、Linux上の動作は未確認である。現状のセットアップはPowerShell、WSLのディストリビューション管理、Windows側のパスに依存する。移植時はセットアップ・起動スクリプトとパス設定を置き換え、GPUと依存関係を確認する必要がある。

### クイックスタート
```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content .\README.md -Raw -Encoding UTF8 | codex exec -C . "READMEの手順に従って環境をセットアップし、スモークテストと同梱テストデータのインデックス作成まで実行してください。前提条件が不足または確認不能なら、インストールや変更をせず停止して報告してください。"
```

## 技術スタック

### Phase 1で使用中

| 項目 | 技術・構成 |
| --- | --- |
| ホストOS | Windows 11 |
| Linux環境 | 専用WSL 2ディストリビューション `Argonaut`（Ubuntu 24.04.5） |
| GPU | NVIDIA GeForce RTX 3070 8GB。Windows側のNVIDIAドライバーを使い、WSLからCUDAを利用する |
| 言語・実行環境 | Python 3.12、WSL内のvenv |
| GPU推論 | PyTorch 2.11.0+cu128、CUDA 12.8 |
| マルチモーダルEmbedding | Jina CLIP v2でテキストと画像・動画フレームを共通のベクトル空間に変換。ベクトル次元数は1024。モデルと補助コードのリビジョンは `model-cache.json` で固定 |
| マルチモーダル検索 | テキストはTXT・画像・動画・PDF、画像とPDFは画像・動画・PDF、動画は動画を検索 |
| AIライブラリ | Sentence Transformers 3.4.1、Transformers 4.48.3 |
| ベクトルDB | Qdrant Server 1.19.1（qdrant-client 1.19.1）。WSL内の127.0.0.1:6333へ接続。1024次元・Cosine・float16で保存 |
| インデックス状態管理 | SQLiteとファイル内容ハッシュ。未変更ファイルの再登録を省き、更新ファイルを判定 |
| テキスト処理 | TXTをチャンク化して登録。チャンク幅1000文字、重複幅100文字 |
| 画像処理 | Pillowによる読み込みと画像Embedding |
| 動画処理 | FFmpegによるフレーム抽出、PySceneDetect 0.7.1によるシーン検出。シーン代表フレームと5秒間隔のフレームを登録 |
| PDF処理 | pypdfium2 5.15.2でページを画像化し、1ページ1ベクトルで登録。画像だけのPDFとZIP内PDFに対応 |
| ZIP処理 | ZIP単位で更新を管理。内部のTXT・画像・動画・PDFを個別に登録し、結果はZIP単位に集約して内部ファイルをプレビュー |
| CLI | `index.py` と `search.py`。検索結果などの標準出力はJSON |
| デモUI | Python標準ライブラリの `HTTPServer` と静的HTML/CSS/JavaScript |
| Codex連携 | Codex CLIからWSL内のPython CLIを実行。MCPとDockerは使用しない |
| キャッシュ・一時データ | モデル、Qdrant、SQLite、動画フレーム、一時ファイルをWSL仮想ディスク内に保存 |

### 今後の導入候補（Phase 1では未使用）

| 用途 | 候補技術 | 状況 |
| --- | --- | --- |
| DOCX処理 | Docling | Phase 2候補。現行の入力対象外 |
| XLSX処理 | openpyxl | Phase 2候補。現行の入力対象外 |
| OCR | RapidOCR、必要に応じてTesseract | Phase 2候補。現行では未実装 |
| 動画音声の文字起こし | faster-whisper | Phase 3候補。現行では未実装 |

## 固定要件

- リポジトリはWSLから参照できるドライブ文字付きのローカルパスに置く。ソースコードは `src/`、起動スクリプトは `scripts/`、WSL仮想ディスクは `.wsl/` に置く。入力元だけは指定のWindows共有をWSLへマウントして使う。
- リポジトリルート直下には `README.md` と `LICENSE` を置き、RAGの実装やデータなどは置かない。
- Windows GPUドライバー、Microsoft WSL共有カーネル、ディストリビューションの登録情報はOS管理対象とする。WSL内にLinux版NVIDIAドライバーを入れない。
- Microsoft Store版Ubuntuアプリは追加せず、Ubuntu 24.04.5の専用WSL 2ディストリビューション `Argonaut` を `.wsl\Argonaut\` に登録する。
- 既存の `Ubuntu` ディストリビューションは変更しない。
- Phase 1ではTXT、JPG/JPEG/PNG、MP4/MOV/MKV/AVI/WEBM、PDFと、これらを含むZIPを扱うマルチモーダルRAG検索を対象にする。EmbeddingはJina CLIP v2、保存先は専用WSLのQdrant Server。全形式の保存ベクトルをfloat16に統一する。
- Docker、MCP、回答生成LLM、DOCX/XLSX、OCR、音声検索は対象外。

## 保存場所

| 内容 | 保存先 |
| --- | --- |
| README（この手順書） | リポジトリルートの `README.md` |
| 実装・CLI | `src/` |
| 起動・環境構築 | `scripts/` |
| 同梱テスト入力 | `data\rag-test-data\`（Gitで管理） |
| 標準の追加入力 | `.env` の `SEARCH_ROOTS` に書いたフォルダー（Git外。例: Windows共有 `\\fileserver\share1\inbox\`、WSL内では `/mnt/share1/inbox/`） |
| CLIで明示する追加入力 | 任意の読み取り可能なフォルダー。同梱テストデータ以外はGitで管理しない |
| Ubuntuイメージとチェックサム | `.bootstrap\` |
| WSL仮想ディスク（Python環境、モデル、pip/HFキャッシュ、Qdrant、作業用一時ファイル） | `.wsl\Argonaut\ext4.vhdx` 内の `/home/argonaut/runtime/` |
| CLI出力 | JSONを標準出力へ出力。必要な成果物は `output\` に置く |

WSL内のLinuxパスはVHDX内に保存される。VHDXの保存場所もプロジェクトの `.wsl\` 配下である。ベクトルデータベース、キャッシュ、一時ファイルは各PCで再生成し、Gitには含めない。モデルのライセンスはCC BY-NC 4.0で、商用利用できない。

## WSL内の環境設定

アプリは `src/rag/config.py` で保存先を固定する。モデル関連ライブラリを読み込む前に環境変数を設定する。キャッシュと一時ファイルはWSL VHDX内に保存し、Windowsユーザープロファイルなどには置かない。

| 環境変数 | 固定値 | 用途 |
| --- | --- | --- |
| `RAG_RUNTIME_DIR` | `/home/argonaut/runtime` | WSL内の実行データの基準ディレクトリ |
| `HF_HOME` | `/home/argonaut/runtime/cache/huggingface` | Hugging Faceのモデル・tokenizer・コードキャッシュ |
| `TORCH_HOME` | `/home/argonaut/runtime/cache/torch` | PyTorchキャッシュ |
| `XDG_CACHE_HOME` | `/home/argonaut/runtime/cache/xdg` | Linuxアプリ共通キャッシュ |
| `PIP_CACHE_DIR` | `/home/argonaut/runtime/cache/pip` | pipパッケージキャッシュ |
| `TMPDIR` | `/home/argonaut/runtime/tmp` | PythonやFFmpegなどの一時ファイル |
| `HF_HUB_OFFLINE` | `1` | 通常実行でHugging Face Hubへ接続せず、準備済みキャッシュを使う |

`prepare-model-cache.py` はモデル準備中だけHubへの接続を許可し、固定版をキャッシュしてから各リポジトリの `main` 参照も固定コミットに合わせる。実際のインデックス・検索では `HF_HUB_OFFLINE=1` が有効になり、オンライン更新によるモデルコードの差し替わりを防ぐ。Qdrantの永続データ、インデックス状態SQLite、動画フレーム、ログも同じ `/home/argonaut/runtime/` 内に保存する。

## 環境の再構築

環境構築前に、Windows上でWSL 2とCUDA対応のNVIDIAドライバーが利用できることを確認する。Ubuntu、Python依存関係、モデルの取得にはインターネット接続が必要。

Codex CLIからセットアップする場合は、Codex CLIがインストールされ、実行できることも確認する。前提が不足している、または確認できない場合は、セットアップを始めず不足項目を報告する。CodexはWSLやGPUドライバーをインストールしない。WSL内にLinux版GPUドライバーを別途入れない。

動作を確認したOSはWindows 11（OSビルド 10.0.26200.9168）である。確認時はWSL 2.4.10、RTX 3070 8GB、Windowsドライバー 595.95を使用した。

### Codex CLIでの詳細なセットアップ手順

PowerShellでリポジトリのルートを開き、次を実行する。Windows PowerShell 5.1とPowerShell 7の両方でREADMEの日本語を保つため、ファイル読み込みとCodexへの入力をUTF-8にする。README全体がCodexへの入力として渡される。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content .\README.md -Raw -Encoding UTF8 | codex exec -C . "READMEの手順に従って環境をセットアップし、スモークテストと同梱テストデータのインデックス作成まで実行してください。前提条件が不足または確認不能なら、インストールや変更をせず停止して報告してください。"
```

Codexは最初に `wsl.exe --version`、`wsl.exe --status`、`wsl.exe --help` とWindows側の `nvidia-smi` を確認する。`wsl.exe --help` に `--install --from-file`、`--manage`、`--cd` がない場合は停止する。`nvidia-smi` でCUDA 12.8に対応するWindowsドライバー（570.65以上）とGPUを確認できない場合も停止する。WSLやドライバーの導入・更新は行わない。リポジトリの場所がドライブ文字付きのローカルパスでない場合も停止する。すべての前提を確認してから、次のスクリプトを実行する。

```powershell
$ProjectRoot = (Resolve-Path .).Path
& (Join-Path $ProjectRoot 'scripts\recreate.ps1') -RunSmokeTest
```

スモークテストが成功した後、同梱のTXT・画像・動画を初期インデックスに登録する。通常の差分更新を使い、既存のQdrantコレクションを消去する `--rebuild` は指定しない。

```powershell
$ProjectRoot = (Resolve-Path .).Path
$DriveLetter = $ProjectRoot.Substring(0, 1).ToLowerInvariant()
$RelativePath = $ProjectRoot.Substring(3).Replace('\', '/')
$WslProjectRoot = "/mnt/$DriveLetter/$RelativePath"
wsl.exe --distribution Argonaut --cd $WslProjectRoot --user argonaut --exec /home/argonaut/runtime/.venv/bin/python src/rag/index.py data/rag-test-data
if ($LASTEXITCODE -ne 0) { throw '同梱テストデータのインデックス作成に失敗しました。' }
```

この初期インデックスは各PCの `.wsl` 内に生成される。別のPCでは同梱データから新たに作成する。

### セットアップスクリプトの処理

スクリプトは自身の場所からリポジトリルートを特定する。

```powershell
$ProjectRoot = (Resolve-Path .).Path
& (Join-Path $ProjectRoot 'scripts\recreate.ps1') -RunSmokeTest
```

スクリプトは次の処理を行う。

1. WSLが利用可能か確認する。
2. `Argonaut` が未登録の場合、Ubuntu 24.04.5の公式WSLイメージを `.bootstrap\` に取得し、SHA256を照合して `.wsl\Argonaut\` にWSL 2として登録する。
3. 登録済みの場合はWSLの登録先を照合する。登録先がプロジェクト外なら停止し、移動や削除をしない。
4. WSL内でPython 3.12用venv、FFmpeg、ランタイム用ディレクトリを準備し、固定バージョンのPyTorch CUDA 12.8版と `requirements.lock` を導入する。
5. `.env` の `SHARE_DEVICES`（UNC）を `SHARE_MOUNTS`（WSL内のマウント先）へマウントし、`/etc/fstab` に起動時マウント設定を追加する。`.env` が無い場合や、`SEARCH_ROOTS`・`EXPLORER_ROOTS` のフォルダーが見つからない場合は停止する。
6. Jina CLIP v2と内部で使うJina/XLM-Rモデル・補助コードを固定リビジョンで取得し、以後のモデル実行をオフラインキャッシュに固定する。
7. `Argonaut` の既定ユーザーを `argonaut` にする。
8. `-RunSmokeTest` が指定された場合、WSL内の一時領域でTXT・画像・動画の登録と検索を行い、テスト用のQdrant/SQLite記録と入力ファイルを削除する。

スクリプトはディストリビューションの登録解除、既存VHDXの削除、既存Ubuntuの変更を行わない。失敗時は表示されたエラーで停止する。登録済みディストリビューションのBasePathが異なる場合は、先にその状態を人が確認する。

Ubuntuイメージは `ubuntu-24.04.5-wsl-amd64.wsl`。SHA256は `bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e`。

Python依存関係は `requirements.lock` に固定する。CUDA版PyTorchには `torch==2.11.0+cu128` と `torchvision==0.26.0+cu128` を使う。Jinaの固定カスタムモジュールとの互換性を保つため、Sentence Transformers 3.4.1とTransformers 4.48.3を使う。モデルと補助コードのコミットIDは `model-cache.json` に記録し、セットアップ時にその版を取得する。

モデル、tokenizer、カスタムコードはWSL VHDX内にキャッシュし、実行時にキャッシュ外から追加取得しない。モデルと補助コードのリビジョンは `model-cache.json` で管理する。

## 実行方法

CLIコマンドを実行するPowerShellごとに、リポジトリのルートをカレントディレクトリにしてパス変数を設定する。以下の例はリポジトリの場所とドライブ文字を実行時に取得する。

```powershell
$ProjectRoot = (Resolve-Path .).Path
$DriveLetter = $ProjectRoot.Substring(0, 1).ToLowerInvariant()
$RelativePath = $ProjectRoot.Substring(3).Replace('\', '/')
$WslProjectRoot = "/mnt/$DriveLetter/$RelativePath"
```

標準の入力先は `.env` の `SEARCH_ROOTS` に書いたフォルダーで、サブフォルダーを含めて登録する。同梱テストデータは `data\rag-test-data\` にあり、必要ならCLIへ明示して登録できる。WSLでは共有を `.env` の `SHARE_MOUNTS`（例: `/mnt/share1`）にマウントする。共有のホスト名・共有名・フォルダー名は公開しないよう `.env`（Git外）に書き、書式は `.env.example` を参照する。共有がマウントされていない場合や対象フォルダーが見つからない場合、RAGは起動せずエラーにする。

### ファイルマネージャーの起動

![リスト表示の例（左にサイドバーのフォルダーツリー、右に名前・更新日時・種類・サイズ・サムネイルの一覧）](docs/images/explorer-list.png)

![3x3グリッド表示の例（フォルダーは中身を並べたサムネイル、動画は場面を並べたサムネイルに名前の帯を重ねる）](docs/images/explorer-grid.png)

![動画プレビューの例（PC。右に操作ボタンの縦列、中央に前後・10秒/30秒送り・再生、下端に自前のシークバー・音量・ウィンドウ表示⇔フルスクリーン）](docs/images/explorer-video.png)

![漫画ビューアーの例（PC・見開き。中央のカードで表示の切り替え、右に操作ボタンの縦列、下にページ数）](docs/images/explorer-comic.png)

#### スマホ（iPhone）の画面

同じLANのスマホからも開け、タップ・スワイプ・長押しで同じ操作ができる。

<img src="docs/images/mobile-grid-portrait.png" width="300" alt="縦持ちの3x3グリッド表示（フォルダーは中身を並べたサムネイル、動画は場面を並べたサムネイル）">

<img src="docs/images/mobile-grid-landscape2.png" width="600" alt="横持ちのグリッド表示（comics・fashionのフォルダー）">

<img src="docs/images/mobile-comic.png" width="600" alt="横持ちのコミックビュワーで見開き表示">

#### アイコンの説明

**上部メニュー**

| アイコン | 名前 | 働き |
|:---:|---|---|
| <img src="docs/images/icons/left_panel_open.svg" width="20" alt=""> | サイドバー | フォルダーツリーを開閉する |
| <img src="docs/images/icons/arrow_back.svg" width="20" alt=""> | 戻る | 前に見ていた場所へ戻る |
| <img src="docs/images/icons/content_copy.svg" width="20" alt=""> | 宛先へコピー | 選んだ項目を宛先フォルダーへコピー（長押し・右クリックで宛先の履歴から） |
| <img src="docs/images/icons/drive_file_move.svg" width="20" alt=""> | 宛先へ移動 | 選んだ項目を宛先フォルダーへ移動（長押し・右クリックで履歴から） |
| <img src="docs/images/icons/flag.svg" width="20" alt=""> | 宛先にする | 今のフォルダーをコピー・移動の宛先にする |
| <img src="docs/images/icons/search.svg" width="20" alt=""> | 検索 | ファイル名・内容で探すモーダルを開く |
| タグ | タグで絞り込む | 対象フォルダーとタグを選び、一覧を即時更新する |
| <img src="docs/images/icons/bookmark.svg" width="20" alt=""> | ブックマーク | 今の場所を保存する・保存した場所へ移る |
| <img src="docs/images/icons/delete.svg" width="20" alt=""> | 削除 | 選んだ項目を削除（長押し・右クリックで今のフォルダーごと） |
| <img src="docs/images/icons/view_list.svg" width="20" alt=""> | 表示タイプ | リスト→2x2→3x3グリッドの順に切り替える（アイコンは今の表示に合わせて変わる） |
| <img src="docs/images/icons/more_vert.svg" width="20" alt=""> | メニュー | 現在のURLをコピー・同期・RAG登録・修復・動画の分割・Eventトリマー・重複削除・類似グループ・設定 |

**行の︙メニュー（PCは右クリックでも開く）**

| アイコン | 名前 | 働き |
|:---:|---|---|
| <img src="docs/images/icons/content_copy.svg" width="20" alt=""> <img src="docs/images/icons/drive_file_move.svg" width="20" alt=""> | 宛先へコピー／移動 | その項目だけをコピー・移動 |
| <img src="docs/images/icons/delete.svg" width="20" alt=""> | 削除 | その項目を削除 |
| <img src="docs/images/icons/edit.svg" width="20" alt=""> | リネーム | 名前を変える |
| <img src="docs/images/icons/image_search.svg" width="20" alt=""> | 似たものを検索 | 中身が似たファイルを探す（RAG登録時） |
| <img src="docs/images/icons/folder_open.svg" width="20" alt=""> | 所在フォルダーを開く | 検索結果やタグで絞り込んだ一覧から、そのファイルのある場所へ移る |
| タグ | タグを編集 | ファイルにタグを付ける・外す |
| ︙ | Eventトリマーの見本にする | そのファイルを見本にしてEventトリマーを開く |
| <img src="docs/images/icons/create_new_folder.svg" width="20" alt=""> | フォルダーを追加 | そのフォルダーの中に新しいフォルダーを作る |
| <img src="docs/images/icons/open_in_new.svg" width="20" alt=""> | エクスプローラーで開く | PCのWindowsエクスプローラーで開く |
| <img src="docs/images/icons/info.svg" width="20" alt=""> | 詳細 | 場所・種類・サイズ・更新日時など（フォルダーは中身の件数・合計サイズ） |
| <img src="docs/images/icons/build.svg" width="20" alt=""> | 修復 | 再生できない動画や、対象となる再生のカクつきを修復する |

**動画プレビュー**

| アイコン | 名前 | 働き |
|:---:|---|---|
| <img src="docs/images/icons/close.svg" width="20" alt=""> | 閉じる | 一覧へ戻る |
| プレビュー右側のボタン | 削除・リネーム・タグを編集・コピー・移動・詳細 | 見ているファイルをその場で操作する |
| <img src="docs/images/icons/skip_previous.svg" width="20" alt=""> <img src="docs/images/icons/skip_next.svg" width="20" alt=""> | 前へ／次へ | 同じフォルダーの前後のファイルへ |
| <img src="docs/images/icons/replay_10.svg" width="20" alt=""> <img src="docs/images/icons/forward_10.svg" width="20" alt=""> <img src="docs/images/icons/replay_30.svg" width="20" alt=""> <img src="docs/images/icons/forward_30.svg" width="20" alt=""> | 戻す／進める | 10秒・30秒ずつ戻す・進める |
| <img src="docs/images/icons/play_arrow_fill.svg" width="20" alt=""> | 再生／一時停止 | 再生と一時停止を切り替える |
| <img src="docs/images/icons/repeat.svg" width="20" alt=""> | 連続再生 | 終わったら次へ進むのをON/OFF |
| <img src="docs/images/icons/repeat_one.svg" width="20" alt=""> <img src="docs/images/icons/playlist_play.svg" width="20" alt=""> <img src="docs/images/icons/shuffle.svg" width="20" alt=""> | 連続再生の切り替え | このコンテンツ／全体／ランダムを切り替える |
| 1x | 再生速度 | 速度をメニューから選ぶ |
| <img src="docs/images/icons/picture_in_picture_alt.svg" width="20" alt=""> | ピクチャーインピクチャー | 小窓で再生する |
| <img src="docs/images/icons/volume_up.svg" width="20" alt=""> | ミュート・音量 | 音を消す・横のスライダーで音量を変える（PC） |
| <img src="docs/images/icons/fullscreen_exit.svg" width="20" alt=""> <img src="docs/images/icons/fullscreen.svg" width="20" alt=""> | ウィンドウ表示／フルスクリーン | プレビューを開いたまま表示を切り替える（PC） |

**コミックビュワー**

| アイコン | 名前 | 働き |
|:---:|---|---|
| <img src="docs/images/icons/menu_book.svg" width="20" alt=""> | 見開き／シングル | 2ページ並べるか1ページずつかを切り替える |
| <img src="docs/images/icons/fit_page_height.svg" width="20" alt=""> | 横／縦フィット | ページを画面の幅・高さに合わせる |
| <img src="docs/images/icons/view_week.svg" width="20" alt=""> | ページ選択 | ページの一覧から飛ぶ |
| <img src="docs/images/icons/grid_on.svg" width="20" alt=""> | タップエリア設定 | 画面のどこを押すとページをめくるかを決める |
| <img src="docs/images/icons/fullscreen.svg" width="20" alt=""> | フルスクリーン／普通 | 表示を切り替える |
| <img src="docs/images/icons/skip_previous.svg" width="20" alt=""> <img src="docs/images/icons/skip_next.svg" width="20" alt=""> | 前／次のコンテンツ | 前後の書庫・画像フォルダーへ |
| <img src="docs/images/icons/close.svg" width="20" alt=""> ほか右の縦列 | 閉じる・削除・リネーム・タグを編集・コピー・移動・詳細 | 動画プレビューと同じ |

RAG検索とは別に動く、共有フォルダーの閲覧・操作画面。`.env` の `EXPLORER_ROOTS`（未設定なら `SEARCH_ROOTS`）に書いたフォルダーがその順にルート直下に並ぶ。一覧・操作・ファイル名検索はPython標準ライブラリだけで動き、モデルとQdrantは内容検索・RAG登録を初めて使ったときに起動する。

一覧はファイル台帳（`/home/argonaut/runtime/file_ledger.sqlite3`、`scripts/update-ledger.py` で作成）から作る。台帳にないファイル（台帳更新後に増えたもの）や空のフォルダーは表示されない。削除・コピー・リネームは実ファイルと台帳（files・videos・scenes）の両方に反映する。途中で失敗した場合も、実際に消えた分・複製できた分を台帳に反映して、実ファイルとずれないようにする。台帳の場所は `src/file_manager/server.py --ledger` で変えられる。

```powershell
& .\scripts\start-file-manager.ps1
```

既定のURLは `http://localhost:8766/`。ポートは `-Port` で変えられる。

- シングルクリックでフォルダーへ移動し、ファイルは新しいタブで開く（画像・動画・PDFは表示し、それ以外はダウンロード）
- チェックした項目は、上部メニューから削除またはコピーし、貼り付け先のフォルダーでペーストする
- 各行の︙からは、その1件のコピー・削除・リネームができる
- 削除はゴミ箱を通さない完全削除。同じ名前があるときは「名前 (2)」で貼り付ける
- 共有フォルダー自体は削除もリネームもできず、ルート階層には貼り付けられない
- リスト表示では「種類」列（MP4・TXT・ZIP・PDF・JPGなど拡張子の大文字、フォルダー・共有フォルダー、拡張子なしはファイル）を出し、見出しで並べ替えられる。PCとスマホ横持ちだけで、スマホ縦持ち・グリッドでは出さない
- リストのサムネイル列の見出しを押すと、x1からx3まで0.25倍ずつ切り替わり、その後は各行の2×2、3×3、x1の順に切り替わる。2×2・3×3はx3の大きさで、動画・書庫はコマ・ページを分割表示する。設定はブラウザーに保存する
- パンくずをダブルクリック（スマホはダブルタップ）するとパスの入力欄になり、Enterでそのパスへ移動する（ファイルなら所在フォルダーへ移動して強調）。共有フォルダー名から（`media/sub/a.mp4`）、Linuxの実パス（`/mnt/share2/media/sub/a.mp4`）、UNC（`\ホスト\共有名\残り` は `/mnt/共有名/残り` として扱う）を受け付け、前後の引用符・空白は取り除く。Esc・入力欄の外のクリックで戻る
- スマホでページ端のバウンスが終わったら、ページの位置を正規の範囲へ戻して上部メニューのタップ判定を直す
- スマホは一覧の一番上から下へ画面の高さの1/4以上引っ張ると、リロードアイコンの縁を白い線が0.6秒かけて一周し、一周し終えてから離すとページ全体を再読み込みする（途中で離す・1/4より上へ戻すと更新しない）。引いてできたすき間にリロードアイコンを出す（ビュワー・ダイアログを開いている間、行をつかんでいる間、サイドバーの中を引いたときは無効）
- ダイアログや画面中央のスピナーを表示している間は、背景の一覧のスクロールやスワイプを止める。ダイアログ内はスクロールできる
- スマホの動画プレビューは、拡大していないときはスワイプで画面が動かない（ピンチ拡大と拡大中の移動はできる）
- PCの動画プレビューも標準の操作バーを使わず、下端に自前のシークバー（経過・残り時間）・ミュート・音量スライダー・ウィンドウ表示⇔フルスクリーンの切り替えを出す（他のボタンと一緒にマウス停止で消える）。開くとページ全体のフルスクリーンになり、切り替えボタンでプレビューを閉じずにウィンドウ表示へ、もう一度押すとフルスクリーンへ戻る（Esc・✖はどちらでもプレビューを閉じる）。動画のクリックで再生／一時停止、ピクチャーインピクチャーは左上のボタン（PiP中にフルスクリーンが解けてもプレビューは閉じず、PiPから戻すとPiP前のフルスクリーン／ウィンドウ表示に戻す。ブラウザーがフルスクリーンにさせないときはウィンドウ表示）、再生速度は左上の速度ボタン
- 動画プレビューの中央に、⟲10・⟲30・再生・⟳10・⟳30 を出す（スマホは上段 ⟲10・再生・⟳10、下段 ⟲30・⟳30。PCは ⟲10/⟲30 と ⟳10/⟳30 を縦に並べ、再生と⏮⏭は上下中央）。PCは←→・A/Dとマウスの戻る・進むボタンで30秒戻す・進め、Shift+←→・Shift+A/Dで前後の動画へ移る（画像は←→・A/Dでも前後）。PCの動画はスペースで再生／一時停止、↑↓とホイールで音量を5%ずつ上げ下げ（上げるとミュート解除、音量を画面上部に表示）。プレビュー表示中はTabでフォーカスを動かさない。PCの画像プレビューとコミックビュワーはCtrl＋ホイールでマウス位置を中心に等倍〜4倍で拡大縮小（画像プレビューは拡大中に左ドラッグで移動、前後の画像・閉じると等倍）
- 削除ボタンを長押し（約0.5秒。PCは右クリック）すると、確認のうえ今いるフォルダーを中身ごと削除して親フォルダーへ移る。対象は通常のフォルダー表示で開いている共有フォルダー配下のフォルダー
- PCは一覧の行を中クリック（ホイールボタン）すると新しいタブで開く（フォルダーはそのフォルダー、画像・動画・書庫は所在フォルダーでファイルマネージャーのビュワー、他はファイル本体）。今のタブではその行を強調するだけ
- ブックマークボタンで、今のフォルダー・選択・強調を記録して後から再現できる。強調項目（無ければ最初の選択項目）まで一覧をスクロールする（先頭の「新規追加」、以降は新しい順で10件分の高さ。保存はブラウザーのlocalStorageで、端末・ブラウザーごと）。右クリック（スマホは長押し）で名前の変更・削除
- 削除・旗・移動のアイコンは、スマホは長押し、PCは右クリックで別の操作になる（アイコンが薄いときも使える）
- フォルダーの︙メニュー、通常のフォルダー表示の空き部分の右クリック、サイドバーの右クリックで「フォルダーを追加」を選べる。︙メニューと通常のフォルダー表示の空き部分では「フォルダーを開く」でPCのWindowsエクスプローラーで開く（スマホから押してもPC側で開く）
- サイドバーの右クリック「フォルダーを削除」、一覧の空き部分の右クリック「このフォルダーを削除」で、確認してフォルダーを中身ごと削除する（共有フォルダー自体は不可）。今開いているフォルダー（またはその中）を消したら親へ移る
- コピー・移動のアイコン（上部・各行の︙・動画プレビュー・コミックビュワー）の長押し・右クリックは、選んだフォルダーを宛先にしてそこへコピー・移動する。メニューの先頭の「📁 フォルダーから選ぶ…」でサイドバーと同じツリーをモーダルで出して選べ（外側・Esc・✖で何もせず閉じる）、その下に宛先の履歴が並ぶ。選んだフォルダーは宛先の履歴に残る（履歴はブラウザーのlocalStorageで端末ごと）
- 旗ボタンを長押し（PCは右クリック）すると、これまで宛先にしたフォルダー（新しい順・最大10件・重複なし）から選んで宛先にできる。無くなったフォルダーは選んだときに履歴から外す
- サイドバーのフォルダーを右クリック（スマホは約0.5秒の長押し）すると「宛先にする／宛先を解除」「フォルダーを追加」「名前を変更」「フォルダーを削除」を選べる
- サイドバーのツリーはページを開くたびに全部閉じた状態から始め、今いるフォルダーまでの親とそのフォルダー自身だけを開く（別のフォルダーへ移っても開いているものは閉じない）
- URLに場所（#以降）もビュワーの指定も無く開いたとき（ホーム画面のアイコンなど）は、最後に表示していた一覧とスクロール位置を戻す。ビュワーは戻さない。表示していた場所はブラウザーのlocalStorageに端末ごとに保存する
- 動画・画像プレビューと漫画ビューアーの情報ボタン（ⓘ）で、ファイルの詳細（場所・実パス・種類・サイズ・更新日時、動画は入れ物・長さ・映像と音声のコーデックなど、画像は形式・縦横サイズ、書庫はページ数）を出す。押したときにffprobeなどで調べる。一覧の︙・右クリックのⓘはフォルダー・共有フォルダーにも出し、場所・実パス・種類・更新日時と、台帳から数えた配下のファイル数・フォルダー数・合計サイズ（サムネイル置き場は除く）を出す
- 動画プレビュー左上の速度ボタン（1xなど）で再生速度を 0.5x・1x・1.5x・2x から選べる（端末に保存し、次の動画・次回も同じ速度）
- 動画プレビューの左上で連続再生をON/OFFし、ONのときは「この動画を連続再生→全体を連続再生→全体をランダム再生」を切り替えられる（設定は端末に保存）。全体は今の一覧の動画（⏮⏭と同じ並び）で、最後まで行くと最初へ戻る。ランダムは一巡するまで同じ動画を出さず、一巡ごとに混ぜ直す
- スマホの縦持ちではリストの列を絞り、名前の下に更新日時とサイズを出す
- 上部の⋮の「設定」でテーマを「システム（OSの設定に従う）・ライト・ダーク」から選べる。選ぶとすぐ切り替わり、ブラウザーのlocalStorageに端末・ブラウザーごとに保存する（既定はシステム）。スマホでは縦持ちでも⋮を表示し、画面に収まらない項目はメニュー内をスクロールして選べる
- 「設定」の「サムネイルにファイル名を表示」をONにすると、2x2・3x3グリッドのサムネイルのあるファイルにもフォルダーと同じ半透明の帯で名前（最大2行）を重ねる（右下の種類アイコンは帯の中のアイコンに置き換わる）。既定はOFFで、テーマと同じくブラウザーごとに保存する
- グリッド表示の︙はサムネイルの右下にあり、ファイル名はその左で最大2行に折り返す。上部とファイルごとの︙メニューは、Escやメニュー外のクリック・タップで閉じる。外側を押したときはメニューだけが閉じる
- スピナーはPCでマウスを重ねると、スマホでタップすると進捗を表示する。スマホの表示は数秒で消える。件数が分かる処理では完了件数・総件数・割合を出す

#### タグ

- 一覧の︙またはプレビューの「タグを編集」で、ファイルに複数のタグを付け外しできる。複数ファイルをチェックし、そのうちの1件から開けば、チェックしたファイルに一括で反映する。既存の★・1〜10・🗝️はそのままタグとして使える
- タグ一覧には色と柄が表示され、名前で検索できる。ABC順・ABC逆順・利用履歴順に並べ替えられる。「新規タグ」や各タグの「編集」では、名前から決まる自動色、指定色、単色・虹・ゼブラの背景を選べる
- グリッドではサムネイルの左上にタグを最大3行で並べる。長いタグ名は先頭7文字と「…」を表示し、収まらないタグは「+N」で件数を示す。リストでは「タグ」列に表示する
- 上部の「タグで絞り込む」で、チェックしたすべてのタグが付いたファイルを表示する。対象は最初に開いていたフォルダーとその配下で、フォルダー選択から「ルート（全共有フォルダー）」も選べる。チェックや対象フォルダーを変えると一覧に即時反映し、全チェックを外すと元の一覧へ戻る
- タグはサーバーに保存する。削除すると対象のタグを外し、移動・リネームではタグを引き継ぐ。コピー先のファイルには元のタグを付けない

#### ファイルマネージャーの検索（ファイル名＋内容）

上部の虫眼鏡ボタンで検索のモーダルを開いて入力すると、ファイル名検索と内容検索（ファイルマネージャー専用RAG）を同時に行い、結果をいつもの一覧に表示する。旧RAG（`ui_server.py`・`index.py`）とは別のQdrantコレクション `explorer_multimodal` と登録状態DB `/home/argonaut/runtime/explorer_rag.sqlite3` を使い、埋め込みモデルとQdrantの起動処理はRAG検索と共用する。

- 範囲はフォルダーツリー、「このフォルダー」、「ルート（全共有フォルダー）」、最近使った検索先から選ぶ。検索語も見本も空のまま検索すると、対象フォルダーとその配下の全ファイルを一つの一覧に表示する
- 検索結果の表示中はパンくずが「検索: 言葉（範囲）✖」（類似検索は「似たもの: 見本（範囲）✖」）になる。言葉を押すと検索のモーダル、ダブルクリック（ダブルタップ）でパス入力欄、✖で検索をやめて検索前のフォルダーへ戻る
- 「見本を選ぶ」から複数のファイルを選ぶか、検索モーダルにドロップできる。「類似検索の設定」で「🗝️見本を使用」をチェックすると、🗝️タグ付きファイルのサムネイルから見本を複数選べる。類似度のしきい値は見本ファイルを追加するか、このチェックを入れると有効になる。検索語も指定すると名前または内容が一致した類似ファイルに絞る
- 類似グループ・ファイル名検索・内容検索・類似検索の結果はサーバーに保存する。上部の︙から「現在のURLをコピー」を選ぶと、`id` 付きのURLを別の端末へ渡せる。検索結果では表示中のタブと並べ替えも共有する。共有URLやリロードでは保存済みの結果をローカル台帳から復元する
- 結果の上部のタブで「すべて／ファイル名／内容」を切り替える。「すべて」はファイル名一致を今の並べ替えで先頭に、内容一致をスコア順で後に並べる。列見出しで並べ替えると区別なくその列で並ぶ
- ファイル名検索はファイルとフォルダーが対象で、空白区切りのAND部分一致。大文字小文字・全角半角・ひらがなカタカナを区別しない。所在フォルダー（範囲からの相対パス）を名前の下に出し、一致部分を強調する。1000件を超えると打ち切る
- 内容検索はファイル単位にまとめ、一致度と一致した位置を名前の下に出す。動画は一致した時刻から再生し、書庫（ZIP・RAR・7z）とPDFは一致したページから開く。書庫内のTXT・PDF・動画で一致した場合は書庫を開く
- 各行の︙（PCは右クリックでも開く）に「似たものを検索」があり、検索結果やタグで絞り込んだ一覧では「所在フォルダーを開く」も使える。検索結果から削除・コピー・移動・リネーム・タグ編集ができる
- ⋮メニューの「同期」はRAG対象の既存ファイルの大きさ・更新日時も確認し、同期で追加・更新・削除されたファイルだけを自動でRAGに反映する。「RAG登録」は台帳全体と登録状態を照合するため、既存台帳の未登録ファイルもまとめて登録できる
- RAG登録はファイルマネージャーとは別のプロセス（`src/file_manager/rag_worker.py`）で動くので、ファイルマネージャーを再起動・停止しても最後まで続く。二重起動はロックファイル、進み具合と結果は状態JSON（どちらも `/home/argonaut/runtime/` の `explorer_rag_index.lock` / `explorer_rag_index.json`）で受け渡し、ログは `/home/argonaut/runtime/logs/explorer-rag-index.log` に出る。登録は1ファイルごとに確定するので、途中で止まっても次のRAG登録で続きから進む
- 登録対象はTXT・画像（JPG・PNG・GIF・WebP・BMP）・動画・PDF・書庫。書庫は漫画ビュワーと同じページ順で画像を登録し、ZIP・RARの中のTXT・PDF・動画も登録する
- Qdrantのポイントは内容ID（大きさと先頭・中央・末尾から計算）だけを持ち、パスは登録状態DBで引く。削除・移動・リネーム・コピーは登録状態DBの書き換えだけで済み、再ベクトル化しない。同じ内容のファイルはベクトルを共有し、どこからも参照されなくなった内容は次のRAG登録で消す
- 同期からの登録に失敗したファイルは次の同期で再試行する。手動登録に失敗したファイルは次の「RAG登録」で再試行する。モデル・Qdrantを使えないときはファイル名検索だけ表示し、内容タブにエラーを出す
- 登録状態DBの場所は `src/file_manager/server.py --rag-state` で変えられる
- 内容検索のモデルは `rag.config` を読むため、`.env` の `SEARCH_ROOTS` の共有がマウントされている必要がある（旧RAGを消すときにこの確認を外す）

LAN内のスマホなどから開く場合は、管理者のPowerShellで次を一度実行する。LANのIPの `8766` をWSLのlocalhostへ転送し、同じサブネットからの受信だけを許可する。認証はないため、信頼できるLANでのみ使う。

```powershell
& .\scripts\enable-lan-file-manager.ps1            # LANのIPは自動で選ぶ（-ListenAddressで指定も可）
& .\scripts\enable-lan-file-manager.ps1 -Remove    # 解除
```

#### Eventトリマー

1. 上部の︙から「Eventトリマー」を開く。共有フォルダー内のパスを入力するか、「ファイルを選択」や入力欄へのドロップで見本ファイルを指定する。PCから追加した見本はサーバーに保存する
2. 対象フォルダーを選ぶ。初期値は現在のフォルダーで、選んだフォルダーとその配下の登録済み動画が対象。検索しきい値（既定値は0.99）と削除開始・終了時刻を指定して「設定を追加」を押す。時刻は各動画の先頭を0秒として指定する
3. 保存した設定の「実行」を押すと、その設定で一致した動画をすぐに編集する。見本のエンベディングが必要なら自動で行う。設定一覧では各設定の編集・削除もできる

再エンコードせずに映像・音声をストリームコピーし、指定範囲内のキーフレームを使ってカットする。先頭から削除する場合は、指定範囲内に切れる位置がなければ終了時刻の次のキーフレームまで削除する。切れる位置がない動画はスキップし、検証に通った動画は元ファイルを上書きしてエンベディングとインデックスを更新する。

画面下部で検索・動画編集・エンベディング・インデックス更新の進捗とエラーを確認できる。「停止」を押すと上書き前の編集を中断し、一時動画を削除する。上書き済みの動画はインデックス更新まで行う。登録に失敗した場合は「登録を再試行」で再登録できる。

#### 動画修復

ファイルの︙で個別に、上部の︙で一括に「修復」を実行できる。再生できない動画の形式や、フレーム間隔が繰り返し乱れるMP4を修復できる。個別修復では、3コマ周期で動きが偏る区間の補間にも対応する。時刻の補正と補間では映像を再エンコードし、音声をコピーする。出力を検証してから元ファイルを置き換える。

## 実装ファイル

- `src/rag/`: Embedding、ファイル分割、動画処理、Qdrant操作
- `requirements.txt`: 直接依存関係の許容範囲
- `requirements.lock`: この再現対象環境で解決済みのPython全依存バージョン
- `model-cache.json`: モデル・tokenizer・カスタムコードの固定リビジョン
- `src/rag/archive.py`: ZIPの検査と一時展開
- `src/rag/pdf.py`: PDFのページ画像化と一時画像の解放
- `tests/test_video.py`: 動画末尾の時刻補正、重複排除、本来の抽出エラーを確認する隔離テスト
- `src/file_manager/`: 共有フォルダーの一覧・ファイル操作・台帳
- `src/viewer/`: ファイルマネージャーから開く画像・動画・書庫のプレビューと再生
- `tests/test_file_manager.py`: ファイルマネージャーの一覧・削除・コピー・リネームと共有フォルダー外への操作拒否を確認するテスト
- `src/file_manager/content_search/`: ファイルマネージャー専用RAG（`state.py` 登録状態DB、`names.py` ファイル名検索、`indexer.py` 台帳ベースの差分登録、`search.py` 内容・類似検索、`store.py` Qdrantコレクション、`embedder.py` モデルの共有、`job.py` 登録プロセスの起動と状態の受け渡し）
- `src/file_manager/rag_worker.py`: ファイルマネージャーから起動されるRAG登録プロセス（内部用）
- `tests/test_file_manager_content_search.py`: ファイル名の正規化・範囲、操作の追従、差分登録・掃除、内容検索のまとめを確認するテスト（モデル・Qdrantは代替）

全テストは専用WSLでリポジトリルートから `/home/argonaut/runtime/.venv/bin/python -B -m unittest discover -s tests -v` を実行する。テスト用ファイルは `output/` の一時ディレクトリに置く。画像の検証にはPillowを使い、検索テストにはモデルとQdrantの代替を使う。

実モデル・CUDA・Qdrantを使う動作確認では、Windows側の `python` ではなく、専用WSL内の `/home/argonaut/runtime/.venv/bin/python` を使う。Windows側にPyTorchやQdrantの依存関係がないことは、WSLでの実環境テストを省く理由にはならない。既存のPhase 1スモークテストはTXT・画像・動画を確認する。ZIPの実環境確認では、ZIP登録後にテキスト・画像・動画の各検索と画面プレビューを個別に確認する。

既存のスモークテストは次のコマンドで専用WSL内から実行する。

```powershell
wsl.exe --distribution Argonaut --cd $WslProjectRoot --user argonaut --exec /home/argonaut/runtime/.venv/bin/python scripts/smoke-test.py
```

セットアップスクリプトは次の順で動く。

| スクリプト | 実行場所・役割 |
| --- | --- |
| `scripts/recreate.ps1` | Windows PowerShellから実行する入口。WSLの存在を確認し、Ubuntu未登録ならイメージのSHA256を検証して `.wsl\` に登録する。登録済みならBasePathが指定場所か検査し、違えば停止する。続けてWSL構築スクリプトを呼び、既定ユーザーを `argonaut` にする。 |
| `scripts/setup-wsl.sh` | 専用WSL内でrootとして実行。Windows共有をマウントして起動時設定し、Python 3.12 venv、FFmpeg、`argonaut` ユーザー、ランタイム用ディレクトリを準備する。pip、CUDA 12.8版PyTorch、`requirements.lock` の依存、モデルキャッシュ、Qdrant Server、既存DBのfloat16移行まで実行する。 |
| `scripts/prepare-model-cache.py` | `model-cache.json` の4つの固定コミットを読み、推論に必要なチェックポイント、tokenizer、カスタムコードをHFキャッシュに取得する。不要なONNX配布物は取得しない。 |
| `scripts/smoke-test.py` | `-RunSmokeTest` のとき実行。一時TXT・画像・動画で登録と各種検索、動画時刻を確認し、自分が作成したファイルとQdrant/SQLite記録を削除する。 |
| `scripts/prepare-qdrant-server.py` | Serverを配置・起動して旧Local DBをfloat16へ移行する。`--start-only` は配置済みServerの起動だけを行う。 |

依存関係を意図して更新するときは、変更した `requirements.txt` と、対象環境で生成し直した `requirements.lock` を一緒に保存する。通常の再構築ではlockファイルを直接使用する。

## 実運用に向けた課題

- Jina CLIP v2のライセンスはCC BY-NC 4.0で、商用利用できない。商用運用では利用条件に合うモデルを選ぶ。検索精度も検証し直す。
- UIサーバーには認証・認可がなく、既定では `127.0.0.1` のみで待ち受ける。ネットワークから利用する場合は、アクセス制御を設け、検索結果とプレビュー対象のファイルを利用者ごとに保護する。
- Qdrant、SQLite、モデルキャッシュなどの実行データは各PCのWSL仮想ディスク内に保存し、Gitでは管理しない。データの保持期間と削除方法、バックアップと復元の手順を決める。
- ログは出力する。稼働監視、エラー通知、ログの保存期間は未設定である。障害を検知して復旧する手順を決める。

## ライセンス

リポジトリの `LICENSE` は、このプロジェクトで作成したソースコードと文書を対象とするMITライセンスである。第三者素材には個別のライセンスや権利条件が適用され、MITライセンスの対象には含めない。Jina CLIP v2、Python依存ライブラリ、テストデータ、画面キャプチャなどが該当する。Jina CLIP v2はCC BY-NC 4.0で、商用利用できない。

ファイルマネージャーの画面アイコンは、Googleの [Material Symbols](https://github.com/google/material-design-icons)（Rounded・太さ400、`@material-symbols/svg-400` 0.49.0、Apache License 2.0）のSVGパスを `src/file_manager/ui/icons.js` に埋め込んで使っている。

## 参照元

- [Ubuntu 24.04 WSLイメージ](https://releases.ubuntu.com/noble/)
- [Microsoft WSL基本コマンド](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)
- [NVIDIA CUDA on WSLガイド](https://docs.nvidia.com/cuda/wsl-user-guide/)
- [CUDA 12.8のドライバー要件](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/)
- [PyTorch公式インストール案内](https://docs.pytorch.org/get-started/locally/)
- [Sentence Transformers 3.4.1の依存定義](https://github.com/UKPLab/sentence-transformers/blob/v3.4.1/pyproject.toml)
- [Jina CLIP v2モデルカードとライセンス](https://huggingface.co/jinaai/jina-clip-v2)
- [pypdfium2公式API・ページ描画とスレッド制約](https://pypdfium2.readthedocs.io/en/stable/python_api.html)

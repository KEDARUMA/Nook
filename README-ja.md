<p align="right"><a href="README.md">English</a> / <strong>日本語</strong></p>

# <img src="src/file_manager/ui/nook-app-icon-512.png" width="40" height="40" alt=""> Nook

[![ライセンス MIT](https://img.shields.io/github/license/KEDARUMA/Nook)](LICENSE)
[![最新バージョンタグ](https://img.shields.io/github/v/tag/KEDARUMA/Nook?sort=semver)](https://github.com/KEDARUMA/Nook/tags)
[![Windows / WSL 2](https://img.shields.io/badge/Windows-WSL%202-0078D4)](#動作環境)

![内蔵・外付けドライブ、NAS、Amazon S3の写真・動画・コミックをPCとスマートフォンで閲覧・整理できるNook](docs/images/nook-storage-hero-ja.png)

Nook（ヌック）は、大量の画像・動画・電子書籍・コミックなどをブラウザーでプレビューしながら整理できるファイルマネージャーです。内蔵・外付けドライブ、NAS（SMB）、Amazon S3に対応し、数万件のファイルから重複や似た内容を探せます。

[Nookの動作デモを見る（YouTube）](https://youtu.be/47q1hHTLwo0)

**サーバーの動作にはWindows、WSL 2、CUDAとBF16に対応するNVIDIA製グラフィックボードが必要です。** 閲覧や整理は、同じLANにあるPCやスマートフォンのブラウザーで行えます。

## 主な機能

1. **ファイルの閲覧：**\
   数万件規模の写真・動画・電子書籍・コミックを一覧やサムネイルで閲覧できます。動画の代表的な場面や書籍のページを3×3に並べたサムネイルで、ファイルを開かずに中身を見渡せます。
2. **プレビュー：**\
   画像・動画はその場で表示でき、連続再生やランダム再生に対応します。電子書籍・コミックはEPUB、PDF、CBZ、CBR、DRMなしのAZW3・MOBIに対応し、内蔵ビューアーで1ページ表示と見開きを切り替えられます。
3. **ファイル操作：**\
   一覧やプレビューから、コピー・移動・名前変更・削除・タグ付けができます。
4. **ファイル名・内容検索：**\
   ファイル名で検索できます。探したい内容を言葉で入力すると、画像・動画・音楽などの音声ファイルや、対応する文書・電子書籍を横断して探せます。
5. **類似検索：**\
   画像・動画・音楽など、対応するファイルを見本にして似た内容を探せます。似ている画像や動画をグループに並べ、プレビューで見比べられます。
6. **重複削除：**\
   内容が同一のファイルを検出します。候補を確認したあと、重複分を一括で自動削除できます。
7. **タグ管理：**\
   複数ファイルにタグを一括で付け、複数のタグを組み合わせて絞り込めます。文字色や背景柄はタグごとに設定できます。
8. **検索結果の共有：**\
   検索結果や類似グループをURLで共有し、同じサーバーにアクセスできる別の端末でも開けます。
9. **動画の編集・修復：**\
   Eventトリマーで、見本に一致した動画の指定区間を一括で削除できます。長い動画の分割や、再生できない動画の修復にも対応します。
10. **PC・スマホ対応：**\
    ブラウザーから閲覧・整理できます。スマホでは上部の「︙」から、ホーム画面に追加する手順を確認できます。
11. **多言語対応：**\
    日本語を既定とし、設定画面からアプリの表示を全12言語の中から切り替えられます。

## 動作環境

| 項目 | 要件 |
| --- | --- |
| サーバーPC | WindowsとWSL 2。専用のUbuntu 24.04.5ディストリビューション `nook` を使います |
| GPU | BF16をサポートするCUDA対応のNVIDIA製グラフィックボードと、CUDA 12.8に対応するWindows用NVIDIAドライバー。WSLではWindows側のドライバーを使います |
| 保存先 | リポジトリは `D:\Workshop\nook` のようなドライブ文字付きのローカルパスに置きます。WSL仮想ディスク、モデル、検索データを保存する空き容量が必要です |
| 対応ストレージ | 内蔵・外付けドライブ上のフォルダー、NAS（SMB共有）、Amazon S3。コピー・移動・削除には、接続先で操作に応じた権限が必要です |
| 初回セットアップ | Ubuntuイメージ、Pythonの依存関係、モデルを取得するためのインターネット接続が必要です |

動作確認環境は Windows 11（OSビルド 10.0.26200.9168）、WSL 2.4.10、GeForce RTX 3070 8 GB、NVIDIAドライバー 595.95 です。

## セットアップと起動

### 1. Nookを取得する

GitをインストールしたWindows PCで、保存先のフォルダーをPowerShellで開いて実行します。

```powershell
git clone https://github.com/KEDARUMA/Nook.git
cd Nook
```

### 2. ストレージ接続を設定する

[設定例](nook.config.example.json) をリポジトリ直下の `nook.config.json` にコピーします。使う接続方式の項目を残し、接続先に合わせて値を書き換えます。

```powershell
Copy-Item nook.config.example.json nook.config.json
```

サムネイルは既定でNookサーバーのローカル領域（標準構成では `/home/nook/runtime/file_ledger.thumbnails`）に保存します。従来の保存方法に戻すには、`nook.config.json` の `LOCAL_THUMBNAIL_CACHE` を `false` にしてNookを再起動します。

`STORAGE_CONNECTIONS` に接続先を表示順に並べます。各接続の `roots` に `path` と `label`（表示名）を指定します。SMBは `source`（UNCパス）と `mount`（WSLのマウント先）を設定し、`path` にはマウント先配下のWSL絶対パスを使います。ローカルの `path` にはWindowsまたはWSLの絶対パスを使います。S3はバケットと認証プロファイルを設定し、`path` ごとにバケット内のプレフィックス（例 `data/photos/`）をマウントします。空文字はバケット全体を指定します。同じバケットで範囲が重なるプレフィックスは登録できません。`nook.config.json` はGit管理の対象外です。従来の設定形式も読み込めます。

### ストレージを追加する

Nookを起動しているPCで `http://localhost:8766/` を開き、右上の「設定」→「ストレージを追加」を選びます。管理用コードは、通常版ならWSLの `/home/nook/runtime/file_ledger.storage/admin-code` にあります。

| 接続方式 | 入力する内容 |
| --- | --- |
| ローカル | Windowsの `D:\Videos` や、WSLで参照できるフォルダーの絶対パス |
| SMB | WSLでマウント済みの共有フォルダーのパス。利用できる場合は同じ共有のUNCパス |
| Amazon S3 | バケット名、必要に応じてプレフィックス・リージョン・AWSプロファイル名 |

S3の認証はNookを実行するWSLユーザーのAWSプロファイル、またはAWS SDKの既定認証を使います。アップロード、コピー、移動、削除に使う権限は、対象バケットとプレフィックスで設定してください。S3の空フォルダーは末尾が `/` のオブジェクトで保持します。

追加した接続を一覧と検索に反映するには「同期」を実行します。画面から登録したローカル・SMB・S3の接続も、同じ `STORAGE_CONNECTIONS` に追加されます。

### 3. 専用WSL環境を構築する

事前に `wsl.exe --version`、`wsl.exe --status`、`nvidia-smi` でWSL 2とGPUを確認します。`wsl.exe --help` で `--install --from-file`、`--manage`、`--cd` が使えることを確認してください。NVIDIAドライバーはWindows側に入れます。

```powershell
& .\scripts\recreate.ps1 -RunSmokeTest
```

専用の `nook` ディストリビューションを `.wsl\nook\` に登録し、Python環境、FFmpeg、ファイルマネージャー用のEmbeddingGemma 2とLanceDB、単体RAG CLI用のJinaとQdrantを準備します。設定にSMB共有があれば `/etc/fstab` に登録し、起動時にマウントします。`-RunSmokeTest` は単体CLIでTXT・画像・動画の登録と検索を確認します。既存の `nook` を利用する場合は、スクリプトが登録先を照合します。

### 4. ファイルマネージャーを開く

```powershell
& .\scripts\start-file-manager.ps1
```

ブラウザーで `http://localhost:8766/` を開き、上部の「︙」から「同期」を実行します。登録済みのストレージで追加・更新・削除されたファイルを台帳と検索インデックスに反映します。台帳にある対応ファイルの未登録分も検索インデックスに追加されます。失敗したファイルのパスと理由は同期結果に表示されます。

### 5. スマートフォンや別のPCから開く

管理者として起動したPowerShellで実行します。表示されたWindows PCのLANアドレスを、同じLANにある端末のブラウザーで開きます。

```powershell
& .\scripts\enable-lan-file-manager.ps1
```

このスクリプトはポート転送と、同じサブネットからの受信を許可するファイアウォール規則を設定します。ファイルマネージャーにはログイン認証がないため、信頼できるLAN内で利用してください。設定解除は `.\scripts\enable-lan-file-manager.ps1 -Remove`、ポートの変更は起動・LAN設定の両方で `-Port` を指定します。

## メニューと操作ボタン

### ファイル一覧の右上にある「⋮」

![ファイル一覧の右上にある「⋮」のメニュー項目](docs/images/nook-toolbar-menu.png)

| メニュー | できること |
| --- | --- |
| 現在のURLをコピー | 開いているフォルダー、検索結果、類似グループのURLをコピーします。同じNookサーバーにアクセスできる端末で開けます。 |
| 同期 | 登録済みのストレージでの変更を台帳と検索インデックスに反映し、未登録の対応ファイルも索引に追加します。 |
| 修復 | 選択した動画、または現在のフォルダー以下の対象動画をまとめて修復します。 |
| 10分以上の動画を分割 | 対象の長い動画を場面ごとに分割します。 |
| Eventトリマー | 見本に一致した動画から、動画の先頭を基準に指定した区間を一括削除します。編集後は元ファイルを上書きして検索インデックスを更新します。 |
| 同一ファイルの削除 | 内容が同じファイルを検出し、重複を削除します。 |
| 類似ファイルをグループ表示 | 似ている画像・動画をまとめ、グループごとに見比べられます。 |
| ホーム画面に追加 | スマートフォンのホーム画面にNookを追加する手順を表示します。 |
| 設定 | 表示言語など、Nookの設定を変更します。 |

Eventトリマーは見本ファイル、対象フォルダー、検索しきい値（既定値は0.99）、削除範囲を設定ごとに保存できます。必要な見本の登録は実行時に行い、動画はキーフレームに合わせて再エンコードせずにカットします。停止すると未確定の一時ファイルを削除し、上書き済みの動画はインデックス更新まで進めます。

### ファイルの右クリック／各項目の「⋮」

ファイルやフォルダーを右クリックするか、行やサムネイルの「⋮」を押します。項目の種類や開いている一覧によって、表示される操作が変わります。上部と各項目の「⋮」は、Escキーやメニュー外のクリック・タップで閉じられます。

![ファイルやフォルダーの右クリックと「⋮」で使える操作](docs/images/nook-file-menu.png)

| メニュー | できること |
| --- | --- |
| タグを編集 | ファイルのタグを付け外しします。複数ファイルをチェックし、選択中の1件から開くと一括で変更できます。 |
| 宛先へコピー／宛先へ移動 | 指定済みの宛先へコピー・移動します。ボタンを右クリック・長押しすると、宛先の履歴から選べます。 |
| 削除 | 選んだ項目を保存先から削除します。ゴミ箱は経由しません。 |
| リネーム | ファイルやフォルダーの名前を変更します。 |
| 似たものを検索 | 対応するファイルを見本にして類似検索します。 |
| 所在フォルダーを開く | 検索結果や類似グループから元のフォルダーへ移動します。 |
| フォルダーを追加 | 選んだフォルダーの中に新しいフォルダーを作ります。 |
| Windowsでファイルを表示／Windowsでフォルダーを開く | Nookが動作しているWindows PCのエクスプローラーで開きます。ファイルの場合は所在フォルダーでそのファイルが選択されます。 |
| 詳細 | サイズや更新日時などを確認します。 |
| 修復 | 対象の動画を修復します。選択中の複数ファイルに対しても実行できます。 |

### ファイルマネージャーのヘッダー

![サイドバー、戻る、コピー、移動、宛先、検索、タグ、ブックマーク、削除、表示タイプ、メニューの各アイコン](docs/images/nook-header-buttons.png)

| ボタン | できること |
| --- | --- |
| サイドバー | フォルダーツリーを開閉します。 |
| 戻る | 直前に表示していた場所へ戻ります。 |
| 宛先へコピー／宛先へ移動 | 選択した項目を指定済みの宛先にコピー・移動します。右クリック・長押しで宛先の履歴を開けます。 |
| 宛先にする | 現在のフォルダーをコピー・移動先に指定します。右クリック・長押しで履歴から選べます。 |
| 検索 | ファイル名や内容をキーワードで探します。画像・動画・音楽など、対応するファイルを見本に類似検索もできます。 |
| タグで絞り込む | 対象フォルダー以下から、選んだタグがすべて付いたファイルを即時表示します。全チェックを外すと元の一覧に戻ります。 |
| ブックマーク | 現在地やファイルの選択状態を保存し、後で開けます。 |
| 削除 | チェックした項目を削除します。右クリック・長押しは現在のフォルダーを削除する操作です。 |
| 表示タイプ | リストと3×3グリッドを切り替えます。 |
| メニュー | 右上の「⋮」を開きます。 |

検索語も見本も空にして検索すると、対象フォルダー以下の全ファイルを一つの一覧で表示します。内容検索で一致した動画は該当時刻から、PDFやコミック書庫は該当ページから開けます。処理中のスピナーは、PCではマウスを重ね、スマートフォンではタップして進捗を確認できます。

### プレビューのボタン

**動画**

![動画プレビューの左上、右側、中央、下部にある操作ボタン](docs/images/nook-video-buttons.png)

| ボタン | できること |
| --- | --- |
| ピクチャーインピクチャー | 対応ブラウザーで動画を小さな別ウィンドウに表示します。 |
| 連続再生／連続再生の切り替え | 連続再生をオン・オフし、このコンテンツの繰り返し、一覧の順番、ランダムから選びます。 |
| 再生速度 | 動画の再生速度を切り替えます。 |
| 前のコンテンツ／次のコンテンツ | 一覧の前後の項目を開きます。 |
| 再生／一時停止、10秒・30秒送り／戻し | 動画を再生・一時停止したり、指定の秒数だけ前後に移動したりします。 |
| 再生位置 | シークバーを操作して、見たい時刻に移動します。 |
| ミュート／音量 | 音のオン・オフと音量を調整します。 |
| 全画面／ウィンドウ表示 | ページ内の表示と全画面表示を切り替えます。 |
| 閉じる | プレビューを閉じて一覧へ戻ります。 |
| タグを編集、リネーム、コピー、移動、削除、詳細 | 開いているファイルをその場で整理し、情報を確認できます。 |

**画像・コミック**

![画像・コミックの表示、ページ選択、タップエリア、連続再生、ファイル操作のボタン](docs/images/nook-reader-buttons.png)

| ボタン | できること |
| --- | --- |
| 横／縦フィット | 画像やページを表示領域の幅・高さに合わせます。 |
| 見開き／1ページ | コミックを見開き、または1ページで表示します。 |
| ページ選択 | コミックのサムネイル一覧から指定のページへ移動します。 |
| タップエリア設定 | 画面の領域ごとにページ送りやメニュー表示などの操作を割り当てます。 |
| 全画面／通常表示、閉じる | 表示サイズを切り替えたり、プレビューを閉じたりします。 |
| 前のコンテンツ／次のコンテンツ | 一覧の前後のファイルを開きます。 |
| 連続再生／連続再生の切り替え | 自動送りのオン・オフと再生順を切り替えます。 |
| タグを編集、リネーム、コピー、移動、削除、詳細 | 表示中の画像やコミックをその場で整理し、情報を確認できます。 |

## 運用と開発

### デモ専用のストレージを設定する

`output/demo/nook.config.json` に、[設定例](nook.config.example.json) と同じ形式でデモ用のフォルダー、SMB共有、またはS3の接続先を登録します。

```powershell
& .\scripts\recreate.ps1 -Mode Demo
& .\scripts\start-file-manager.ps1 -Mode Demo
```

`http://localhost:18766/` で開き、初回は「同期」を実行します。デモ用の台帳と検索データは専用WSL `nook-demo` に保存されます。切り替え時は実行中の処理を終え、起動スクリプトを Ctrl+C で停止し、対象のWSLだけを `wsl.exe --terminate nook-demo` または `wsl.exe --terminate nook` で停止します。普段用は `-Mode Demo` を外して起動します。

### 保存場所と構成

| 内容 | 保存先・構成 |
| --- | --- |
| メディア原本 | `nook.config.json` で指定したローカルフォルダー、SMB共有、またはS3バケット |
| WSL環境 | `.wsl\nook\ext4.vhdx` |
| Ubuntuイメージ | `.bootstrap\ubuntu-24.04.5-wsl-amd64.wsl`。専用WSLを新規登録するときに使用 |
| ランタイムデータ | WSL内の `/home/nook/runtime/`。Python環境、モデル、キャッシュ、ログ、一時ファイル、各種状態を保存 |
| ファイル台帳 | `/home/nook/runtime/file_ledger.sqlite3`。一覧・操作に使用。手動の台帳更新は `scripts/update-ledger.py` |
| ファイルマネージャーの検索 | `/home/nook/runtime/explorer_rag_gemma2_256.sqlite3` と `/home/nook/runtime/explorer_rag_gemma2_256.lancedb/` |
| タグの定義と付与状態 | `/home/nook/runtime/ui_stars.json` |
| 共有URLの検索結果と類似グループ | `/home/nook/runtime/search-result-shares/` と `/home/nook/runtime/similar-group-shares/` |
| Eventトリマーの設定とアップロードした見本 | `/home/nook/runtime/event-trimmer.json` と `/home/nook/runtime/event-trimmer-references/` |
| 単体RAG CLIのデータ | `/home/nook/runtime/qdrant-server/storage/` |
| 実装 | [ファイルマネージャー](src/file_manager/)、[プレビュー](src/viewer/)、[マルチモーダル検索](src/file_manager/content_search/)、[単体RAG CLI](src/rag/)、[セットアップ・運用スクリプト](scripts/) |

ファイル台帳に載るファイルが一覧の対象です。Nookの外でファイルを追加・変更した場合は「同期」で反映します。ファイルマネージャーで移動・削除すると、保存先のファイルと台帳の両方が更新されます。

### マルチモーダル検索と技術スタック

ファイルマネージャーはEmbeddingGemma 2を使い、TXT、画像、動画、音声、PDF、EPUB、対応するコミック書庫などの内容を横断して検索できます。音楽は録音された音をもとに、「アコースティックギターの独奏」のような言葉で探したり、手元の曲に似た内容を探したりできます。対応する音声ファイルの拡張子は `.wav`、`.mp3`、`.flac`、`.m4a`、`.aac`、`.ogg`、`.opus`、`.wma` です。アップグレード後は「同期」で対象ファイルを索引に登録します。

| 項目 | 使用技術 |
| --- | --- |
| サーバー・画面 | WSL 2のUbuntu 24.04.5でPython 3.12のHTTPサーバーを実行。画面はHTML、CSS、JavaScript |
| メディア処理 | FFmpegで音声を16 kHzのモノラルに変換して30秒単位で処理。動画はPySceneDetectで場面の切り替わりを検出し、各場面の中央からFFmpegで1枚ずつ抽出 |
| 埋め込み | Sentence TransformersとTransformersでEmbeddingGemma 2を実行。PyTorch 2.11とCUDA 12.8でBF16を使用し、ベクトルを256次元に切り詰めて正規化 |
| 検索インデックス | LanceDB（`explorer_multimodal`）にBF16の値を保てるfloat32形式でベクトルを保存。ファイルごとの登録状態はSQLiteで管理 |
| 単体RAG CLI | JinaのモデルとQdrant（`rag_multimodal`） |

検索の依存関係は [requirements-file-manager-rag.txt](requirements-file-manager-rag.txt)、モデルのリビジョンは [model-cache.json](model-cache.json) に固定しています。セットアップ後のモデル実行では取得済みのキャッシュを使います。

索引登録は別プロセスで実行します。進捗はランタイムの `explorer_rag_index.json`、ログは `logs/explorer-rag-index.log` に記録されます。途中で止まった場合は、再度「同期」すると未処理分を登録できます。

### コマンドでの確認

次のコマンドは専用WSL内で、リポジトリのルートから実行します。

```sh
# 同梱のTXT・画像・動画を登録して、独立したRAG検索用のインデックスを作成
/home/nook/runtime/.venv/bin/python src/rag/index.py data/rag-test-data

# モデル・CUDA・Qdrantを使ったスモークテスト
/home/nook/runtime/.venv/bin/python scripts/smoke-test.py

# リポジトリのテストを実行
/home/nook/runtime/.venv/bin/python -B -m unittest discover -s tests -v
```

同梱データは、各PCのWSLにある単体RAG CLI用のQdrantコレクション `rag_multimodal` に差分登録されます。

`src/rag/index.py --rebuild` は、独立RAGのコレクション全体と登録履歴を消去し、指定したフォルダーから作り直します。同梱データのフォルダーだけを指定した場合は、同梱データだけが再登録されます。

Codex CLIにセットアップを依頼する場合は、PowerShellでリポジトリのルートから実行できます。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content .\README-ja.md -Raw -Encoding UTF8 | codex exec -C . "READMEの手順に従って前提条件を確認し、環境をセットアップしてください。スモークテストと同梱テストデータの登録も実行してください。前提条件が不足している場合は、不足項目を報告してください。"
```

## ライセンスと参照先

プロジェクトで作成したコードと文書は [MITライセンス](LICENSE) です。第三者のモデル・ライブラリ・素材にはそれぞれの条件が適用されます。ファイルマネージャーはApache 2.0のEmbeddingGemma 2を、単体RAG CLIは非商用のCC BY-NC 4.0で提供されるJina CLIP v2を使用します。画面アイコンには Material Symbols を使用しています。 [EmbeddingGemma 2モデルカード](https://huggingface.co/google/embeddinggemma-2)・[Jina CLIP v2モデルカード](https://huggingface.co/jinaai/jina-clip-v2)・[Material Symbols](https://github.com/google/material-design-icons)

- [Microsoft WSL基本コマンド](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)
- [NVIDIA CUDA on WSLガイド](https://docs.nvidia.com/cuda/wsl-user-guide/)
- [CUDA 12.8のドライバー要件](https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/)
- [Ubuntu 24.04 WSLイメージ](https://releases.ubuntu.com/noble/)

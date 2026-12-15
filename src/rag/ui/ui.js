// 定数: 画面が検索入力として受け付ける拡張子。
const ALLOWED_EXTENSIONS = new Set([
  "txt",
  "jpg",
  "jpeg",
  "png",
  "mp4",
  "mov",
  "mkv",
  "avi",
  "webm",
  "pdf",
  "xlsx",
  "zip",
  "rar",
]);
// 状態: 追加順とプレビューURLを保持するドロップファイル一覧。
const fileQueue = [];
// 状態: 新しいファイル項目に割り当てる識別子。
let nextFileId = 1;
// 要素: ファイルドロップ領域。
const dropZone = document.getElementById("drop-zone");
// 要素: ファイル選択用入力。
const fileInput = document.getElementById("file-input");
// 要素: ファイル選択ボタン。
const chooseFilesButton = document.getElementById("choose-files");
// 要素: 追加したファイルのサムネイル一覧。
const fileList = document.getElementById("file-list");
// 要素: テキスト検索入力欄。
const queryText = document.getElementById("query-text");
// 要素: 検索ボタン。
const searchButton = document.getElementById("search-button");
// 要素: 検索状態表示。
const searchStatus = document.getElementById("search-status");
// 要素: 検索結果一覧。
const resultList = document.getElementById("result-list");
// 要素: 検索結果件数。
const resultCount = document.getElementById("result-count");
// 要素: インデックス更新ボタン。
const indexButton = document.getElementById("index-button");
// 要素: インデックス更新の進捗モーダル。
const indexDialog = document.getElementById("index-dialog");
// 要素: 進捗モーダルの閉じるボタン。
const indexDialogClose = document.getElementById("index-dialog-close");
// 要素: インデックス更新の状態表示。
const indexDialogStatus = document.getElementById("index-dialog-status");
// 要素: 処理済み件数表示。
const indexProgressCount = document.getElementById("index-progress-count");
// 要素: 処理済み割合表示。
const indexProgressPercent = document.getElementById("index-progress-percent");
// 要素: インデックス更新の進捗バー。
const indexProgress = document.getElementById("index-progress");
// 要素: 現在処理中のファイル名。
const indexCurrentFile = document.getElementById("index-current-file");
// 要素: インデックス更新ログ一覧。
const indexLog = document.getElementById("index-log");
// 要素: 検索結果プレビュー用モーダル。
const previewDialog = document.getElementById("preview-dialog");
// 要素: プレビューの種別表示。
const previewType = document.getElementById("preview-type");
// 要素: プレビューのファイル名。
const previewTitle = document.getElementById("preview-title");
// 要素: プレビューの検索メタ情報。
const previewMeta = document.getElementById("preview-meta");
// 要素: プレビューの状態表示。
const previewStatus = document.getElementById("preview-status");
// 要素: プレビュー内容の表示領域。
const previewContent = document.getElementById("preview-content");
// 要素: プレビュー元ファイルのダウンロードリンク。
const previewDownload = document.getElementById("preview-download");
// 要素: プレビューモーダルの閉じるボタン。
const previewClose = document.getElementById("preview-close");
// 状態: 検索中かどうか。
let isSearching = false;
// 状態: インデックス更新中かどうか。
let isIndexing = false;
// 状態: 画面へ追加済みの更新ログ件数。
let displayedIndexLogCount = 0;
// 状態: 現在表示している検索結果。
let currentResults = [];
// 状態: 古いテキスト読込応答を無視するための識別子。
let previewRequestId = 0;
// 定数: プレビュー動画の音量設定を保存するlocalStorageキー。
const VIDEO_VOLUME_STORAGE_KEY = "rag-preview-video-volume";
// 要素: ★一覧の表示切り替えボタン。
const starListToggle = document.getElementById("star-list-toggle");
// 要素: 結果一覧の見出し。
const resultsHeading = document.getElementById("results-heading");
// 要素: DB詳細表示用モーダル。
const detailDialog = document.getElementById("detail-dialog");
// 要素: DB詳細モーダルのファイル名。
const detailTitle = document.getElementById("detail-title");
// 要素: DB詳細モーダルの表示領域。
const detailContent = document.getElementById("detail-content");
// 要素: DB詳細モーダルの閉じるボタン。
const detailClose = document.getElementById("detail-close");
// 定数: 検索前に結果欄へ出す案内文。
const INITIAL_RESULT_MESSAGE = "検索すると結果がここに表示されます。";
// 定数: インフォメーションアイコンのSVG。
const INFO_ICON_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
  + '<circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="2"/>'
  + '<line x1="12" y1="11" x2="12" y2="17" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
  + '<circle cx="12" cy="7.5" r="1.3" fill="currentColor"/></svg>';
// 状態: サーバーに保存された★の一覧（新しい順）。
let starEntries = [];
// 状態: ★を付けたファイルのキー集合。
let starKeys = new Set();
// 状態: 結果欄に★一覧を表示しているかどうか。
let isStarListMode = false;
// 状態: 直前の検索結果。未検索ならnull。
let lastSearchResults = null;
// 要素: プレビューモーダルの★ボタン。
const previewStar = document.getElementById("preview-star");
// 状態: プレビュー表示中の検索結果。未表示ならnull。
let previewResult = null;
// 要素: 重複グルーピングボタン。
const duplicateButton = document.getElementById("duplicate-button");
// 要素: 重複処理の進捗モーダルと表示要素。
const duplicateDialog = document.getElementById("duplicate-dialog");
const duplicateDialogClose = document.getElementById("duplicate-dialog-close");
const duplicateDialogHeading = document.getElementById("duplicate-dialog-heading");
const duplicateDialogStatus = document.getElementById("duplicate-dialog-status");
const duplicateProgressCount = document.getElementById("duplicate-progress-count");
const duplicateProgressPercent = document.getElementById("duplicate-progress-percent");
const duplicateProgress = document.getElementById("duplicate-progress");
const duplicateCurrentFile = document.getElementById("duplicate-current-file");
const duplicateLog = document.getElementById("duplicate-log");
// 要素: 削除確認モーダルと表示要素。
const deleteConfirmDialog = document.getElementById("delete-confirm-dialog");
const deleteConfirmMessage = document.getElementById("delete-confirm-message");
const deleteConfirmList = document.getElementById("delete-confirm-list");
const deleteConfirmCancel = document.getElementById("delete-confirm-cancel");
const deleteConfirmOk = document.getElementById("delete-confirm-ok");
// 定数: 完全一致ファイルの色分けに使う色の数（CSSと対応）。
const IDENTICAL_COLOR_COUNT = 6;
// 定数: 重複処理の段階名の表示。
const DUPLICATE_PHASE_LABELS = { load: "読み込み", compare: "比較", details: "詳細取得", delete: "削除" };
// 状態: 重複グルーピング・削除の実行中かどうか。
let isDuplicateRunning = false;
// 状態: 表示中の重複グループ。重複表示でなければnull。
let duplicateGroups = null;
// 状態: 削除対象としてチェックしたファイルのパス集合。
let checkedPaths = new Set();
// 状態: 画面へ追加済みの重複処理ログ件数。
let displayedDuplicateLogCount = 0;
// 定数: ログ一覧に残す最大行数。これより古い行は画面から消す。
const LOG_DISPLAY_LIMIT = 1000;

/**
 * 状態確認APIの差分ログを一覧へ追加し、最大行数を超えた古い行を消す。追加後の取得済み件数を返す。
 */
function appendStatusLogs(listElement, payload, displayedCount) {
  // 定数: 今回のログの開始位置。旧形式の応答は全件扱い。
  const offset = Number.isInteger(payload.log_offset) ? payload.log_offset : 0;
  if (offset !== displayedCount) {
    // 新しいジョブや取りこぼしで連続しないときは、表示を作り直す。
    listElement.replaceChildren();
  }
  for (const entry of payload.logs || []) {
    // 定数: 画面に追加するログ項目。
    const logItem = document.createElement("li");
    logItem.dataset.level = entry.level || "info";
    logItem.textContent = entry.message;
    listElement.append(logItem);
  }
  while (listElement.childElementCount > LOG_DISPLAY_LIMIT) {
    listElement.firstElementChild.remove();
  }
  listElement.scrollTop = listElement.scrollHeight;
  return Number.isInteger(payload.log_count) ? payload.log_count : offset + (payload.logs || []).length;
}

/**
 * プレビューモーダルの★ボタンを現在の★状態に合わせる。
 */
function updatePreviewStar() {
  // 定数: プレビュー中のファイルに★が付いているかどうか。
  const isStarred = previewResult !== null && starKeys.has(getStarKey(previewResult));
  previewStar.setAttribute("aria-pressed", String(isStarred));
  previewStar.setAttribute("aria-label", isStarred ? "★を外す" : "★を付ける");
  previewStar.textContent = isStarred ? "★" : "☆";
}

/**
 * 保存済みの音量とミュート状態を動画へ適用する。未保存・読込失敗時は何もしない。
 */
function applySavedVideoVolume(video) {
  try {
    // 定数: 保存済みの音量設定。
    const saved = JSON.parse(localStorage.getItem(VIDEO_VOLUME_STORAGE_KEY) || "null");
    if (saved && Number.isFinite(saved.volume) && saved.volume >= 0 && saved.volume <= 1) {
      video.volume = saved.volume;
      video.muted = Boolean(saved.muted);
    }
  } catch {
    // 保存領域が使えない場合は既定の音量のままにする。
  }
}

/**
 * 動画の現在の音量とミュート状態を保存する。
 */
function saveVideoVolume(video) {
  try {
    localStorage.setItem(
      VIDEO_VOLUME_STORAGE_KEY,
      JSON.stringify({ volume: video.volume, muted: video.muted }),
    );
  } catch {
    // 保存領域が使えない場合は保存しない。
  }
}

/**
 * ファイル名から拡張子を小文字で取り出す。
 */
function getExtension(fileName) {
  const segments = fileName.toLowerCase().split(".");
  return segments.length > 1 ? segments[segments.length - 1] : "";
}

/**
 * 受け付けるファイルを一覧へ追加し、表示を更新する。
 */
function addFiles(files) {
  let rejected = 0;
  for (const file of files) {
    const extension = getExtension(file.name);
    if (!ALLOWED_EXTENSIONS.has(extension)) {
      rejected += 1;
      continue;
    }
    const isPreviewable = ["jpg", "jpeg", "png", "mp4", "mov", "mkv", "avi", "webm"].includes(extension);
    fileQueue.push({
      id: nextFileId,
      file,
      extension,
      previewUrl: isPreviewable ? URL.createObjectURL(file) : "",
    });
    nextFileId += 1;
  }
  renderFiles();
  if (rejected > 0) {
    searchStatus.textContent = "対応していない形式のファイルは追加しませんでした。";
  }
}

/**
 * 現在のファイル項目をサムネイル一覧へ描画する。
 */
function renderFiles() {
  fileList.replaceChildren();
  for (const item of fileQueue) {
    const card = document.createElement("li");
    card.className = "thumbnail-card";
    card.dataset.fileId = String(item.id);

    const removeButton = document.createElement("button");
    removeButton.className = "remove-file";
    removeButton.type = "button";
    removeButton.dataset.removeFileId = String(item.id);
    removeButton.setAttribute("aria-label", item.file.name + "を削除");
    removeButton.textContent = "×";
    card.append(removeButton);

    const visual = document.createElement("div");
    visual.className = "thumbnail-visual";
    if (["jpg", "jpeg", "png"].includes(item.extension)) {
      const image = document.createElement("img");
      image.src = item.previewUrl;
      image.alt = "";
      visual.append(image);
    } else if (["mp4", "mov", "mkv", "avi", "webm"].includes(item.extension)) {
      const video = document.createElement("video");
      video.src = item.previewUrl;
      video.muted = true;
      video.preload = "metadata";
      video.setAttribute("aria-label", item.file.name);
      visual.append(video);
    } else {
      const icon = document.createElement("span");
      icon.className = "thumbnail-icon";
      icon.textContent = item.extension.toUpperCase();
      visual.append(icon);
    }
    card.append(visual);

    const name = document.createElement("p");
    name.className = "thumbnail-name";
    name.title = item.file.name;
    name.textContent = item.file.name;
    card.append(name);
    fileList.append(card);
  }
}

/**
 * 指定したファイルを一覧から除き、プレビュー資源を解放する。
 */
function removeFile(fileId) {
  const itemIndex = fileQueue.findIndex((item) => item.id === fileId);
  if (itemIndex < 0) {
    return;
  }
  const removedItems = fileQueue.splice(itemIndex, 1);
  if (removedItems[0].previewUrl) {
    URL.revokeObjectURL(removedItems[0].previewUrl);
  }
  renderFiles();
}

/**
 * 検索結果を関連情報付きのプレビューカードとして描画する。
 */
function renderResults(results, emptyMessage = "一致する結果がありません。") {
  currentResults = results;
  resultList.replaceChildren();
  resultCount.textContent = results.length + "件";
  if (results.length === 0) {
    const empty = document.createElement("li");
    empty.className = "empty-state";
    empty.textContent = emptyMessage;
    resultList.append(empty);
    return;
  }
  for (const [index, result] of results.entries()) {
    resultList.append(createResultRow(result, index));
  }
}

/**
 * 1件の結果カードを作る。checkableなら先頭に削除用チェックボックスを付ける。
 */
function createResultRow(result, index, checkable = false) {
  // 定数: 1件の検索結果を囲むカード要素。
  const row = document.createElement("li");
  row.className = "result-row";
  // 定数: ★ボタンとファイル名を並べる行。
  const titleLine = document.createElement("div");
  titleLine.className = "result-title-line";
  if (checkable) {
    // 定数: 削除対象として選ぶチェックボックス。
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "result-check";
    checkbox.dataset.checkIndex = String(index);
    checkbox.checked = checkedPaths.has(result.path);
    checkbox.setAttribute("aria-label", `${result.name}を削除対象にする`);
    titleLine.append(checkbox);
  }
  // 定数: ★の付け外しボタン。
  const starButton = document.createElement("button");
  // 定数: このファイルに★が付いているかどうか。
  const isStarred = starKeys.has(getStarKey(result));
  starButton.className = "star-button";
  starButton.type = "button";
  starButton.dataset.starIndex = String(index);
  starButton.setAttribute("aria-pressed", String(isStarred));
  starButton.setAttribute("aria-label", isStarred ? "★を外す" : "★を付ける");
  starButton.textContent = isStarred ? "★" : "☆";
  titleLine.append(starButton);
  // 定数: ファイルプレビューを開くボタン。
  const openButton = document.createElement("button");
  openButton.className = "result-open";
  openButton.type = "button";
  openButton.dataset.resultIndex = String(index);
  openButton.textContent = result.archive_member
    ? `${result.name} → ${result.archive_member}`
    : result.name;
  titleLine.append(openButton);
  row.append(titleLine);

  // 定数: 類似度とファイル固有情報の表示欄。
  const metadata = document.createElement("p");
  metadata.className = "result-metadata";
  metadata.textContent = formatResultMetadata(result);
  // 定数: DB詳細を開くインフォメーションボタン（該当時刻の右＝行末）。
  const infoButton = document.createElement("button");
  infoButton.className = "info-button";
  infoButton.type = "button";
  infoButton.dataset.infoIndex = String(index);
  infoButton.setAttribute("aria-label", "DBの詳細を表示");
  infoButton.title = "DBの詳細";
  infoButton.innerHTML = INFO_ICON_SVG;
  metadata.append(infoButton);
  row.append(metadata);
  // 定数: 本文側（★・ファイル名・メタ情報）をまとめる領域。
  const body = document.createElement("div");
  body.className = "result-body";
  body.append(titleLine, metadata);
  row.replaceChildren(body, createResultThumbnail(result, index));
  return row;
}

/**
 * 重複グループを区切って描画し、末尾にチェック済みファイルの削除ボタンを置く。
 */
function renderDuplicateGroups(groups) {
  // 定数: 全グループのファイルを通し番号で並べた一覧（ボタンの番号と対応）。
  const flatResults = groups.flatMap((group) => group.files);
  currentResults = flatResults;
  resultList.replaceChildren();
  resultCount.textContent = `${groups.length}グループ / ${flatResults.length}件`;
  if (groups.length === 0) {
    // 定数: グループが無いときの案内。
    const empty = document.createElement("li");
    empty.className = "empty-state";
    empty.textContent = "似たファイルのグループはありません。";
    resultList.append(empty);
    return;
  }
  let index = 0;
  for (const group of groups) {
    // 定数: 1グループを囲む要素。
    const groupItem = document.createElement("li");
    groupItem.className = "duplicate-group";
    groupItem.setAttribute("aria-label", `${getResultTypeLabel(group.type)}のグループ（${group.files.length}件）`);
    // 定数: グループ内のファイル一覧。
    const list = document.createElement("ul");
    list.className = "result-list duplicate-group-list";
    for (const result of group.files) {
      // 定数: グループ内の1ファイルのカード。
      const row = createResultRow(result, index, true);
      if (Number.isInteger(result.identical_color)) {
        row.classList.add("is-identical");
        row.dataset.identicalColor = String(result.identical_color % IDENTICAL_COLOR_COUNT);
        row.title = "内容が完全に同じファイル";
      }
      list.append(row);
      index += 1;
    }
    groupItem.append(list);
    resultList.append(groupItem);
  }
  // 定数: 一覧末尾の削除操作欄。
  const actions = document.createElement("li");
  actions.className = "duplicate-actions";
  // 定数: チェック済みファイルの削除ボタン。
  const deleteButton = document.createElement("button");
  deleteButton.id = "duplicate-delete-button";
  deleteButton.className = "primary-button danger-button";
  deleteButton.type = "button";
  deleteButton.dataset.duplicateDelete = "true";
  deleteButton.textContent = "削除";
  actions.append(deleteButton);
  resultList.append(actions);
  syncDeleteButton();
}

/**
 * チェック状態と実行状態に合わせて削除ボタンの有効・無効を切り替える。
 */
function syncDeleteButton() {
  // 定数: 一覧末尾の削除ボタン。
  const deleteButton = document.getElementById("duplicate-delete-button");
  if (deleteButton) {
    deleteButton.disabled = checkedPaths.size === 0 || isSearching || isIndexing || isDuplicateRunning;
    deleteButton.textContent = checkedPaths.size > 0 ? `削除（${checkedPaths.size}件）` : "削除";
  }
}

/**
 * 検索結果のサムネイル画像URLを作る。TXTなど画像を作らない種類は空文字。
 */
function buildThumbnailUrl(result) {
  if (!["image", "video", "pdf"].includes(result.type)) {
    return "";
  }
  // 定数: サムネイルAPIへ渡す条件。
  const params = new URLSearchParams({ path: result.path });
  if (result.archive_member) {
    params.set("member", result.archive_member);
  }
  if (result.type === "video" && Number.isFinite(Number(result.time))) {
    params.set("time", String(Number(result.time)));
  }
  if (result.type === "pdf" && Number.isInteger(result.page)) {
    params.set("page", String(result.page));
  }
  return `/api/thumbnail?${params.toString()}`;
}

/**
 * 結果行の右端に置く、クリックでプレビューを開くサムネイルを作る。
 */
function createResultThumbnail(result, index) {
  // 定数: プレビューを開くサムネイルボタン。
  const thumbButton = document.createElement("button");
  thumbButton.className = "result-thumb";
  thumbButton.type = "button";
  thumbButton.dataset.resultIndex = String(index);
  thumbButton.setAttribute("aria-label", `${result.name}をプレビュー`);
  // 関数: 画像が無い・作れないときに種別の文字アイコンへ置き換える。
  const showLabel = () => {
    // 定数: 種別の文字アイコン。
    const label = document.createElement("span");
    label.className = "result-thumb-label";
    label.textContent = result.type === "text" ? "TXT" : getResultLabel(result);
    thumbButton.replaceChildren(label);
  };
  // 定数: サムネイル画像のURL。
  const thumbnailUrl = buildThumbnailUrl(result);
  if (!thumbnailUrl) {
    showLabel();
    return thumbButton;
  }
  // 定数: 画面に入ってから読み込むサムネイル画像。
  const image = document.createElement("img");
  image.loading = "lazy";
  image.decoding = "async";
  image.alt = "";
  image.src = thumbnailUrl;
  image.addEventListener("error", showLabel, { once: true });
  thumbButton.append(image);
  return thumbButton;
}

/**
 * ★の記録単位（パス＋ZIP内ファイル名）を表すキーを作る。サーバー側と同じ形式。
 */
function getStarKey(result) {
  return `${result.path}\n${result.archive_member || ""}`;
}

/**
 * サーバーから受け取った★一覧を状態へ反映する。
 */
function applyStars(stars) {
  starEntries = Array.isArray(stars) ? stars : [];
  starKeys = new Set(starEntries.map((entry) => entry.key));
  updatePreviewStar();
}

/**
 * 現在の表示モードに合わせて結果欄を描画し直す。
 */
function refreshResultView() {
  if (isStarListMode) {
    resultsHeading.textContent = "★一覧";
    renderResults(
      starEntries.map((entry) => entry.result).filter(Boolean),
      "★を付けたファイルはありません。",
    );
    return;
  }
  if (duplicateGroups !== null) {
    resultsHeading.textContent = "重複グループ";
    renderDuplicateGroups(duplicateGroups);
    return;
  }
  resultsHeading.textContent = "検索結果";
  if (lastSearchResults === null) {
    currentResults = [];
    resultList.replaceChildren();
    resultCount.textContent = "";
    const empty = document.createElement("li");
    empty.className = "empty-state";
    empty.textContent = INITIAL_RESULT_MESSAGE;
    resultList.append(empty);
    return;
  }
  renderResults(lastSearchResults);
}

/**
 * ★一覧と検索結果の表示を切り替える。
 */
function setStarListMode(enabled) {
  isStarListMode = enabled;
  starListToggle.setAttribute("aria-pressed", String(enabled));
  starListToggle.setAttribute(
    "aria-label",
    enabled ? "検索結果の表示に戻す" : "★を付けたファイルの一覧を表示",
  );
  refreshResultView();
}

/**
 * サーバーに保存された★一覧を読み込む。
 */
async function loadStars() {
  try {
    // 定数: ★一覧取得APIの応答。
    const response = await fetch("/api/stars", { cache: "no-store" });
    // 定数: ★一覧のJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "★一覧を読み込めませんでした。");
    }
    applyStars(payload.stars);
    if (!isSearching) {
      refreshResultView();
    }
  } catch (error) {
    searchStatus.textContent = error instanceof Error ? error.message : "★一覧を読み込めませんでした。";
  }
}

/**
 * 検索結果の★を付け外しし、サーバーへ記録する。
 */
async function toggleStar(result) {
  // 定数: 操作前に★が付いていたかどうか。
  const isStarred = starKeys.has(getStarKey(result));
  // 定数: サーバーへ送る★操作。
  const requestBody = isStarred
    ? { action: "remove", path: result.path, archive_member: result.archive_member || null }
    : { action: "add", result };
  try {
    // 定数: ★更新APIの応答。
    const response = await fetch("/api/stars", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(requestBody),
    });
    // 定数: 更新後の★一覧のJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "★を記録できませんでした。");
    }
    applyStars(payload.stars);
    if (!isSearching) {
      refreshResultView();
    }
  } catch (error) {
    searchStatus.textContent = error instanceof Error ? error.message : "★を記録できませんでした。";
  }
}

/**
 * DBのペイロード値を表示用の文字列へ変換する。
 */
function formatDetailValue(value) {
  if (value === null || value === undefined) {
    return "null";
  }
  if (typeof value === "object") {
    return JSON.stringify(value, null, 2);
  }
  return String(value);
}

/**
 * 検索結果に含まれるDB記録の全項目をモーダルの表で表示する。
 */
function openDetailDialog(result) {
  detailTitle.textContent = result.archive_member
    ? `${result.name} → ${result.archive_member}`
    : result.name;
  detailContent.replaceChildren();
  // 定数: DBに記録されたペイロード。
  const payload = result.payload;
  if (!payload || typeof payload !== "object") {
    // 定数: 詳細が無いときの案内文。
    const message = document.createElement("p");
    message.className = "preview-status";
    message.textContent = "この結果にはDBの詳細情報がありません。";
    detailContent.append(message);
  } else {
    // 定数: 項目名と値の表。
    const table = document.createElement("table");
    table.className = "detail-table";
    // 定数: 表の本体。
    const body = document.createElement("tbody");
    for (const [key, value] of Object.entries(payload)) {
      // 定数: 1項目分の行。
      const row = document.createElement("tr");
      // 定数: 項目名セル。
      const header = document.createElement("th");
      header.scope = "row";
      header.textContent = key;
      // 定数: 値セル。
      const cell = document.createElement("td");
      cell.textContent = formatDetailValue(value);
      row.append(header, cell);
      body.append(row);
    }
    table.append(body);
    detailContent.append(table);
  }
  if (!detailDialog.open) {
    detailDialog.showModal();
  }
}

/**
 * 貼り付けた画像に「pasted-日時」形式のファイル名を付ける。
 */
function buildPastedFileName(mimeType, index) {
  // 定数: 画像MIMEタイプと拡張子の対応。
  const extensionMap = { "image/png": "png", "image/jpeg": "jpg" };
  // 定数: ファイル名に使う拡張子。
  const extension = extensionMap[mimeType] || mimeType.split("/")[1] || "png";
  // 定数: 貼り付け時刻。
  const now = new Date();
  // 関数: 2桁の0埋め文字列にする。
  const pad = (value) => String(value).padStart(2, "0");
  // 定数: 日時部分の文字列。
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`
    + `-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
  return `pasted-${stamp}${index > 0 ? `-${index + 1}` : ""}.${extension}`;
}

/**
 * テキスト欄へ画像を貼り付けたら、ドロップと同じくファイル一覧へ追加する。
 */
function handleQueryPaste(event) {
  // 定数: クリップボード内の画像ファイル。
  const images = Array.from(event.clipboardData?.files || [])
    .filter((file) => file.type.startsWith("image/"));
  if (images.length === 0) {
    return;
  }
  event.preventDefault();
  addFiles(images.map((file, index) => new File(
    [file],
    buildPastedFileName(file.type, index),
    { type: file.type, lastModified: Date.now() },
  )));
}

/**
 * 結果の種類ラベルを返す。書庫はZIP・RARを区別する。
 */
function getResultLabel(result) {
  if (result.type === "zip" && !result.archive_member) {
    // 書庫はZIP・RARを拡張子で表示し分ける。
    return getExtension(result.path || "") === "rar" ? "RAR" : "ZIP";
  }
  return getResultTypeLabel(result.type);
}

/**
 * 検索結果の種類を画面表示用の日本語へ変換する。
 */
function getResultTypeLabel(type) {
  if (type === "pdf") {
    return "PDF";
  }
  if (type === "video") {
    return "動画";
  }
  if (type === "image") {
    return "画像";
  }
  if (type === "text") {
    return "テキスト";
  }
  if (type === "zip") {
    return "ZIP";
  }
  return "ファイル";
}

/**
 * 秒数を時分秒の表示へ変換する。
 */
function formatMediaTime(value) {
  if (value === null || value === undefined || value === "") {
    return "";
  }
  // 定数: 表示可能な0以上の秒数。
  const totalSeconds = Number(value);
  if (!Number.isFinite(totalSeconds) || totalSeconds < 0) {
    return "";
  }
  // 定数: 秒を切り捨てた整数値。
  const wholeSeconds = Math.floor(totalSeconds);
  // 定数: 時間単位の値。
  const hours = Math.floor(wholeSeconds / 3600);
  // 定数: 時間を除いた分単位の値。
  const minutes = Math.floor((wholeSeconds % 3600) / 60);
  // 定数: 分を除いた秒単位の値。
  const seconds = wholeSeconds % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/**
 * 検索結果に含まれる類似度とメタ情報を整形する。
 */
function formatResultMetadata(result) {
  // 定数: カードへ表示する情報の一覧。
  const details = [getResultLabel(result)];
  // 定数: Qdrantが返した類似度スコア。
  const score = Number(result.score);
  if (result.duplicate_group && result.identical_only) {
    details.push("完全一致");
  } else if (Number.isFinite(score)) {
    details.push(`類似度 ${score.toFixed(3)}`);
  }
  if (result.type === "pdf" && Number.isInteger(result.page)) {
    details.push(`${result.page} / ${result.page_count}ページ`);
  } else if (result.type === "video" && !result.duplicate_group) {
    // 重複グループでは検索用のシーン・該当時刻を出さない。
    // 定数: 動画シーンの開始・終了時刻。
    const sceneStart = formatMediaTime(result.start);
    const sceneEnd = formatMediaTime(result.end);
    // 定数: 類似フレームの時刻。
    const hitTime = formatMediaTime(result.time);
    if (sceneStart && sceneEnd) {
      details.push(`シーン ${sceneStart}–${sceneEnd}`);
    }
    if (hitTime) {
      details.push(`該当 ${hitTime}`);
    }
  } else if (result.type === "image" && result.width && result.height) {
    details.push(`${result.width} × ${result.height}px`);
  } else if (result.type === "text" && Number.isInteger(result.chunk_index)) {
    details.push(`チャンク ${result.chunk_index + 1}`);
  }
  // 定数: 実ファイルのサイズ表示。
  const sizeText = formatFileSize(result.size);
  if (sizeText) {
    details.push(sizeText);
  }
  // 定数: 動画の長さ表示。
  const durationText = formatMediaTime(result.duration);
  if (durationText) {
    details.push(`長さ ${durationText}`);
  }
  return details.join("　・　");
}

/**
 * バイト数をB・KB・MB・GBの表示へ変換する。不明なら空文字。
 */
function formatFileSize(value) {
  if (value === null || value === undefined || value === "") {
    return "";
  }
  // 定数: 表示可能な0以上のバイト数。
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes < 0) {
    return "";
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  // 定数: 1024倍ごとの単位。
  const units = ["KB", "MB", "GB", "TB"];
  let size = bytes / 1024;
  let unitIndex = 0;
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex += 1;
  }
  return `${size >= 10 ? size.toFixed(0) : size.toFixed(1)} ${units[unitIndex]}`;
}

/**
 * 選択した検索結果を動画・画像・PDF・TXTのモーダルプレビューで開く。
 */
async function openResultPreview(result) {
  // 定数: このプレビュー要求に割り当てる識別子。
  const requestId = previewRequestId + 1;
  previewRequestId = requestId;
  previewResult = result;
  updatePreviewStar();
  // 定数: ブラウザーから同一オリジンで取得するファイルURL。
  const fileUrl = `/api/file?path=${encodeURIComponent(result.path)}`
    + (result.archive_member ? `&member=${encodeURIComponent(result.archive_member)}` : "");
  previewType.textContent = getResultLabel(result);
  previewTitle.textContent = result.archive_member
    ? `${result.name} → ${result.archive_member}`
    : result.name;
  previewMeta.textContent = formatResultMetadata(result);
  previewStatus.textContent = "";
  previewContent.replaceChildren();
  previewDownload.href = fileUrl;
  previewDownload.download = result.archive_member
    ? result.archive_member.split("/").pop()
    : result.name;
  previewDownload.hidden = false;
  if (!previewDialog.open) {
    previewDialog.showModal();
  }

  if (result.type === "pdf") {
    // 定数: 一致したページを開くPDFビューアー。
    const viewer = document.createElement("iframe");
    viewer.className = "preview-pdf";
    viewer.src = `${fileUrl}#page=${Number.isInteger(result.page) ? result.page : 1}`;
    viewer.title = `${result.name} ${result.page || 1}ページ`;
    previewContent.append(viewer);
    return;
  }

  if (result.type === "video") {
    // 定数: 検索結果の動画プレーヤー。
    const video = document.createElement("video");
    video.className = "preview-video";
    video.controls = true;
    video.preload = "metadata";
    applySavedVideoVolume(video);
    video.addEventListener("volumechange", function rememberVolume() {
      saveVideoVolume(video);
    });
    // 元ファイルを変換せずそのまま再生する。
    video.src = fileUrl;
    previewStatus.textContent = "動画を読み込んでいます…";
    // 関数: メタデータ読み込み後に検索で一致した時刻へ移動する。
    video.addEventListener("loadedmetadata", function seekToMatch() {
      if (requestId !== previewRequestId) {
        return;
      }
      // 定数: 検索で一致した動画時刻。
      const hitTime = Number(result.time);
      if (Number.isFinite(hitTime) && hitTime >= 0) {
        video.currentTime = Math.min(hitTime, Math.max(video.duration - 0.05, 0));
      }
    }, { once: true });
    // 関数: 再生可能なデータが届いたら準備中表示を消す。
    video.addEventListener("canplay", function clearVideoStatus() {
      if (requestId === previewRequestId) {
        previewStatus.textContent = "";
      }
    }, { once: true });
    // 関数: 再生できない動画のエラーをモーダルへ表示する。
    video.addEventListener("error", function showVideoError() {
      if (requestId === previewRequestId) {
        previewStatus.textContent = "このブラウザーでは動画を再生できませんでした。ダウンロードして確認してください。";
      }
    }, { once: true });
    previewContent.append(video);
    return;
  }

  if (result.type === "image") {
    // 定数: 検索結果の画像プレビュー。
    const image = document.createElement("img");
    image.className = "preview-image";
    image.src = fileUrl;
    image.alt = result.name;
    // 関数: 読み込めない画像のエラーをモーダルへ表示する。
    image.addEventListener("error", function showImageError() {
      if (requestId === previewRequestId) {
        previewStatus.textContent = "画像を読み込めませんでした。";
      }
    }, { once: true });
    previewContent.append(image);
    return;
  }

  if (result.type === "text") {
    previewStatus.textContent = "読み込み中…";
    try {
      // 定数: TXTファイル取得APIの応答。
      const response = await fetch(fileUrl);
      if (!response.ok) {
        throw new Error("TXTファイルを読み込めませんでした。");
      }
      // 定数: TXTファイル全体の内容。
      const text = await response.text();
      if (requestId !== previewRequestId) {
        return;
      }
      // 定数: TXT全文を表示するテキスト領域。
      const documentText = document.createElement("pre");
      documentText.className = "preview-text";
      documentText.textContent = text;
      previewContent.append(documentText);
      previewStatus.textContent = "";
    } catch (error) {
      if (requestId === previewRequestId) {
        previewStatus.textContent = error instanceof Error
          ? error.message
          : "TXTファイルを読み込めませんでした。";
      }
    }
    return;
  }

  previewStatus.textContent = "このファイル形式はプレビューできません。";
}

/**
 * ファイルカードのクリックを対応するモーダルプレビューへつなぐ。
 */
function handleResultListClick(event) {
  if (event.target.closest("[data-check-index]")) {
    return;
  }
  if (event.target.closest("[data-duplicate-delete]")) {
    openDeleteConfirm();
    return;
  }
  // 定数: クリック対象の★ボタン。
  const starButton = event.target.closest("[data-star-index]");
  if (starButton) {
    // 定数: ★を付け外しする検索結果。
    const starResult = currentResults[Number(starButton.dataset.starIndex)];
    if (starResult) {
      toggleStar(starResult);
    }
    return;
  }
  // 定数: クリック対象のインフォメーションボタン。
  const infoButton = event.target.closest("[data-info-index]");
  if (infoButton) {
    // 定数: 詳細を表示する検索結果。
    const infoResult = currentResults[Number(infoButton.dataset.infoIndex)];
    if (infoResult) {
      openDetailDialog(infoResult);
    }
    return;
  }
  // 定数: クリック対象のプレビューボタン。
  const openButton = event.target.closest("[data-result-index]");
  if (!openButton) {
    return;
  }
  // 定数: ボタンの番号から取得する検索結果。
  const result = currentResults[Number(openButton.dataset.resultIndex)];
  if (result) {
    openResultPreview(result);
  }
}

/**
 * プレビューモーダルを閉じたときに再生と一時表示を片付ける。
 */
function handlePreviewDialogClose() {
  previewRequestId += 1;
  previewResult = null;
  // 定数: モーダル内の動画プレーヤー。
  const video = previewContent.querySelector("video");
  if (video) {
    video.pause();
    video.removeAttribute("src");
    video.load();
  }
  previewContent.replaceChildren();
  previewDownload.removeAttribute("href");
  previewDownload.removeAttribute("download");
  previewDownload.hidden = true;
}

/**
 * プレビューモーダルを閉じる。
 */
function closePreviewDialog() {
  if (previewDialog.open) {
    previewDialog.close();
  }
}

/**
 * 入力テキストと追加ファイルを送り、検索結果を同じ画面に更新する。
 */
async function runSearch() {
  if (previewDialog.open) {
    closePreviewDialog();
  }
  if (isStarListMode) {
    isStarListMode = false;
    starListToggle.setAttribute("aria-pressed", "false");
    starListToggle.setAttribute("aria-label", "★を付けたファイルの一覧を表示");
    resultsHeading.textContent = "検索結果";
  }
  if (duplicateGroups !== null) {
    duplicateGroups = null;
    checkedPaths = new Set();
    resultsHeading.textContent = "検索結果";
  }
  isSearching = true;
  syncActionButtons();
  searchStatus.textContent = "検索しています…";
  resultList.replaceChildren();
  resultCount.textContent = "";

  const requestBody = new FormData();
  requestBody.append("query", queryText.value);
  for (const item of fileQueue) {
    requestBody.append("files", item.file, item.file.name);
  }

  try {
    const response = await fetch("/api/search", {
      method: "POST",
      body: requestBody,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "検索に失敗しました。");
    }
    lastSearchResults = payload.results;
    renderResults(payload.results);
    searchStatus.textContent = "検索が完了しました。";
  } catch (error) {
    lastSearchResults = null;
    const message = error instanceof Error ? error.message : "検索に失敗しました。";
    searchStatus.textContent = message;
    resultList.replaceChildren();
    resultCount.textContent = "";
    const errorRow = document.createElement("li");
    errorRow.className = "empty-state";
    errorRow.textContent = message;
    resultList.append(errorRow);
  } finally {
    isSearching = false;
    syncActionButtons();
  }
}

/**
 * 検索とインデックス更新の実行状態に合わせてボタンを切り替える。
 */
function syncActionButtons() {
  // 定数: 操作を受け付けない共通の実行状態。
  const isBusy = isSearching || isIndexing || isDuplicateRunning;
  searchButton.disabled = isBusy;
  indexButton.disabled = isBusy;
  duplicateButton.disabled = isBusy;
  // 検索中・重複処理中は結果欄の表示切り替えを止め、表示と見出しの食い違いを防ぐ。
  starListToggle.disabled = isSearching || isDuplicateRunning;
  syncDeleteButton();
}

/**
 * 重複処理の進捗・状態・新しいログをモーダルへ反映する。
 */
function renderDuplicateStatus(payload) {
  // 定数: 現在の段階の処理済み件数と全件数。
  const processed = Number(payload.processed) || 0;
  const total = Number(payload.total) || 0;
  // 定数: 段階を合算した全体の進捗率。
  const percent = Math.min(100, Math.max(0, Number(payload.percent) || 0));
  // 定数: 現在の段階名。
  const phaseLabel = DUPLICATE_PHASE_LABELS[payload.phase] || "";
  duplicateProgress.value = percent;
  duplicateProgressCount.textContent = `${phaseLabel ? `${phaseLabel} ` : ""}${processed} / ${total}件`;
  duplicateProgressPercent.textContent = `${percent}%`;
  duplicateCurrentFile.textContent = payload.current_file ? `処理中: ${payload.current_file}` : "";
  isDuplicateRunning = payload.status === "running";
  syncActionButtons();

  // 定数: 削除処理かどうか。
  const isDelete = payload.mode === "delete";
  duplicateDialogHeading.textContent = isDelete ? "ファイルの削除" : "重複グルーピング";
  if (payload.status === "running") {
    duplicateDialogStatus.textContent = isDelete ? "ファイルを削除しています…" : "似たファイルを探しています…";
  } else if (payload.status === "completed") {
    duplicateDialogStatus.textContent = isDelete ? "削除が完了しました。" : "グルーピングが完了しました。";
  } else if (payload.status === "completed_with_errors") {
    duplicateDialogStatus.textContent = "削除は完了しました。一部ファイルでエラーが発生しました。";
  } else if (payload.status === "failed") {
    duplicateDialogStatus.textContent = payload.error || "処理に失敗しました。";
  }
  duplicateDialogClose.hidden = payload.status === "running";
  displayedDuplicateLogCount = appendStatusLogs(duplicateLog, payload, displayedDuplicateLogCount);
}

/**
 * 重複処理の終了後に、結果欄とモーダルを処理内容に合わせて更新する。
 */
function finishDuplicateJob(payload) {
  if (payload.mode === "delete") {
    // 削除後は結果を消し、検索待ちの状態へ戻す。
    duplicateGroups = null;
    lastSearchResults = null;
    checkedPaths = new Set();
    isStarListMode = false;
    starListToggle.setAttribute("aria-pressed", "false");
    starListToggle.setAttribute("aria-label", "★を付けたファイルの一覧を表示");
    refreshResultView();
    loadStars();
  } else if (payload.status === "completed") {
    duplicateGroups = Array.isArray(payload.groups) ? payload.groups : [];
    checkedPaths = new Set();
    isStarListMode = false;
    starListToggle.setAttribute("aria-pressed", "false");
    starListToggle.setAttribute("aria-label", "★を付けたファイルの一覧を表示");
    refreshResultView();
    searchStatus.textContent = "重複グルーピングが完了しました。";
  }
  if (payload.status === "completed" && duplicateDialog.open) {
    duplicateDialog.close();
  }
}

/**
 * 重複処理の状態を取得し、実行中なら次の確認を予約する。終了時は結果を反映する。
 */
async function pollDuplicateStatus() {
  try {
    // 定数: 重複処理状態取得APIの応答。
    const response = await fetch(`/api/duplicates/status?since=${displayedDuplicateLogCount}`, { cache: "no-store" });
    // 定数: 重複処理状態のJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "処理状態を取得できませんでした。");
    }
    renderDuplicateStatus(payload);
    if (payload.status === "running") {
      window.setTimeout(pollDuplicateStatus, 500);
      return;
    }
    finishDuplicateJob(payload);
  } catch (error) {
    duplicateDialogStatus.textContent = error instanceof Error ? error.message : "処理状態を取得できませんでした。";
    if (isDuplicateRunning) {
      window.setTimeout(pollDuplicateStatus, 1000);
    }
  }
}

/**
 * 重複処理モーダルを初期化して開く。
 */
function openDuplicateDialog(message) {
  if (!duplicateDialog.open) {
    duplicateDialog.showModal();
  }
  duplicateLog.replaceChildren();
  displayedDuplicateLogCount = 0;
  duplicateProgress.value = 0;
  duplicateProgressCount.textContent = "0 / 0件";
  duplicateProgressPercent.textContent = "0%";
  duplicateCurrentFile.textContent = "";
  duplicateDialogStatus.textContent = message;
  duplicateDialogClose.hidden = true;
}

/**
 * 重複処理ジョブを開始し、完了まで進捗を取得する。
 */
async function startDuplicateJob(url, requestInit, startMessage, heading) {
  if (isSearching || isIndexing || isDuplicateRunning) {
    return;
  }
  if (previewDialog.open) {
    closePreviewDialog();
  }
  duplicateDialogHeading.textContent = heading;
  openDuplicateDialog(startMessage);
  isDuplicateRunning = true;
  syncActionButtons();
  try {
    // 定数: 開始APIの応答。
    const response = await fetch(url, { method: "POST", ...requestInit });
    // 定数: 開始APIのJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "処理を開始できませんでした。");
    }
    pollDuplicateStatus();
  } catch (error) {
    // 定数: 開始に失敗したときの表示文。
    const message = error instanceof Error ? error.message : "処理を開始できませんでした。";
    isDuplicateRunning = false;
    syncActionButtons();
    duplicateDialogStatus.textContent = message;
    duplicateDialogClose.hidden = false;
    // 定数: モーダルへ追加する開始エラー項目。
    const logItem = document.createElement("li");
    logItem.dataset.level = "error";
    logItem.textContent = message;
    duplicateLog.append(logItem);
  }
}

/**
 * 重複グルーピングを開始する。
 */
function startDuplicateGrouping() {
  startDuplicateJob("/api/duplicates", {}, "重複グルーピングを開始しています…", "重複グルーピング");
}

/**
 * チェック済みファイルの件数と名前を確認モーダルに表示する。
 */
function openDeleteConfirm() {
  if (checkedPaths.size === 0 || isSearching || isIndexing || isDuplicateRunning) {
    return;
  }
  // 定数: 削除対象の結果（パスの重複を除く）。
  const targets = [];
  // 定数: 追加済みのパス。
  const seen = new Set();
  for (const result of currentResults) {
    if (checkedPaths.has(result.path) && !seen.has(result.path)) {
      seen.add(result.path);
      targets.push(result);
    }
  }
  deleteConfirmMessage.textContent = `次の${targets.length}件のファイルを削除します。元に戻せません。よろしいですか？`;
  deleteConfirmList.replaceChildren();
  for (const result of targets) {
    // 定数: 削除対象の1件。
    const item = document.createElement("li");
    item.textContent = result.name;
    item.title = result.path;
    deleteConfirmList.append(item);
  }
  if (!deleteConfirmDialog.open) {
    deleteConfirmDialog.showModal();
  }
}

/**
 * 確認後にチェック済みファイルの削除を開始する。
 */
function confirmDelete() {
  deleteConfirmDialog.close();
  // 定数: 削除対象のパス一覧。
  const paths = Array.from(checkedPaths);
  if (paths.length === 0) {
    return;
  }
  startDuplicateJob(
    "/api/duplicates/delete",
    { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paths }) },
    "ファイルの削除を開始しています…",
    "ファイルの削除",
  );
}

/**
 * 削除用チェックボックスの変更をチェック済み集合へ反映する。
 */
function handleResultListChange(event) {
  // 定数: 変更されたチェックボックス。
  const checkbox = event.target.closest("[data-check-index]");
  if (!checkbox) {
    return;
  }
  // 定数: チェックボックスに対応する結果。
  const result = currentResults[Number(checkbox.dataset.checkIndex)];
  if (!result) {
    return;
  }
  if (checkbox.checked) {
    checkedPaths.add(result.path);
  } else {
    checkedPaths.delete(result.path);
  }
  syncDeleteButton();
}

/**
 * ページ再読み込み後も実行中の重複処理をモーダルへ復元する。
 */
async function restoreDuplicateStatus() {
  try {
    // 定数: 復元する重複処理状態の応答。
    const response = await fetch("/api/duplicates/status", { cache: "no-store" });
    // 定数: 復元する重複処理状態のJSONデータ。
    const payload = await response.json();
    if (!response.ok || payload.status !== "running") {
      return;
    }
    openDuplicateDialog("処理中です…");
    renderDuplicateStatus(payload);
    pollDuplicateStatus();
  } catch {
    return;
  }
}

/**
 * サーバーから届いた更新状態と新しいログをモーダルへ反映する。
 */
function renderIndexStatus(payload) {
  // 定数: サーバーから受け取った処理済み件数。
  const processed = Number(payload.processed) || 0;
  // 定数: 更新対象となるファイル件数。
  const total = Number(payload.total) || 0;
  // 定数: 更新が終了状態かどうか。
  const isFinished = payload.status !== "running" && payload.status !== "idle";
  // 定数: 登録前の変更確認中かどうか（変更確認中は確認の進み具合を表示する）。
  const isChecking = payload.status === "running" && payload.phase === "check";
  // 定数: 今の工程で数える件数（変更確認中は確認済み、登録中は登録・飛ばし済み）。
  const count = isChecking ? Number(payload.checked) || 0 : processed;
  // 定数: 今の工程の進捗率。
  const percent = total > 0 ? Math.floor((count / total) * 100) : isFinished ? 100 : 0;
  // 定数: 件数の前に付ける工程名。
  const phaseLabel = isChecking ? "変更確認 " : payload.status === "running" ? "登録 " : "";

  indexProgress.value = Math.min(100, percent);
  indexProgressCount.textContent = `${phaseLabel}${count} / ${total}件`;
  indexProgressPercent.textContent = `${Math.min(100, percent)}%`;
  indexCurrentFile.textContent = payload.current_file
    ? `${isChecking ? "確認中" : "処理中"}: ${payload.current_file}`
    : "";
  isIndexing = payload.status === "running";
  syncActionButtons();

  if (payload.status === "running") {
    indexDialogStatus.textContent = "インデックスを更新しています…";
  } else if (payload.status === "completed_with_errors") {
    indexDialogStatus.textContent = "更新は完了しました。一部ファイルでエラーが発生しました。";
  } else if (payload.status === "completed") {
    indexDialogStatus.textContent = "インデックスの更新が完了しました。";
  } else if (payload.status === "failed") {
    indexDialogStatus.textContent = payload.error || "インデックスの更新に失敗しました。";
  }

  indexDialogClose.hidden = !isFinished;
  displayedIndexLogCount = appendStatusLogs(indexLog, payload, displayedIndexLogCount);
}

/**
 * 更新状態を取得し、処理中なら次の状態確認を予約する。
 */
async function pollIndexStatus() {
  try {
    // 定数: 更新状態取得APIの応答。
    const response = await fetch(`/api/index/status?since=${displayedIndexLogCount}`, { cache: "no-store" });
    // 定数: 更新状態とログのJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "更新状態を取得できませんでした。");
    }
    renderIndexStatus(payload);
    if (payload.status === "running") {
      window.setTimeout(pollIndexStatus, 500);
    }
  } catch (error) {
    // 定数: 進捗状態を取得できないときの表示文。
    const message = error instanceof Error ? error.message : "更新状態を取得できませんでした。";
    indexDialogStatus.textContent = message;
    if (isIndexing) {
      window.setTimeout(pollIndexStatus, 1000);
    }
  }
}

/**
 * 差分更新を開始し、完了まで進捗状態を取得する。
 */
async function startIndexUpdate() {
  if (isSearching || isIndexing || isDuplicateRunning) {
    return;
  }
  if (!indexDialog.open) {
    indexDialog.showModal();
  }
  indexLog.replaceChildren();
  displayedIndexLogCount = 0;
  indexProgress.value = 0;
  indexProgressCount.textContent = "0 / 0件";
  indexProgressPercent.textContent = "0%";
  indexCurrentFile.textContent = "";
  indexDialogStatus.textContent = "インデックス更新を開始しています…";
  indexDialogClose.hidden = true;
  isIndexing = true;
  syncActionButtons();

  try {
    // 定数: 更新開始APIの応答。
    const response = await fetch("/api/index", { method: "POST" });
    // 定数: 更新開始APIのJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || "インデックス更新を開始できませんでした。");
    }
    pollIndexStatus();
  } catch (error) {
    // 定数: 更新開始に失敗したときの表示文。
    const message = error instanceof Error ? error.message : "インデックス更新を開始できませんでした。";
    isIndexing = false;
    syncActionButtons();
    indexDialogStatus.textContent = message;
    indexDialogClose.hidden = false;
    // 定数: モーダルへ追加する開始エラー項目。
    const logItem = document.createElement("li");
    logItem.dataset.level = "error";
    logItem.textContent = message;
    indexLog.append(logItem);
  }
}

/**
 * ページ再読み込み後も実行中の更新状態をモーダルへ復元する。
 */
async function restoreIndexStatus() {
  try {
    // 定数: 復元する更新状態の応答。
    const response = await fetch("/api/index/status", { cache: "no-store" });
    // 定数: 復元する更新状態とログのJSONデータ。
    const payload = await response.json();
    if (!response.ok) {
      return;
    }
    displayedIndexLogCount = 0;
    renderIndexStatus(payload);
    if (payload.status === "running") {
      if (!indexDialog.open) {
        indexDialog.showModal();
      }
      pollIndexStatus();
    }
  } catch {
    return;
  }
}

/**
 * 更新中は進捗モーダルを閉じないようにする。
 */
function handleIndexDialogCancel(event) {
  if (isIndexing) {
    event.preventDefault();
  }
}

/**
 * 更新完了後に進捗モーダルを閉じる。
 */
function closeIndexDialog() {
  indexDialog.close();
}

/**
 * ファイル選択ダイアログで選んだファイルを一覧へ追加する。
 */
function handleFileSelection() {
  addFiles(fileInput.files);
  fileInput.value = "";
}

/**
 * ドロップされたファイルを一覧へ追加する。
 */
function handleDrop(event) {
  event.preventDefault();
  dropZone.classList.remove("is-dragging");
  addFiles(event.dataTransfer.files);
}

/**
 * ファイル一覧内の削除ボタン操作を処理する。
 */
function handleFileListClick(event) {
  const removeButton = event.target.closest("[data-remove-file-id]");
  if (removeButton) {
    removeFile(Number(removeButton.dataset.removeFileId));
  }
}

/**
 * ドロップ中の見た目を更新する。
 */
function handleDragOver(event) {
  event.preventDefault();
  dropZone.classList.add("is-dragging");
}

/**
 * ファイルが領域から離れたときにドロップ中の見た目を戻す。
 */
function handleDragLeave(event) {
  if (!dropZone.contains(event.relatedTarget)) {
    dropZone.classList.remove("is-dragging");
  }
}

chooseFilesButton.addEventListener("click", function openFilePicker() {
  fileInput.click();
});
fileInput.addEventListener("change", handleFileSelection);
dropZone.addEventListener("dragover", handleDragOver);
dropZone.addEventListener("dragleave", handleDragLeave);
dropZone.addEventListener("drop", handleDrop);
fileList.addEventListener("click", handleFileListClick);
searchButton.addEventListener("click", runSearch);
resultList.addEventListener("click", handleResultListClick);
previewClose.addEventListener("click", closePreviewDialog);
previewDialog.addEventListener("close", handlePreviewDialogClose);
indexButton.addEventListener("click", startIndexUpdate);
indexDialogClose.addEventListener("click", closeIndexDialog);
indexDialog.addEventListener("cancel", handleIndexDialogCancel);
queryText.addEventListener("paste", handleQueryPaste);
previewStar.addEventListener("click", function togglePreviewStar() {
  if (previewResult) {
    toggleStar(previewResult);
  }
});
starListToggle.addEventListener("click", function toggleStarList() {
  setStarListMode(!isStarListMode);
});
detailClose.addEventListener("click", function closeDetailDialog() {
  detailDialog.close();
});
resultList.addEventListener("change", handleResultListChange);
duplicateButton.addEventListener("click", startDuplicateGrouping);
duplicateDialogClose.addEventListener("click", function closeDuplicateDialog() {
  duplicateDialog.close();
});
duplicateDialog.addEventListener("cancel", function preventDuplicateDialogCancel(event) {
  if (isDuplicateRunning) {
    event.preventDefault();
  }
});
deleteConfirmCancel.addEventListener("click", function cancelDelete() {
  deleteConfirmDialog.close();
});
deleteConfirmOk.addEventListener("click", confirmDelete);
restoreIndexStatus();
restoreDuplicateStatus();
loadStars();

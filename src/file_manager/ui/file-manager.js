"use strict";

// HTMLに書いたアイコン（data-icon）へMaterial Symbolsのパスを入れる（icons.js）。
hydrateIcons();

// 定数: 画面要素。
const elements = {
  deleteButton: document.getElementById("delete-button"),
  copyButton: document.getElementById("copy-button"),
  moveButton: document.getElementById("move-button"),
  destinationButton: document.getElementById("destination-button"),
  destMenu: document.getElementById("dest-menu"),
  bookmarkButton: document.getElementById("bookmark-button"),
  bookmarkMenu: document.getElementById("bookmark-menu"),
  bookmarkDialog: document.getElementById("bookmark-dialog"),
  bookmarkTitle: document.getElementById("bookmark-title"),
  bookmarkName: document.getElementById("bookmark-name"),
  bookmarkInfo: document.getElementById("bookmark-info"),
  bookmarkDelete: document.getElementById("bookmark-delete"),
  bookmarkOk: document.getElementById("bookmark-ok"),
  backButton: document.getElementById("back-button"),
  viewButton: document.getElementById("view-button"),
  listThumbScaleButton: document.getElementById("list-thumb-scale-button"),
  toolMenuButton: document.getElementById("tool-menu-button"),
  toolMenu: document.getElementById("tool-menu"),
  copyUrlButton: document.getElementById("copy-url-button"),
  syncButton: document.getElementById("sync-button"),
  transferDialog: document.getElementById("transfer-dialog"),
  transferTitle: document.getElementById("transfer-title"),
  transferMessage: document.getElementById("transfer-message"),
  transferList: document.getElementById("transfer-list"),
  transferOk: document.getElementById("transfer-ok"),
  breadcrumb: document.getElementById("breadcrumb"),
  status: document.getElementById("status"),
  syncToast: document.getElementById("sync-toast"),
  syncToastMessage: document.getElementById("sync-toast-message"),
  syncToastErrors: document.getElementById("sync-toast-errors"),
  syncToastClose: document.getElementById("sync-toast-close"),
  errorToast: document.getElementById("error-toast"),
  errorToastMessage: document.getElementById("error-toast-message"),
  errorToastClose: document.getElementById("error-toast-close"),
  selectAll: document.getElementById("select-all"),
  body: document.getElementById("file-body"),
  rowMenu: document.getElementById("row-menu"),
  confirmDialog: document.getElementById("confirm-dialog"),
  confirmMessage: document.getElementById("confirm-message"),
  confirmList: document.getElementById("confirm-list"),
  repairDialog: document.getElementById("repair-dialog"),
  repairMessage: document.getElementById("repair-message"),
  renameDialog: document.getElementById("rename-dialog"),
  renameInput: document.getElementById("rename-input"),
  infoDialog: document.getElementById("info-dialog"),
  folderPickerDialog: document.getElementById("folder-picker-dialog"),
  folderPickerTitle: document.getElementById("folder-picker-title"),
  folderPickerTree: document.getElementById("folder-picker-tree"),
  infoBody: document.getElementById("info-body"),
  searchButton: document.getElementById("search-button"),
  searchDialog: document.getElementById("search-dialog"),
  searchClose: document.getElementById("search-close"),
  searchForm: document.getElementById("search-form"),
  searchInput: document.getElementById("search-input"),
  searchScope: document.getElementById("search-scope"),
  searchFilesButton: document.getElementById("search-files-button"),
  searchFilesInput: document.getElementById("search-files-input"),
  searchFilesList: document.getElementById("search-files-list"),
  searchAdvanced: document.getElementById("search-advanced"),
  searchKeyEnabled: document.getElementById("search-key-enabled"),
  searchKeyList: document.getElementById("search-key-list"),
  searchThreshold: document.getElementById("search-threshold"),
  searchSubmit: document.getElementById("search-submit"),
  searchProgress: document.getElementById("search-progress"),
  folderPickerRoot: document.getElementById("folder-picker-root"),
  searchTabs: document.getElementById("search-tabs"),
  searchResultStatus: document.getElementById("search-result-status"),
  searchResultSpinner: document.getElementById("search-result-spinner"),
  searchResultMessage: document.getElementById("search-result-message"),
  repairBatchButton: document.getElementById("repair-batch-button"),
  splitBatchButton: document.getElementById("split-batch-button"),
  duplicatesButton: document.getElementById("duplicates-button"),
  duplicatesDialog: document.getElementById("duplicates-dialog"),
  duplicatesMessage: document.getElementById("duplicates-message"),
  duplicatesList: document.getElementById("duplicates-list"),
  duplicatesOk: document.getElementById("duplicates-ok"),
  similarGroupsButton: document.getElementById("similar-groups-button"),
  similarGroupsDialog: document.getElementById("similar-groups-dialog"),
  similarGroupsMessage: document.getElementById("similar-groups-message"),
  settingsButton: document.getElementById("settings-button"),
  settingsDialog: document.getElementById("settings-dialog"),
  splitDialog: document.getElementById("split-dialog"),
  splitMessage: document.getElementById("split-message"),
};

// 定数: 検索（ファイル名・内容）と類似検索を表すURLのハッシュの先頭。
const SEARCH_HASH = "#search?";
const SIMILAR_HASH = "#similar?";
const SIMILAR_GROUPS_HASH = "#similar-groups";
const SHARED_GROUPS_HASH = `${SIMILAR_GROUPS_HASH}?`;
// 定数: 検索結果のタブ（すべて・ファイル名・内容）。
const SEARCH_TABS = ["all", "name", "content"];
// 定数: URLから復元する検索結果の並べ替え列。
const SEARCH_SORT_KEYS = ["starred", "name", "mtime", "kind", "size"];
// 状態: 一覧の読込順と、共有前に完了を待つ内容検索。
let viewLoadVersion = 0;
// 状態: 表示中の内容検索。表示が変わったら問い合わせを止める。
let contentSearchRequest = null;
let pendingContentResults = null;

// 関数: 検索・類似検索の表示か。
function isSearchMode(mode = state.mode) {
  return mode === "search" || mode === "similar";
}

// 定数: 全ファイル一覧を表すURLのハッシュ。
const ALL_HASH = "#all";
// 定数: ゴミ箱をファイル一覧に表示するURLのハッシュ。
const TRASH_HASH = "#trash";
// 定数: ★の段階の上限（null＝なし、0＝★、1〜10＝数字）。
const MAX_STAR_LEVEL = 10;
// 定数: ★と排他的な検索の見本マーク。
const SEARCH_KEY_LEVEL = MAX_STAR_LEVEL + 1;
// 定数: 各表示の初期の並べ替え（★一覧は★を付けた新しい順）。
const DEFAULT_SORT = { name: { key: "name", direction: "asc" }, stars: { key: "starred", direction: "desc" } };
// 定数: 名前の比較（数字は数として比べる。9万件超の並べ替えでも速いよう使い回す）。
const NAME_COLLATOR = new Intl.Collator(nookLanguage, { numeric: true });


// 関数: 項目の★の段階を返す（null＝なし、0＝★、1〜10＝数字）。
function starLevelOf(entry) {
  return entry?.starred ? entry.star_level ?? 0 : null;
}

// 関数: ★の段階の表記（☆・★・★1〜★10）。
function starLevelText(level) {
  if (level === null) return "☆";
  if (level === SEARCH_KEY_LEVEL) return "🗝️";
  return level === 0 ? "★" : `★${level}`;
}


// 定数: 宛先フォルダーの保存キー（端末のブラウザ）。
const DESTINATION_KEY = "explorer-destination";

// 関数: 保存済みの宛先を読む（読めなければ未指定）。
function loadDestination() {
  try {
    return localStorage.getItem(DESTINATION_KEY) || "";
  } catch {
    return "";
  }
}

// 定数: 一覧とサムネイル列で使う表示の保存キーとグリッドの種類。
const VIEW_MODE_KEY = "explorer-view-mode";
const LIST_THUMB_SCALE_KEY = "explorer-list-thumb-scale";
const GRID_THUMB_VARIANT = "grid3";

// 関数: 保存値を読み、旧2×2設定を3×3へ引き継ぐ。
function loadThumbnailPreference(key) {
  let saved = null;
  try {
    saved = localStorage.getItem(key);
    if (saved === "grid2") localStorage.setItem(key, GRID_THUMB_VARIANT);
  } catch {
    // 保存できない環境でも、読めた設定は画面に反映する。
  }
  return saved === "grid2" ? GRID_THUMB_VARIANT : saved;
}

// 状態: 表示中の階層・一覧・選択・宛先・並べ替え。
const state = {
  viewMode: loadThumbnailPreference(VIEW_MODE_KEY) || "list",
  mode: "folder",
  path: "",
  lastFolderPath: "",
  entries: [],
  // 状態: 類似グループを開始した画面のハッシュと比較結果。通常表示はnull。
  similarGroups: null,
  returningFromSimilarGroups: false,
  rootNames: [],
  checked: new Set(),
  // Shift＋クリックの範囲選択の起点（最後に普通クリック・Ctrl＋クリック・□を押した項目）。
  anchor: "",
  // コピー・移動の宛先フォルダー（仮想パス、端末のブラウザに保存）。
  destination: loadDestination(),
  sort: { ...DEFAULT_SORT.name },
  menuEntry: null,
  // ︙メニューを開いた項目が複数選択の中なら、「修復」で一括修復する選択（それ以外はnull）。
  menuRepairPaths: null,
  sorted: [],
  renderLimit: 0,
  // 戻ったとき・プレビューを閉じたときに強調する行のパス（チェックとは別）。
  highlight: "",
  // ファイルマネージャー内の履歴の位置（戻る・進むボタンの押せる・押せないに使う）。
  historyIndex: 0,
  // 検索の条件（検索語・範囲・類似検索の元ファイル）。
  search: { q: "", scope: "", path: "" },
  // 検索結果のタブと、ファイル名・内容それぞれの結果。内容は後から届く（loading・done・error）。
  searchTab: "all",
  nameEntries: [],
  contentEntries: [],
  contentStatus: "done",
  contentProgress: null,
  nameSearchFailed: false,
  nameTruncated: false,
  // 検索結果で列見出しの並べ替えを使ったか（使うまでは内容をスコア順に並べる）。
  searchSorted: false,
  // 内容検索の応答の取り違えを防ぐ番号。
  searchToken: 0,
  // 所在フォルダーを開いた後に強調する行。
  pendingHighlight: "",
};

// 定数: 一度に描く行数（ファイルが多いフォルダーで画面が止まらないよう少しずつ足す）。
const RENDER_CHUNK = 200;
// 定数: スピナーを出すまでの待ち時間（ミリ秒）。
const SPINNER_DELAY = 300;
// 定数: サムネイルを同時に読み込む数。
const THUMB_CONCURRENCY = 2;
// 状態: 通信中の処理名とスピナー表示タイマー。
const busyRequests = new Map();
let spinnerTimer = null;
// 定数: 中央のスピナーと、比較検索の実行中だけ表示する中止ボタン。
const spinner = document.getElementById("spinner");
const spinnerTrigger = document.getElementById("spinner-trigger");
const spinnerStatus = document.getElementById("spinner-status");
// 定数: 中央スピナーの処理名と、ホバーまたはタップで出す件数。
const spinnerLabel = document.getElementById("spinner-label");
const spinnerCount = document.getElementById("spinner-count");
const cancelComparisonButton = document.getElementById("cancel-comparison");
// 状態: 現在のタブから実行中の検索または同一ファイルの削除。
let activeComparison = null;
// 定数: 中止ボタンの進捗を問い合わせる間隔。
const COMPARISON_PROGRESS_INTERVAL = 500;
// 定数: ファイル操作や内容検索の進捗を問い合わせる間隔。
const REQUEST_PROGRESS_INTERVAL = 500;
// 関数: HTTPのLAN接続でも使える乱数で処理IDを作る。
function newOperationId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), (value) => value.toString(16).padStart(8, "0")).join("");
}
// 定数: 操作ごとの対象パス配列のキー。
const FILE_OPERATION_PATH_KEYS = new Map([
  ["/api/delete", "paths"], ["/api/paste", "sources"], ["/api/move", "sources"], ["/api/trash/empty", "ids"],
]);

// 定数: 件数を取得できないAPI通信でも、中央に何を処理しているかを出す。
const API_PROGRESS_LABELS = {
  "/api/all": nookText("全ファイル一覧を読み込み中"), "/api/list": nookText("フォルダーを読み込み中"),
  "/api/roots": nookText("共有フォルダーを確認中"), "/api/locate": nookText("所在を確認中"),
  "/api/info": nookText("ファイルの詳細を読み込み中"), "/api/stars": nookText("★を確認中"),
  "/api/comic": nookText("プレビューを読み込み中"), "/api/comic/page": nookText("ページを読み込み中"),
  "/api/delete": nookText("ファイルを削除中"), "/api/paste": nookText("ファイルをコピー中"), "/api/move": nookText("ファイルを移動中"),
  "/api/trash/empty": nookText("ゴミ箱を空にしています"), "/api/undo": nookText("ファイル操作を取り消し中"),
  "/api/trash/restore": nookText("復元中"),
  "/api/rename": nookText("名前を変更中"), "/api/mkdir": nookText("フォルダーを追加中"), "/api/open-windows": nookText("エクスプローラーで開く準備中"),
  "/api/search/name": nookText("ファイル名を検索中"), "/api/search/shared-groups": nookText("類似グループを読み込み中"),
  "/api/search/shared-results": nookText("検索結果を読み込み中"), "/api/thumb/detail": nookText("ファイル情報を確認中"),
  "/api/video/repairable": nookText("動画を確認中"), "/api/video/repair": nookText("動画を修復中"),
  "/api/event-trimmer": nookText("Eventトリマーを更新中"),
};

// 関数: 総数が分かっている工程だけ、実際の件数と割合を添える。
function progressLabel(label, progress, unit = "") {
  if (!Number.isFinite(progress?.total) || progress.total <= 0 || !Number.isFinite(progress.done)) return label;
  const { done, total } = progress;
  const percent = Math.max(0, Math.min(100, Math.floor(done * 100 / total)));
  return `${label} ${done.toLocaleString(nookLanguage)}/${total.toLocaleString(nookLanguage)}${unit}（${percent}%）`;
}

// 関数: 中央のスピナーに表示する読み上げ用テキストとヒントを揃える。
function renderBusyProgress() {
  const requests = [...busyRequests.values()];
  const labels = [...new Set(requests.map(({ label }) => label))];
  const status = activeComparison ? comparisonProgressLabel(activeComparison) : labels.join("・");
  const message = status || nookText("読み込み中");
  const counts = activeComparison ? [] : requests.flatMap(({ label, progress }) => {
    if (!Number.isFinite(progress?.total) || progress.total <= 0 || !Number.isFinite(progress.done)) return [];
    const { done, total } = progress;
    const count = `${done}/${total}(${Math.floor(done * 100 / total)}%)`;
    return [requests.length > 1 ? `${label} ${count}` : count];
  });
  const detail = counts.join("・");
  if (spinnerLabel.textContent !== message) spinnerLabel.textContent = message;
  if (spinnerCount.textContent !== detail) spinnerCount.textContent = detail;
  spinnerCount.hidden = !detail;
  spinnerTrigger.setAttribute("aria-label", detail ? `${message} ${detail}` : message);
}

// 関数: 0.3秒を超えた通信だけをモーダル表示し、最後の通信が完了したら閉じる。
function beginBusy(busy) {
  const request = Symbol();
  busyRequests.set(request, busy);
  renderBusyProgress();
  if (!spinnerTimer && !spinner.open) {
    spinnerTimer = setTimeout(() => {
      spinnerTimer = null;
      spinner.hidden = false;
      spinner.showModal();
      if (!cancelComparisonButton.hidden) cancelComparisonButton.focus({ preventScroll: true });
    }, SPINNER_DELAY);
  }
  return () => {
    busyRequests.delete(request);
    if (busyRequests.size) {
      renderBusyProgress();
      return;
    }
    clearTimeout(spinnerTimer);
    spinnerTimer = null;
    spinnerStatus.classList.remove("is-visible");
    if (spinner.open) spinner.close();
    spinner.hidden = true;
  };
}

// イベント: 通信待ちはEscで閉じず、対応する処理だけ専用の中止ボタンを使う。
spinner.addEventListener("cancel", (event) => event.preventDefault());

// 関数: モーダルの外と中央スピナーに向けたスクロール・スワイプを止める。
function guardModalScroll(event) {
  if (!document.querySelector("dialog[open]")) return;
  const dialog = event.target.closest?.("dialog[open]");
  const active = document.activeElement?.closest("dialog[open]") ?? (spinner.open ? spinner : null);
  if (dialog && dialog !== spinner && (!active || active === dialog)) {
    const point = event.touches?.[0] ?? event;
    if (event.target !== dialog || !Number.isFinite(point.clientX)) return;
    const bounds = dialog.getBoundingClientRect();
    if (point.clientX >= bounds.left && point.clientX <= bounds.right
        && point.clientY >= bounds.top && point.clientY <= bounds.bottom) return;
  }
  event.preventDefault();
}

// イベント: iOSで指を置いた後も止められるよう、常に捕捉段階で待ち受ける。
for (const type of ["wheel", "touchmove"]) {
  window.addEventListener(type, guardModalScroll, { capture: true, passive: false });
}
window.addEventListener("keydown", (event) => {
  if (event.target === cancelComparisonButton && event.key === " ") return;
  if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) {
    guardModalScroll(event);
  }
}, { capture: true });

// 関数: 仮想パスをURLのハッシュへ変換する。
function pathToHash(path) {
  return "#/" + (path ? path.split("/").map(encodeURIComponent).join("/") : "");
}

// 定数: スマホの長押し（ボタンの別の操作）とみなす時間（ミリ秒）。
const SECONDARY_LONG_PRESS = 500;
// 状態: 長押しの待ち（同時に1つだけ）。指を離したら、どのボタンの上でも取りやめる。
let secondaryPressTimer = null;

// 関数: 長押しの待ちをやめる。
function cancelSecondaryPress() {
  clearTimeout(secondaryPressTimer);
  secondaryPressTimer = null;
}
document.addEventListener("pointerup", cancelSecondaryPress, true);
document.addEventListener("pointercancel", cancelSecondaryPress, true);

// 関数: ボタンに別の操作を付ける。スマホは長押し、PCは右クリック（マウスの長押しは普通のクリックのまま）。
// ボタンが薄い（aria-disabled）ときも動く。発動した直後のclickは止める。
function attachSecondaryPress(button, onPress) {
  let lastPointerType = "";
  let fired = false;
  button.addEventListener("pointerdown", (event) => {
    lastPointerType = event.pointerType;
    fired = false;
    if (event.pointerType === "mouse") return;
    cancelSecondaryPress();
    secondaryPressTimer = setTimeout(() => {
      secondaryPressTimer = null;
      fired = true;
      navigator.vibrate?.(20);
      onPress(button);
    }, SECONDARY_LONG_PRESS);
  });
  button.addEventListener("pointerleave", cancelSecondaryPress);
  button.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    // タッチの長押しで端末が出すcontextmenuは無視する（長押しの待ちで発動する）。
    if (lastPointerType && lastPointerType !== "mouse") return;
    onPress(button);
  });
  button.addEventListener(
    "click",
    (event) => {
      if (!fired) return;
      fired = false;
      event.preventDefault();
      event.stopImmediatePropagation();
    },
    true,
  );
}

// 関数: ボタンを薄く見せる（disabledにすると長押し・右クリックが届かないため aria-disabled を使う）。
function setSoftDisabled(button, disabled) {
  button.setAttribute("aria-disabled", String(disabled));
  button.classList.toggle("is-disabled", disabled);
}

// 関数: 薄いボタンか。
function isSoftDisabled(button) {
  return button.getAttribute("aria-disabled") === "true";
}

// 関数: 検索のハッシュを作る（scopeは範囲の仮想パス、空なら全体）。
function searchHash(q, scope) {
  return SEARCH_HASH + new URLSearchParams({ q, scope }).toString();
}

// 関数: 類似検索のハッシュを作る。
function similarHash(path, scope) {
  return SIMILAR_HASH + new URLSearchParams({ path, scope }).toString();
}

// 関数: 類似グループを表示するハッシュか。旧形式も処理する。
function isSimilarGroupsHash(hash = location.hash) {
  return hash === SIMILAR_GROUPS_HASH || hash.startsWith(SHARED_GROUPS_HASH);
}

// 関数: URLのハッシュを表示モードと仮想パスへ戻す。検索ではpathにハッシュ全体（表示の識別用）を入れる。
function parseHash() {
  if (location.hash === TRASH_HASH) return { mode: "trash", path: TRASH_HASH };
  if (location.hash.startsWith(TAGS_HASH)) {
    return { mode: "tags", path: location.hash, tagFilters: activeTagFilters(), tagScope: activeTagScope() };
  }
  if (location.hash === ALL_HASH || location.hash.startsWith(`${ALL_HASH}?`)) {
    const allScope = new URLSearchParams(location.hash.slice(ALL_HASH.length + 1)).get("scope") ?? "";
    return { mode: "all", path: location.hash, allScope };
  }
  if (isSimilarGroupsHash()) return { mode: "similarGroups", path: location.hash };
  const starMatch = location.hash.match(/^#stars(?:\/(\d+))?$/);
  if (starMatch && Number(starMatch[1] || 0) <= SEARCH_KEY_LEVEL) {
    return { mode: "stars", path: location.hash, starLevel: Number(starMatch[1] || 0) };
  }
  for (const [prefix, mode] of [[SEARCH_HASH, "search"], [SIMILAR_HASH, "similar"]]) {
    if (location.hash.startsWith(prefix)) {
      const params = new URLSearchParams(location.hash.slice(prefix.length));
      return {
        mode,
        path: location.hash,
        sharedSearchId: params.get("id") ?? params.get("share"),
        search: {
          q: params.get("q") || "", scope: params.get("scope") || "", path: params.get("path") || "",
          result: params.has("reference") ? "reference" : params.get("result") || "",
        },
      };
    }
  }
  const raw = location.hash.replace(/^#\/?/, "");
  if (!raw) return { mode: "folder", path: "" };
  try {
    return { mode: "folder", path: raw.split("/").map(decodeURIComponent).join("/") };
  } catch {
    return { mode: "folder", path: "" };
  }
}

// 関数: 実行中の処理が終わるまで、サーバーの最新の進捗を取得する。
function watchProgress(url, update) {
  const controller = new AbortController();
  let timer = setTimeout(poll, REQUEST_PROGRESS_INTERVAL);

  // 関数: 前回の取得を終えてから次の取得を予約する。
  async function poll() {
    try {
      const response = await fetch(url, { signal: controller.signal });
      if (response.ok) {
        const { progress } = await response.json();
        if (!controller.signal.aborted && progress) {
          update(progress);
        }
      }
    } catch {
      // 進捗の取得に失敗しても処理自体は続く。
    }
    if (!controller.signal.aborted) timer = setTimeout(poll, REQUEST_PROGRESS_INTERVAL);
  }

  return () => {
    clearTimeout(timer);
    controller.abort();
  };
}

// 関数: API呼び出し。エラー応答は例外にする。
async function callApi(url, body, { background = false } = {}) {
  const path = url.split("?", 1)[0];
  const group = state.similarGroups?.id;
  const targets = body?.[FILE_OPERATION_PATH_KEYS.get(path)];
  const progress = !background && Array.isArray(targets) && targets.length ? { done: 0, total: targets.length } : null;
  const busy = { label: API_PROGRESS_LABELS[path] ?? nookText("読み込み中"), progress };
  // HTTPのLAN接続でも利用できる乱数で、処理ごとのIDを作る。
  const progressId = progress && newOperationId();
  if (progressId) body = { ...body, progress_id: progressId };
  const options = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  let response;
  let data = {};
  const endBusy = background ? null : beginBusy(busy);
  const stopProgress = progressId ? watchProgress(`/api/file-operations/status?${new URLSearchParams({ id: progressId })}`, (value) => {
    busy.progress = value;
    renderBusyProgress();
  }) : null;
  try {
    response = await fetch(url, options);
    try {
      data = await response.json();
    } catch {
      data = {};
    }
  } finally {
    stopProgress?.();
    endBusy?.();
  }
  if (!response.ok) throw new Error(nookMessage(data.error) || nookText`通信エラー (${response.status})`);
  if (data.undo) rememberUndo({ ...data.undo, group });
  return data;
}

// 定数: 状態表示を出しておく時間（ミリ秒）。エラーは長め。
const TOAST_DURATION = 2000;
const TOAST_ERROR_DURATION = 5000;
// 状態: 状態表示を消すタイマー。
let toastTimer = null;

// 関数: 状態表示を画面下に一時的に出して消す。
function showStatus(message, isError = false) {
  // エラーは自動で消さず、✖で閉じるまで出す（続けて起きたら最新に置き換える）。
  if (isError) {
    elements.errorToastMessage.textContent = message;
    elements.errorToast.hidden = false;
    return;
  }
  clearTimeout(toastTimer);
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
  elements.status.hidden = false;
  toastTimer = setTimeout(() => (elements.status.hidden = true), isError ? TOAST_ERROR_DURATION : TOAST_DURATION);
}

// 関数: URLをクリップボードに書き込み、成功したかを返す。
async function copyUrl(url) {
  let copied = false;
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(url);
      copied = true;
    } catch {
      // クリップボードAPIを使えない場合は、下の選択コピーを試す。
    }
  }

  if (!copied) {
    // LANのHTTP接続でも使えるよう、一時的な入力欄からコピーする。
    const focused = document.activeElement;
    const field = document.createElement("textarea");
    field.value = url;
    field.readOnly = true;
    field.style.position = "fixed";
    field.style.inset = "0 auto auto 0";
    field.style.opacity = "0";
    document.body.append(field);
    try {
      field.select();
      field.setSelectionRange(0, url.length);
      copied = document.execCommand("copy");
    } catch {
      copied = false;
    } finally {
      field.remove();
      focused?.focus?.({ preventScroll: true });
    }
  }

  return copied;
}

// 関数: 現在のURLをコピーする。検索中なら結果の保存を待つ。
async function copyCurrentUrl() {
  const { mode, sharedSearchId } = parseHash();
  const sharingGroups = mode === "similarGroups";
  const sharingSearch = isSearchMode(mode);
  try {
    if (sharingGroups) {
      if (state.similarGroups?.hash !== location.hash) throw new Error(nookText("共有できる類似グループがありません"));
    } else if (sharingSearch) {
      if (state.path !== location.hash) throw new Error(nookText("検索結果を読み込み中です"));
      if (sharedSearchId === null && pendingContentResults) {
        const version = viewLoadVersion;
        showStatus(nookText("検索結果の保存を待っています"));
        await pendingContentResults;
        if (version !== viewLoadVersion) return;
      }
      if (!parseHash().sharedSearchId || state.search.shareUnavailable) {
        throw new Error(nookText("共有できる検索結果がありません"));
      }
    }
    const url = new URL(location.href);
    if (await copyUrl(url.href)) {
      showStatus(nookText("現在のURLをコピーしました"));
    } else if (sharingGroups || sharingSearch) {
      // 非同期の保存後にコピーが許可されない端末でも、押し直してコピーできるようにする。
      const dialog = document.getElementById("shared-url-dialog");
      const field = document.getElementById("shared-url-input");
      field.value = url.href;
      dialog.showModal();
      field.select();
    } else {
      showStatus(nookText("現在のURLをコピーできませんでした"), true);
    }
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 定数: 種類アイコン（Material Symbolsの塗り版）。フォルダー・動画・画像だけSVGで出す。
const KIND_ICON_NAMES = {
  folder: "folder_fill",
  video: "movie_fill",
  image: "image_fill",
};
// 定数: 拡張子から種類アイコンを決める対応表。
const KIND_BY_EXTENSION = {
  ...Object.fromEntries(["mp4", "mov", "mkv", "avi", "webm"].map((item) => [item, "video"])),
  ...Object.fromEntries(["jpg", "jpeg", "png", "gif", "webp", "bmp"].map((item) => [item, "image"])),
  ...Object.fromEntries(["zip", "rar", "7z", "cbz", "cbr"].map((item) => [item, "archive"])),
  pdf: "pdf",
  txt: "text",
};

// 関数: 項目の大まかな種類（folder・video・image・archive・pdf・text・other）を返す。
function entryKind(entry) {
  if (entry.is_dir) return "folder";
  return KIND_BY_EXTENSION[entry.name.split(".").pop().toLowerCase()] || "other";
}

// 定数: 拡張子別の種類アイコン（file-icon-vectors、MIT。vendor/file-icons）がある拡張子。ないものは汎用（blank）。
const FILE_ICON_EXTENSIONS = new Set(["7z", "aac", "ai", "apk", "avi", "bat", "bmp", "bz2", "cfg", "conf", "css", "csv", "db", "dmg", "doc", "docx", "eps", "epub", "exe", "flac", "flv", "gif", "gz", "heic", "htm", "html", "ico", "ini", "iso", "jpeg", "jpg", "js", "json", "log", "m4a", "md", "mid", "mkv", "mobi", "mov", "mp3", "mp4", "msi", "ods", "odt", "ogg", "otf", "pdf", "png", "ppt", "pptx", "ps1", "psd", "py", "rar", "raw", "rtf", "sh", "sql", "sqlite", "svg", "tar", "tgz", "tif", "tiff", "torrent", "ts", "tsv", "ttf", "txt", "wav", "webm", "webp", "wma", "wmv", "woff", "xls", "xlsx", "xml", "yaml", "yml", "zip"]);
// 定数: SVGの種類アイコンにする種類（フォルダー・動画・画像）。
const LINE_ICON_KINDS = new Set(["folder", "video", "image"]);

// 関数: 種類アイコンを作る。フォルダー・動画・画像はMaterialの塗りのSVG、それ以外は拡張子別の色付きアイコン画像。
function kindIcon(entry) {
  const kind = entryKind(entry);
  if (!LINE_ICON_KINDS.has(kind)) return fileTypeIcon(entry, `kind-icon file-icon kind-${kind}`);
  return createIcon(KIND_ICON_NAMES[kind], `kind-icon kind-${kind}`);
}

// 関数: 拡張子別の色付き種類アイコン画像を作る（アイコンのない拡張子は汎用）。
function fileTypeIcon(entry, className) {
  const extension = entry.name.includes(".") ? entry.name.split(".").pop().toLowerCase() : "";
  const image = document.createElement("img");
  image.className = className;
  image.src = `/vendor/file-icons/${FILE_ICON_EXTENSIONS.has(extension) ? extension : "blank"}.svg`;
  image.alt = "";
  image.setAttribute("aria-hidden", "true");
  return image;
}

// 関数: ゴミ箱の項目を読み取る場合だけ、削除マークのIDをプレビューURLに添える。
function itemReadUrl(endpoint, entry, options = {}) {
  const params = new URLSearchParams({ path: entry.path, ...options });
  if (entry.trashId) params.set("trash", entry.trashId);
  return `${endpoint}?${params}`;
}

// 関数: 一覧用サムネイルを作る。ドラッグ中は表示位置に関係なく読み込む。
function thumbImage(entry, { standalone = false, eager = false } = {}) {
  const kind = entryKind(entry);
  const extension = entry.name.split(".").pop().toLowerCase();
  const gridVariant = currentViewMode().variant || (eager && entry.is_dir ? GRID_THUMB_VARIANT : "");
  const ebook = EBOOK_EXTENSIONS.includes(extension);
  const canTile = ebook || ["video", "archive", "pdf"].includes(kind);
  const variant = standalone ? GRID_THUMB_VARIANT : gridVariant || (canTile ? listThumbVariant() : "");
  // 動画・画像・書庫・PDF・電子書籍が対象。グリッドではフォルダーにも中身を並べる。
  const folderTile = entry.is_dir && Boolean(gridVariant) && !entry.is_root;
  if (!folderTile && kind !== "video" && kind !== "image" && kind !== "pdf"
      && !COMIC_EXTENSIONS.includes(extension) && !ebook) return null;
  const image = document.createElement("img");
  image.className = "thumb";
  image.loading = eager ? "eager" : "lazy";
  image.decoding = "async";
  image.alt = "";
  // 更新日時をURLに含め、ファイルが変わったときだけ読み直させる。読み込みは見えてから順番に行う。
  const url = itemReadUrl("/api/thumb", entry, { v: entry.mtime, size: entry.size, ...(variant ? { variant } : {}) });
  image.dataset.src = kind === "pdf" && variant ? `${url}&pages=1` : url;
  if (ebook && variant && !entry.is_dir) {
    image.ebookThumbnail = { entry, columns: 3 };
  }
  if (standalone || eager) loadThumbSource(image);
  else {
    thumbObserver.observe(image);
  }
  return image;
}

// 状態: 読み込み待ちのサムネイルと、読み込み中の数。
const thumbQueue = new Set();
let thumbActive = 0;

// 関数: 電子書籍のグリッドを生成し、作れない場合は通常のサムネイルを読む。
async function loadThumbSource(image, disconnected) {
  const grid = image.ebookThumbnail;
  const src = grid ? await ebookGridThumbnail(grid.entry, grid.columns) : "";
  if (disconnected && !image.isConnected) disconnected();
  else image.src = src || image.dataset.src;
}

// 関数: 待ちのサムネイルを同時THUMB_CONCURRENCY件まで読み込む。
function pumpThumbs() {
  for (const image of thumbQueue) {
    if (thumbActive >= THUMB_CONCURRENCY) return;
    thumbQueue.delete(image);
    if (!image.isConnected) continue; // 描き直しで消えた行は読まない
    thumbActive += 1;
    const done = () => {
      thumbActive -= 1;
      pumpThumbs();
    };
    image.addEventListener("load", done, { once: true });
    image.addEventListener(
      "error",
      () => {
        // グリッドではサムネイルの代わりに種類アイコン＋名前を出す。
        const row = image.closest("tr");
        row?.classList.add("no-thumb");
        row?.classList.remove("folder-thumb");
        image.remove();
        done();
      },
      { once: true },
    );
    loadThumbSource(image, done);
    thumbObserver.unobserve(image);
  }
}

// 定数: 画面に入ったサムネイルを待ちに入れ、出たら（未読み込みなら）待ちから外す。
const thumbObserver = new IntersectionObserver(
  (records) => {
    for (const record of records) {
      const image = record.target;
      if (record.isIntersecting) thumbQueue.add(image);
      else thumbQueue.delete(image);
    }
    pumpThumbs();
  },
  { rootMargin: "100px" },
);

// 状態: 画面内の再生時間・書庫件数を、サムネイル画像とは別に取得する。
const thumbDetailQueue = new Set();
let thumbDetailActive = 0;

// 関数: 画面内のサムネイルの補足だけを、同時取得数を制限して読み込む。
function pumpThumbDetails() {
  for (const cell of thumbDetailQueue) {
    if (thumbDetailActive >= THUMB_CONCURRENCY) return;
    thumbDetailQueue.delete(cell);
    if (!cell.isConnected || !cell.dataset.detailUrl) continue;
    thumbDetailObserver.unobserve(cell);
    const url = cell.dataset.detailUrl;
    delete cell.dataset.detailUrl;
    thumbDetailActive += 1;
    fetch(url)
      .then((response) => response.ok ? response.json() : {})
      .then(({ duration, file_count }) => {
        if (!cell.isConnected || cell.parentElement.classList.contains("processed")) return;
        const label = Number.isFinite(duration) && duration > 0 ? formatVideoTime(duration)
          : Number.isInteger(file_count) && file_count >= 0 ? nookText`${file_count.toLocaleString(nookLanguage)}件` : "";
        if (label) cell.append(subLine("thumb-detail", label));
      })
      .catch(() => { /* 補足を読めない場合も一覧は操作できる。 */ })
      .finally(() => {
        thumbDetailActive -= 1;
        pumpThumbDetails();
      });
  }
}

// 定数: サムネイルがスクロールで見える位置に来たときだけ補足を待ち行列に入れる。
const thumbDetailObserver = new IntersectionObserver((records) => {
  for (const { target, isIntersecting } of records) {
    if (isIntersecting && target.dataset.detailUrl) thumbDetailQueue.add(target);
    else thumbDetailQueue.delete(target);
  }
  pumpThumbDetails();
});

// 関数: 1件ごとの結果から失敗分をまとめて表示する。
function reportResults(results, successLabel, pathLabel = lastName) {
  const failed = results.filter((result) => !result.ok);
  const succeeded = results.length - failed.length;
  if (failed.length === 0) {
    showStatus(nookText`${succeeded}件を${successLabel}しました`);
    return;
  }
  const details = failed.map((result) => `${pathLabel(result.path)}: ${nookMessage(result.error)}`).join(" / ");
  showStatus(nookText`${succeeded}件成功、${failed.length}件失敗 — ${details}`, true);
}

// 関数: 仮想パスの表示名（末尾要素、ルートは共有フォルダー名）を返す。
function lastName(path) {
  const parts = path.split("/");
  if (parts.length === 1) return state.rootNames[Number(parts[0])] || path;
  return parts[parts.length - 1];
}

// 関数: 仮想パスを「共有フォルダー名 / サブ / …」の表示へ変換する。
function displayLocation(path) {
  const parts = path.split("/");
  parts[0] = state.rootNames[Number(parts[0])] || parts[0];
  return parts.join(" / ");
}

// 定数: サイズ表記の単位（1024ごとに次の単位へ上げる）。
const SIZE_UNITS = ["B", "KB", "MB", "GB", "TB"];

// 関数: バイト数を整数・空白なしの最大5文字（例 14MB、393KB）に整形する。数字が1000以上なら次の単位へ上げる。
function formatSize(size) {
  if (size === null || size === undefined) return "";
  let value = size;
  let unit = 0;
  while (Math.round(value) >= 1000 && unit < SIZE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${Math.round(value)}${SIZE_UNITS[unit]}`;
}

// 関数: 更新日時のセルを「日付」と「時刻」の2段で作る（表形式の列幅を縮めるため）。
function modifiedCellOf(modified) {
  const element = cell("col-modified", "");
  element.title = modified || "";
  for (const part of (modified || "").split(" ").filter(Boolean)) {
    const line = document.createElement("span");
    line.className = "date-part";
    line.textContent = part;
    element.append(line);
  }
  return element;
}

// 関数: 並べ替えに使う値を返す。★列は一覧では★の段階（☆<★<1<…<10）、★一覧では★を付けた日時。
function sortValue(entry, key) {
  if (key === "starred") return state.mode === "stars" ? entry.starred_at || "" : starLevelOf(entry) ?? -1;
  return entry[key] ?? -1;
}

// 関数: フォルダーを先、ファイルを後にして指定列で並べ替える。
// 検索結果は、列見出しで並べ替えるまで本文一致、ファイル名一致、類似度の順に並べる。
function sortedEntries() {
  if (state.similarGroups !== null) return state.entries;
  if (isSearchMode() && !state.searchSorted) {
    const exact = state.entries.filter((entry) => entry.hit?.exact);
    const byName = sortEntries(state.entries.filter((entry) => entry.match === "name" && !entry.hit?.exact));
    const byScore = state.entries
      .filter((entry) => entry.match !== "name" && !entry.hit?.exact)
      .sort((left, right) => (right.score || 0) - (left.score || 0));
    return [...exact, ...byName, ...byScore];
  }
  return sortEntries(state.entries);
}

// 関数: 項目をフォルダーを先にして今の列で並べ替えた新しい配列を返す。
function sortEntries(entries) {
  const { key, direction } = state.sort;
  const factor = direction === "asc" ? 1 : -1;
  return [...entries].sort((left, right) => {
    if (left.is_dir !== right.is_dir) return left.is_dir ? -1 : 1;
    const a = sortValue(left, key);
    const b = sortValue(right, key);
    const compared =
      typeof a === "string" ? NAME_COLLATOR.compare(a, b) : a - b;
    return compared * factor;
  });
}

// 関数: パンくずを描画する。
function renderBreadcrumb() {
  // パスの入力中は描き直さない（同期などの再描画で入力が消えないように）。
  if (pathEditing) return;
  elements.breadcrumb.replaceChildren();
  if (state.mode === "similarGroups") {
    appendSimilarGroupsCrumb();
    return;
  }
  const crumbs = [{ label: nookText("ルート"), path: "" }];
  if (state.mode === "trash") {
    crumbs.push({ label: nookText("ゴミ箱"), hash: TRASH_HASH });
  } else if (state.mode === "stars") {
    crumbs.push({ label: nookText`${starLevelText(state.starLevel)}一覧`, hash: state.path });
  } else if (state.mode === "tags") {
    const names = activeTagFilters().map((id) => tagCatalog.get(id)?.name || id).join(" ＋ ");
    crumbs.push({ label: names || nookText("タグ"), hash: state.path });
  } else if (state.mode === "all") {
    const label = state.allScope ? nookText`${displayLocation(state.allScope)}（全ファイル）` : nookText("ALL（全ファイル）");
    crumbs.push({ label, hash: state.path });
  } else if (isSearchMode()) {
    renderSearchCrumb();
    return;
  } else if (state.path) {
    const parts = state.path.split("/");
    parts.forEach((part, index) => {
      crumbs.push({
        label: index === 0 ? state.rootNames[Number(part)] || part : part,
        path: parts.slice(0, index + 1).join("/"),
      });
    });
  }
  crumbs.forEach((crumb, index) => {
    if (index > 0) {
      const separator = document.createElement("span");
      separator.className = "separator";
      separator.append(createIcon("chevron_right", "separator-icon"));
      elements.breadcrumb.append(separator);
    }
    const link = document.createElement("a");
    link.href = crumb.hash || pathToHash(crumb.path);
    link.textContent = crumb.label;
    elements.breadcrumb.append(link);
  });
  if (state.mode === "trash" && state.entries.length) {
    const empty = document.createElement("button");
    empty.type = "button";
    empty.className = "tool-button trash-empty-action";
    empty.textContent = nookText("ゴミ箱を空にする");
    empty.addEventListener("click", () => openTrash(true));
    elements.breadcrumb.append(empty);
  }
  // スマホで階層が深いときも、今いる場所が見えるよう右端へ寄せる。
  elements.breadcrumb.scrollLeft = elements.breadcrumb.scrollWidth * (nookLanguage === "ar" ? -1 : 1);
}

// 関数: パンくずにグループ表示の状態と、元の一覧に戻るボタンを足す。
function appendSimilarGroupsCrumb() {
  const label = document.createElement("span");
  label.className = "similar-groups-label";
  label.textContent = nookText("類似グループ");
  if (state.similarGroups) label.title = state.similarGroups.description;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "search-crumb-close";
  close.setAttribute("aria-label", nookText("通常一覧に戻る"));
  close.title = nookText("通常一覧に戻る");
  close.append(createIcon("close", "overlay-icon"));
  close.addEventListener("click", closeSimilarGroups);
  elements.breadcrumb.append(label, close);
}

// 状態: 検索結果のパンくずを押してから検索のモーダルを開くまでの待ち（ダブルクリック・ダブルタップならパス入力にする）。
let searchCrumbTimer = null;

// 関数: 検索結果の表示中のパンくずを「検索: 言葉（範囲）」と✖にする。
// 言葉を1回押すとダブルクリック・ダブルタップか見分けてから検索のモーダルを開き、✖で検索をやめて検索前のフォルダーへ戻る。
function renderSearchCrumb() {
  const where = state.search.scope ? displayLocation(state.search.scope) : nookText("全体");
  const query = state.search.result ? (state.search.q || nookText("見本ファイル")) : lastName(state.search.path);
  const label = state.mode === "search" ? nookText`検索: ${state.search.q}（${where}）` : nookText`似たもの: ${query}（${where}）`;
  const crumb = document.createElement("button");
  crumb.type = "button";
  crumb.className = "search-crumb";
  crumb.textContent = label;
  crumb.title = nookText`${label}（押すと検索を開く）`;
  crumb.addEventListener("click", () => {
    clearTimeout(searchCrumbTimer);
    searchCrumbTimer = setTimeout(() => {
      searchCrumbTimer = null;
      if (!pathEditing) openSearchDialog();
    }, DOUBLE_TAP_DELAY);
  });
  const close = document.createElement("button");
  close.type = "button";
  close.className = "search-crumb-close";
  close.setAttribute("aria-label", nookText("検索をやめる"));
  close.title = nookText("検索をやめる");
  close.append(createIcon("close", "overlay-icon"));
  close.addEventListener("click", (event) => {
    event.stopPropagation();
    clearTimeout(searchCrumbTimer);
    searchCrumbTimer = null;
    location.hash = pathToHash(state.lastFolderPath);
  });
  elements.breadcrumb.append(crumb, close);
}

// 状態: パンくずをパスの入力欄にしているか。
let pathEditing = false;
// 定数: ダブルタップとみなす2回のタップの間隔（ミリ秒）と、指のずれの上限（px）。
const DOUBLE_TAP_DELAY = 350;
const DOUBLE_TAP_MOVE_LIMIT = 24;

// 関数: パンくずをパスの入力欄にする。初期値は今のフォルダー（共有フォルダー名からの表記）を全選択。
function startPathEdit() {
  if (pathEditing) return;
  pathEditing = true;
  // 検索結果のパンくずの1回目の押下で待っていた検索のモーダルは開かない。
  clearTimeout(searchCrumbTimer);
  searchCrumbTimer = null;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "path-input";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("aria-label", nookText("移動するパス"));
  input.placeholder = nookText("共有フォルダー名・/mnt/…・\\\\ホスト\\共有名\\… のパス");
  const folder = state.mode === "folder" ? state.path : state.lastFolderPath;
  input.value = folder ? displayPath(folder) : "";
  let submitting = false;
  input.addEventListener("keydown", async (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      endPathEdit();
    } else if (event.key === "Enter" && !event.isComposing && !submitting) {
      event.preventDefault();
      submitting = true;
      try {
        await goToInputPath(input.value);
      } finally {
        submitting = false;
      }
    }
  });
  // 入力欄の外をクリックしたら（入力欄から外れたら）パンくずに戻る。移動の問い合わせ中は待つ。
  input.addEventListener("blur", () => {
    if (!submitting) endPathEdit();
  });
  elements.breadcrumb.replaceChildren(input);
  input.focus();
  input.select();
}

// 関数: パスの入力をやめてパンくずに戻す。
function endPathEdit() {
  if (!pathEditing) return;
  pathEditing = false;
  renderBreadcrumb();
}

// 関数: 入力されたパスへ移動する。ファイルなら所在フォルダーへ移動して強調する。見つからなければ入力欄を残す。
async function goToInputPath(text) {
  let data;
  try {
    data = await callApi(`/api/locate?path=${encodeURIComponent(text)}`);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
    return;
  }
  pathEditing = false;
  if (!data.is_dir) {
    openLocation({ path: data.path });
    return;
  }
  const hash = pathToHash(data.path);
  if (location.hash === hash) renderBreadcrumb();
  else location.hash = hash;
}

// イベント: PCはパンくずのダブルクリック、タッチ端末はダブルタップでパスの入力欄にする。
elements.breadcrumb.addEventListener("dblclick", (event) => {
  if (IS_TOUCH || pathEditing) return;
  event.preventDefault();
  startPathEdit();
});
let lastBreadcrumbTap = null;
elements.breadcrumb.addEventListener("pointerup", (event) => {
  if (!IS_TOUCH || event.pointerType === "mouse" || pathEditing) return;
  const now = Date.now();
  const last = lastBreadcrumbTap;
  lastBreadcrumbTap = { time: now, x: event.clientX, y: event.clientY };
  if (
    last &&
    now - last.time <= DOUBLE_TAP_DELAY &&
    Math.hypot(event.clientX - last.x, event.clientY - last.y) <= DOUBLE_TAP_MOVE_LIMIT
  ) {
    lastBreadcrumbTap = null;
    event.preventDefault();
    // 2回目のタップの直後に来るクリックでパンくずのリンクへ移動しないようにする。
    const suppress = (click) => click.preventDefault();
    elements.breadcrumb.addEventListener("click", suppress, { capture: true, once: true });
    setTimeout(() => elements.breadcrumb.removeEventListener("click", suppress, { capture: true }), 600);
    startPathEdit();
  }
});

// 関数: 一覧表を描画する。並べ替えた全件のうち、描画済みの行数（最低RENDER_CHUNK）までを描く。
function renderTable() {
  renderSearchResultStatus();
  // 消える行のサムネイル待ちを片付ける。
  thumbObserver.disconnect();
  thumbQueue.clear();
  thumbDetailObserver.disconnect();
  tagRackObserver.disconnect();
  thumbDetailQueue.clear();
  elements.body.replaceChildren();
  state.sorted = sortedEntries();
  const limit = Math.max(state.renderLimit, RENDER_CHUNK);
  state.renderLimit = 0;
  appendRows(limit);
  const grouped = state.similarGroups !== null;
  const displayedSort = grouped ? { key: "size", direction: "desc" } : state.sort;
  document.querySelectorAll(".sortable").forEach((header) => {
    header.dataset.direction = header.dataset.sort === displayedSort.key ? displayedSort.direction : "";
    if (grouped) header.setAttribute("aria-disabled", "true");
    else header.removeAttribute("aria-disabled");
  });
  updateToolbar();
}

// 関数: まだ描いていない行を最大count行足す。
function appendRows(count) {
  const end = Math.min(state.sorted.length, state.renderLimit + count);
  const fragment = document.createDocumentFragment();
  for (let index = state.renderLimit; index < end; index += 1) {
    const entry = state.sorted[index];
    if (index > 0 && entry.similarGroup !== state.sorted[index - 1].similarGroup) {
      const gap = document.createElement("tr");
      gap.className = "similar-group-gap";
      gap.setAttribute("aria-hidden", "true");
      gap.insertCell().colSpan = 8;
      fragment.append(gap);
    }
    fragment.append(buildRow(entry));
  }
  elements.body.append(fragment);
  state.renderLimit = end;
  // 監視し直して、足した後も下端が見えていればさらに足させる。
  const loadMore = document.getElementById("load-more");
  moreObserver.unobserve(loadMore);
  moreObserver.observe(loadMore);
}

// 定数: 表の下端が近づいたら次の行を足す監視。
const moreObserver = new IntersectionObserver(
  (records) => {
    if (records.some((record) => record.isIntersecting) && state.renderLimit < state.sorted.length) {
      appendRows(RENDER_CHUNK);
    }
  },
  { rootMargin: "800px" },
);

// 関数: 1行分の要素を作る。
function buildRow(entry) {
  {
    const readOnly = Boolean(entry.operationStatus);
    const row = document.createElement("tr");
    row.dataset.path = entry.path;
    if (drag?.sourcePaths.has(entry.path)) row.classList.add("drag-source");
    row.classList.toggle("checked", state.checked.has(entry.path));
    row.classList.toggle("highlight", entry.path === state.highlight);
    row.classList.toggle("destination", entry.path === state.destination);
    if (entry.is_root && !entry.available) row.classList.add("unavailable");

    const checkCell = document.createElement("td");
    checkCell.className = "col-check";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = state.checked.has(entry.path);
    checkbox.setAttribute("aria-label", nookText`${entry.name}を選択`);
    checkbox.addEventListener("change", () => {
      state.anchor = entry.path; // Shift＋クリックの範囲選択の起点
      toggleChecked(entry.path, checkbox.checked);
    });
    checkCell.append(checkbox);
    // チェック欄のどこを押しても開かず、チェックの切り替えにする。
    checkCell.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!readOnly && event.target !== checkbox) {
        checkbox.checked = !checkbox.checked;
        state.anchor = entry.path;
        toggleChecked(entry.path, checkbox.checked);
      }
    });

    const nameCell = document.createElement("td");
    nameCell.className = "col-name";
    const bookTitle = isSearchMode() && entry.hit?.title;
    row.classList.toggle("ebook-result", Boolean(bookTitle || entry.hit?.exact));
    row.classList.toggle("ebook-exact", Boolean(entry.hit?.exact));
    nameCell.title = bookTitle ? `${bookTitle} (${entry.name})` : entry.name;
    const nameLine = document.createElement("div");
    nameLine.className = "name-line";
    nameLine.append(kindIcon(entry), ...(bookTitle ? [document.createTextNode(bookTitle)] : highlightedName(entry)));
    nameCell.append(nameLine);
    const similarResult = state.similarGroups !== null || state.mode === "similar";
    const listView = currentViewMode().id === "list";
    if (similarResult) {
      if (listView) {
        const folder = entry.location || parentPath(entry.path);
        nameCell.append(subLine("sub-line similar-location", displayLocation(folder)));
      }
      if (state.similarGroups === null && entry.hit) nameCell.append(subLine("sub-line hit-line", hitLabel(entry)));
    } else if (["stars", "tags", "all", "trash"].includes(state.mode) && entry.location) {
      nameCell.append(subLine("sub-line", displayLocation(entry.location)));
    } else if (isSearchMode() && entry.location !== undefined) {
      nameCell.append(subLine("sub-line", searchLocation(entry.location)));
      if (entry.hit) nameCell.append(subLine("sub-line hit-line", hitLabel(entry)));
    }
    const meta = [entry.modified, formatSize(entry.size)].filter(Boolean).join("　");
    if (meta) nameCell.append(subLine("sub-line meta-line", meta));

    const modifiedCell = modifiedCellOf(entry.modified);
    const kindCell = cell("col-kind", nookText(entry.kind));
    const sizeCell = cell("col-size", formatSize(entry.size));
    const thumbCell = document.createElement("td");
    thumbCell.className = "col-thumb";
    const thumb = readOnly ? null : thumbImage(entry);
    if (thumb) thumbCell.append(thumb);
    else row.classList.add("no-thumb");
    const showThumbDetails = listView || similarResult;
    if (thumb && showThumbDetails && ["video", "archive"].includes(entryKind(entry))) {
      thumbCell.classList.add("thumb-detail-cell");
      thumbCell.dataset.detailUrl = itemReadUrl("/api/thumb/detail", entry, { v: entry.mtime, size: entry.size });
      thumbDetailObserver.observe(thumbCell);
    }
    // グリッドでサムネイルだけだと種類がわからないので、ファイルには右下に小さな種類アイコンを重ねる。
    if (thumb && !entry.is_dir) thumbCell.append(fileTypeIcon(entry, "thumb-badge"));
    // グリッドのフォルダーは中身の画像の下部に名前の帯を重ねる。
    if (thumb && entry.is_dir) row.classList.add("folder-thumb");

    const menuCell = document.createElement("td");
    menuCell.className = "col-menu";
    const menuButton = document.createElement("button");
    menuButton.type = "button";
    menuButton.className = "menu-button";
    menuButton.append(createIcon("more_vert", "menu-icon"));
    menuButton.setAttribute("aria-label", nookText`${entry.name}のメニュー`);
    menuButton.addEventListener("click", (event) => {
      event.stopPropagation();
      openRowMenu(entry, menuButton);
    });
    menuCell.append(menuButton);

    row.append(checkCell, nameCell, fileTagCell(entry, !listView), modifiedCell, kindCell, sizeCell, thumbCell, menuCell);
    if (readOnly) disableProcessedRow(row, entry.operationStatus);
    // スマホはタップで開く。PCはクリックで選択し、ダブルクリックで開く（Windowsのエクスプローラーと同じ）。
    row.addEventListener("click", (event) => {
      if (readOnly) return;
      if (IS_TOUCH) openEntry(entry);
      else selectByClick(entry, event);
    });
    row.addEventListener("dblclick", (event) => {
      // ★・□・︙の連打では開かない。
      if (readOnly || IS_TOUCH || event.target.closest("input, button, a, td.col-check")) return;
      openEntry(entry);
    });
    return row;
  }
}

// 関数: 処理済みの行を残し、行の操作とサムネイルの新規読み込みを止める。
function disableProcessedRow(row, status) {
  delete row.dataset.path;
  row.classList.remove("checked", "highlight", "destination");
  if (status) row.classList.add("processed");
  row.setAttribute("aria-disabled", "true");
  row.querySelectorAll("input, button").forEach((control) => { control.disabled = true; });
  row.querySelector("input").checked = false;
  if (status) row.querySelector(".col-name").append(subLine("sub-line operation-status", nookText(status)));
  const thumb = row.querySelector(".thumb");
  if (thumb) {
    thumbQueue.delete(thumb);
    thumbObserver.unobserve(thumb);
  }
  const thumbCell = row.querySelector(".col-thumb");
  thumbDetailQueue.delete(thumbCell);
  thumbDetailObserver.unobserve(thumbCell);
  delete thumbCell.dataset.detailUrl;
}

// 関数: 名前を、ファイル名検索で一致した部分を強調した文字の並びにする。
function highlightedName(entry) {
  const ranges = Array.isArray(entry.ranges) ? entry.ranges : [];
  if (!ranges.length) return [document.createTextNode(entry.name)];
  // 範囲はサーバーが文字（コードポイント）単位で返すので、配列にしてから切り出す。
  const chars = [...entry.name];
  const nodes = [];
  let position = 0;
  for (const [start, end] of ranges) {
    if (start > position) nodes.push(document.createTextNode(chars.slice(position, start).join("")));
    const mark = document.createElement("mark");
    mark.className = "name-match";
    mark.textContent = chars.slice(start, end).join("");
    nodes.push(mark);
    position = end;
  }
  if (position < chars.length) nodes.push(document.createTextNode(chars.slice(position).join("")));
  return nodes;
}

// 関数: 検索結果の所在フォルダーを、検索範囲からの相対パス（範囲の直下は範囲の名前）で表す。
function searchLocation(location) {
  const scope = state.search.scope;
  if (!scope) return displayLocation(location);
  if (location === scope) return nookText`${lastName(scope)} 直下`;
  if (location.startsWith(`${scope}/`)) return location.slice(scope.length + 1).split("/").join(" / ");
  return displayLocation(location);
}

// 関数: 秒数を「分:秒」（1時間以上は「時:分:秒」）にする。
function formatTime(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = String(total % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

// 関数: 内容一致の補足（一致度と、一致した位置）を作る。
function hitLabel(entry) {
  const hit = entry.hit || {};
  const parts = [hit.exact ? nookText("本文一致") : nookText`一致 ${Math.round((entry.score || 0) * 100)}%`];
  if (hit.chapter_title) parts.push(hit.chapter_title);
  if (hit.member) parts.push(nookText`書庫内: ${hit.member}`);
  if ((hit.type === "video_frame" || hit.type === "audio_segment") && typeof hit.time === "number") parts.push(formatTime(hit.time));
  if (hit.type === "comic_page" && typeof hit.page === "number") parts.push(nookText`${hit.page + 1}/${hit.page_count}ページ`);
  if (hit.type === "pdf_page" && typeof hit.page === "number") parts.push(nookText`${hit.page}/${hit.page_count}ページ`);
  if (["text", "ebook_chapter"].includes(hit.type) && hit.text) {
    parts.push(hit.exact ? hit.text : hit.text.replace(/\s+/g, " ").slice(0, 80));
  }
  return parts.join("　");
}

// 関数: 名前の下に出す補足行を作る。
function subLine(className, text) {
  const element = document.createElement("div");
  element.className = className;
  element.textContent = text;
  return element;
}

// 関数: 文字だけのセルを作る。
function cell(className, text) {
  const element = document.createElement("td");
  element.className = className;
  element.textContent = text;
  element.title = text;
  return element;
}

// 関数: ツールバーとすべて選択の状態を更新する。
function updateToolbar() {
  const checkedEntries = state.entries.filter((entry) => state.checked.has(entry.path));
  const trash = state.mode === "trash";
  const selectableCount = state.entries.length - (state.similarGroups?.processed.size ?? 0);
  const hasRootChecked = checkedEntries.some((entry) => entry.is_root);
  // 宛先が未指定のときはコピー・移動できない。共有フォルダー自体は移動できない。
  // コピー・移動は長押し・右クリック（宛先の履歴）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.copyButton, trash || checkedEntries.length === 0 || !state.destination);
  setSoftDisabled(elements.moveButton, trash || checkedEntries.length === 0 || !state.destination || hasRootChecked);
  // 共有フォルダー自体は削除できない。
  // 削除ボタンは長押し（今のフォルダーの削除）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.deleteButton, trash || checkedEntries.length === 0 || hasRootChecked);
  // ルート階層と★一覧は宛先にできない。今のフォルダーが宛先なら押された状態（もう一度押すと解除）。
  const isDestinationHere = state.mode === "folder" && Boolean(state.path) && state.path === state.destination;
  // 旗は長押し（宛先の履歴）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.destinationButton, state.mode !== "folder" || !state.path);
  elements.destinationButton.setAttribute("aria-pressed", String(isDestinationHere));
  elements.destinationButton.title = isDestinationHere ? nookText("宛先を解除") : nookText("宛先にする");
  elements.breadcrumb.classList.toggle("destination-here", isDestinationHere);
  const filterCount = activeTagFilters().length;
  tagUI["filter-button"].setAttribute("aria-pressed", String(filterCount > 0));
  tagUI["filter-button"].title = filterCount ? nookText`タグで絞り込み中（${filterCount}件）` : nookText("タグで絞り込む");
  elements.backButton.disabled = state.returningFromSimilarGroups || (state.historyIndex <= 0 && state.mode !== "similarGroups");
  elements.selectAll.disabled = state.similarGroups !== null && selectableCount === 0;
  elements.selectAll.checked = selectableCount > 0 && checkedEntries.length === selectableCount;
  elements.selectAll.indeterminate = checkedEntries.length > 0 && checkedEntries.length < selectableCount;
}

// 関数: チェック状態を切り替える。
function toggleChecked(path, checked) {
  if (checked) state.checked.add(path);
  else state.checked.delete(path);
  const row = [...elements.body.rows].find((item) => item.dataset.path === path);
  if (row) row.classList.toggle("checked", checked);
  updateToolbar();
}

// 関数: 表示中の行のチェック表示を、選択の状態に合わせ直す。
function refreshChecked() {
  for (const row of elements.body.rows) {
    const checked = state.checked.has(row.dataset.path);
    row.classList.toggle("checked", checked);
    const checkbox = row.querySelector("td.col-check input");
    if (checkbox) checkbox.checked = checked;
  }
  updateToolbar();
}

// 関数: PCのクリックで選択する。普通はその項目だけ、Ctrlは付け外し、Shiftは起点からの範囲（今の並び順）。
function selectByClick(entry, event) {
  // ダブルクリックの2回目のクリックでは選択を変えない（開く操作なので）。
  if (event.detail >= 2) return;
  if (event.shiftKey) {
    const paths = contentList().map((item) => item.path);
    const end = paths.indexOf(entry.path);
    let start = paths.indexOf(state.anchor);
    if (start < 0) start = end; // 起点がこの一覧にないときはクリックした項目だけ
    const [from, to] = start <= end ? [start, end] : [end, start];
    state.checked = new Set(paths.slice(from, to + 1));
  } else if (event.ctrlKey || event.metaKey) {
    if (state.checked.has(entry.path)) state.checked.delete(entry.path);
    else state.checked.add(entry.path);
    state.anchor = entry.path;
  } else if (state.checked.has(entry.path) && state.checked.size > 1) {
    // 複数選んでいるときは、ほかの選択を外してクリックした項目だけにする（Windowsのエクスプローラーと同じ）。
    state.checked = new Set([entry.path]);
    state.anchor = entry.path;
  } else if (state.checked.has(entry.path)) {
    // その項目だけ選んでいるときにクリックしたら、選択を外す。
    state.checked.delete(entry.path);
    state.anchor = entry.path;
  } else {
    state.checked = new Set([entry.path]);
    state.anchor = entry.path;
  }
  refreshChecked();
}

// 関数: 項目を開く。フォルダーへ移動、ファイルは種類に合わせて開く（PCはダブルクリック、スマホはタップ）。
// 内容検索の結果は、一致した位置（動画の時刻・書庫やPDFのページ）から開く。
function openEntry(entry) {
  const hit = !entry.is_dir && entry.hit && !entry.hit.member ? entry.hit : {};
  if (entry.is_dir) {
    if (entry.trashId) {
      openOverlay(entry);
      return;
    }
    if (entry.is_root && !entry.available) {
      showStatus(nookText`${entry.name} は利用できません`, true);
      return;
    }
    location.hash = pathToHash(entry.path);
    return;
  }
  const extension = entry.name.split(".").pop().toLowerCase();
  // 画像は同じフォルダーの画像を名前順に並べてコミックビュワーで開く。
  if (IMAGE_COMIC_EXTENSIONS.includes(extension)) {
    openImageComic(entry);
    return;
  }
  // 動画はPC・スマホとも同じ画面に重ねて開く（クリック・タップ操作中に再生すると音ありで自動再生できる）。
  if (PREVIEW_EXTENSIONS.includes(extension)) {
    const startTime = hit.type === "video_frame" && typeof hit.time === "number" ? hit.time : 0;
    // 開く前の修復の確認はしない（再生できなければエラーを出して終わる。修復は⋮の「修復」から）。
    openOverlay(entry, startTime);
    return;
  }
  // 書庫・PDF・電子書籍はコミックビュワーで、一致したページや章から開く。
  if (COMIC_EXTENSIONS.includes(extension) || EBOOK_EXTENSIONS.includes(extension) || extension === "pdf") {
    const position = { comic_page: hit.page, pdf_page: hit.page - 1, ebook_chapter: hit.chapter }[hit.type];
    openComic(entry, position > 0 ? position : 0);
    return;
  }
  // それ以外はファイルそのものを新しいタブで開く。
  window.open(itemReadUrl("/api/file", entry), "_blank", "noopener");
}

// 定数: コミックビュワーでフォルダー内の画像として開く拡張子。
const IMAGE_COMIC_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "webp", "bmp"];
// 定数: 重ね表示で開く拡張子（動画・画像）。
const PREVIEW_EXTENSIONS = ["mp4", "mov", "mkv", "avi", "webm", "jpg", "jpeg", "png", "gif", "webp", "bmp"];

// 定数: タッチ操作の端末（スマホ・タブレット）かどうか。
const IS_TOUCH = window.matchMedia("(pointer: coarse)").matches;
/* viewer:viewer.js */
// 定数: ファイルマネージャー内の履歴の最大位置を残す場所（タブごと）。
const HISTORY_MAX_KEY = "explorer-history-max";

// 関数: ファイルマネージャー内の履歴の最大位置を返す。
function historyMaxIndex() {
  try {
    return Number(sessionStorage.getItem(HISTORY_MAX_KEY)) || 0;
  } catch {
    return state.historyIndex;
  }
}

// 関数: ファイルマネージャー内の履歴の最大位置を記録する（新しく移ると、その先の進む履歴は無くなる）。
function saveHistoryMaxIndex(index) {
  try {
    sessionStorage.setItem(HISTORY_MAX_KEY, String(index));
  } catch {
    // 保存できない環境では進むボタンが押せないままになるだけ
  }
}

// 関数: ancestorがdescendantの祖先なら、ancestor直下の（descendant側の）項目のパスを返す。違えば空文字。
function childTowards(ancestor, descendant) {
  const prefix = ancestor ? `${ancestor}/` : "";
  if (descendant === ancestor || !descendant.startsWith(prefix)) return "";
  return prefix + descendant.slice(prefix.length).split("/")[0];
}

// 関数: 一覧に無いフォルダーが今の並べ替えで並ぶはずの位置の次（無ければ直前）の項目のパスを返す（項目が無ければ""）。
function neighborOf(path) {
  const missing = { name: lastName(path), path, is_dir: true };
  const order = sortEntries([...state.sorted, missing]);
  const index = order.indexOf(missing);
  return (order[index + 1] || order[index - 1])?.path || "";
}

// 関数: 行の強調を消す。
function clearHighlight() {
  state.highlight = "";
  elements.body.querySelectorAll("tr.highlight").forEach((row) => row.classList.remove("highlight"));
}

// 関数: 一覧の項目を強調し、その行が描かれるまで行を足してから画面中央へスクロールする。
function highlightEntry(path) {
  if (!state.sorted.some((entry) => entry.path === path)) return;
  clearHighlight();
  state.highlight = path;
  const row = scrollToEntry(path);
  if (row) row.classList.add("highlight");
}

// 関数: 一覧の項目の行が描かれるまで行を足してから画面中央へスクロールし、その行を返す（無ければnull）。
function scrollToEntry(path) {
  const index = state.sorted.findIndex((entry) => entry.path === path);
  if (index < 0) return null;
  if (index >= state.renderLimit) appendRows(index - state.renderLimit + RENDER_CHUNK);
  const row = [...elements.body.rows].find((item) => item.dataset.path === path);
  if (!row) return null;
  // フルスクリーンの解除中は位置が定まらないので、解除後にスクロールする。
  const scroll = () => requestAnimationFrame(() => row.scrollIntoView({ block: "center" }));
  if (document.fullscreenElement) document.addEventListener("fullscreenchange", scroll, { once: true });
  else scroll();
  return row;
}

// 関数: サーバーに保存されたグループと現在の行をまとめて読み込む。
async function loadSimilarGroupsView(hash, isCurrent) {
  const params = new URLSearchParams(hash.slice(SHARED_GROUPS_HASH.length));
  const id = params.get("id");
  let result;
  try {
    if (!id) throw new Error(nookText("類似グループのIDがありません。類似グループを検索し直してください"));
    [result] = await Promise.all([
      callApi(`/api/search/shared-groups?${new URLSearchParams({ id })}`),
      loadRootNames(),
    ]);
  } catch (error) {
    if (isCurrent()) showStatus(nookText`類似グループを開けません: ${nookMessage(error.message)}`, true);
  }
  if (!isCurrent()) return;
  state.mode = "similarGroups";
  state.path = hash;
  if (state.similarGroups?.hash !== hash || !result) {
    state.checked.clear();
    state.anchor = "";
    state.highlight = "";
    state.renderLimit = 0;
  }
  if (result) {
    state.lastFolderPath = result.folderPath;
    const { entries, processed, ...snapshot } = result;
    state.similarGroups = { ...snapshot, id, hash, previousView: history.state?.previousGroupView,
      processed: new Map(processed.map((entry) => [entry.path, entry])) };
    renderSimilarGroups(entries);
    if (result.star_error) showStatus(nookText`★を読み込めません: ${result.star_error}`, true);
  } else {
    state.similarGroups = null;
    state.entries = [];
    renderBreadcrumb();
    renderSearchTabs();
    renderTable();
  }
  syncTreeAfterLoad();
}

// 関数: 台帳の表示を取り込み、操作済みの行があるグループは結果を残す。
function renderSimilarGroups(entries) {
  const byPath = new Map(entries.map((entry) => [entry.path, entry]));
  state.entries = state.similarGroups.groups.flatMap((group, index) => {
    const live = group.flatMap(({ path, size, mtime }) => {
      const processed = state.similarGroups.processed.get(path);
      if (processed) return [processed];
      const entry = byPath.get(path);
      return entry && entry.size === size && entry.mtime === mtime ? [{ ...entry, similarGroup: index }] : [];
    });
    return live.length >= 2 || live.some((entry) => entry.operationStatus) ? live : [];
  });
  const existing = new Set(state.entries.map((entry) => entry.path));
  for (const path of state.checked) if (!existing.has(path)) state.checked.delete(path);
  renderBreadcrumb();
  renderSearchTabs();
  renderTable();
}

// 関数: 履歴に検索前の一覧があれば戻り、ブックマークから開いた場合は保存した場所へ移る。
function closeSimilarGroups() {
  if (state.returningFromSimilarGroups) return;
  const origin = state.similarGroups?.originHash ?? pathToHash(state.lastFolderPath);
  state.returningFromSimilarGroups = true;
  elements.backButton.disabled = true;
  if (state.historyIndex > 0 && history.state?.similarGroupsFrom === origin) history.back();
  else location.hash = origin;
}

// 関数: 表示中のグループには成功した項目だけを反映し、通常一覧では読み込み直す。
async function refreshAfterFileOperation(grouping, succeeded, status) {
  if (!grouping) {
    if (state.similarGroups?.hash !== location.hash) await loadView();
    return;
  }
  if (!succeeded.length) return;
  const changed = new Set(succeeded.map((result) => result.path));
  const isActive = grouping === state.similarGroups && grouping.hash === location.hash;
  const entries = isActive ? state.entries : grouping.groups.flatMap((group, index) => group
    .filter((entry) => changed.has(entry.path))
    .map((entry) => ({ ...entry, similarGroup: index })));
  const processed = [];
  for (const entry of entries) {
    if (!changed.has(entry.path) || entry.operationStatus) continue;
    entry.operationStatus = status;
    grouping.processed.set(entry.path, entry);
    processed.push(entry);
    if (isActive) state.checked.delete(entry.path);
  }
  if (isActive) {
    if (changed.has(state.anchor)) state.anchor = "";
    if (changed.has(state.highlight)) state.highlight = "";
    if (changed.has(state.menuEntry?.path)) closeRowMenu();
    for (const row of elements.body.rows) {
      if (changed.has(row.dataset.path)) disableProcessedRow(row, status);
    }
    updateToolbar();
  }
  if (processed.length) {
    try {
      await callApi("/api/search/shared-groups", {
        id: grouping.id,
        operations: processed.map(({ path, operationStatus }) => ({ path, operationStatus })),
      });
    } catch (error) {
      showStatus(nookText`類似グループの操作結果を保存できません: ${nookMessage(error.message)}`, true);
    }
  }
  if (!isActive && !isSimilarGroupsHash()) await loadView();
}

// 関数: ソートや表示に使う共有フォルダー名を初回だけ読む。
async function loadRootNames(background = false) {
  if (state.rootNames.length) return;
  const roots = await callApi("/api/roots", undefined, { background });
  state.rootNames = roots.names;
}

// 関数: 現在の表示（階層または★一覧）を読み込んで描画する。
async function loadView({ background = false, folderData = null } = {}) {
  contentSearchRequest?.abort();
  const version = ++viewLoadVersion;
  const hash = location.hash;
  const isCurrent = () => version === viewLoadVersion && location.hash === hash;
  closeRowMenu();
  const currentHash = parseHash();
  if (currentHash.mode !== "tags") {
    try {
      await refreshTags();
    } catch (error) {
      if (isCurrent()) showStatus(nookMessage(error.message), true);
    }
    if (!isCurrent()) return;
  }
  if (isSimilarGroupsHash()) {
    await loadSimilarGroupsView(hash, isCurrent);
    return;
  }
  state.similarGroups = null;
  const { mode, path, search, starLevel, tagFilters, tagScope, allScope, sharedSearchId = null } = currentHash;
  const read = (url) => callApi(url, undefined, { background });
  let shared = null;
  try {
    await loadRootNames(background);
    let data;
    if (sharedSearchId !== null) {
      shared = await read(`/api/search/shared-results?${new URLSearchParams({ id: sharedSearchId })}`);
      if (shared.mode !== mode) throw new Error(nookText("検索結果の共有URLが不正です"));
      data = { entries: shared.nameEntries, truncated: shared.nameTruncated, path };
    } else if (mode === "trash") {
      const { entries } = await read("/api/trash");
      data = { path, entries: entries.map((entry) => ({ ...entry, trashId: entry.id })) };
    }
    else if (mode === "tags") data = { ...(await refreshTags(tagFilters, null, tagScope)), path };
    else if (mode === "stars") data = { ...(await read(`/api/stars?level=${starLevel}`)), path };
    else if (mode === "all") {
      const query = allScope ? `?${new URLSearchParams({ scope: allScope })}` : "";
      data = { ...(await read(`/api/all${query}`)), path };
    }
    else if (mode === "search") {
      const params = new URLSearchParams({ q: search.q, scope: search.scope });
      data = { ...(await read(`/api/search/name?${params}`)), path };
    } else if (mode === "similar") data = { entries: [], path };
    else data = folderData?.path === path ? folderData : await read(`/api/list?path=${encodeURIComponent(path)}`);
    if (!isCurrent()) return;
    const changedView = mode !== state.mode || path !== state.path;
    if (changedView) {
      state.checked.clear();
      state.anchor = "";
      state.highlight = ""; // 別のフォルダーへ移ったら強調は消す
      state.renderLimit = 0; // 別のフォルダーは先頭のRENDER_CHUNK行から描く
      // 検索結果は今の並べ替えのまま（★一覧からは名前順）。それ以外は表示ごとの初期の並べ替え。
      if (isSearchMode(mode)) {
        state.searchSorted = false;
        state.searchTab = mode === "similar" ? "content" : "all";
        if (state.mode === "stars") state.sort = { ...DEFAULT_SORT.name };
      } else if (mode !== state.mode) {
        state.sort = { ...(mode === "stars" ? DEFAULT_SORT.stars : DEFAULT_SORT.name) };
      }
    }
    state.mode = mode;
    state.path = data.path;
    if (mode === "stars") state.starLevel = starLevel;
    if (mode === "all") state.allScope = allScope;
    if (isSearchMode(mode)) {
      state.search = search;
      // 選んだ検索先と、検索前に開いていたフォルダーを区別する。
      state.lastFolderPath = shared?.originFolder ?? history.state?.searchOriginFolder ?? (state.lastFolderPath || search.scope);
      state.nameEntries = data.entries;
      state.nameTruncated = Boolean(data.truncated);
      state.nameSearchFailed = Boolean(shared?.nameSearchFailed);
      state.contentEntries = shared?.contentEntries ?? [];
      state.contentStatus = shared?.contentStatus ?? "loading";
      state.contentProgress = null;
      if (shared && changedView) restoreSearchPresentation(hash, shared);
      state.entries = searchTabEntries();
    } else {
      state.entries = data.entries;
    }
    if (mode === "folder") state.lastFolderPath = data.path;
    // 消えた項目のチェックは外す。
    const existing = new Set(state.entries.map((entry) => entry.path));
    state.checked.forEach((checkedPath) => {
      if (!existing.has(checkedPath)) state.checked.delete(checkedPath);
    });
    // 件数は出さず、★を読めないときだけ知らせる。
    if (data.star_error) showStatus(nookText`★を読み込めません: ${data.star_error}`, true);
  } catch (error) {
    if (!isCurrent()) return;
    state.mode = mode;
    state.path = path;
    state.entries = [];
    state.checked.clear();
    if (isSearchMode(mode)) {
      state.search = sharedSearchId === null ? search : { ...search, shareUnavailable: true };
      state.nameEntries = [];
      state.nameTruncated = false;
      state.nameSearchFailed = mode === "search";
      state.contentEntries = [];
      // ファイル名検索に失敗しても、内容検索は続ける。
      state.contentStatus = sharedSearchId === null ? "loading" : "error";
      state.contentProgress = null;
    }
    showStatus(nookMessage(error.message), true);
  }
  renderBreadcrumb();
  renderSearchTabs();
  renderTable();
  syncTreeAfterLoad();
  if (isSearchMode(mode) && sharedSearchId === null) {
    const pending = completeSearch(isCurrent);
    pendingContentResults = pending;
    pending.finally(() => {
      if (pendingContentResults === pending) pendingContentResults = null;
    });
  }
}

// 関数: URLに表示設定があれば、保存時のタブと並べ替えに優先して適用する。
function restoreSearchPresentation(hash, saved) {
  const params = new URLSearchParams(hash.slice(hash.indexOf("?") + 1));
  const tab = params.get("tab");
  const [key, direction] = (params.get("order") || "").split(".");
  state.searchTab = SEARCH_TABS.includes(tab) ? tab : saved.tab;
  state.searchSorted = saved.sorted;
  state.sort = saved.sort;
  if (SEARCH_SORT_KEYS.includes(key) && ["asc", "desc"].includes(direction)) {
    state.searchSorted = true;
    state.sort = { key, direction };
  }
}

// 関数: サーバーに保存する検索結果と現在の表示設定をまとめる。
function searchSnapshot() {
  return {
    mode: state.mode,
    nameEntries: state.nameEntries,
    contentEntries: state.contentEntries,
    contentStatus: state.contentStatus,
    nameTruncated: state.nameTruncated,
    nameSearchFailed: state.nameSearchFailed,
    originFolder: state.lastFolderPath,
    tab: state.searchTab,
    sorted: state.searchSorted,
    sort: state.sort,
  };
}

// 関数: 一覧の履歴を増やさず、検索結果のIDと表示設定をURLへ反映する。
function setSavedSearchUrl(id = parseHash().sharedSearchId) {
  if (!id || state.path !== location.hash) return;
  const prefix = state.mode === "search" ? SEARCH_HASH : SIMILAR_HASH;
  const params = new URLSearchParams(location.hash.slice(prefix.length));
  params.set("id", id);
  params.delete("share");
  if (params.has("result")) {
    params.delete("result");
    params.set("reference", "1");
  }
  params.set("tab", state.searchTab);
  if (state.searchSorted) params.set("order", `${state.sort.key}.${state.sort.direction}`);
  const hash = prefix + params.toString();
  history.replaceState(history.state, "", hash);
  if (searchDraftHash === state.path) searchDraftHash = hash;
  state.path = hash;
  saveLastView();
}

// 関数: 初回検索が完了してからサーバーに保存し、保存した結果へのURLに切り替える。
async function completeSearch(isCurrent) {
  if (!(await loadContentResults()) || !isCurrent()) return;
  try {
    const { id } = await callApi("/api/search/shared-results", searchSnapshot());
    if (isCurrent()) setSavedSearchUrl(id);
  } catch (error) {
    if (isCurrent()) showStatus(nookText`検索結果を保存できません: ${nookMessage(error.message)}`, true);
  }
}

// 関数: 今のタブに出す検索結果を返す。「すべて」は同じ項目を1行にまとめる（ファイル名一致に内容一致の情報を足す）。
function searchTabEntries() {
  if (state.searchTab === "name") return state.nameEntries;
  if (state.searchTab === "content") return state.contentEntries;
  const byPath = new Map(state.nameEntries.map((entry) => [entry.path, entry]));
  const merged = [...state.nameEntries];
  for (const entry of state.contentEntries) {
    const named = byPath.get(entry.path);
    if (named) Object.assign(named, { score: entry.score, hit: entry.hit, contentMatch: true });
    else merged.push(entry);
  }
  return merged;
}

// 関数: 内容検索（類似検索）の結果を取りに行き、届いたら一覧へ反映する。表示が変わっていれば捨てる。
async function loadContentResults() {
  const token = ++state.searchToken;
  const viewPath = state.path;
  const { q, scope, path, result } = state.search;
  if (result) {
    state.contentStatus = "error";
    state.contentEntries = [];
    refreshSearchEntries();
    showStatus(nookText("このリンクに保存された検索結果がありません。検索の見本を指定し直してください"), true);
    return false;
  }
  const textSearch = state.mode === "search";
  const endpoint = textSearch ? "/api/search/content" : "/api/search/similar";
  const params = new URLSearchParams(textSearch ? { q, scope } : { path, scope });
  const controller = new AbortController();
  const { signal } = controller;
  contentSearchRequest = controller;
  const isCurrent = () => !signal.aborted && token === state.searchToken && state.path === viewPath
    && location.hash === viewPath && state.similarGroups === null;
  let stopProgress;
  let data = null;
  let errorMessage = "";
  if (textSearch) {
    // 本文に同じ一文があれば、意味検索のモデルを待たずに表示する。
    const exactParams = new URLSearchParams({ q, scope, epub_exact: "1" });
    fetch(`/api/search/content?${exactParams}`, { signal })
      .then((response) => response.ok ? response.json() : null)
      .then((exact) => {
        if (!isCurrent() || state.contentStatus !== "loading" || !exact?.entries?.length) return;
        state.contentEntries = exact.entries;
        refreshSearchEntries();
      })
      .catch(() => {});
  }
  try {
    // 進捗IDが取れない場合も、結果を取得して表示する。
    const ticket = await fetch("/api/comparisons/start-with-progress", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", signal,
    }).then((response) => response.ok ? response.json() : null).catch(() => null);
    if (!isCurrent()) return false;
    if (ticket?.id) {
      params.set("progress_id", ticket.id);
      stopProgress = watchProgress(`/api/comparisons/status?${new URLSearchParams({ id: ticket.id })}`, (progress) => {
        if (!isCurrent()) return;
        state.contentProgress = progress;
        renderSearchResultStatus();
      });
    }
    const response = await fetch(`${endpoint}?${params}`, { signal });
    data = await response.json().catch(() => ({}));
    if (!response.ok) errorMessage = nookMessage(data.error) || nookText`通信エラー (${response.status})`;
    else if (!Array.isArray(data.entries)) errorMessage = nookText("内容検索に失敗しました");
  } catch (error) {
    errorMessage = nookMessage(error.message) || nookText("内容検索に失敗しました");
  } finally {
    stopProgress?.();
    if (contentSearchRequest === controller) contentSearchRequest = null;
  }
  if (!isCurrent()) return false;
  if (errorMessage) {
    state.contentStatus = "error";
    showStatus(errorMessage, true);
  } else {
    state.contentStatus = "done";
    state.contentEntries = data.entries;
  }
  refreshSearchEntries();
  return true;
}

// 関数: 検索中・失敗・0件を結果欄に表示し、検索の進捗をスピナーに添える。
function renderSearchResultStatus() {
  const search = isSearchMode() && state.similarGroups === null;
  const loading = search && state.contentStatus === "loading";
  const contentFailed = search && state.contentStatus === "error" && state.searchTab !== "name";
  const nameFailed = search && state.nameSearchFailed && state.searchTab !== "content";
  const empty = search && state.entries.length === 0;
  const message = loading ? nookText("検索中…")
    : contentFailed || nameFailed ? nookText("検索に失敗しました")
      : empty ? nookText("一致する項目はありません")
        : state.mode === "trash" && !state.entries.length ? nookText("ゴミ箱は空です") : "";
  elements.searchResultStatus.hidden = !message;
  elements.searchResultSpinner.parentElement.hidden = !loading;
  if (elements.searchResultMessage.textContent !== message) elements.searchResultMessage.textContent = message;
  const labels = {
    model: nookText("モデルを読み込み中"), embedding: nookText("エンベディング中"), vectors: nookText("ベクトル読込中"),
    scope: nookText("対象を集計中"), compare: nookText("比較中"), finish: nookText("結果整理中"),
  };
  const progress = state.contentProgress;
  setSpinnerLabel(elements.searchResultSpinner, loading ? progressLabel(labels[progress?.stage] ?? message, progress) : "");
}

// 関数: タブ・結果の変化を一覧へ反映する（描いた行数は保つ）。
function refreshSearchEntries() {
  if (state.similarGroups !== null) return;
  state.entries = searchTabEntries();
  const existing = new Set(state.entries.map((entry) => entry.path));
  state.checked.forEach((checkedPath) => {
    if (!existing.has(checkedPath)) state.checked.delete(checkedPath);
  });
  renderSearchTabs();
  renderTable();
}

// 関数: 検索結果のタブ（件数・内容検索の状態付き）を描く。類似検索は内容だけなので出さない。
function renderSearchTabs() {
  elements.searchTabs.hidden = state.mode !== "search" || state.similarGroups !== null;
  if (elements.searchTabs.hidden) return;
  const contentCount =
    state.contentStatus === "loading" ? nookText("検索中…") : state.contentStatus === "error" ? nookText("エラー") : String(state.contentEntries.length);
  const nameCount = `${state.nameEntries.length}${state.nameTruncated ? "+" : ""}`;
  const labels = { all: nookText("すべて"), name: nookText`ファイル名 ${nameCount}`, content: nookText`内容 ${contentCount}` };
  for (const button of elements.searchTabs.querySelectorAll("button[data-tab]")) {
    button.textContent = labels[button.dataset.tab];
    button.setAttribute("aria-selected", String(button.dataset.tab === state.searchTab));
  }
}

// 関数: 宛先を保存して表示を更新する（空文字で解除）。
function setDestination(path) {
  state.destination = path;
  if (path) addDestinationHistory(path);
  try {
    if (path) localStorage.setItem(DESTINATION_KEY, path);
    else localStorage.removeItem(DESTINATION_KEY);
  } catch {
    showStatus(nookText("宛先を保存できませんでした（このページを開いている間だけ有効）"), true);
  }
  renderTable();
  renderTree(); // サイドバーの宛先の色も合わせる
}

// 関数: パスの先頭部分（oldPath自身・配下）を新しいパスへ置き換える。該当しなければそのまま返す。
function replacePathPrefix(path, oldPath, newPath) {
  if (path === oldPath) return newPath;
  if (path.startsWith(`${oldPath}/`)) return newPath + path.slice(oldPath.length);
  return path;
}

// 関数: 宛先（またはその上のフォルダー）が名前変更・移動されたら、宛先を新しいパスへ合わせる。
function followDestination(oldPath, newPath) {
  const updated = replacePathPrefix(state.destination, oldPath, newPath);
  if (updated !== state.destination) setDestination(updated);
}

// 定数: 宛先の履歴の保存キーと件数の上限。
const DEST_HISTORY_KEY = "explorer-destination-history";
const DEST_HISTORY_LIMIT = 100;
// 定数: 宛先メニューに一度に見せる件数（超える分はメニューの中でスクロール）。
const DEST_MENU_VISIBLE = 10;

// 関数: 宛先の履歴（新しい順・重複なし）を読む。読めなければ空。
function loadDestinationHistory() {
  try {
    const list = JSON.parse(localStorage.getItem(DEST_HISTORY_KEY) || "[]");
    return Array.isArray(list) ? list.filter((item) => typeof item === "string" && item) : [];
  } catch {
    return [];
  }
}

// 関数: 宛先の履歴を保存する（上限件数まで）。保存できなくても操作は続ける。
function saveDestinationHistory(list) {
  try {
    localStorage.setItem(DEST_HISTORY_KEY, JSON.stringify(list.slice(0, DEST_HISTORY_LIMIT)));
  } catch {
    // 保存できない環境では履歴を残さない
  }
}

// 関数: 宛先にしたフォルダーを履歴の先頭へ足す（同じものは前の位置から外す）。
function addDestinationHistory(path) {
  saveDestinationHistory([path, ...loadDestinationHistory().filter((item) => item !== path)]);
}

// 関数: 指定のフォルダー（とその配下）を履歴から外す。
function removeDestinationHistory(removedPaths) {
  const list = loadDestinationHistory();
  const kept = list.filter((item) => !removedPaths.some((path) => replacePathPrefix(item, path, "") !== item));
  if (kept.length !== list.length) saveDestinationHistory(kept);
}

// 関数: 宛先（またはその上のフォルダー）が削除されたら、宛先を解除する。削除したフォルダーは履歴からも外す。
function dropDestinationUnder(removedPaths) {
  removeDestinationHistory(removedPaths);
  if (removedPaths.some((path) => replacePathPrefix(state.destination, path, "") !== state.destination)) {
    setDestination("");
    showStatus(nookText("宛先のフォルダーが削除されたため、宛先を解除しました"));
  }
}

// 定数: コピー・移動の表示名とAPI。
const TRANSFER_MODES = {
  copy: { label: nookText("コピー"), api: "/api/paste" },
  move: { label: nookText("移動"), api: "/api/move" },
};

// 関数: 項目を宛先へコピー・移動する。確認モーダルで選んでから実行し、成功した項目の結果一覧を返す（中止はnull）。
// destinationを渡すと宛先の代わりにそこへ送る（ドラッグ＆ドロップ。宛先の設定は変えない）。
async function transferEntries(paths, mode, destination = state.destination) {
  if (state.mode === "trash") return null;
  const { label, api } = TRANSFER_MODES[mode];
  const grouping = state.similarGroups;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return null;
  if (!destination) {
    showStatus(nookText("先に宛先のフォルダーを指定してください"), true);
    return null;
  }
  elements.transferTitle.textContent = nookText`${label}の確認`;
  elements.transferMessage.textContent = nookText`${paths.length}件を「${displayLocation(destination)}」へ${label}します。`;
  elements.transferList.replaceChildren(
    ...paths.map((path) => {
      const item = document.createElement("li");
      item.textContent = state.mode !== "folder" ? displayLocation(path) : lastName(path);
      return item;
    }),
  );
  elements.transferOk.textContent = label;
  if ((await showDialog(elements.transferDialog)) !== "ok") return null;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return null;
  showStatus(nookText`${label}中…`);
  try {
    const data = await callApi(api, { sources: paths, destination });
    const succeeded = data.results.filter((result) => result.ok);
    const current = parseHash();
    let nextPath = current.path;
    if (mode === "move") {
      for (const result of succeeded) {
        state.checked.delete(result.path);
        followDestination(result.path, result.new_path);
        if (current.mode === "folder") nextPath = replacePathPrefix(nextPath, result.path, result.new_path);
      }
    }
    // 途中で失敗しても宛先にフォルダーができることがあるため、ツリーを読み直す。
    if (data.results.length) invalidateTree();
    if (nextPath !== current.path) location.hash = pathToHash(nextPath);
    else if (mode === "move") await refreshAfterFileOperation(grouping, succeeded, "移動済み");
    else await loadView();
    renderTree();
    reportResults(data.results, label);
    return succeeded;
  } catch (error) {
    showStatus(nookMessage(error.message), true);
    return null;
  }
}

// 関数: 確認ダイアログを出し、OKならゴミ箱に入れる。
async function deleteEntries(paths) {
  const grouping = state.similarGroups;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return;
  elements.confirmMessage.textContent = nookText`${paths.length}件をゴミ箱に入れます。`;
  elements.confirmList.replaceChildren(
    ...paths.map((path) => {
      const item = document.createElement("li");
      item.textContent = state.mode !== "folder" ? displayLocation(path) : lastName(path);
      return item;
    }),
  );
  const answer = await showDeleteConfirmation(nookText("ゴミ箱に入れる"));
  if (answer !== "ok") return;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return;
  showStatus(nookText("削除中…"));
  try {
    const data = await callApi("/api/delete", { paths });
    const succeeded = data.results.filter((result) => result.ok);
    // 削除した項目（またはその中）が宛先なら解除する。
    dropDestinationUnder(succeeded.map((result) => result.path));
    invalidateTree();
    await refreshAfterFileOperation(grouping, succeeded, "削除済み");
    reportResults(data.results, nookText("削除"));
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: 削除確認の実行ボタンを、行おうとしている操作の文言に合わせる。
function showDeleteConfirmation(label) {
  elements.confirmDialog.querySelector('button[value="ok"]').textContent = label;
  return showDialog(elements.confirmDialog);
}

// 関数: 名前変更ダイアログを出してリネームする。
async function renameEntry(entry) {
  elements.renameInput.value = entry.name;
  const dialogPromise = showDialog(elements.renameDialog);
  // 拡張子を除いた部分を選択状態にする。
  const dot = entry.is_dir ? -1 : entry.name.lastIndexOf(".");
  elements.renameInput.focus();
  elements.renameInput.setSelectionRange(0, dot > 0 ? dot : entry.name.length);
  const answer = await dialogPromise;
  const newName = elements.renameInput.value.trim();
  if (answer !== "ok" || !newName || newName === entry.name) return;
  try {
    const data = await callApi("/api/rename", { path: entry.path, name: newName });
    let searchError = "";
    try {
      await renameReferenceEntry(entry.path, data.path);
    } catch (error) {
      searchError = nookMessage(error.message);
    }
    // チェックと宛先のパスを新しい名前へ置き換える。
    state.checked = new Set([...state.checked].map((path) => replacePathPrefix(path, entry.path, data.path)));
    followDestination(entry.path, data.path);
    // サイドバーの展開状態も新しい名前へ置き換える。
    tree.expanded = new Set([...tree.expanded].map((path) => replacePathPrefix(path, entry.path, data.path)));
    saveTreeExpanded();
    invalidateTree();
    // 今いるフォルダー（またはその上）の名前を変えたら、新しいパスへ移る（サイドバーからの変更）。
    const inside = state.mode === "folder" && (state.path === entry.path || state.path.startsWith(`${entry.path}/`));
    if (inside) {
      location.hash = pathToHash(replacePathPrefix(state.path, entry.path, data.path));
    } else {
      renderTree();
      await loadView();
    }
    const message = nookText`「${entry.name}」を「${newName}」に変更しました`;
    showStatus(searchError ? nookText`${message}。検索結果を保存できません: ${searchError}` : message, Boolean(searchError));
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: ダイアログを開き、閉じたときの戻り値を返す。
function showDialog(dialog) {
  return new Promise((resolve) => {
    dialog.returnValue = "cancel";
    dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
    dialog.showModal();
  });
}

// イベント: 名前入力ダイアログでEnterを押したら「追加／変更」で閉じる。
// フォームの暗黙送信は先頭の送信ボタン（キャンセル）扱いになるため自分で閉じる。日本語変換中のEnterは除く。
elements.renameInput.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  elements.renameDialog.close("ok");
});

// 関数: ︙メニューを開く。画面外にはみ出さない位置へ出す。
function openRowMenu(entry, anchor) {
  if (entry.trashId) {
    const rect = anchor.getBoundingClientRect();
    openDestMenu([{ label: nookText("復元"), run: () => restoreTrashSelection(entry) }], rect.left, rect.bottom);
    return;
  }
  state.menuEntry = entry;
  const isRoot = Boolean(entry.is_root);
  elements.rowMenu.querySelector('[data-action="delete"]').disabled = isRoot;
  elements.rowMenu.querySelector('[data-action="tags"]').closest("li").hidden = entry.is_dir;
  elements.rowMenu.querySelector('[data-action="rename"]').disabled = isRoot;
  // 宛先が未指定ならコピー・移動できない。共有フォルダー自体は移動できない。
  // 長押し・右クリック（宛先の履歴）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.rowMenu.querySelector('[data-action="copy"]'), !state.destination);
  setSoftDisabled(elements.rowMenu.querySelector('[data-action="move"]'), !state.destination || isRoot);
  // 似たものを検索は内容を登録できる種類のファイルだけ。所在フォルダーを開くは検索結果・★一覧だけ。
  const extension = entry.name.split(".").pop().toLowerCase();
  elements.rowMenu.querySelector('[data-action="similar"]').closest("li").hidden =
    entry.is_dir || !SIMILAR_EXTENSIONS.includes(extension);
  elements.rowMenu.querySelector('[data-action="locate"]').closest("li").hidden = state.mode === "folder" && state.similarGroups === null;
  // フォルダーの追加はフォルダーだけ。Windowsで開くはフォルダー・ファイルとも（ファイルは選んだ状態で所在フォルダーを開く）。
  elements.rowMenu.querySelector('[data-action="mkdir"]').closest("li").hidden = !entry.is_dir;
  const winopen = elements.rowMenu.querySelector('[data-action="winopen"]');
  winopen.title = entry.is_dir ? nookText("フォルダーを開く（Windowsのエクスプローラー）") : nookText("エクスプローラーで表示（所在フォルダーで選んだ状態）");
  winopen.querySelector("span").textContent = entry.is_dir ? nookText("Windowsでフォルダーを開く") : nookText("Windowsでファイルを表示");
  // 詳細はファイル・フォルダーとも（フォルダーは配下の件数・合計サイズも出す）。
  elements.rowMenu.querySelector('[data-action="info"]').closest("li").hidden = false;
  // 修復は、2件以上選んだ中の項目なら選んだもの全部（一括修復）、それ以外は直せるかもしれない動画（mp4・m4v・mov）だけ。
  state.menuRepairPaths = state.checked.size > 1 && state.checked.has(entry.path) ? [...state.checked] : null;
  elements.rowMenu.querySelector('[data-action="repair"]').closest("li").hidden =
    !state.menuRepairPaths && (entry.is_dir || !REPAIR_CHECK_EXTENSIONS.includes(extension));
  elements.rowMenu.hidden = false;
  elements.rowMenu.scrollTop = 0;
  const rect = anchor.getBoundingClientRect();
  const menuRect = elements.rowMenu.getBoundingClientRect();
  const edge = 8;
  const bottomLimit = window.innerHeight - menuRect.height - edge;
  const top = rect.bottom <= bottomLimit ? rect.bottom : Math.min(rect.top - menuRect.height, bottomLimit);
  const left = Math.min(rect.right - menuRect.width, window.innerWidth - menuRect.width - edge);
  elements.rowMenu.style.top = `${Math.max(edge, top)}px`;
  elements.rowMenu.style.left = `${Math.max(edge, left)}px`;
}

// 関数: ︙メニューを閉じる。
function closeRowMenu() {
  elements.rowMenu.hidden = true;
  state.menuEntry = null;
}

// イベント: ︙メニューのコピー・移動の長押し・右クリックは、宛先の履歴から選んだフォルダーへコピー・移動する。
for (const mode of ["copy", "move"]) {
  attachSecondaryPress(elements.rowMenu.querySelector(`[data-action="${mode}"]`), (button) => {
    const entry = state.menuEntry;
    if (!entry) return;
    if (mode === "move" && entry.is_root) {
      showStatus(nookText("共有フォルダー自体は移動できません"), true);
      return;
    }
    // ボタンの位置を使うので、履歴を出してから︙メニューを閉じる。
    openTransferDestinations(button, mode, () => transferEntries([entry.path], mode));
    closeRowMenu();
  });
}

// イベント: ︙メニューの各操作。
elements.rowMenu.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button || button.disabled || isSoftDisabled(button) || !state.menuEntry) return;
  const entry = state.menuEntry;
  closeRowMenu();
  if (button.dataset.action === "tags") openTagMenu(entry);
  if (button.dataset.action === "copy") transferEntries([entry.path], "copy");
  if (button.dataset.action === "move") transferEntries([entry.path], "move");
  if (button.dataset.action === "delete") deleteEntries([entry.path]);
  if (button.dataset.action === "rename") renameEntry(entry);
  if (button.dataset.action === "similar") {
    // 空の検索範囲は全共有フォルダーを表す。
    navigateSearch(similarHash(entry.path, ""));
  }
  if (button.dataset.action === "locate") openLocation(entry);
  if (button.dataset.action === "mkdir") addFolder(entry.path);
  if (button.dataset.action === "winopen") openInWindows(entry.path);
  if (button.dataset.action === "info") showFileInfo(entry);
  if (button.dataset.action === "repair") {
    if (state.menuRepairPaths) startRepairBatch(state.menuRepairPaths, nookText`選んだ${state.menuRepairPaths.length}件`);
    else repairEntry(entry);
  }
});

// 関数: フォルダーの中に名前を入れてフォルダーを作る（名前の変更ダイアログを使い回す）。
// 作った後は移動せず、今の一覧の中に作ったときはその行を強調する。
async function addFolder(parentPath) {
  const title = document.getElementById("rename-title");
  const ok = document.getElementById("rename-ok");
  title.textContent = nookText("フォルダーを追加");
  ok.textContent = nookText("追加");
  elements.renameInput.value = nookText("新しいフォルダー");
  const dialogPromise = showDialog(elements.renameDialog);
  elements.renameInput.focus();
  elements.renameInput.select();
  const answer = await dialogPromise;
  title.textContent = nookText("名前の変更");
  ok.textContent = nookText("変更");
  const name = elements.renameInput.value.trim();
  if (answer !== "ok" || !name) return;
  try {
    const data = await callApi("/api/mkdir", { path: parentPath, name });
    // ツリー全体ではなく親だけ読み直し、親と上位を開いて新しいフォルダーをすぐ見せる。
    tree.children.delete(parentPath);
    tree.loading.delete(parentPath);
    for (const path of [...ancestorPaths(parentPath), parentPath]) {
      if (path) tree.expanded.add(path);
    }
    saveTreeExpanded();
    renderTree();
    if (state.mode === "folder" && state.path === parentPath) {
      state.pendingHighlight = data.path;
      await loadView();
      applyPendingHighlight();
    }
    showStatus(nookText`「${displayLocation(parentPath)}」に「${name}」を追加しました`);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: フォルダーをPCのWindowsエクスプローラーで開く（ファイルは選んだ状態で所在フォルダーを開く。スマホから押してもPC側で開く）。
async function openInWindows(path) {
  try {
    const data = await callApi("/api/open-windows", { path });
    showStatus(nookText`Windowsのエクスプローラーで開きました: ${data.windows_path}`);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// イベント: PCは一覧の項目が無いところの右クリックで「フォルダーを追加」「フォルダーを開く」を出す。
// 対象は今のフォルダー。★/ALL/検索表示と共有フォルダー一覧（最上位）では押せない。
document.addEventListener("contextmenu", (event) => {
  if (IS_TOUCH) return;
  const target = event.target;
  const inList = target.closest?.("main.explorer") && !target.closest("tr[data-path], thead");
  if (!inList && target !== document.body && target !== document.documentElement) return;
  event.preventDefault();
  const path = state.path;
  const usable = state.mode === "folder" && !isSearchMode() && Boolean(path);
  openDestMenu(
    [
      { label: nookText("フォルダーを追加"), disabled: !usable, run: () => addFolder(path) },
      { label: nookText("フォルダーを開く（Windows）"), disabled: !usable, run: () => openInWindows(path) },
      { label: nookText("このフォルダーを削除"), disabled: !usable || !path.includes("/"), run: () => deleteCurrentFolder() },
    ],
    event.clientX,
    event.clientY,
  );
});

// 定数: 似たものを検索できる（内容を登録できる）拡張子。
const SIMILAR_EXTENSIONS = [
  "txt", "jpg", "jpeg", "png", "gif", "webp", "bmp", "mp4", "mov", "mkv", "avi", "webm", "pdf", "zip", "rar", "7z",
  "wav", "mp3", "flac", "m4a", "aac", "ogg", "opus", "wma",
];

// 関数: 項目のあるフォルダーを開き、その項目を強調する。
function openLocation(entry) {
  const parent = entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : "";
  state.similarGroups = null;
  state.pendingHighlight = entry.path;
  const hash = pathToHash(parent);
  if (location.hash === hash) {
    loadView().then(applyPendingHighlight);
  } else {
    location.hash = hash;
  }
}

// 関数: 所在フォルダーを開いた後の強調を行う。
function applyPendingHighlight() {
  if (!state.pendingHighlight) return;
  const path = state.pendingHighlight;
  state.pendingHighlight = "";
  if (state.mode === "folder") highlightEntry(path);
}

// イベント: PCは行の右クリックで︙メニューを開く（スマホの長押しは行をつかむ操作のまま）。
elements.body.addEventListener("contextmenu", (event) => {
  if (IS_TOUCH) return;
  const row = event.target.closest("tr[data-path]");
  if (!row) return;
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  if (!entry) return;
  event.preventDefault();
  const point = { getBoundingClientRect: () => new DOMRect(event.clientX, event.clientY, 0, 0) };
  openRowMenu(entry, point);
});

// 定数: 新しいタブでファイルをファイルマネージャーのビュワーで開くときのURLクエリ名（comicは以前の書庫用）。
const OPEN_ENTRY_QUERY = "open";
const OPEN_COMIC_QUERY = "comic";

// 関数: ファイルマネージャーのビュワー（コミックビュワー・動画プレビュー）で開く種類か。
function opensInViewer(entry) {
  return viewerKind(entry) !== "generic";
}

// 関数: 項目を新しいタブで開く。フォルダーはそのフォルダー、画像・動画・書庫は所在フォルダー＋ビュワー、他はファイル本体。
function openEntryInNewTab(entry) {
  let url;
  if (entry.trashId && (entry.is_dir || opensInViewer(entry))) {
    url = `/?${new URLSearchParams({ [OPEN_ENTRY_QUERY]: entry.path })}${TRASH_HASH}`;
  } else if (entry.is_dir) {
    url = `/${pathToHash(entry.path)}`;
  } else if (opensInViewer(entry)) {
    const parent = entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : "";
    url = `/?${new URLSearchParams({ [OPEN_ENTRY_QUERY]: entry.path })}${pathToHash(parent)}`;
  } else {
    url = itemReadUrl("/api/file", entry);
  }
  window.open(url, "_blank", "noopener");
}

// イベント: PCは行の中ボタン（ホイール）で押すとブラウザの自動スクロールを始めない。
elements.body.addEventListener("mousedown", (event) => {
  if (event.button === 1 && event.target.closest("tr[data-path]")) event.preventDefault();
});

// イベント: PCは行の中クリックで新しいタブに開く（今のタブは選択・移動・プレビューしない）。
elements.body.addEventListener("auxclick", (event) => {
  if (event.button !== 1) return;
  const row = event.target.closest("tr[data-path]");
  if (!row) return;
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  if (!entry) return;
  event.preventDefault();
  // 今のタブでは中クリックした行を強調するだけ（選択・移動・スクロールはしない）。
  clearHighlight();
  state.highlight = entry.path;
  row.classList.add("highlight");
  openEntryInNewTab(entry);
});

// 関数: 新しいタブで開いたとき（?open=仮想パス）、所在フォルダーを読んだ後にそのファイルをビュワーで開く。
function openComicFromQuery() {
  const params = new URLSearchParams(location.search);
  const path = params.get(OPEN_ENTRY_QUERY) || params.get(OPEN_COMIC_QUERY);
  if (!path) return false;
  params.delete(OPEN_ENTRY_QUERY);
  params.delete(OPEN_COMIC_QUERY);
  const search = params.toString();
  history.replaceState(history.state, "", `${location.pathname}${search ? `?${search}` : ""}${location.hash}`);
  loadView().then(() => {
    const entry = state.entries.find((item) => item.path === path);
    if (entry && (entry.trashId || opensInViewer(entry))) openEntry(entry);
    else if (state.mode === "folder") highlightEntry(path);
  });
  return true;
}

// 定数: 検索モーダルの入力と検索先履歴の保存先。
const LAST_SEARCH_KEY = "explorer-last-search";
const SEARCH_FOLDER_HISTORY_KEY = "explorer-search-folder-history";
// 状態: 検索モーダルで指定した検索先・見本と、実行中の通信。
let searchFolder = "";
let searchReferencePath = "";
// 状態: ブラウザーから追加した見本と、そのプレビュー用URL。
const searchFiles = new Map();
// 状態: 選んだカギ見本、取得済みの項目情報、一覧とサムネイルの版。
let searchKeyPaths = new Set();
let searchKeyEntries = new Map();
let searchKeyVersion = Date.now();
let searchDraftReady = false;
let searchDraftHash = "";
let referenceRequest = null;

// 関数: 検索先の履歴を新しい順で読む。
function loadSearchFolderHistory() {
  try {
    const saved = JSON.parse(readSetting(SEARCH_FOLDER_HISTORY_KEY) || "[]");
    return Array.isArray(saved) ? saved.filter((path) => typeof path === "string").slice(0, DEST_HISTORY_LIMIT) : [];
  } catch {
    return [];
  }
}

// 関数: 実際に検索したフォルダーを履歴に記録する。
function rememberSearchFolder(scope) {
  const recent = [scope, ...loadSearchFolderHistory().filter((path) => path !== scope)];
  writeSetting(SEARCH_FOLDER_HISTORY_KEY, JSON.stringify(recent.slice(0, DEST_HISTORY_LIMIT)));
}

// 関数: 検索モーダルの入力を保存する。PCから追加した見本はページ内だけに置く。
function saveSearchDraft() {
  if (!searchDraftReady) return;
  writeSetting(LAST_SEARCH_KEY, JSON.stringify({
    q: elements.searchInput.value,
    scope: searchFolder,
    path: searchReferencePath,
    keyPaths: [...searchKeyPaths],
    keyEnabled: elements.searchKeyEnabled.checked,
    threshold: elements.searchThreshold.value,
    advanced: elements.searchAdvanced.open,
    hash: searchDraftHash,
  }));
}

// 関数: 最初にモーダルを開くとき、保存した入力を復元する。
function restoreSearchDraft() {
  let saved = null;
  try {
    saved = JSON.parse(readSetting(LAST_SEARCH_KEY) || "null");
  } catch {
    saved = null;
  }
  elements.searchInput.value = typeof saved?.q === "string" ? saved.q : "";
  const scope = typeof saved?.scope === "string" ? saved.scope : saved?.all ? "" : state.lastFolderPath;
  setSearchFolder(scope);
  searchReferencePath = typeof saved?.path === "string" ? saved.path : "";
  searchKeyPaths = new Set(Array.isArray(saved?.keyPaths) ? saved.keyPaths.filter((path) => typeof path === "string") : []);
  elements.searchKeyEnabled.checked = saved?.keyEnabled === true;
  elements.searchThreshold.value = typeof saved?.threshold === "string" ? saved.threshold : String(loadSimilarityThreshold());
  elements.searchAdvanced.open = saved?.advanced === true;
  searchDraftHash = saved?.hash ?? "";
  searchDraftReady = true;
}

// 関数: 検索に入る前のフォルダーを履歴に記録する。
function navigateSearch(hash) {
  if (location.hash === hash) {
    loadView();
    return;
  }
  const origin = state.lastFolderPath;
  location.hash = hash;
  history.replaceState({ ...history.state, searchOriginFolder: origin }, "");
}

// 関数: 名前を変更した見本検索の行を、更新後の結果としてサーバーに保存する。
async function renameReferenceEntry(oldPath, newPath) {
  const hash = location.hash;
  if (state.mode !== "similar" || state.path !== hash || !state.search.result || !parseHash().sharedSearchId
      || !state.contentEntries.some((entry) => entry.path === oldPath)) return;
  const contentEntries = state.contentEntries.map((entry) => entry.path === oldPath
    ? { ...entry, path: newPath, name: lastName(newPath), location: parentPath(newPath) } : entry);
  const { id } = await callApi("/api/search/shared-results", { ...searchSnapshot(), contentEntries });
  if (location.hash === hash) setSavedSearchUrl(id);
}

// 関数: 検索先の名前をボタンに出す。空のパスは共有フォルダーのルート。
function setSearchFolder(path) {
  searchFolder = path;
  const label = path ? displayLocation(path) : nookText("ルート（全共有フォルダー）");
  elements.searchScope.textContent = label;
  elements.searchScope.title = nookText`検索先: ${label}`;
  elements.searchScope.setAttribute("aria-label", elements.searchScope.title);
}

// 関数: ファイルやカギを指定した見本検索かどうかを判定する。
function hasSearchReference() {
  return Boolean(searchReferencePath || searchFiles.size || (usesSearchKeys() && searchKeyPaths.size));
}

// 関数: チェックが有効な間だけ選択済みのカギ見本を使う。
function usesSearchKeys() {
  return elements.searchKeyEnabled.checked && !elements.searchKeyEnabled.disabled;
}

// 関数: 見本があるときだけ、類似度のしきい値を編集できるようにする。
function updateSearchThreshold() {
  elements.searchThreshold.disabled = !hasSearchReference();
}

// 関数: 上の見本一覧とサムネイルの選択表示を同じパスで同期する。
function syncSearchKeyTiles() {
  for (const tile of elements.searchKeyList.children) {
    const selected = !tile.disabled && (searchKeyPaths.has(tile.dataset.path) || searchReferencePath === tile.dataset.path);
    tile.setAttribute("aria-pressed", String(selected));
  }
}

// 関数: 台帳に残るカギ付きファイルを表示し、外れたタグの選択を解除する。
function renderSearchKeyList(entries) {
  searchKeyEntries = new Map(entries.map((entry) => [entry.path, entry]));
  const tiles = entries.map((entry) => {
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = "search-key-tile";
    tile.dataset.path = entry.path;
    const extension = entry.name.split(".").pop().toLowerCase();
    tile.disabled = !SIMILAR_EXTENSIONS.includes(extension);
    tile.title = tile.disabled ? nookText`${entry.name}（見本に使えない種類）` : displayLocation(entry.path);
    const name = document.createElement("span");
    name.textContent = entry.name;
    tile.append(thumbImage(entry, { standalone: true }) || fileTypeIcon(entry, "search-key-file-icon"), name);
    tile.addEventListener("click", () => {
      if (searchKeyPaths.has(entry.path) || searchReferencePath === entry.path) {
        searchKeyPaths.delete(entry.path);
        if (searchReferencePath === entry.path) searchReferencePath = "";
      } else {
        searchKeyPaths.add(entry.path);
      }
      renderSearchFiles();
    });
    return tile;
  });
  const available = new Set(tiles.filter((tile) => !tile.disabled).map((tile) => tile.dataset.path));
  searchKeyPaths = new Set([...searchKeyPaths].filter((path) => available.has(path)));
  elements.searchKeyList.replaceChildren(...tiles);
  elements.searchKeyEnabled.disabled = tiles.length === 0;
  if (!tiles.length) elements.searchKeyEnabled.checked = false;
  renderSearchFiles();
}

// 関数: 見本の画像や動画フレームを表示し、プレビューできないときは種類アイコンを表示する。
function searchFileThumbnail(entry, source) {
  const frame = document.createElement("span");
  frame.className = "search-file-thumbnail";
  const video = source && entryKind(entry) === "video";
  const media = source ? document.createElement(video ? "video" : "img")
    : entry.path && thumbImage(entry, { standalone: true });
  if (!media) {
    frame.append(fileTypeIcon(entry, "search-file-thumbnail-icon"));
    return frame;
  }
  media.setAttribute("aria-hidden", "true");
  media.addEventListener("error", () => media.replaceWith(fileTypeIcon(entry, "search-file-thumbnail-icon")), { once: true });
  if (video) {
    media.muted = true;
    media.playsInline = true;
    media.preload = "metadata";
    media.addEventListener("loadedmetadata", () => {
      if (media.duration > 0) media.currentTime = Math.min(0.1, media.duration / 2);
    }, { once: true });
    media.src = source;
  } else if (source) {
    media.alt = "";
    media.decoding = "async";
    media.src = source;
  }
  frame.append(media);
  return frame;
}

// 関数: 見本を一覧に並べ、個別に取り除けるようにする。
function renderSearchFiles() {
  const keyPaths = usesSearchKeys() ? [...searchKeyPaths] : [];
  const paths = new Set([searchReferencePath, ...keyPaths].filter(Boolean));
  const files = Array.from(paths, (path) => {
    const entry = searchKeyEntries.get(path) || state.entries.find((item) => item.path === path)
      || { path, name: lastName(path), mtime: searchKeyVersion };
    return { entry, remove: () => {
      if (usesSearchKeys()) searchKeyPaths.delete(path);
      if (searchReferencePath === path) searchReferencePath = "";
    } };
  });
  for (const [entry, source] of searchFiles) {
    files.push({ entry, source, remove: () => {
      if (source) URL.revokeObjectURL(source);
      searchFiles.delete(entry);
    } });
  }
  elements.searchFilesList.replaceChildren(...files.map(({ entry, source, remove }) => {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = entry.name;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "✖";
    button.setAttribute("aria-label", nookText`見本から ${entry.name} を外す`);
    button.addEventListener("click", () => { remove(); renderSearchFiles(); });
    item.append(searchFileThumbnail(entry, source), label, button);
    return item;
  }));
  elements.searchFilesList.hidden = files.length === 0;
  elements.searchKeyList.hidden = !usesSearchKeys();
  syncSearchKeyTiles();
  updateSearchThreshold();
}

// 関数: 選択・ドロップ・貼り付けで渡された見本を今回の一覧に足す。
function addSearchFiles(files) {
  const previousCount = searchFiles.size;
  for (const file of files) {
    const duplicate = [...searchFiles.keys()].some((other) =>
      other.name === file.name && other.size === file.size && other.lastModified === file.lastModified);
    if (duplicate) continue;
    const kind = entryKind(file);
    searchFiles.set(file, kind === "image" || kind === "video" ? URL.createObjectURL(file) : null);
  }
  renderSearchFiles();
  if (searchFiles.size > previousCount) {
    elements.searchFilesList.scrollTop = elements.searchFilesList.scrollHeight;
    if (!referenceRequest) elements.searchProgress.hidden = true;
  }
}

// 関数: ブラウザーが拡張子を付けずに渡した画像に、登録処理が認識できる名前を付ける。
function clipboardSearchFile(file) {
  if (entryKind(file) === "image") return file;
  const extension = file.type.split("/")[1]?.replace(/^x-ms-/, "");
  if (KIND_BY_EXTENSION[extension] !== "image") return null;
  return new File([file], `${file.name || "clipboard"}.${extension}`, { type: file.type, lastModified: file.lastModified });
}

// 関数: 入力を保って検索モーダルを開く。別の検索結果を表示中なら、その検索条件を入れる。
// 押した操作の中で呼ぶと入力欄にカーソルを置いてキーボードも出る（待ってから呼んだ場合、iPhoneはキーボードが出ないことがある）。
function openSearchDialog() {
  if (elements.searchDialog.open) return;
  if (!searchDraftReady) restoreSearchDraft();
  if (isSearchMode() && searchDraftHash !== location.hash) {
    elements.searchInput.value = state.search.q;
    setSearchFolder(state.search.scope);
    searchReferencePath = state.mode === "similar" ? state.search.path : "";
  }
  searchDraftHash = location.hash;
  elements.searchProgress.hidden = true;
  const keyVersion = ++searchKeyVersion;
  renderSearchFiles();
  elements.searchDialog.showModal();
  elements.searchInput.focus();
  elements.searchInput.select();
  fetchTags([`legacy-${SEARCH_KEY_LEVEL}`]).then(({ entries }) => {
    if (elements.searchDialog.open && searchKeyVersion === keyVersion) renderSearchKeyList(entries);
  }).catch((error) => {
    if (elements.searchDialog.open && searchKeyVersion === keyVersion) showStatus(nookMessage(error.message), true);
  });
}

// イベント: 上部の虫眼鏡で検索のモーダルを開く。✖では何もせず閉じる。
elements.searchButton.addEventListener("click", openSearchDialog);
elements.searchClose.addEventListener("click", () => elements.searchDialog.close());
elements.searchDialog.addEventListener("close", () => {
  saveSearchDraft();
  referenceRequest?.abort();
  referenceRequest = null;
  elements.searchSubmit.disabled = false;
  elements.searchDialog.classList.remove("is-file-over");
  if (elements.searchDialog.contains(elements.destMenu)) closeDestMenu();
});
// イベント: モーダルを開いたまま再読み込みした場合も、入力を復元できるよう保存する。
window.addEventListener("pagehide", () => {
  if (elements.searchDialog.open) saveSearchDraft();
});
elements.searchFilesButton.addEventListener("click", () => elements.searchFilesInput.click());
elements.searchKeyEnabled.addEventListener("change", renderSearchFiles);
elements.searchFilesInput.addEventListener("change", () => {
  addSearchFiles(elements.searchFilesInput.files);
  elements.searchFilesInput.value = "";
});
// イベント: ダイアログ内に貼り付けた画像を見本に追加する。
elements.searchDialog.addEventListener("paste", (event) => {
  const clipboard = event.clipboardData;
  if (!clipboard) return;
  const files = clipboard.files.length ? [...clipboard.files]
    : [...clipboard.items].filter((item) => item.kind === "file").map((item) => item.getAsFile()).filter(Boolean);
  const images = files.filter((file) => file.type.startsWith("image/") || (!file.type && entryKind(file) === "image"));
  if (!images.length) return;
  event.preventDefault();
  const references = images.map(clipboardSearchFile).filter(Boolean);
  if (references.length) addSearchFiles(references);
  if (references.length < images.length) {
    elements.searchProgress.textContent = nookText("見本に使えない種類のファイルです");
    elements.searchProgress.hidden = false;
  }
});
elements.searchDialog.addEventListener("dragover", (event) => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  elements.searchDialog.classList.add("is-file-over");
});
elements.searchDialog.addEventListener("dragleave", (event) => {
  if (!elements.searchDialog.contains(event.relatedTarget)) elements.searchDialog.classList.remove("is-file-over");
});
elements.searchDialog.addEventListener("drop", (event) => {
  if (!event.dataTransfer?.files.length) return;
  event.preventDefault();
  elements.searchDialog.classList.remove("is-file-over");
  addSearchFiles(event.dataTransfer.files);
});

// イベント: 検索のモーダルの外側（背景）を押したら何もせず閉じる（枠の内側の余白では閉じない）。
elements.searchDialog.addEventListener("click", (event) => {
  if (event.target !== elements.searchDialog) return;
  const rect = elements.searchDialog.getBoundingClientRect();
  const inside =
    event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
  if (!inside) elements.searchDialog.close();
});

// イベント: 見本指定があれば類似検索し、キーワードだけなら既存の検索を使う。
elements.searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (referenceRequest) return;
  const q = elements.searchInput.value.trim();
  const scope = searchFolder;
  const path = searchReferencePath;
  if (!hasSearchReference()) {
    const all = scope ? `${ALL_HASH}?${new URLSearchParams({ scope })}` : ALL_HASH;
    const hash = q ? searchHash(q, scope) : all;
    searchDraftHash = hash;
    rememberSearchFolder(scope);
    elements.searchDialog.close();
    navigateSearch(hash);
    return;
  }
  const threshold = elements.searchThreshold.valueAsNumber;
  if (!validSimilarityThreshold(threshold)) {
    elements.searchAdvanced.open = true;
    elements.searchThreshold.focus();
    elements.searchProgress.hidden = false;
    elements.searchProgress.textContent = nookText("しきい値は0以上1以下で入力してください");
    return;
  }
  const form = new FormData();
  const keyPaths = usesSearchKeys() ? [...searchKeyPaths] : [];
  form.append("options", JSON.stringify({ q, scope, path, key_paths: keyPaths, threshold }));
  for (const file of searchFiles.keys()) form.append("files", file);
  const request = new AbortController();
  referenceRequest = request;
  elements.searchSubmit.disabled = true;
  elements.searchProgress.hidden = true;
  const endBusy = beginBusy({ label: nookText("見本を使って検索中…"), progress: null });
  try {
    const response = await fetch("/api/search/references", { method: "POST", body: form, signal: request.signal });
    const data = await response.json();
    if (!response.ok) throw new Error(nookMessage(data.error) || nookText`通信エラー (${response.status})`);
    if (request.signal.aborted || !elements.searchDialog.open) return;
    const { id } = await callApi("/api/search/shared-results", {
      mode: "similar",
      nameEntries: [],
      contentEntries: data.entries,
      contentStatus: "done",
      nameTruncated: false,
      originFolder: state.lastFolderPath,
      tab: "content",
      sorted: false,
      sort: state.mode === "stars" ? DEFAULT_SORT.name : state.sort,
    });
    if (request.signal.aborted || !elements.searchDialog.open) return;
    const hash = SIMILAR_HASH + new URLSearchParams({ scope, q, path, reference: "1", id });
    searchDraftHash = hash;
    rememberSearchFolder(scope);
    elements.searchDialog.close();
    navigateSearch(hash);
  } catch (error) {
    if (!request.signal.aborted) {
      elements.searchProgress.textContent = nookMessage(error.message);
      elements.searchProgress.hidden = false;
    }
  } finally {
    endBusy();
    if (referenceRequest === request) {
      referenceRequest = null;
      elements.searchSubmit.disabled = false;
    }
  }
});

// 関数: 共通のフォルダー選択をツリー、このフォルダー、ルート、履歴の順に出す。
function openSearchScopeMenu(event, button, host, selected, select) {
  event.stopPropagation();
  if (!elements.destMenu.hidden && host.contains(elements.destMenu)) {
    closeDestMenu();
    return;
  }
  const current = state.lastFolderPath;
  const items = [
    { label: nookText("フォルダーから選ぶ…"), content: iconLabel("folder_open", nookText("フォルダーから選ぶ…")),
      run: () => openFolderPicker(nookText("検索先を選ぶ"), null, select) },
    { label: nookText("このフォルダー"), pressed: Boolean(current) && selected === current, run: () => select(current) },
    { label: nookText("ルート（全共有フォルダー）"), pressed: selected === "", run: () => select("") },
    ...loadSearchFolderHistory().filter((path) => path && path !== current).map((path) => ({
      label: displayLocation(path),
      pressed: path === selected,
      run: () => select(path),
    })),
  ];
  const rect = button.getBoundingClientRect();
  openDestMenu(items, rect.left, rect.bottom + 6, { host });
}

elements.searchScope.addEventListener("click", (event) => {
  openSearchScopeMenu(event, elements.searchScope, elements.searchDialog, searchFolder, setSearchFolder);
});

// イベント: 検索結果のタブを切り替える。
elements.searchTabs.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-tab]");
  if (!button || !SEARCH_TABS.includes(button.dataset.tab) || button.dataset.tab === state.searchTab) return;
  state.searchTab = button.dataset.tab;
  setSavedSearchUrl();
  state.renderLimit = 0;
  refreshSearchEntries();
});

window.addEventListener("scroll", closeRowMenu, { passive: true });

// イベント: 上部メニュー。
elements.copyButton.addEventListener("click", () => {
  if (!isSoftDisabled(elements.copyButton)) transferEntries([...state.checked], "copy");
});
// イベント: コピーの長押し・右クリックは、宛先の履歴から選んだフォルダーを宛先にしてそこへコピーする。
attachSecondaryPress(elements.copyButton, (button) => {
  const paths = [...state.checked];
  if (!paths.length) {
    showStatus(nookText("コピーする項目を選んでください"), true);
    return;
  }
  openTransferDestinations(button, "copy", () => transferEntries(paths, "copy"));
});
elements.moveButton.addEventListener("click", () => {
  if (!isSoftDisabled(elements.moveButton)) transferEntries([...state.checked], "move");
});
// イベント: 移動の長押し・右クリックは、宛先の履歴から選んだフォルダーを宛先にしてそこへ移動する。
attachSecondaryPress(elements.moveButton, (button) => {
  const paths = [...state.checked];
  if (!paths.length) {
    showStatus(nookText("移動する項目を選んでください"), true);
    return;
  }
  if (state.entries.some((entry) => entry.is_root && state.checked.has(entry.path))) {
    showStatus(nookText("共有フォルダー自体は移動できません"), true);
    return;
  }
  openTransferDestinations(button, "move", () => transferEntries(paths, "move"));
});
elements.destinationButton.addEventListener("click", () => {
  // 今のフォルダーを宛先にする。宛先のフォルダーでもう一度押すと解除する。
  if (state.mode !== "folder" || !state.path) return;
  const clear = state.destination === state.path;
  setDestination(clear ? "" : state.path);
  showStatus(clear ? nookText("宛先を解除しました") : nookText`「${displayLocation(state.path)}」を宛先にしました`);
});
// 関数: 宛先メニュー（履歴・サイドバーの右クリック共通）に項目を並べて、指定の位置に出す。
// itemsは { label, pressed, disabled, run } の配列。
function openDestMenu(items, x, y, options = {}) {
  const menu = elements.destMenu;
  menu.replaceChildren(
    ...items.map((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = item.className || "tool-menu-item dest-menu-item";
      button.setAttribute("role", "menuitem");
      if (item.content) button.append(item.content);
      else button.textContent = item.label;
      button.title = item.label;
      button.setAttribute("aria-label", item.label);
      button.disabled = Boolean(item.disabled);
      if (item.pressed) button.setAttribute("aria-pressed", "true");
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        closeDestMenu();
        item.run?.();
      });
      return button;
    }),
  );
  // 検索ダイアログやフルスクリーン中は、その表示の内側にメニューを置く。
  const host = options.host ?? fullscreenHost();
  if (menu.parentElement !== host) host.append(menu);
  menu.hidden = false;
  // 縦一列のときは10件分の高さまでにし、残りはメニューの中でスクロールする（画面の高さも超えない）。
  menu.style.maxHeight = "";
  menu.scrollTop = 0;
  if (menu.children.length > DEST_MENU_VISIBLE) {
    const limit = menu.children[DEST_MENU_VISIBLE].offsetTop;
    menu.style.maxHeight = `min(${limit}px, calc(100vh - 16px))`;
  }
  const width = menu.offsetWidth;
  const height = menu.offsetHeight;
  menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - width - 8))}px`;
  menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - height - 8))}px`;
}

// 関数: 宛先メニューを閉じる。
function closeDestMenu() {
  elements.destMenu.hidden = true;
}

// 状態: ポップアップメニューを外側のタップで閉じたとき、そのタップの続きを捨てているか。
let popupDismissal = false;

// 関数: 開いているポップアップメニューと閉じる関数の組を返す（外側に触れたら閉じる対象）。
function openPopups() {
  return [
    [elements.destMenu, closeDestMenu],
    [elements.bookmarkMenu, closeBookmarkMenu],
    [elements.toolMenu, () => setToolMenuOpen(false)],
    [elements.rowMenu, closeRowMenu],
  ].filter(([menu]) => !menu.hidden);
}

// 関数: メニューの外側なら、開いているメニューをまとめて閉じる。
function dismissPopupsOutside(target) {
  const popups = openPopups();
  if (!popups.length || popups.some(([menu]) => menu.contains(target))) return false;
  popups.forEach(([, close]) => close());
  return true;
}

// イベント: ポップアップメニューの外側に触れたら、閉じるだけにする（下の一覧・ボタン・ページめくりなどに渡さない）。
// iPhoneは余白のタップでclickが出ないため、触れた瞬間（pointerdown）に閉じる。
window.addEventListener(
  "pointerdown",
  (event) => {
    popupDismissal = dismissPopupsOutside(event.target);
    if (!popupDismissal) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  },
  true,
);
// 閉じたタップに続くイベントも止め、背後の長押しやクリックを発火させない。
for (const type of ["pointerup", "mousedown", "mouseup", "touchstart", "touchend"]) {
  window.addEventListener(
    type,
    (event) => {
      if (popupDismissal) event.stopImmediatePropagation();
    },
    true,
  );
}
window.addEventListener("pointercancel", () => { popupDismissal = false; }, true);
for (const type of ["click", "auxclick", "contextmenu"]) {
  window.addEventListener(type, (event) => {
    if (!popupDismissal && !dismissPopupsOutside(event.target)) return;
    if (type !== "contextmenu") popupDismissal = false;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
}

// イベント: Escでメニューを閉じ、同じキーを背後の画面へ渡さない。
window.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || event.isComposing) return;
  const popups = openPopups();
  if (!popups.length) return;
  popups.forEach(([, close]) => close());
  event.preventDefault();
  event.stopImmediatePropagation();
}, true);

// 関数: 履歴から選んだフォルダーがあるか確かめて宛先にする。無ければ履歴から外す。宛先にできたらtrue。
async function chooseDestinationFromHistory(path) {
  try {
    const data = await callApi(`/api/locate?path=${encodeURIComponent(displayPath(path))}`);
    if (data.path !== path || !data.is_dir) throw new Error("not a folder");
  } catch {
    removeDestinationHistory([path]);
    showStatus(nookText`見つかりません: ${displayPath(path)}（履歴から外しました）`, true);
    return false;
  }
  setDestination(path);
  showStatus(nookText`「${displayLocation(path)}」を宛先にしました`);
  return true;
}

// 関数: ボタンの下に宛先の履歴（新しい順・最大100件、10件を超える分はスクロール、今の宛先に✔）を出す。
// 選んだフォルダーを宛先にし、afterChosenがあれば続けて実行する（移動アイコンは宛先にしてから移動）。
// leadingは履歴の前に置く項目（コピー・移動の「フォルダーから選ぶ」）。
function openDestinationHistory(anchor = elements.destinationButton, afterChosen = null, leading = []) {
  const list = loadDestinationHistory();
  const history = list.length
    ? list.map((path) => ({
        label: displayPath(path),
        content: checkedLabel(path === state.destination, displayPath(path)),
        pressed: path === state.destination,
        run: async () => {
          if ((await chooseDestinationFromHistory(path)) && afterChosen) afterChosen();
        },
      }))
    : [{ label: nookText("宛先の履歴はありません"), disabled: true }];
  const rect = anchor.getBoundingClientRect();
  openDestMenu([...leading, ...history], rect.left, rect.bottom + 6);
}

// 関数: アイコン＋文字の中身（メニュー項目用）を作る。
function iconLabel(name, text) {
  const fragment = document.createDocumentFragment();
  fragment.append(createIcon(name, "menu-item-icon"), document.createTextNode(text));
  return fragment;
}

// 関数: 選択中ならcheckアイコンを頭に付けた中身（メニュー項目用）を作る。
function checkedLabel(checked, text) {
  return checked ? iconLabel("check", text) : document.createTextNode(text);
}

// 関数: コピー・移動の長押し・右クリックのメニュー。先頭の「フォルダーから選ぶ」でツリーのモーダルを開き、続けて宛先の履歴を出す。
function openTransferDestinations(anchor, mode, afterChosen) {
  if (state.mode === "trash") return;
  const title = mode === "move" ? nookText("移動先を選ぶ") : nookText("コピー先を選ぶ");
  openDestinationHistory(anchor, afterChosen, [
    {
      label: nookText("フォルダーから選ぶ…"),
      content: iconLabel("folder_open", nookText("フォルダーから選ぶ…")),
      run: () => openFolderPicker(title, afterChosen),
    },
  ]);
}

// イベント: 旗の長押し（スマホ）・右クリック（PC）で宛先の履歴を出す（旗が薄いときも出す）。
attachSecondaryPress(elements.destinationButton, (button) => openDestinationHistory(button));

window.addEventListener("scroll", closeDestMenu, { passive: true });

// 関数: 今いるフォルダーを確認のうえ中身ごと削除し、親フォルダーへ移る。共有フォルダー自体・最上位・★/ALL/検索では削除しない。
async function deleteCurrentFolder() {
  const path = state.path;
  if (state.mode !== "folder" || !path || !path.includes("/")) {
    showStatus(nookText("このフォルダーは削除できません"), true);
    return;
  }
  await deleteFolder(path, true);
}

// 関数: 確認してフォルダーを中身ごと削除する。今開いているフォルダー（またはその中）を消したら、消したフォルダーの親へ移る。
// onlyCurrentなら、確認中に別のフォルダーへ移っていたときは何もしない（今のフォルダーを消す操作のため）。
async function deleteFolder(path, onlyCurrent = false) {
  if (!path.includes("/")) {
    showStatus(nookText("共有フォルダー自体は削除できません"), true);
    return;
  }
  elements.confirmMessage.textContent = nookText`フォルダー「${lastName(path)}」をゴミ箱に入れます。`;
  const item = document.createElement("li");
  item.textContent = displayPath(path);
  elements.confirmList.replaceChildren(item);
  const answer = await showDeleteConfirmation(nookText("ゴミ箱に入れる"));
  if (answer !== "ok") return;
  if (onlyCurrent && (state.mode !== "folder" || state.path !== path)) return;
  showStatus(nookText("削除中…"));
  try {
    const data = await callApi("/api/delete", { paths: [path] });
    const result = data.results[0];
    if (!result?.ok) {
      reportResults(data.results, nookText("削除"));
      return;
    }
    dropDestinationUnder([path]);
    invalidateTree();
    const inside = state.mode === "folder" && (state.path === path || state.path.startsWith(`${path}/`));
    if (inside) {
      location.hash = pathToHash(path.slice(0, path.lastIndexOf("/")));
    } else {
      renderTree();
      await loadView();
    }
    showStatus(nookText`フォルダー「${lastName(path)}」を削除しました`);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: 確認した時点のゴミ箱だけを完全削除する。
async function emptyTrash(entries) {
  if (!entries.length) {
    showStatus(nookText("ゴミ箱は空です"));
    return;
  }
  elements.confirmMessage.textContent = nookText`ゴミ箱の${entries.length}件を完全に削除します。元に戻せません。`;
  elements.confirmList.replaceChildren(...entries.map((entry) => {
    const row = document.createElement("li");
    row.textContent = displayLocation(entry.path);
    return row;
  }));
  if ((await showDeleteConfirmation(nookText("完全に削除"))) !== "ok") return;
  const { results } = await callApi("/api/trash/empty", { ids: entries.map((entry) => entry.id) });
  invalidateTree();
  await loadView({ background: true });
  reportResults(results, nookText("完全に削除"), displayLocation);
}

// 関数: ゴミ箱の一覧を表示するか、確認画面へ進む。
async function openTrash(empty = false) {
  try {
    if (empty) {
      const { entries } = await callApi("/api/trash");
      await emptyTrash(entries);
    } else if (location.hash === TRASH_HASH) {
      await loadView();
    } else {
      location.hash = TRASH_HASH;
    }
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: 右クリックした項目が選択済みなら、選択したゴミ箱の項目をまとめて復元する。
async function restoreTrashSelection(entry) {
  const entries = state.checked.has(entry.path) ? state.entries.filter((item) => state.checked.has(item.path)) : [entry];
  try {
    const { results, cleared_batches: cleared } = await callApi("/api/trash/restore", { ids: entries.map((item) => item.trashId) });
    if (lastUndo?.mode === "delete" && cleared.includes(lastUndo.batch)) rememberUndo(null);
    if (results.some((item) => item.ok)) {
      invalidateTree();
      await loadView({ background: true });
    }
    const byId = new Map(entries.map((item) => [item.trashId, item.path]));
    reportResults(results.map((item) => ({ ...item, path: item.path ?? byId.get(item.id) })), nookText("復元"), displayLocation);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// イベント: 削除の長押し・右クリックでゴミ箱と現在のフォルダーの操作を開く。
attachSecondaryPress(elements.deleteButton, (button) => {
  const rect = button.getBoundingClientRect();
  openDestMenu([
    { label: nookText("ゴミ箱を見る"), run: () => openTrash() },
    { label: nookText("ゴミ箱を空にする"), run: () => openTrash(true) },
    { label: nookText("今のフォルダーを削除"), run: deleteCurrentFolder, disabled: state.mode !== "folder" || !state.path.includes("/") },
  ], rect.left, rect.bottom + 4);
});
// 関数: ヘッダーの削除とDeleteキーで、同じ選択項目の削除確認を開く。
function deleteCheckedEntries() {
  if (!isSoftDisabled(elements.deleteButton)) deleteEntries([...state.checked]);
}
elements.deleteButton.addEventListener("click", deleteCheckedEntries);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Delete" || event.repeat || event.isComposing || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  if (event.target.closest?.("input:not([type='checkbox']), textarea, select, [contenteditable]:not([contenteditable='false'])")) return;
  if (document.querySelector("dialog[open]") || overlayEntry || comicState.entry || openPopups().length || drag) return;
  if (isSoftDisabled(elements.deleteButton)) return;
  event.preventDefault();
  deleteCheckedEntries();
});
// ===== ブックマーク（フォルダー・選択・強調を記録して再現する。保存はこのブラウザーのlocalStorage） =====

// 定数: メニューに一度に見せる行数（新規追加＋ブックマーク10件）。
const BOOKMARK_MENU_ROWS = 11;
// 定数: ブックマークの保存キーと名前の長さの上限。
const BOOKMARKS_KEY = "explorer-bookmarks";
const BOOKMARK_NAME_MAX = 200;

// 関数: ブックマークを登録順に読む。未保存なら空、壊れていればエラーにして上書きを防ぐ。
function loadBookmarks() {
  let text;
  try {
    text = localStorage.getItem(BOOKMARKS_KEY);
  } catch {
    throw new Error(nookText("このブラウザーではブックマークを保存できません"));
  }
  if (!text) return [];
  let list;
  try {
    list = JSON.parse(text);
  } catch {
    throw new Error(nookText("ブックマークの保存内容が壊れています"));
  }
  if (!Array.isArray(list)) throw new Error(nookText("ブックマークの保存内容が壊れています"));
  return list.filter((item) => item && typeof item === "object" && typeof item.id === "string");
}

// 関数: ブックマークを保存する。保存できなければエラー。
function saveBookmarks(list) {
  try {
    localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(list));
  } catch {
    throw new Error(nookText("ブックマークを保存できませんでした"));
  }
}

// 関数: ブックマークの名前を検証する（前後の空白は除く）。
function bookmarkName(value) {
  const name = typeof value === "string" ? value.trim() : "";
  if (!name) throw new Error(nookText("ブックマークの名前を入力してください"));
  if (name.length > BOOKMARK_NAME_MAX) throw new Error(nookText`ブックマークの名前は${BOOKMARK_NAME_MAX}文字までです`);
  return name;
}

// 関数: ブックマークを追加・名前変更・削除する（bodyは { action: "add" | "rename" | "delete", ... }）。
function updateBookmarks(body) {
  const bookmarks = loadBookmarks();
  if (body.action === "add") {
    // HTTP（LAN）ではcrypto.randomUUIDが使えないため、時刻と乱数でIDを作る。
    const bookmark = {
      id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`,
      name: bookmarkName(body.name),
      path: body.path || "",
      checked: [...(body.checked || [])],
      highlight: body.highlight || "",
      created: new Date().toISOString(),
    };
    saveBookmarks([...bookmarks, bookmark]);
    return bookmark;
  }
  const target = bookmarks.find((item) => item.id === body.id);
  if (!target) throw new Error(nookText("ブックマークが見つかりません"));
  if (body.action === "rename") {
    target.name = bookmarkName(body.name);
    saveBookmarks(bookmarks);
    return target;
  }
  if (body.action === "delete") {
    saveBookmarks(bookmarks.filter((item) => item !== target));
    return {};
  }
  throw new Error(nookText("ブックマークの操作が不正です"));
}

// 関数: ブックマークの場所の表示名（空は共有フォルダーの一覧）。
function bookmarkPlace(path) {
  return path ? displayPath(path) : nookText("共有フォルダーの一覧");
}

// 関数: ブックマークのダイアログを出す。名前だけ編集でき、フォルダー・選択・強調は表示のみ。
// 戻り値は { action: "ok" | "delete" | "cancel", name }。
async function showBookmarkDialog({ title, name, path, checked, highlight, okLabel, deletable }) {
  elements.bookmarkTitle.textContent = title;
  elements.bookmarkName.value = name;
  elements.bookmarkOk.textContent = okLabel;
  elements.bookmarkDelete.hidden = !deletable;
  const rows = [
    [nookText("フォルダー"), bookmarkPlace(path)],
    [nookText("選択"), checked.length ? nookText`${checked.length}件: ${checked.map(lastName).join("、")}` : nookText("なし")],
    [nookText("強調"), highlight ? lastName(highlight) : nookText("なし")],
  ];
  elements.bookmarkInfo.replaceChildren(
    ...rows.flatMap(([label, value]) => {
      const term = document.createElement("dt");
      term.textContent = label;
      const detail = document.createElement("dd");
      detail.textContent = value;
      return [term, detail];
    }),
  );
  const closed = showDialog(elements.bookmarkDialog);
  elements.bookmarkName.focus();
  elements.bookmarkName.select();
  const action = await closed;
  return { action, name: elements.bookmarkName.value.trim() };
}

// イベント: ダイアログの削除（Enterでの送信が削除にならないよう、送信ボタンにはしない）。
elements.bookmarkDelete.addEventListener("click", () => elements.bookmarkDialog.close("delete"));

// 関数: 今のフォルダー・選択・強調をブックマークに追加する（通常のフォルダー表示のときだけ）。
async function addBookmark() {
  if (state.mode !== "folder") return;
  const path = state.path;
  const checked = state.entries.filter((entry) => state.checked.has(entry.path)).map((entry) => entry.path);
  const highlight = state.highlight || "";
  const answer = await showBookmarkDialog({
    title: nookText("ブックマークを追加"),
    name: path ? lastName(path) : nookText("共有フォルダー"),
    path,
    checked,
    highlight,
    okLabel: nookText("追加"),
    deletable: false,
  });
  if (answer.action !== "ok") return;
  try {
    updateBookmarks({ action: "add", name: answer.name, path, checked, highlight });
    showStatus(nookText`ブックマーク「${answer.name}」を追加しました`);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: ブックマークの名前を変える・削除する（右クリック・長押し）。
async function editBookmark(bookmark) {
  const answer = await showBookmarkDialog({
    title: nookText("ブックマークの編集"),
    name: bookmark.name,
    path: bookmark.path,
    checked: bookmark.checked || [],
    highlight: bookmark.highlight || "",
    okLabel: nookText("保存"),
    deletable: true,
  });
  try {
    if (answer.action === "ok" && answer.name !== bookmark.name) {
      updateBookmarks({ action: "rename", id: bookmark.id, name: answer.name });
      showStatus(nookText`ブックマークの名前を「${answer.name}」にしました`);
    } else if (answer.action === "delete") {
      elements.confirmMessage.textContent = nookText`ブックマーク「${bookmark.name}」を削除します（フォルダーやファイルは消えません）。`;
      elements.confirmList.replaceChildren();
      if ((await showDeleteConfirmation(nookText("削除"))) !== "ok") return;
      updateBookmarks({ action: "delete", id: bookmark.id });
      showStatus(nookText`ブックマーク「${bookmark.name}」を削除しました`);
    }
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  }
}

// 関数: ブックマークのフォルダーへ移り、読み込み後に選択と強調を戻す。フォルダーが無ければ移らない。
async function openBookmark(bookmark) {
  if (bookmark.path) {
    try {
      const data = await callApi(`/api/locate?path=${encodeURIComponent(displayPath(bookmark.path))}`);
      if (data.path !== bookmark.path || !data.is_dir) throw new Error("not a folder");
    } catch {
      showStatus(nookText`見つかりません: ${bookmarkPlace(bookmark.path)}`, true);
      return;
    }
  }
  state.pendingBookmark = { checked: bookmark.checked || [], highlight: bookmark.highlight || "" };
  const hash = pathToHash(bookmark.path);
  if (state.mode === "folder" && state.path === bookmark.path) {
    await loadView();
    applyPendingBookmark();
  } else {
    location.hash = hash;
  }
}

// 関数: 移った先で、ブックマークの選択（今もある項目だけ）と強調を戻す。
function applyPendingBookmark() {
  const pending = state.pendingBookmark;
  if (!pending) return;
  state.pendingBookmark = null;
  if (state.mode !== "folder") return;
  const existing = new Set(state.entries.map((entry) => entry.path));
  state.checked = new Set(pending.checked.filter((path) => existing.has(path)));
  state.anchor = "";
  refreshChecked();
  // 強調は登録時のとおりにする（祖先へ戻ったときの子フォルダーの強調などは消す）。
  clearHighlight();
  if (pending.highlight && existing.has(pending.highlight)) {
    highlightEntry(pending.highlight);
    return;
  }
  // 強調が無ければ、並び順で最初の選択項目までスクロールする。
  const first = state.sorted.find((entry) => state.checked.has(entry.path));
  if (first) scrollToEntry(first.path);
}

// 関数: メニューの1行を作る。
function bookmarkMenuItem(label, title) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "tool-menu-item dest-menu-item";
  button.setAttribute("role", "menuitem");
  button.textContent = label;
  button.title = title;
  return button;
}

// 関数: ブックマークのメニューを開く（先頭は新規追加、以降は新しい順。10件分の高さで残りはスクロール）。
async function openBookmarkMenu() {
  let bookmarks;
  try {
    bookmarks = loadBookmarks().reverse(); // 新しい順
  } catch (error) {
    showStatus(nookText`ブックマークを読み込めません: ${nookMessage(error.message)}`, true);
    return;
  }
  const add = bookmarkMenuItem(nookText("＋ 新規追加"), nookText("今のフォルダー・選択・強調をブックマークに追加"));
  add.disabled = state.mode !== "folder";
  add.addEventListener("click", (event) => {
    event.stopPropagation();
    closeBookmarkMenu();
    addBookmark();
  });
  const items = bookmarks.map((bookmark) => {
    const button = bookmarkMenuItem(bookmark.name, `${bookmark.name}\n${bookmarkPlace(bookmark.path)}`);
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      closeBookmarkMenu();
      openBookmark(bookmark);
    });
    // 右クリック（PC）・長押し（スマホ）で名前の変更・削除。
    attachSecondaryPress(button, () => {
      closeBookmarkMenu();
      editBookmark(bookmark);
    });
    return button;
  });
  const menu = elements.bookmarkMenu;
  menu.replaceChildren(add, ...items);
  menu.hidden = false;
  menu.scrollTop = 0;
  menu.style.maxHeight = `${add.offsetHeight * BOOKMARK_MENU_ROWS + 8}px`;
  elements.bookmarkButton.setAttribute("aria-expanded", "true");
  const rect = elements.bookmarkButton.getBoundingClientRect();
  menu.style.top = `${rect.bottom + 6}px`;
  menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - menu.offsetWidth - 8))}px`;
}

// 関数: ブックマークのメニューを閉じる。
function closeBookmarkMenu() {
  elements.bookmarkMenu.hidden = true;
  elements.bookmarkButton.setAttribute("aria-expanded", "false");
}

// イベント: ブックマークボタンでメニューを開閉する。
elements.bookmarkButton.addEventListener("click", (event) => {
  event.stopPropagation();
  if (elements.bookmarkMenu.hidden) openBookmarkMenu();
  else closeBookmarkMenu();
});

// 関数: 操作可能な項目のパスだけを集める。
function selectablePaths() {
  return state.entries.filter((entry) => !entry.operationStatus).map((entry) => entry.path);
}

// イベント: すべて選択。
elements.selectAll.addEventListener("change", () => {
  state.checked = elements.selectAll.checked
    ? new Set(selectablePaths())
    : new Set();
  renderTable();
});

// イベント: PCのCtrl＋A（Macは⌘＋A）で一覧の項目をすべて選択する（全選択のチェックと同じ）。
// 入力欄の文字選択、ダイアログ・メニュー・プレビュー・ビュワーの表示中はブラウザ・各画面の操作に任せる。
document.addEventListener("keydown", (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.code !== "KeyA") return;
  if (event.target.closest?.("input, textarea, select, [contenteditable='true']")) return;
  if (document.querySelector("dialog[open]") || overlayEntry || comicState.entry) return;
  if (!elements.rowMenu.hidden || !elements.destMenu.hidden || !elements.toolMenu.hidden) return;
  event.preventDefault();
  state.checked = new Set(selectablePaths());
  renderTable();
});

// イベント: 列見出しクリックで並べ替え。
document.querySelectorAll(".sortable").forEach((header) => {
  header.addEventListener("click", () => {
    if (state.similarGroups !== null) return;
    const key = header.dataset.sort;
    state.sort =
      state.sort.key === key
        ? { key, direction: state.sort.direction === "asc" ? "desc" : "asc" }
        : { key, direction: key === "starred" ? "desc" : "asc" };
    // 検索結果も見出しで並べ替えたら、ファイル名一致・内容一致の区別なくその列で並べる。
    if (isSearchMode()) {
      state.searchSorted = true;
      setSavedSearchUrl();
    }
    renderTable();
  });
});

// 状態: 履歴の位置ごとの、離れたときの表示・スクロール位置・描いた行数（戻る・進むで元の位置へ戻すため）。
const scrollMemory = new Map();

// 関数: 今の履歴の位置の表示とスクロール位置・描いた行数を記録する。
function rememberScroll() {
  scrollMemory.set(state.historyIndex, {
    mode: state.mode,
    path: state.path,
    y: window.scrollY,
    rows: state.renderLimit,
  });
}

// 関数: 一覧の項目を強調だけする（スクロールはしない）。
function markHighlight(path) {
  clearHighlight();
  state.highlight = path;
  [...elements.body.rows].find((row) => row.dataset.path === path)?.classList.add("highlight");
}

// イベント: 戻る・進む・パンくずでの階層移動。
window.addEventListener("hashchange", async () => {
  // 離れる表示のスクロール位置を記録する（スクロールの復元は手動なので、まだ元の位置のまま）。
  rememberScroll();
  // 履歴の位置を数える。番号のない履歴は新しく移った先（その先の進む履歴は消える）。
  const known = Number.isInteger(history.state?.explorerIndex);
  if (known) {
    state.historyIndex = history.state.explorerIndex;
  } else {
    state.historyIndex += 1;
    history.replaceState({ ...(history.state || {}), explorerIndex: state.historyIndex }, "");
    saveHistoryMaxIndex(state.historyIndex);
  }
  // 祖先のフォルダーへ戻ったときは、直前にいた側の子フォルダーを強調する。
  const before = { mode: state.mode, path: state.path };
  const hash = location.hash;
  const index = state.historyIndex;
  const previousView = state.similarGroups?.originHash === hash ? state.similarGroups.previousView : null;
  await loadView();
  if (location.hash !== hash || state.historyIndex !== index) return;
  state.returningFromSimilarGroups = false;
  updateToolbar();
  const child = before.mode === "folder" && state.mode === "folder" ? childTowards(state.path, before.path) : "";
  const childExists = Boolean(child) && state.sorted.some((entry) => entry.path === child);
  // 戻る・進むで記録がある表示は、離れたときの位置へ戻す（記録した行数まで描いてから）。子フォルダーは強調だけする。
  const saved = known ? scrollMemory.get(state.historyIndex) : null;
  if (previousView) {
    const existing = new Set(state.entries.map((entry) => entry.path));
    state.checked = new Set(previousView.checked.filter((path) => existing.has(path)));
    state.anchor = existing.has(previousView.anchor) ? previousView.anchor : "";
    if (previousView.rows > state.renderLimit) appendRows(previousView.rows - state.renderLimit);
    if (existing.has(previousView.highlight)) markHighlight(previousView.highlight);
    refreshChecked();
    window.scrollTo(0, previousView.y);
  } else if (saved && saved.mode === state.mode && saved.path === state.path) {
    if (saved.rows > state.renderLimit) appendRows(saved.rows - state.renderLimit);
    if (childExists) markHighlight(child);
    window.scrollTo(0, saved.y);
  } else if (child) {
    // 祖先へ移ったとき（記録なし）は子フォルダーを強調して中央へ。消えていたら（削除後など）元の位置の前後の項目、項目が無ければ先頭へ。
    const target = childExists ? child : neighborOf(child);
    if (target) highlightEntry(target);
    else window.scrollTo(0, 0);
  } else {
    // 新しく移った表示は先頭から。
    window.scrollTo(0, 0);
  }
  applyPendingHighlight();
  applyPendingBookmark();
  saveLastView();
});

// イベント: 類似グループ表示は元の一覧に戻り、通常の一覧では履歴を1つ戻る。
elements.backButton.addEventListener("click", () => {
  if (state.returningFromSimilarGroups) return;
  if (state.mode === "similarGroups") closeSimilarGroups();
  else if (state.historyIndex > 0) history.back();
});

// ===== ⋮メニュー（同期） =====

// 定数: 同期の状態を問い合わせる間隔（ミリ秒）。
const SYNC_POLL_INTERVAL = 1500;
// 定数: 同期の状態を取得できなかったときの再確認間隔（ミリ秒）。
const SYNC_RETRY_INTERVAL = 5000;
// 状態: 同期の完了待ちタイマー。
let syncPollTimer = null;

// 関数: ⋮メニューを開閉する。
function setToolMenuOpen(open) {
  elements.toolMenu.hidden = !open;
  elements.toolMenuButton.setAttribute("aria-expanded", String(open));
}

// 関数: 同期の実行中表示を切り替える（実行中は押せない）。
function setSyncRunning(running, progress = null) {
  elements.syncButton.disabled = running;
  elements.syncButton.textContent = running ? (progress?.stage === "rag" ? nookText("同期後のRAG登録中…") : nookText("同期中…")) : nookText("同期");
  syncRunning = running;
  syncProgress = progress;
  updateLegacyRagProgress();
  sampleLegacyRagTiming(running ? progress : null);
  updateBackgroundSpinner();
}

// 状態: 台帳更新からRAG登録までの同期の進捗。
let syncRunning = false;
let syncProgress = null;
// 状態: 改修前から実行中のワーカーに限り、サーバーの集計結果を一度読む。
let legacyRagProgress = null;
// 状態: 旧ワーカーでは画面を開いてからの処理件数と時間を計測する。
let legacyRagTiming = null;

// 関数: 再起動前の旧サーバーが配信できる静的ファイルから、今回と累計の件数だけを読む。
async function updateLegacyRagProgress() {
  if (!syncRunning || syncProgress?.stage !== "rag" || !Number.isInteger(syncProgress.total)
      || Number.isInteger(syncProgress.already_current)) {
    legacyRagProgress = null;
    return;
  }
  if (legacyRagProgress?.jobTotal === syncProgress.total) return;
  const snapshot = { jobTotal: syncProgress.total, alreadyCurrent: 0 };
  legacyRagProgress = snapshot;
  try {
    const response = await fetch("/vendor/file-icons/ragstat.svg", { cache: "no-store" });
    if (!response.ok) return;
    const payload = new DOMParser().parseFromString(await response.text(), "image/svg+xml").documentElement;
    if (legacyRagProgress !== snapshot || Number(payload.getAttribute("data-job-total")) !== snapshot.jobTotal) return;
    const total = Number(payload.getAttribute("data-total"));
    if (!Number.isSafeInteger(total) || total < snapshot.jobTotal) return;
    snapshot.alreadyCurrent = Math.max(0, total - snapshot.jobTotal);
    updateBackgroundSpinner();
  } catch (error) {
    console.warn("RAG進捗の総数を取得できませんでした", error);
  }
}

// 関数: 旧ワーカーの完了件数が増えた時点で実測時間を記録する。
function sampleLegacyRagTiming(progress) {
  if (progress?.stage !== "rag" || Number.isFinite(progress.elapsed_seconds)
      || !Number.isInteger(progress.done) || !Number.isInteger(progress.total)) {
    legacyRagTiming = null;
    return;
  }
  const now = performance.now();
  if (legacyRagTiming?.total !== progress.total || progress.done < legacyRagTiming.done) {
    legacyRagTiming = { total: progress.total, initialDone: progress.done, start: now, done: progress.done, elapsed: 0 };
  } else if (progress.done > legacyRagTiming.done) {
    legacyRagTiming.done = progress.done;
    legacyRagTiming.elapsed = (now - legacyRagTiming.start) / 1000;
  }
}

// 関数: 平均は秒まで、残り時間は1分以上なら分まで表示する。
function formatRagDuration(seconds, showSeconds) {
  const units = [["day", 86400], ["hour", 3600], ["minute", 60], ["second", 1]];
  let remaining = Math.round(seconds);
  const parts = [];
  for (const [unit, length] of units) {
    if (unit === "second" && !showSeconds && parts.length) break;
    const count = Math.floor(remaining / length);
    if (count > 0 || (unit === "second" && !parts.length)) {
      parts.push(new Intl.NumberFormat(nookLanguage, { style: "unit", unit, unitDisplay: "short" }).format(count));
    }
    remaining %= length;
  }
  return nookLanguage === "ja" ? parts.join("").replace(/\s+/g, "") : parts.join(" ");
}

// 関数: 持ち越し分を除いて1ファイルあたりの時間と残り時間を見積もる。
function ragTimingLabel(progress) {
  const sample = legacyRagTiming;
  const processed = Number.isFinite(progress.elapsed_seconds)
    ? progress.done - progress.already_current
    : (sample ? sample.done - sample.initialDone : 0);
  const elapsed = progress.elapsed_seconds ?? sample?.elapsed;
  if (!(processed > 0) || !(elapsed > 0)) return nookText("平均・残り時間を計測中…");
  const average = elapsed / processed;
  const remaining = Math.max(0, progress.total - progress.done);
  return nookText`平均 ${formatRagDuration(average, true)}/ファイル ｜ 残り ${formatRagDuration(average * remaining, false)}`;
}

// 状態: 一括修復・一括分割の実行中か。
let repairRunning = false;
let splitRunning = false;
let repairProgress = null;
let splitProgress = null;
// 状態: Eventトリマーの実行中だけ、同期と同じ位置に進捗を追加する。
let eventBackgroundProgress = "";
// 定数: 修復・分割の処理中に断るときの文言（サーバーと同じ）。
const BUSY_MESSAGE = nookText("処理中です（修復・分割）。終わってからやり直してください");

// 関数: 共有先と同期の工程名を、実測した件数に添える。
function syncProgressLabel(progress) {
  const stages = {
    prepare: nookText("台帳を準備中"), scan: nookText("フォルダーを探索中"), files: nookText("ファイル確認"), "new-files": nookText("見つかったファイルを確認"),
    folders: nookText("フォルダーの更新日時を確認"), listings: nookText("更新フォルダーの中身を確認"),
    videos: nookText("動画情報を確認"), ledger: nookText("台帳を更新中"), rag: nookText("RAG登録中"),
  };
  const stage = stages[progress?.stage];
  const scope = progress?.folder ? `・${progress.folder}` : "";
  const carried = legacyRagProgress?.alreadyCurrent ?? 0;
  const counts = carried && progress?.stage === "rag"
    ? { done: progress.done + carried, total: progress.total + carried }
    : progress;
  return progressLabel(stage ? nookText`同期中${scope}・${stage}` : nookText("同期中"), counts, nookText("件"));
}

// 関数: スピナーの進捗表示と読み上げを同じ文言に揃える。
function setSpinnerLabel(element, label) {
  const status = document.getElementById(element.getAttribute("aria-controls"));
  if (status.textContent !== label) status.textContent = label;
  if (!label) status.classList.remove("is-visible");
  element.setAttribute("aria-label", label || nookText("処理の進捗"));
}

// 定数: タップしたときだけ進捗を表示する時間（ミリ秒）。
const SPINNER_HINT_TIME = 3000;
// 状態: 各スピナーのタップ表示を消すタイマー。
const spinnerHintTimers = new WeakMap();
document.addEventListener("click", (event) => {
  const trigger = event.target.closest("[data-spinner-progress]");
  if (!trigger) return;
  const status = document.getElementById(trigger.getAttribute("aria-controls"));
  if (!status.textContent) return;
  clearTimeout(spinnerHintTimers.get(status));
  status.classList.add("is-visible");
  spinnerHintTimers.set(status, setTimeout(() => status.classList.remove("is-visible"), SPINNER_HINT_TIME));
});

// 関数: ツールバーの小さなスピナーに、同時に動いている工程の実測進捗を出す。
function updateBackgroundSpinner() {
  const spinnerElement = document.getElementById("sync-spinner");
  const label = [
    syncRunning && syncProgressLabel(syncProgress),
    repairRunning && progressLabel(repairProgress?.scanning ? nookText("修復対象を確認中") : nookText("修復中"), repairProgress, nookText("本")),
    splitRunning && progressLabel(splitProgress?.scanning ? nookText("分割対象を確認中") : nookText("分割中"), splitProgress, nookText("本")),
    eventBackgroundProgress,
  ]
    .filter(Boolean)
    .join(" ／ ");
  spinnerElement.parentElement.hidden = !label;
  const isRag = syncRunning && syncProgress?.stage === "rag";
  const summary = isRag ? `${label}\n${ragTimingLabel(syncProgress)}` : label;
  const currentPath = isRag ? syncProgress.current : "";
  setSpinnerLabel(spinnerElement, currentPath ? `${summary}\n${currentPath}` : summary);
}

// 関数: 同期の結果を✖で閉じるまで残る表示で出す（ほかの表示はこの下に出る）。
function showSyncToast(message, isError = false, failures = []) {
  elements.syncToastMessage.textContent = message;
  const items = document.createDocumentFragment();
  for (const { stage, path, error } of failures) {
    const item = document.createElement("li");
    item.textContent = `${stage} ${path} — ${nookMessage(error)}`;
    items.append(item);
  }
  elements.syncToastErrors.replaceChildren(items);
  elements.syncToastErrors.hidden = !failures.length;
  elements.syncToast.classList.toggle("error", isError);
  elements.syncToast.hidden = false;
}

// イベント: ✖で同期の結果の表示を閉じる。
// フルスクリーンの画面の中へ移したトーストの操作が、プレビュー・コミックビュワーのタップ（ページめくりなど）にならないようにする。
for (const type of ["click", "pointerdown", "pointerup", "touchstart", "touchend"]) {
  document.querySelector(".toast-stack").addEventListener(type, (event) => event.stopPropagation());
}

// エラーのトーストは✖で閉じる。
elements.errorToastClose.addEventListener("click", () => {
  elements.errorToast.hidden = true;
});

elements.syncToastClose.addEventListener("click", () => {
  elements.syncToast.hidden = true;
});

// 関数: 台帳とRAG登録の結果を、失敗したパスと理由を添えて表示する。
function showSyncResult(data) {
  if (data.error) {
    showSyncToast(nookText`同期に失敗しました: ${nookMessage(data.error)}`, true);
    return;
  }
  const result = data.result || {};
  const changes = result.added || result.changed || result.removed
    ? nookText`追加${result.added}・更新${result.changed}・削除${result.removed}` : nookText("変更なし");
  const failed = result.errors?.length ? nookText`、失敗${result.errors.length}件` : "";
  const rag = result.rag?.result;
  const ragError = result.rag?.error || rag?.error;
  const registration = rag
    ? nookText`／RAG 新規${rag.indexed}・再利用${rag.reused}・解除${rag.removed}・失敗${rag.failed}` : "";
  const ragFailure = ragError ? nookText`／RAG登録失敗: ${nookMessage(ragError)}` : "";
  const failures = [
    ...(result.errors || []).map((entry) => ({ ...entry, stage: nookText("同期") })),
    ...(rag?.errors || []).map((entry) => ({ ...entry, stage: nookText("RAG登録") })),
  ];
  showSyncToast(nookText`同期完了: ${changes}${failed}${registration}${ragFailure}`, Boolean(failures.length || ragError), failures);
}

// 関数: 同期の状態を取得する（待ち中の問い合わせは画面を操作中表示にしない）。
async function fetchSyncState(method = "GET") {
  const response = await fetch("/api/sync", { method });
  const data = await response.json();
  if (method === "POST" && !response.ok && typeof data?.error === "string" && data.error) {
    return data;
  }
  if (!response.ok || typeof data?.running !== "boolean") {
    throw new Error(nookText`通信エラー (${response.status})`);
  }
  return data;
}

// 関数: 確認できた同期の完了を表示し、通信が切れたときは状態確認だけを続ける。
function waitSync(showCompletion = true, delay = SYNC_POLL_INTERVAL) {
  clearTimeout(syncPollTimer);
  const timer = setTimeout(async () => {
    let data;
    try {
      data = await fetchSyncState();
    } catch {
      if (syncPollTimer === timer) waitSync(showCompletion, SYNC_RETRY_INTERVAL);
      return;
    }
    if (syncPollTimer !== timer) return;
    if (data.running) {
      setSyncRunning(true, data.progress);
      waitSync();
      return;
    }
    syncPollTimer = null;
    setSyncRunning(false);
    if (showCompletion && (data.result || data.error)) {
      showSyncResult(data);
      loadView();
    }
  }, delay);
  syncPollTimer = timer;
}

// ===== Eventトリマー =====

// 定数: 設定一覧、編集フォームと共有の進捗表示。
const eventTrimmer = Object.fromEntries(
  ["button", "dialog", "spinner", "status", "errors", "retry", "stop", "settings", "settings-region",
    "form", "reference", "file", "pick", "scope", "scope-label", "threshold", "start", "end", "reset", "save"]
    .map((name) => [name, document.getElementById(`event-trimmer-${name}`)]),
);
// 状態: 編集中の設定と、サーバーから受け取った状態。
let eventDraft = null;
let eventFile = null;
let eventScope = null;
let eventScopeSelected = false;
let eventTrimmerData = { settings: [], job: null };
let eventTrimmerSignature = "";
let eventTrimmerTimer = null;
let eventTrimmerVersion = 0;
let eventTrimmerBusy = false;
let eventTrimmerUploading = false;
let eventTrimmerError = "";

// 関数: 新規または一覧から選んだ設定を入力欄に入れる。
function setEventDraft(setting = null) {
  eventDraft = setting;
  eventFile = null;
  eventTrimmer.file.value = "";
  eventTrimmer.reference.value = setting?.reference ? eventReferenceLabel(setting) : "";
  eventTrimmer.threshold.value = setting?.threshold ?? 0.99;
  eventTrimmer.start.value = setting?.start ?? 0;
  eventTrimmer.end.value = setting?.end ?? "";
  eventTrimmer.reset.hidden = !setting?.id;
  eventTrimmer.save.textContent = setting?.id ? nookText("変更を保存") : nookText("設定を追加");
  setEventScope(setting?.id ? (setting.scope ?? null) : (state.lastFolderPath || null), Boolean(setting?.id));
}

// 関数: 保存済みの見本を、アップロード名または共有内のパスで表示する。
function eventReferenceLabel(setting) {
  return setting.upload ? setting.reference : displayPath(setting.reference);
}

// 関数: 明示的なルート選択と未選択を区別して対象を表示する。
function setEventScope(path, selected = false) {
  eventScope = path;
  eventScopeSelected = selected;
  eventTrimmer["scope-label"].textContent = eventScopeLabel(path, nookText("未選択"));
}

// 関数: 名前の取得前や表示できない対象の代わりに、内部番号を出さない。
function eventScopeLabel(path, unselected) {
  if (typeof path !== "string") return unselected;
  if (!path) return nookText("ルート（全共有フォルダー）");
  if (!state.rootNames.length) return nookText("フォルダー名を確認中");
  const root = Number(path.split("/", 1)[0]);
  return state.rootNames[root] ? displayLocation(path) : nookText("対象フォルダー不明");
}

// 関数: 選択またはドロップした見本を保存前の入力に入れる。
function chooseEventFile(files) {
  if (files.length !== 1) {
    eventTrimmerError = nookText("見本ファイルを1件選んでください");
  } else {
    eventFile = files[0];
    eventTrimmer.reference.value = eventFile.name;
    eventTrimmerError = "";
  }
  renderEventTrimmer();
}

// 関数: 工程ごとの件数と進捗を読みやすい表示にする。
function eventTrimmerProgress(job) {
  if (!job) return "";
  if (!job.running) {
    if (job.action === "embed") return nookMessage(job.error) || nookText("見本のエンベディングが完了しました");
    const counts = nookText`一致 ${job.matched}件、編集 ${job.edited}件、編集失敗 ${job.failed}件`;
    return `${nookMessage(job.error) || (job.stage === "stopped" ? nookText("停止しました") : nookText("完了"))}　${counts}`;
  }
  const label = {
    searching: nookText("検索中"), editing: nookText("動画編集中"), embedding: nookText("エンベディング中"), indexing: nookText("インデックス更新中"),
    reference_check: nookText("見本ファイルを確認中"), reference_embedding: nookText("見本のエンベディング中"),
  }[job.stage] ?? nookText("処理中");
  const stage = job.stopRequested ? nookText`停止要求済み・${label}` : label;
  if (!job.total) return stage;
  const fraction = job.stage === "editing" ? job.fraction : 0;
  const percent = Math.min(100, Math.floor((job.done + fraction) / job.total * 100));
  return `${stage}　${job.done}/${job.total} (${percent}%)${job.current ? `　${lastName(job.current)}` : ""}`;
}

// 関数: 該当動画一覧を挟まず、保存設定と現在の実行状態だけを表示する。
function renderEventTrimmer() {
  const { settings, job } = eventTrimmerData;
  const running = Boolean(job?.running);
  eventTrimmer.spinner.hidden = !running && !eventTrimmerUploading;
  const label = eventTrimmerUploading ? nookText("見本ファイルを保存中…") : eventTrimmerProgress(job);
  setSpinnerLabel(eventTrimmer.spinner, eventTrimmer.spinner.hidden ? "" : label);
  eventBackgroundProgress = running ? nookText`Eventトリマー・${eventTrimmerProgress(job)}` : "";
  updateBackgroundSpinner();
  eventTrimmer.status.textContent = eventTrimmerError ||
    label;
  eventTrimmer.retry.hidden = running || !job?.pending.length;
  eventTrimmer.retry.disabled = eventTrimmerBusy;
  eventTrimmer.stop.hidden = !running;
  eventTrimmer.stop.disabled = eventTrimmerBusy || Boolean(job?.stopRequested);
  eventTrimmer.stop.textContent = job?.stopRequested ? nookText("停止中…") : nookText("停止");
  eventTrimmer.save.disabled = eventTrimmerBusy;
  const errors = job?.errors ?? [];
  eventTrimmer.errors.hidden = !errors.length;
  eventTrimmer.errors.replaceChildren(...errors.map((message) => {
    const item = document.createElement("li");
    item.textContent = nookMessage(message);
    return item;
  }));
  eventTrimmer["scope-label"].textContent = eventScopeLabel(eventScope, nookText("未選択"));
  const signature = JSON.stringify([settings, state.rootNames, running, job?.settingId, Boolean(job?.pending.length), eventTrimmerBusy]);
  if (signature === eventTrimmerSignature) return;
  eventTrimmerSignature = signature;
  eventTrimmer["settings-region"].hidden = !settings.length;
  eventTrimmer.settings.replaceChildren(...settings.map((setting) => {
    const row = document.createElement("tr");
    for (const value of [
      eventReferenceLabel(setting),
      eventScopeLabel(setting.scope, nookText("対象未指定")),
      setting.threshold,
      nookText`${setting.start}～${setting.end}秒`,
    ]) {
      const cell = document.createElement("td");
      cell.textContent = String(value);
      row.append(cell);
    }
    const actions = document.createElement("td");
    for (const [label, action] of [[nookText("実行"), "run"], [nookText("編集"), "edit"], [nookText("削除"), "delete"]]) {
      const button = document.createElement("button");
      button.type = "button";
      const active = running && job.settingId === setting.id;
      button.textContent = active && job.action === action ? nookText`${label}中…` : label;
      button.disabled = eventTrimmerBusy || active ||
        (action === "run" && (running || job?.pending.length || typeof setting.scope !== "string"));
      button.addEventListener("click", () => {
        if (action === "edit") setEventDraft(setting);
        else changeEventTrimmer({ action, id: setting.id });
      });
      actions.append(button);
    }
    row.append(actions);
    return row;
  }));
}

// 関数: 他端末の変更・進捗を再取得する。処理中はダイアログを閉じても監視する。
async function pollEventTrimmer() {
  clearTimeout(eventTrimmerTimer);
  if (eventTrimmerBusy) return;
  const version = ++eventTrimmerVersion;
  try {
    const response = await fetch("/api/event-trimmer");
    const data = await response.json();
    if (!response.ok) throw new Error(nookMessage(data.error) || nookText("Eventトリマーの状態を取得できません"));
    if (version !== eventTrimmerVersion || eventTrimmerBusy) return;
    const finished = eventTrimmerData.job?.running && !data.job?.running && data.job?.edited;
    eventTrimmerData = data;
    renderEventTrimmer();
    if (finished) {
      invalidateTree();
      await loadView();
    }
  } catch (error) {
    if (version === eventTrimmerVersion && eventTrimmer.dialog.open) {
      eventTrimmer.status.textContent = nookMessage(error.message);
    }
  } finally {
    if (version === eventTrimmerVersion) {
      const interval = eventTrimmer.dialog.open || eventTrimmerData.job?.running ? 1200 : 5000;
      eventTrimmerTimer = setTimeout(pollEventTrimmer, interval);
    }
  }
}

// 関数: 一覧の行に対して、指定された操作だけを行う。
async function changeEventTrimmer(body, file = null) {
  if (eventTrimmerBusy) return;
  eventTrimmerBusy = true;
  eventTrimmerUploading = Boolean(file);
  eventTrimmerVersion += 1;
  eventTrimmerError = "";
  renderEventTrimmer();
  try {
    if (file) {
      const response = await fetch("/api/event-trimmer/upload", {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Event-Filename": encodeURIComponent(file.name),
          "X-Event-Options": encodeURIComponent(JSON.stringify(body)),
        },
        body: file,
      });
      const data = await response.json();
      if (!response.ok) throw new Error(nookMessage(data.error) || nookText("見本ファイルを保存できません"));
      eventTrimmerData = data;
    } else {
      eventTrimmerData = await callApi("/api/event-trimmer", body);
    }
    if (body.action === "save" || (body.action === "delete" && eventDraft?.id === body.id)) setEventDraft();
  } catch (error) {
    eventTrimmerError = nookMessage(error.message);
  } finally {
    eventTrimmerBusy = false;
    eventTrimmerUploading = false;
    renderEventTrimmer();
    pollEventTrimmer();
  }
}

// 関数: 上部の⋮からEventトリマーの設定一覧を開く。
function openEventTrimmer() {
  setToolMenuOpen(false);
  if (!eventScopeSelected) setEventScope(state.lastFolderPath || null);
  eventTrimmerError = "";
  if (!eventTrimmer.dialog.open) eventTrimmer.dialog.showModal();
  pollEventTrimmer();
}

eventTrimmer.button.addEventListener("click", () => openEventTrimmer());
eventTrimmer.pick.addEventListener("click", () => eventTrimmer.file.click());
eventTrimmer.file.addEventListener("change", () => {
  chooseEventFile(eventTrimmer.file.files);
  eventTrimmer.file.value = "";
});
eventTrimmer.reference.addEventListener("input", () => { eventFile = null; });
eventTrimmer.scope.addEventListener("click", (event) => {
  openSearchScopeMenu(event, eventTrimmer.scope, eventTrimmer.dialog, eventScope, (path) => {
    setEventScope(path, true);
    rememberSearchFolder(path);
  });
});
eventTrimmer.dialog.addEventListener("dragover", (event) => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  eventTrimmer.dialog.classList.add("is-file-over");
});
eventTrimmer.dialog.addEventListener("dragleave", (event) => {
  if (!eventTrimmer.dialog.contains(event.relatedTarget)) eventTrimmer.dialog.classList.remove("is-file-over");
});
eventTrimmer.dialog.addEventListener("drop", (event) => {
  if (!event.dataTransfer?.files.length) return;
  event.preventDefault();
  eventTrimmer.dialog.classList.remove("is-file-over");
  chooseEventFile(event.dataTransfer.files);
});
eventTrimmer.dialog.addEventListener("close", () => {
  eventTrimmer.dialog.classList.remove("is-file-over");
  if (eventTrimmer.dialog.contains(elements.destMenu)) closeDestMenu();
});
eventTrimmer.reset.addEventListener("click", () => setEventDraft());
eventTrimmer.retry.addEventListener("click", () => changeEventTrimmer({ action: "retry" }));
eventTrimmer.stop.addEventListener("click", () => {
  changeEventTrimmer({ action: "stop", jobId: eventTrimmerData.job?.jobId });
});
eventTrimmer.form.addEventListener("submit", (event) => {
  event.preventDefault();
  const { value: input } = eventTrimmer.reference;
  const { valueAsNumber: start } = eventTrimmer.start;
  const { valueAsNumber: end } = eventTrimmer.end;
  if (!(end > start)) {
    eventTrimmerError = nookText("終了時刻は開始時刻より後にしてください");
    renderEventTrimmer();
    return;
  }
  const same = eventDraft?.reference && input === eventReferenceLabel(eventDraft);
  changeEventTrimmer({
    action: "save", id: eventDraft?.id, scope: eventScope, reference: same ? eventDraft.reference : input,
    keepUpload: Boolean(same && eventDraft.upload), pathInput: !same,
    threshold: eventTrimmer.threshold.valueAsNumber, start, end,
  }, eventFile);
});
pollEventTrimmer();

// ===== ⋮メニュー（一括修復） =====

// 定数: 一括修復の状態の問い合わせに続けて失敗しても待ち続ける回数（サーバーの再起動などで一時的に失敗するため）。
const REPAIR_POLL_RETRY_LIMIT = 5;
// 状態: 一括修復の完了待ちタイマーと、続けて失敗した回数。
let repairPollTimer = null;
let repairPollFailures = 0;
// 状態: 一括修復のトースト（全体1つと、修復中のファイルごと。キーはパス）。
let repairOverallToast = null;
const repairFileToasts = new Map();

// 関数: プログレスバー付きのトーストを作り、状態表示の枠（一時表示の上）に置く。
function createProgressToast() {
  const toast = document.createElement("div");
  toast.className = "toast progress-toast";
  toast.setAttribute("role", "status");
  const label = document.createElement("div");
  label.className = "progress-toast-label";
  const track = document.createElement("div");
  track.className = "progress-toast-track";
  const bar = document.createElement("div");
  bar.className = "progress-toast-bar";
  track.append(bar);
  toast.append(label, track);
  elements.status.before(toast);
  return toast;
}

// 関数: プログレスバー付きのトーストの文言と進み具合（0〜1）を合わせる。
function setProgressToast(toast, text, ratio) {
  toast.querySelector(".progress-toast-label").textContent = text;
  toast.querySelector(".progress-toast-bar").style.width = `${Math.round(Math.min(1, Math.max(0, ratio)) * 100)}%`;
}

// 関数: 一括修復の実行中表示（全体のトースト・ファイルごとのトースト・スピナー）を状態に合わせる。
function renderRepairBatch(data) {
  repairProgress = data;
  updateBackgroundSpinner();
  if (!repairOverallToast) repairOverallToast = createProgressToast();
  const counts = nookText`修復${data.repaired}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.scanning) setProgressToast(repairOverallToast, nookText("修復する動画を調べています…"), 0);
  else setProgressToast(repairOverallToast, nookText`修復中 ${data.done}/${data.total}（${counts}）`, data.total ? data.done / data.total : 0);
  // 修復中のファイルだけトーストを出し、終わったもの（一覧から消えたもの）から閉じる。
  const active = new Map((data.active || []).map((item) => [item.path, item]));
  for (const [path, toast] of repairFileToasts) {
    if (active.has(path)) continue;
    toast.remove();
    repairFileToasts.delete(path);
  }
  for (const [path, item] of active) {
    let toast = repairFileToasts.get(path);
    if (!toast) {
      toast = createProgressToast();
      repairFileToasts.set(path, toast);
    }
    setProgressToast(toast, nookText`修復中 ${item.name}`, item.progress || 0);
  }
}

// 関数: 一括修復のトーストをすべて閉じる。
function clearRepairToasts() {
  repairOverallToast?.remove();
  repairOverallToast = null;
  for (const toast of repairFileToasts.values()) toast.remove();
  repairFileToasts.clear();
}

// 関数: 一括修復の実行中かを切り替える（ボタンの文言・スピナー）。
function setRepairRunning(running) {
  repairRunning = running;
  if (!running) repairProgress = null;
  elements.repairBatchButton.textContent = running ? nookText("修復中…") : nookText("修復");
  updateBackgroundSpinner();
  if (!running) clearRepairToasts();
}

// 関数: 一括修復の結果を出す（失敗があればエラー色で✖まで残し、なければ数秒で消える表示）。
function showRepairResult(data) {
  const message = nookText`修復完了: 修復${data.repaired}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.error) {
    showSyncToast(nookText`修復が途中で止まりました: ${nookMessage(data.error)}（${message}）`, true);
    return;
  }
  const first = (data.errors || [])[0];
  if (data.failed) {
    const detail = first ? nookText`（例: ${first.path.split("/").pop()}: ${nookMessage(first.error)}）` : "";
    showSyncToast(`${message}${detail}`, true);
  } else {
    showStatus(message);
  }
}

// 関数: 一括修復の状態を取得する（methodがPOSTなら、bodyの項目で始める）。
async function fetchRepairBatch(method = "GET", body = null) {
  const response = await fetch("/api/repair/batch", {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(nookMessage(data.error) || nookText`通信エラー (${response.status})`);
  return data;
}

// 関数: 一括修復の完了を待ち、進み具合を表示し続ける。終わったら結果を出して一覧を読み直す。
function waitRepairBatch() {
  clearTimeout(repairPollTimer);
  repairPollTimer = setTimeout(async () => {
    let data;
    try {
      data = await fetchRepairBatch();
      repairPollFailures = 0;
    } catch (error) {
      // サーバーの再起動などの一時的な失敗では止めず、続けて失敗したときだけ諦める。
      repairPollFailures += 1;
      if (repairPollFailures < REPAIR_POLL_RETRY_LIMIT) {
        waitRepairBatch();
        return;
      }
      setRepairRunning(false);
      showSyncToast(nookText`修復の進み具合を取得できません: ${nookMessage(error.message)}`, true);
      return;
    }
    if (data.running) {
      renderRepairBatch(data);
      waitRepairBatch();
      return;
    }
    setRepairRunning(false);
    showRepairResult(data);
    loadView();
  }, SYNC_POLL_INTERVAL);
}

// 関数: 一括修復の対象（チェックした項目、なければ今のフォルダー）を返す。対象にできなければ空。
function repairBatchTargets() {
  if (state.checked.size) return [...state.checked];
  if (state.mode === "folder" && state.path) return [state.path];
  return [];
}

// イベント: 上部⋮の「修復」。選んだ項目（なければ今のフォルダー）を一括修復する。
elements.repairBatchButton.addEventListener("click", () => {
  setToolMenuOpen(false);
  const paths = repairBatchTargets();
  if (!paths.length && !repairRunning) {
    showStatus(nookText("修復する項目を選ぶか、フォルダーを開いてください"), true);
    return;
  }
  startRepairBatch(paths, state.checked.size ? nookText`選んだ${paths.length}件` : `「${displayPath(state.path)}」`);
});

// 関数: 一括修復を確認してから裏で始め、進み具合をトーストで出す（上部⋮・複数選択の︙メニューの「修復」）。
// scopeは確認の文言に入れる対象の説明。修復中なら断る。
async function startRepairBatch(paths, scope) {
  if (repairRunning || splitRunning) {
    showStatus(BUSY_MESSAGE, true);
    return;
  }
  elements.repairMessage.textContent =
    nookText`${scope}の配下の動画のうち、直せるものをまとめて修復します（問題のない動画・動画以外はスキップします）。` +
    nookText("中身がMPEG-TSのものはmp4へ詰め替え、ブラウザに非対応の映像はH.264へ変換します。") +
    nookText("フレーム間隔が繰り返し乱れる対象動画は、音声を保って映像を等間隔に並べ直します。") +
    nookText("再エンコードで画質が変わる場合があり、検証後に元のファイルを置き換えます。");
  if ((await showDialog(elements.repairDialog)) !== "ok") return;
  try {
    const data = await fetchRepairBatch("POST", { paths });
    setRepairRunning(true);
    renderRepairBatch(data);
    waitRepairBatch();
  } catch (error) {
    showStatus(nookText`修復を始められません: ${nookMessage(error.message)}`, true);
  }
}

// 初期化: 開いた時点で一括修復中なら、進み具合の表示を続ける。
fetchRepairBatch()
  .then((data) => {
    if (!data.running) return;
    setRepairRunning(true);
    renderRepairBatch(data);
    waitRepairBatch();
  })
  .catch(() => {
    // 状態が取れなくても一覧の表示は続ける
  });

// ===== ⋮メニュー（10分以上の動画の一括分割） =====

// 状態: 一括分割の完了待ちタイマーと、続けて失敗した回数。
let splitPollTimer = null;
let splitPollFailures = 0;
// 状態: 一括分割のトースト（全体1つと、場面検出中のファイルごと。キーはパス）。
let splitOverallToast = null;
const splitFileToasts = new Map();

// 関数: 一括分割の実行中表示（全体のトースト・ファイルごとのトースト）を状態に合わせる。
function renderSplitBatch(data) {
  splitProgress = data;
  updateBackgroundSpinner();
  if (!splitOverallToast) splitOverallToast = createProgressToast();
  const counts = nookText`分割${data.split}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.scanning) setProgressToast(splitOverallToast, nookText("分割する動画を調べています…"), 0);
  else setProgressToast(splitOverallToast, nookText`分割中 ${data.done}/${data.total}（${counts}）`, data.total ? data.done / data.total : 0);
  // 処理中のファイルだけトーストを出し、終わったもの（一覧から消えたもの）から閉じる。
  const active = new Map((data.active || []).map((item) => [item.path, item]));
  for (const [path, toast] of splitFileToasts) {
    if (active.has(path)) continue;
    toast.remove();
    splitFileToasts.delete(path);
  }
  for (const [path, item] of active) {
    let toast = splitFileToasts.get(path);
    if (!toast) {
      toast = createProgressToast();
      splitFileToasts.set(path, toast);
    }
    setProgressToast(toast, nookText`場面を検出中 ${item.name}`, item.progress || 0);
  }
}

// 関数: 一括分割のトーストをすべて閉じる。
function clearSplitToasts() {
  splitOverallToast?.remove();
  splitOverallToast = null;
  for (const toast of splitFileToasts.values()) toast.remove();
  splitFileToasts.clear();
}

// 関数: 一括分割の実行中かを切り替える（ボタンの文言・スピナー）。
function setSplitRunning(running) {
  splitRunning = running;
  if (!running) splitProgress = null;
  elements.splitBatchButton.textContent = running ? nookText("分割中…") : nookText("10分以上の動画を分割");
  updateBackgroundSpinner();
  if (!running) clearSplitToasts();
}

// 関数: 一括分割の結果を出す（失敗があればエラー色で✖まで残し、なければ数秒で消える表示）。
function showSplitResult(data) {
  const message = nookText`分割完了: 分割${data.split}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.error) {
    showSyncToast(nookText`分割が途中で止まりました: ${nookMessage(data.error)}（${message}）`, true);
    return;
  }
  const first = (data.errors || [])[0];
  if (data.failed) {
    const detail = first ? nookText`（例: ${first.path.split("/").pop()}: ${nookMessage(first.error)}）` : "";
    showSyncToast(`${message}${detail}`, true);
  } else {
    showStatus(message);
  }
}

// 関数: 一括分割の状態を取得する（methodがPOSTなら、bodyの項目で始める）。
async function fetchSplitBatch(method = "GET", body = null) {
  const response = await fetch("/api/split/batch", {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(nookMessage(data.error) || nookText`通信エラー (${response.status})`);
  return data;
}

// 関数: 一括分割の完了を待ち、進み具合を表示し続ける。終わったら結果を出してツリーと一覧を読み直す。
function waitSplitBatch() {
  clearTimeout(splitPollTimer);
  splitPollTimer = setTimeout(async () => {
    let data;
    try {
      data = await fetchSplitBatch();
      splitPollFailures = 0;
    } catch (error) {
      // サーバーの再起動などの一時的な失敗では止めず、続けて失敗したときだけ諦める。
      splitPollFailures += 1;
      if (splitPollFailures < REPAIR_POLL_RETRY_LIMIT) {
        waitSplitBatch();
        return;
      }
      setSplitRunning(false);
      showSyncToast(nookText`分割の進み具合を取得できません: ${nookMessage(error.message)}`, true);
      return;
    }
    if (data.running) {
      renderSplitBatch(data);
      waitSplitBatch();
      return;
    }
    setSplitRunning(false);
    showSplitResult(data);
    // 分割で動画名のフォルダーができるので、サイドバーも読み直す。
    invalidateTree();
    renderTree();
    loadView();
  }, SYNC_POLL_INTERVAL);
}

// ===== 設定（テーマ: システム・ライト・ダーク。このブラウザーのlocalStorageに保存） =====

// 定数: テーマの保存キーと選択肢（systemはOSの設定に従い、html に data-theme を付けない）。
// 読み込み直後の適用は index.html の先頭のスクリプトが同じキーで行う。
const THEME_KEY = "explorer-theme";
const THEMES = ["system", "light", "dark"];

// 関数: 保存したテーマを読む（無い・読めないときはシステム）。
function loadTheme() {
  try {
    const theme = localStorage.getItem(THEME_KEY);
    return THEMES.includes(theme) ? theme : "system";
  } catch {
    return "system";
  }
}

// 関数: テーマを当てて保存する。保存できなくても今の表示には当てる。
function applyTheme(theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  try {
    if (theme === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, theme);
  } catch {
    showStatus(nookText("テーマを保存できませんでした（このページを開いている間だけ有効）"), true);
  }
}

// 定数: グリッドのサムネイルにファイル名を重ねるかの保存キー（"1"でON、無ければOFF）。
const THUMB_NAMES_KEY = "explorer-thumb-names";

// 関数: 保存した「サムネイルにファイル名を表示」を読む（無い・読めないときはOFF）。
function loadThumbNames() {
  try {
    return localStorage.getItem(THUMB_NAMES_KEY) === "1";
  } catch {
    return false;
  }
}

// 関数: 「サムネイルにファイル名を表示」を当てて保存する。保存できなくても今の表示には当てる。
function applyThumbNames(enabled, save = true) {
  document.body.classList.toggle("thumb-names", enabled);
  if (!save) return;
  try {
    if (enabled) localStorage.setItem(THUMB_NAMES_KEY, "1");
    else localStorage.removeItem(THUMB_NAMES_KEY);
  } catch {
    showStatus(nookText("設定を保存できませんでした（このページを開いている間だけ有効）"), true);
  }
}

applyThumbNames(loadThumbNames(), false);

// 定数: 類似グループのしきい値の保存キーと初期値。
const SIMILARITY_THRESHOLD_KEY = "explorer-similarity-threshold";
const DEFAULT_SIMILARITY_THRESHOLD = 0.95;

// 関数: 類似度のしきい値として使える数値か確かめる。
function validSimilarityThreshold(value) {
  return Number.isFinite(value) && value >= 0 && value <= 1;
}

// 関数: ブラウザーに保存したしきい値を読み、設定がなければ初期値を返す。
function loadSimilarityThreshold() {
  try {
    const stored = localStorage.getItem(SIMILARITY_THRESHOLD_KEY);
    if (stored?.trim()) {
      const threshold = Number(stored);
      if (validSimilarityThreshold(threshold)) return threshold;
    }
  } catch {
    // 保存領域にアクセスできないときは初期値を使う。
  }
  return DEFAULT_SIMILARITY_THRESHOLD;
}

// 関数: 有効なしきい値を保存し、入力や保存で失敗したときは元の値を表示する。
function saveSimilarityThreshold(input) {
  const threshold = input.valueAsNumber;
  if (!validSimilarityThreshold(threshold)) {
    input.value = String(loadSimilarityThreshold());
    showStatus(nookText("しきい値は0以上1以下で入力してください"), true);
    return;
  }
  try {
    localStorage.setItem(SIMILARITY_THRESHOLD_KEY, String(threshold));
  } catch {
    input.value = String(loadSimilarityThreshold());
    showStatus(nookText("しきい値を保存できませんでした"), true);
  }
}

// イベント: 上部⋮の「設定」。保存済みの値を読み込んで開く。
elements.settingsButton.addEventListener("click", () => {
  setToolMenuOpen(false);
  const current = loadTheme();
  for (const input of elements.settingsDialog.querySelectorAll('input[name="theme"]')) {
    input.checked = input.value === current;
  }
  elements.settingsDialog.querySelector('input[name="thumb-names"]').checked = loadThumbNames();
  elements.settingsDialog.querySelector("#similarity-threshold").value = String(loadSimilarityThreshold());
  showDialog(elements.settingsDialog);
  if (!videoDecodeSettings.hidden) void updateVideoDecodeSettings();
});

// 定数: Nookが動くPCで変更できるCPU復号の設定欄。
const localSettings = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const videoDecodeSettings = document.getElementById("video-decode-settings");
const videoDecodeInput = document.getElementById("video-decode-threads");
const videoDecodeLabel = document.getElementById("video-decode-label");
videoDecodeSettings.hidden = !localSettings;
let videoDecodeLoading = false;

// 関数: CPU数と保存値を読み込み、変更時は次に処理する動画用に保存する。
async function updateVideoDecodeSettings(body) {
  if (videoDecodeLoading) return;
  videoDecodeLoading = true;
  videoDecodeInput.disabled = true;
  try {
    const { threads, limit } = await callApi("/api/settings/video-decode", body, { background: true });
    videoDecodeLabel.textContent = nookText`CPU復号スレッド数（1〜${limit}、空欄で自動）`;
    videoDecodeInput.max = String(limit);
    videoDecodeInput.placeholder = String(limit);
    videoDecodeInput.defaultValue = threads === null ? "" : String(threads);
    videoDecodeInput.value = videoDecodeInput.defaultValue;
    videoDecodeInput.disabled = false;
    if (body) showStatus(nookText("設定を保存しました"));
  } catch (error) {
    if (body) {
      videoDecodeInput.value = videoDecodeInput.defaultValue;
      videoDecodeInput.disabled = false;
    }
    showStatus(error.message, true);
  } finally {
    videoDecodeLoading = false;
  }
}

// イベント: 有効な整数または自動設定を保存する。
videoDecodeInput.addEventListener("change", () => {
  if (!videoDecodeInput.reportValidity()) {
    videoDecodeInput.value = videoDecodeInput.defaultValue;
    return;
  }
  void updateVideoDecodeSettings({ threads: videoDecodeInput.value === "" ? null : videoDecodeInput.valueAsNumber });
});

// 定数: サーバーPCでだけ表示するストレージの登録フォーム。
const storageDialog = document.getElementById("storage-dialog");
const storageForm = document.getElementById("storage-form");
const storageStatus = document.getElementById("storage-status");
const storageList = document.getElementById("storage-connections");
document.getElementById("storage-settings").hidden = !localSettings;

// 関数: 接続方式に必要な入力欄だけを表示する。
function renderStorageFields() {
  const isS3 = storageForm.elements.kind.value === "s3";
  document.getElementById("storage-path").hidden = isS3;
  storageForm.elements.path.disabled = isS3;
  const awsFields = document.getElementById("storage-s3");
  awsFields.hidden = !isS3;
  for (const input of awsFields.querySelectorAll("input")) input.disabled = !isS3;
  storageForm.elements.bucket.required = isS3;
}

// 関数: 既存の接続先と接続状態を設定画面に表示する。
async function loadStorageConnections() {
  const { connections } = await callApi("/api/storage/connections", undefined, { background: true });
  storageList.replaceChildren(...connections.map(({ label, kind, online }) => {
    const row = document.createElement("li");
    const protocol = { local: "ローカル", smb: "SMB", s3: "Amazon S3" }[kind];
    row.textContent = `${label}${protocol ? ` (${nookText(protocol)})` : ""}${online === false ? ` ${nookText("未接続")}` : ""}`;
    return row;
  }));
}

document.getElementById("storage-settings-button").addEventListener("click", async () => {
  elements.settingsDialog.close();
  storageStatus.textContent = "";
  renderStorageFields();
  showDialog(storageDialog);
  try {
    await loadStorageConnections();
  } catch (error) {
    storageStatus.textContent = nookMessage(error.message);
  }
});
storageDialog.querySelector("[data-storage-close]").addEventListener("click", () => storageDialog.close());
storageForm.elements.kind.addEventListener("change", renderStorageFields);
storageForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = storageForm.querySelector('button[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  storageStatus.textContent = nookText("接続を確認中…");
  try {
    const body = Object.fromEntries(new FormData(storageForm));
    const result = await callApi("/api/storage/connections", body, { background: true });
    state.rootNames = result.names;
    storageForm.reset();
    renderStorageFields();
    renderTree();
    await loadStorageConnections();
    storageStatus.textContent = nookText("ストレージを追加しました。");
  } catch (error) {
    storageStatus.textContent = nookMessage(error.message);
  } finally {
    storageForm.elements.code.value = "";
    button.disabled = false;
  }
});

// 関数: 画面幅やタッチ機能ではなく、スマホのOSを見て案内の種類を選ぶ。
function homeScreenPlatform(userAgent, mobile) {
  if (/\biPhone\b|\biPod\b/i.test(userAgent)) return "iphone";
  if (/\bAndroid\b/i.test(userAgent) && (mobile ?? /\bMobile\b/i.test(userAgent))) return "android";
  return "";
}

// 定数: 対応するスマホだけにホーム画面の案内を出す。
const homeScreenHelpButton = document.getElementById("home-screen-help-button");
const homeScreenHelpDialog = document.getElementById("home-screen-help");
const homePlatform = homeScreenPlatform(navigator.userAgent, navigator.userAgentData?.mobile);
homeScreenHelpButton.hidden = !homePlatform;
for (const section of homeScreenHelpDialog.querySelectorAll("[data-home-platform]")) {
  section.hidden = section.dataset.homePlatform !== homePlatform;
}
homeScreenHelpButton.addEventListener("click", () => {
  if (!homePlatform) return;
  setToolMenuOpen(false);
  showDialog(homeScreenHelpDialog);
});

// イベント: 変更した設定を適用して保存する。
elements.settingsDialog.addEventListener("change", (event) => {
  if (event.target.name === "theme" && THEMES.includes(event.target.value)) applyTheme(event.target.value);
  if (event.target.name === "thumb-names") applyThumbNames(event.target.checked);
  if (event.target.name === "similarity-threshold") saveSimilarityThreshold(event.target);
});

// イベント: 上部⋮の「10分以上の動画を分割」。選んだ項目（なければすべての共有フォルダー）が対象。
elements.splitBatchButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  if (repairRunning || splitRunning) {
    showStatus(BUSY_MESSAGE, true);
    return;
  }
  const paths = [...state.checked];
  const all = paths.length === 0;
  const scope = all
    ? nookText("選択がないため、すべての共有フォルダーのすべてのファイルが対象です。")
    : nookText`選んだ${paths.length}件（フォルダーはサブフォルダーも含む配下すべて）が対象です。`;
  elements.splitMessage.textContent =
    nookText`${scope}10分以上の動画を場面の切れ目で分割し、動画名のフォルダーへ「元の名前_001」などの名前で書き出します。` +
    nookText("分割できた動画は元の動画を削除します（元に戻せません）。切れ目がない動画・同じ名前のフォルダーがある動画・10分未満の動画・動画以外はスキップします。");
  if ((await showDialog(elements.splitDialog)) !== "ok") return;
  try {
    const data = await fetchSplitBatch("POST", { paths, all });
    setSplitRunning(true);
    renderSplitBatch(data);
    waitSplitBatch();
  } catch (error) {
    showStatus(nookText`分割を始められません: ${nookMessage(error.message)}`, true);
  }
});

// 関数: 比較対象を、選択・現在のフォルダー・全共有フォルダーの順で決める。
function comparisonScope() {
  const paths = [...state.checked];
  const path = state.mode === "folder" ? state.path : state.lastFolderPath;
  const description = paths.length
    ? nookText`選択した${paths.length}件（フォルダーは配下も含む）`
    : path ? nookText`「${displayLocation(path)}」とその配下` : nookText("すべての共有フォルダーとその配下");
  return { path, paths, description };
}

// 関数: 比較検索・削除の現在の工程と、判明した件数を返す。
function comparisonProgressLabel(comparison) {
  const progress = comparison.progress;
  const labels = {
    collect: nookText("対象を集計中"), sizes: nookText("サイズ確認中"), vectors: nookText("ベクトル読込中"),
    compare: nookText("比較中"), delete: nookText("削除中"), finish: nookText("結果整理中"),
  };
  return progressLabel(labels[progress?.stage] ?? nookText`${comparison.action}中`, progress, nookText("件"));
}

// 関数: 中央に進捗を表示し、中止ボタンに操作名を表示する。
function renderComparisonProgress(comparison) {
  cancelComparisonButton.textContent = comparison.stopRequested ? nookText("中止中…") : nookText`${comparison.action}を中止`;
  renderBusyProgress();
}

// 関数: 検索・削除が続いている間、同じIDの進捗を定期的に取得する。
async function pollComparisonProgress(comparison) {
  try {
    const response = await fetch(`/api/comparisons/status?${new URLSearchParams({ id: comparison.id })}`);
    if (response.ok) {
      const { progress } = await response.json();
      if (progress && activeComparison === comparison) {
        comparison.progress = progress;
        renderComparisonProgress(comparison);
      }
    }
  } catch {
    // 一時的な通信失敗の後も、処理が続く間は中止と次の進捗取得を受け付ける。
  }
  if (activeComparison === comparison) {
    comparison.progressTimer = setTimeout(() => pollComparisonProgress(comparison), COMPARISON_PROGRESS_INTERVAL);
  }
}

// 関数: 処理IDを取得し、検索または削除の完了まで進捗付きの中止ボタンを表示する。
async function runComparison(url, scope, action = "search") {
  if (activeComparison) throw new Error(nookText("検索または削除を実行中です"));
  const comparison = { id: "", action: action === "search" ? nookText("検索") : nookText("削除"), stopRequested: false, progress: null, progressTimer: null };
  activeComparison = comparison;
  try {
    const { id } = await callApi("/api/comparisons/start-with-progress", {});
    if (!id) throw new Error(nookText("処理IDを取得できません"));
    comparison.id = id;
    renderComparisonProgress(comparison);
    cancelComparisonButton.hidden = false;
    if (!spinner.hidden) cancelComparisonButton.focus({ preventScroll: true });
    pollComparisonProgress(comparison);
    const result = await callApi(url, { ...scope, comparison_id: id });
    if (action === "search" && (result.cancelled || comparison.stopRequested)) {
      showStatus(result.cancelled ? nookText("検索を中止しました") : nookText("検索結果を表示せず終了しました"));
      return null;
    }
    return result;
  } finally {
    clearTimeout(comparison.progressTimer);
    activeComparison = null;
    renderBusyProgress();
    cancelComparisonButton.hidden = true;
    cancelComparisonButton.disabled = false;
    cancelComparisonButton.textContent = nookText("検索を中止");
  }
}

// イベント: 実行中の検索・削除に中止を通知し、サーバー側の終了を待つ。
cancelComparisonButton.addEventListener("click", async () => {
  const comparison = activeComparison;
  if (!comparison?.id || comparison.stopRequested) return;
  comparison.stopRequested = true;
  cancelComparisonButton.disabled = true;
  renderComparisonProgress(comparison);
  try {
    await callApi("/api/comparisons/cancel", { id: comparison.id });
  } catch (error) {
    if (activeComparison !== comparison) return;
    comparison.stopRequested = false;
    cancelComparisonButton.disabled = false;
    renderComparisonProgress(comparison);
    showStatus(nookText`${comparison.action}の中止を要求できません: ${nookMessage(error.message)}`, true);
  }
});

// イベント: 上部⋮の「同一ファイルの削除」。検索前と削除前の両方で確認する。
elements.duplicatesButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  const { path, paths, description } = comparisonScope();
  const showShareName = paths.length > 0 || !path;
  elements.duplicatesMessage.textContent = nookText`${description}から同一ファイルを検索します。同期済みのファイルが対象で、件数やサイズによって時間がかかります。`;
  elements.duplicatesList.hidden = true;
  elements.duplicatesList.replaceChildren();
  elements.duplicatesOk.textContent = nookText("検索する");
  elements.duplicatesOk.classList.remove("danger");
  elements.duplicatesButton.disabled = true;
  try {
    if ((await showDialog(elements.duplicatesDialog)) !== "ok") return;
    showStatus(nookText("同一ファイルを検索中…"));
    const preview = await runComparison("/api/duplicates/scope-preview", { path, paths });
    if (!preview) return;
    if (!preview.groups.length) {
      showStatus(nookText("同一ファイルはありません"));
      return;
    }

    let count = 0;
    const list = document.createDocumentFragment();
    for (const [keeper, ...candidates] of preview.groups) {
      const group = document.createElement("li");
      group.textContent = nookText`残す: ${showShareName ? displayLocation(keeper) : keeper}`;
      const targets = document.createElement("ul");
      for (const candidate of candidates) {
        const item = document.createElement("li");
        item.textContent = nookText`削除: ${showShareName ? displayLocation(candidate) : candidate}`;
        targets.append(item);
        count += 1;
      }
      group.append(targets);
      list.append(group);
    }
    elements.duplicatesMessage.textContent = nookText`以下の候補${count}件をゴミ箱に入れます。`;
    elements.duplicatesList.replaceChildren(list);
    elements.duplicatesList.hidden = false;
    elements.duplicatesOk.textContent = nookText("ゴミ箱に入れる");
    elements.duplicatesOk.classList.add("danger");
    showStatus("");
    if ((await showDialog(elements.duplicatesDialog)) !== "ok") return;
    const grouping = state.similarGroups;
    showStatus(nookText("同一ファイルを削除中…"));
    const data = await runComparison("/api/duplicates/delete", { token: preview.token }, "delete");
    const deleted = data.results.filter((result) => result.ok);
    dropDestinationUnder(deleted.map((result) => result.path));
    invalidateTree();
    await refreshAfterFileOperation(grouping, deleted, "削除済み");
    if (data.cancelled) {
      const failed = data.results.length - deleted.length;
      const error = failed ? nookText`、失敗${failed}件` : "";
      showStatus(nookText`削除を中止しました。削除済み${deleted.length}件${error}`, Boolean(failed));
    } else {
      reportResults(data.results, nookText("削除"), displayLocation);
    }
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  } finally {
    elements.duplicatesButton.disabled = false;
  }
});

// イベント: 似ている画像・動画のグループを、今の一覧に表示する。
elements.similarGroupsButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  if (state.returningFromSimilarGroups) return;
  const { mode, path: viewPath } = state;
  const { path, paths, description } = comparisonScope();
  const threshold = loadSimilarityThreshold();
  const hash = location.hash;
  const grouping = state.similarGroups;
  const historyIndex = state.historyIndex;
  const isCurrent = () => location.hash === hash && state.historyIndex === historyIndex
    && state.similarGroups === grouping && state.mode === mode && state.path === viewPath;
  const previousView = grouping?.previousView ?? {
    checked: paths,
    anchor: state.anchor,
    highlight: state.highlight,
    rows: state.renderLimit,
    y: window.scrollY,
  };
  elements.similarGroupsMessage.textContent = nookText`${description}の登録済み画像・動画を、種類ごとに全組み合わせで比較します。しきい値は${threshold}です。件数によって時間がかかります。`;
  elements.similarGroupsButton.disabled = true;
  try {
    if ((await showDialog(elements.similarGroupsDialog)) !== "ok") return;
    if (!isCurrent()) return;
    showStatus(nookText("類似ファイルを比較中…"));
    const data = await runComparison("/api/search/scope-groups", { path, paths, threshold });
    if (!data) return;
    if (!isCurrent()) return;
    if (data.threshold !== threshold) throw new Error(nookText("検索に適用されたしきい値を確認できません"));
    const originHash = grouping?.originHash ?? (hash === SIMILAR_GROUPS_HASH ? pathToHash(path) : hash);
    const { id } = await callApi("/api/search/shared-groups", {
      groups: data.groups,
      processed: [],
      originHash,
      folderPath: path,
      description,
    });
    if (!isCurrent()) return;
    const nextHash = SHARED_GROUPS_HASH + new URLSearchParams({ id });
    if (hash === nextHash) {
      await loadView();
      window.scrollTo(0, 0);
    } else {
      location.hash = nextHash;
      history.replaceState({ ...history.state, previousGroupView: previousView,
        similarGroupsFrom: grouping ? undefined : originHash }, "");
    }
    if (data.star_error) showStatus(nookText`★を読み込めません: ${data.star_error}`, true);
    const count = data.groups.length;
    showStatus(count ? nookText`${count}グループを表示しました` : nookText("類似グループはありません"));
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  } finally {
    elements.similarGroupsButton.disabled = false;
  }
});

// 初期化: 開いた時点で一括分割中なら、進み具合の表示を続ける。
fetchSplitBatch()
  .then((data) => {
    if (!data.running) return;
    setSplitRunning(true);
    renderSplitBatch(data);
    waitSplitBatch();
  })
  .catch(() => {
    // 状態が取れなくても一覧の表示は続ける
  });

// イベント: ⋮でメニューを開閉する。
elements.toolMenuButton.addEventListener("click", (event) => {
  event.stopPropagation();
  setToolMenuOpen(elements.toolMenu.hidden);
});

// イベント: ⋮メニューを閉じて、今のページのURLをコピーする。
elements.copyUrlButton.addEventListener("click", () => {
  setToolMenuOpen(false);
  copyCurrentUrl();
});

// イベント: 保存後に開いたダイアログから、共有URLをもう一度コピーする。
document.getElementById("shared-url-copy").addEventListener("click", async () => {
  const field = document.getElementById("shared-url-input");
  if (await copyUrl(field.value)) {
    document.getElementById("shared-url-dialog").close();
    showStatus(nookText("現在のURLをコピーしました"));
  } else {
    field.focus();
    field.select();
  }
});

// イベント: 同期を選ぶと、サーバーで台帳の同期を始めて完了を待つ。
elements.syncButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  clearTimeout(syncPollTimer);
  syncPollTimer = null;
  setSyncRunning(true);
  // 前回の同期の結果は消す。
  elements.syncToast.hidden = true;
  try {
    const data = await fetchSyncState("POST");
    if (data.running) {
      setSyncRunning(true, data.progress);
      waitSync();
    }
    else {
      setSyncRunning(false);
      showSyncResult(data);
    }
  } catch {
    // 開始の応答が届かなくても、開始リクエストは再送せず状態だけを確認する。
    waitSync(false, SYNC_RETRY_INTERVAL);
  }
});

// 初期化: 開いた時点で同期中なら、実行中表示にして完了を待つ。
waitSync(false, 0);

// ===== 表示タイプ（リスト・3×3グリッド） =====

// 定数: 表示タイプの循環順・名前・アイコン（SVGの中身）・グリッド用サムネイルの種類。
const VIEW_MODES = [
  { id: "list", label: nookText("リスト"), icon: "view_list", variant: "" },
  {
    id: GRID_THUMB_VARIANT,
    label: nookText("3x3グリッド"),
    icon: "apps",
    variant: GRID_THUMB_VARIANT,
  },
];
// 定数: リストのサムネイル倍率の変更幅と上限。
const LIST_THUMB_SCALE_STEP = 1;
const LIST_THUMB_SCALE_MAX = 3;

// 関数: 保存されている倍率または分割表示を読む。旧倍率は最も近い整数に丸める。
function loadListThumbMode() {
  const saved = loadThumbnailPreference(LIST_THUMB_SCALE_KEY);
  if (saved === GRID_THUMB_VARIANT) return saved;
  const scale = Number(saved);
  return scale >= 1 && scale <= LIST_THUMB_SCALE_MAX ? Math.round(scale) : 1;
}

// 状態: リストに適用するサムネイルの倍率または分割表示。
let listThumbMode = loadListThumbMode();

// 関数: リスト内の動画・書庫に使う分割画像の種類を返す。
function listThumbVariant() {
  return listThumbMode === GRID_THUMB_VARIANT ? listThumbMode : "";
}

// 関数: サムネイルの倍率と、見出しに出す現在の表示を更新する。
function applyThumbDisplay() {
  const variant = listThumbVariant();
  const scale = variant ? LIST_THUMB_SCALE_MAX : listThumbMode;
  document.body.style.setProperty("--list-thumb-scale", String(scale));
  const label = variant ? "3×3" : `x${scale}`;
  elements.listThumbScaleButton.textContent = label;
  elements.listThumbScaleButton.setAttribute("aria-label", nookText`サムネイル表示 ${label}`);
}

// 関数: リストの倍率または分割表示を変更し、ブラウザーに保存する。
function setListThumbMode(mode) {
  listThumbMode = mode;
  try {
    localStorage.setItem(LIST_THUMB_SCALE_KEY, String(listThumbMode));
  } catch {
    // 保存できなくても今のページには反映する。
  }
}

// 関数: 今の表示タイプの定義を返す。
function currentViewMode() {
  return VIEW_MODES.find((mode) => mode.id === state.viewMode) || VIEW_MODES[0];
}

// 関数: リストと3×3グリッドを交互に切り替える。
function nextViewMode(mode) {
  return VIEW_MODES[(VIEW_MODES.indexOf(mode) + 1) % VIEW_MODES.length];
}

// 関数: 表示タイプを画面へ反映する（bodyのクラス・ボタンのアイコンと名前）。
function applyViewMode() {
  const mode = currentViewMode();
  for (const item of VIEW_MODES) document.body.classList.toggle(`view-${item.id}`, item.id === mode.id);
  document.body.classList.toggle("view-grid", Boolean(mode.variant));
  const next = nextViewMode(mode);
  elements.viewButton.replaceChildren(createIcon(mode.icon));
  elements.viewButton.title = nookText`表示: ${mode.label}（押すと${next.label}）`;
  elements.viewButton.setAttribute("aria-label", elements.viewButton.title);
}

// 関数: 表示タイプを保存し、並べ替えと選択を保って一覧を描き直す。
function setViewMode(mode) {
  state.viewMode = mode.id;
  try {
    localStorage.setItem(VIEW_MODE_KEY, state.viewMode);
  } catch {
    // 保存できなくても今回は切り替える
  }
  applyViewMode();
  renderTable();
}

// イベント: サムネイル列の見出しで、x1〜x3・3×3の順に切り替える。
elements.listThumbScaleButton.addEventListener("click", () => {
  const previousVariant = listThumbVariant();
  if (typeof listThumbMode === "number" && listThumbMode < LIST_THUMB_SCALE_MAX) {
    setListThumbMode(listThumbMode + LIST_THUMB_SCALE_STEP);
  } else if (previousVariant) {
    setListThumbMode(1);
  } else {
    setListThumbMode(GRID_THUMB_VARIANT);
  }
  applyThumbDisplay();
  if (previousVariant !== listThumbVariant()) renderTable();
});

// イベント: 上部ボタンで表示タイプを切り替える。
elements.viewButton.addEventListener("click", () => setViewMode(nextViewMode(currentViewMode())));

applyViewMode();
applyThumbDisplay();

// イベント: 強調している行以外を触ったら強調を消す。
elements.body.addEventListener("pointerdown", (event) => {
  const row = event.target.closest("tr");
  // 中ボタン（新しいタブで開く）では今のタブを変えない。
  if (event.button === 1) return;
  if (!state.highlight || !row || row.dataset.path === state.highlight) return;
  clearHighlight();
});

// ===== サイドバー（フォルダーツリー）・ドラッグ＆ドロップでの移動 =====

// 定数: サイドバーの要素。
const sidebar = {
  root: document.getElementById("sidebar"),
  tree: document.getElementById("tree"),
  resizer: document.getElementById("sidebar-resizer"),
  button: document.getElementById("sidebar-button"),
  ghost: document.getElementById("drag-ghost"),
  topBar: document.querySelector(".top-bar"),
};
// 定数: 保存キー（開閉は端末の種類ごと、幅・展開状態は共通）。
const SIDEBAR_OPEN_KEY = `explorer-sidebar-open-${IS_TOUCH ? "touch" : "desktop"}`;
const SIDEBAR_WIDTH_KEY = `explorer-sidebar-width-${IS_TOUCH ? "touch" : "desktop"}`;
const TREE_EXPANDED_KEY = "explorer-tree-expanded";
// 定数: サイドバーの幅の下限（px）と上限（画面幅に対する割合）、既定（デスクトップ240px・スマホ画面幅の4割）。
const SIDEBAR_MIN_WIDTH = 120;
const SIDEBAR_MAX_RATIO = 0.7;
const SIDEBAR_DEFAULT_WIDTH = () => (IS_TOUCH ? Math.round(window.innerWidth * 0.4) : 240);
// 定数: ツリーの1段の字下げ（px）。
const TREE_INDENT = 14;

// 関数: 保存値を読む（読めなければnull）。
function readSetting(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

// 関数: 保存値を書く（保存できない環境では今回だけ有効）。
function writeSetting(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 保存できなくても動作は続ける
  }
}

// 状態: 読み込んだ子フォルダー・展開中のパス・パスごとの読み込み識別子。
const tree = {
  children: new Map(),
  expanded: new Set(), // ページを開くたびに全部閉じた状態から始め、今いるフォルダーだけ開く（保存した状態は使わない）
  loading: new Map(),
};

// 関数: 展開状態を保存する。
function saveTreeExpanded() {
  writeSetting(TREE_EXPANDED_KEY, JSON.stringify([...tree.expanded]));
}

// 関数: パスの親（祖先）を浅い順に返す（"0/a/b"なら["0", "0/a"]）。
function ancestorPaths(path) {
  const parts = path ? path.split("/") : [];
  return parts.slice(0, -1).map((_, index) => parts.slice(0, index + 1).join("/"));
}

// 関数: フォルダーの子フォルダーを読む（開いたときだけ。読めたらツリーを描き直す）。
async function loadTreeChildren(path) {
  if (tree.children.has(path) || tree.loading.has(path)) return;
  const request = Symbol();
  tree.loading.set(path, request);
  let children;
  try {
    const response = await fetch(`/api/list?path=${encodeURIComponent(path)}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(nookMessage(data.error) || nookText`通信エラー (${response.status})`);
    children = folderChildren(data.entries || []);
  } catch {
    children = []; // 読めないフォルダーは空として扱う（次に読み直すまで）
  }
  if (tree.loading.get(path) !== request) return;
  tree.loading.delete(path);
  tree.children.set(path, children);
  renderTree();
  renderFolderPicker();
}

// 関数: 一覧の項目からフォルダーだけを名前順で取り出す。
function folderChildren(entries) {
  return entries
    .filter((entry) => entry.is_dir && !(entry.is_root && !entry.available))
    .map((entry) => ({ name: entry.name, path: entry.path, hasSubfolders: entry.has_subfolders }))
    .sort((left, right) => compareValues(naturalNameKey(left.name), naturalNameKey(right.name)));
}

// 関数: 名前の並べ替えキー（数字は数の大きさ順、大文字小文字は区別しない）。
function naturalNameKey(name) {
  return name.toLowerCase().replace(/\d+/g, (digits) => digits.padStart(12, "0"));
}

// 関数: 2つの値を比べる。
function compareValues(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

// 関数: 読み込み済みのツリーの内容を捨てて読み直す（コピー・移動・削除・リネームの後）。
function invalidateTree() {
  tree.children.clear();
  tree.loading.clear();
}

// 関数: ツリーを描き直す。展開中で未読み込みのフォルダーは読み込みを始める。
function renderTree() {
  if (sidebar.root.hidden) return;
  const fragment = document.createDocumentFragment();
  const roots = tree.children.get("");
  if (!roots) loadTreeChildren("");
  for (const node of roots || []) fragment.append(buildTreeNode(node, 0));
  sidebar.tree.replaceChildren(fragment);
}

// 状態: サイドバーのツリーの見せ方（展開状態は保存し、名前を押すとそのフォルダーを開く）。
const sidebarTreeView = {
  expanded: tree.expanded,
  showCurrent: true,
  toggle(path) {
    if (tree.expanded.has(path)) tree.expanded.delete(path);
    else tree.expanded.add(path);
    saveTreeExpanded();
    renderTree();
  },
  // 名前を押すと右の一覧がそのフォルダーになる（サイドバーは閉じない）。
  select(path) {
    if (state.mode !== "folder" || state.path !== path) location.hash = pathToHash(path);
  },
};

// 関数: ツリーの1項目（行と、展開中なら子の一覧）を作る。viewで展開状態と名前を押したときの動作を変える。
function buildTreeNode(node, depth, view = sidebarTreeView) {
  const item = document.createElement("li");
  item.setAttribute("role", "treeitem");
  const expanded = view.expanded.has(node.path);
  const children = tree.children.get(node.path);
  const hasSubfolders = children ? children.length > 0 : node.hasSubfolders;
  if (hasSubfolders) item.setAttribute("aria-expanded", String(expanded));

  const row = document.createElement("div");
  row.className = "tree-row";
  row.dataset.path = node.path;
  row.style.paddingLeft = `${4 + depth * TREE_INDENT}px`;
  row.classList.toggle("current", view.showCurrent && state.mode === "folder" && state.path === node.path);
  row.classList.toggle("destination", view.showDestination !== false && state.destination === node.path);
  row.title = node.name;

  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "tree-toggle";
  toggle.append(createIcon("chevron_right", "tree-toggle-icon"));
  toggle.classList.toggle("expanded", expanded);
  // 初回は一覧APIの判定を使い、展開後は読み込んだ子と一致させる。
  toggle.classList.toggle("empty", !hasSubfolders);
  toggle.setAttribute("aria-label", expanded ? nookText`${node.name}を折り畳む` : nookText`${node.name}を展開`);
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    view.toggle(node.path);
  });

  const name = document.createElement("span");
  name.className = "tree-name";
  name.textContent = node.name;
  if (view.canSelect && !view.canSelect(node.path)) name.setAttribute("aria-disabled", "true");
  row.append(toggle, name);
  row.addEventListener("click", () => view.select(node.path));
  item.append(row);

  if (expanded) {
    if (!children) loadTreeChildren(node.path);
    else if (children.length) {
      const list = document.createElement("ul");
      list.setAttribute("role", "group");
      for (const child of children) list.append(buildTreeNode(child, depth + 1, view));
      item.append(list);
    }
  }
  return item;
}

// 関数: 一覧を読み込んだ後に、今のフォルダーの子をツリーへ反映し、親と今のフォルダー自身を展開して今の行を見える位置へ出す。
// 開いている他のフォルダーはそのままにする。
function syncTreeAfterLoad(folderEntries = state.entries) {
  tree.loadedOnce = true;
  if (state.mode === "folder") {
    tree.children.set(state.path, folderChildren(folderEntries));
    for (const path of [...ancestorPaths(state.path), state.path]) {
      if (path) tree.expanded.add(path);
    }
  }
  renderTree();
  const current = sidebar.tree.querySelector(".tree-row.current");
  current?.scrollIntoView({ block: "nearest" });
}

// ===== 宛先を選ぶモーダル（コピー・移動の長押し・右クリック → 「フォルダーから選ぶ」） =====

// 状態: 開いているモーダルのツリーの見せ方（閉じていればnull）。
let folderPickerView = null;

// 関数: サイドバーと同じツリーをモーダルで出す。毎回すべて閉じた状態から始め、サイドバーの開閉状態とは連動しない。
// フォルダー名は指定された選択処理に渡す。既定は宛先に設定してafterChosenを実行する。
function openFolderPicker(title, afterChosen, chooseFolder = null, { allowAll = Boolean(chooseFolder), canSelect } = {}) {
  folderPickerView = {
    expanded: new Set(),
    showCurrent: false,
    showDestination: !chooseFolder,
    canSelect,
    toggle(path) {
      if (this.expanded.has(path)) this.expanded.delete(path);
      else this.expanded.add(path);
      renderFolderPicker();
    },
    select(path) {
      if (canSelect && !canSelect(path)) return;
      elements.folderPickerDialog.close("chosen");
      if (chooseFolder) {
        chooseFolder(path);
        return;
      }
      setDestination(path);
      showStatus(nookText`「${displayLocation(path)}」を宛先にしました`);
      afterChosen?.();
    },
  };
  elements.folderPickerTitle.textContent = title;
  elements.folderPickerRoot.hidden = !allowAll;
  elements.folderPickerTree.scrollTop = 0;
  renderFolderPicker();
  showDialog(elements.folderPickerDialog).then(() => {
    folderPickerView = null;
    elements.folderPickerTree.replaceChildren();
  });
}

// イベント: 検索先を選ぶときは共有フォルダー全体のルートも選べる。
elements.folderPickerRoot.addEventListener("click", () => folderPickerView?.select(""));

// 関数: モーダルのツリーを描き直す（開いているときだけ。スクロール位置は保つ）。
function renderFolderPicker() {
  const view = folderPickerView;
  if (!view) return;
  const roots = tree.children.get("");
  if (!roots) loadTreeChildren("");
  const list = elements.folderPickerTree;
  const scroll = list.scrollTop;
  list.replaceChildren(...(roots || []).map((node) => buildTreeNode(node, 0, view)));
  list.scrollTop = scroll;
}

// イベント: モーダルの外側（背景）を押したら何もせず閉じる。
// ダイアログ自身の余白を押したときは閉じないよう、枠の外かどうかを座標で確かめる。
elements.folderPickerDialog.addEventListener("click", (event) => {
  if (event.target !== elements.folderPickerDialog) return;
  const rect = elements.folderPickerDialog.getBoundingClientRect();
  const inside =
    event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
  if (!inside) elements.folderPickerDialog.close("cancel");
});

// 関数: サイドバーの幅を画面に収まる範囲で設定する。
function applySidebarWidth(width) {
  const max = Math.max(SIDEBAR_MIN_WIDTH, window.innerWidth * SIDEBAR_MAX_RATIO);
  const clamped = Math.round(Math.min(Math.max(width, SIDEBAR_MIN_WIDTH), max));
  document.documentElement.style.setProperty("--sidebar-w", `${clamped}px`);
  return clamped;
}

// 関数: サイドバーを開く・閉じる（状態は保存する）。
function setSidebarOpen(open) {
  sidebar.root.hidden = !open;
  document.body.classList.toggle("sidebar-open", open);
  sidebar.button.setAttribute("aria-pressed", String(open));
  sidebar.button.title = open ? nookText("サイドバーを閉じる") : nookText("サイドバーを開く");
  writeSetting(SIDEBAR_OPEN_KEY, open ? "1" : "0");
  if (!open) return;
  // 一覧の読み込み前（起動直後）は今のフォルダーの子を反映せず、ツリーだけ描く。
  if (tree.loadedOnce) syncTreeAfterLoad();
  else renderTree();
}

// 関数: 上部の帯の高さをサイドバーの上端に反映する（パンくずの折り返しで高さが変わるため）。
function updateTopBarHeight() {
  document.documentElement.style.setProperty("--topbar-h", `${sidebar.topBar.getBoundingClientRect().height}px`);
}

// イベント: ツールバー左端のボタンでだけ開閉する。
sidebar.button.addEventListener("click", () => setSidebarOpen(sidebar.root.hidden));

// イベント: 境目のドラッグで幅を変える（指・マウス共通）。
sidebar.resizer.addEventListener("pointerdown", (event) => {
  event.preventDefault();
  sidebar.resizer.setPointerCapture(event.pointerId);
  const move = (moveEvent) => applySidebarWidth(moveEvent.clientX);
  const end = () => {
    sidebar.resizer.removeEventListener("pointermove", move);
    sidebar.resizer.removeEventListener("pointerup", end);
    sidebar.resizer.removeEventListener("pointercancel", end);
    const width = parseInt(getComputedStyle(document.documentElement).getPropertyValue("--sidebar-w"), 10);
    writeSetting(SIDEBAR_WIDTH_KEY, String(width));
  };
  sidebar.resizer.addEventListener("pointermove", move);
  sidebar.resizer.addEventListener("pointerup", end);
  sidebar.resizer.addEventListener("pointercancel", end);
});

// イベント: 画面の大きさが変わったら幅を収め直す。
window.addEventListener("resize", () => {
  applySidebarWidth(Number(readSetting(SIDEBAR_WIDTH_KEY)) || SIDEBAR_DEFAULT_WIDTH());
});
new ResizeObserver(updateTopBarHeight).observe(sidebar.topBar);

// 初期表示: 幅と開閉（スマホは閉じた状態、デスクトップは開いた状態で始める）。
updateTopBarHeight();
applySidebarWidth(Number(readSetting(SIDEBAR_WIDTH_KEY)) || SIDEBAR_DEFAULT_WIDTH());
{
  const saved = readSetting(SIDEBAR_OPEN_KEY);
  setSidebarOpen(saved === null ? !IS_TOUCH : saved === "1");
}

// ----- ドラッグ＆ドロップでの移動 -----

// 定数: スマホで行をつかむまでの長押し時間（ミリ秒）と、それまでに動いたらスクロールとみなす距離（px）。
const DRAG_LONG_PRESS = 500;
const DRAG_TOUCH_SLOP = 10;
// 定数: マウスでつかむとみなす移動量（px）。
const DRAG_MOUSE_THRESHOLD = 6;
// 定数: 自動スクロールを始める画面端からの距離（px）と、1コマの最大スクロール量（px）。
const DRAG_EDGE = 48;
const DRAG_SCROLL_STEP = 18;
// 定数: 重ねて表示するサムネイルの上限と、先端を手前のサムネイルに重ねる量（px）。
const DRAG_PREVIEW_LIMIT = 4;
const DRAG_PREVIEW_OVERLAP = 4;

// 状態: ドラッグ中の情報（運ぶパス・指またはカーソルの位置・落とし先の要素・自動スクロールのタイマー）。
let drag = null;
// 状態: ドラッグ直後のclickを止める期限（行を開かないため）。
let dragSuppressClickUntil = 0;

// 関数: 行からドラッグで運ぶパスを返す（チェック済みの行ならチェックした全部、共有フォルダー自体は運べない）。
function dragPathsFor(row) {
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  if (!entry || entry.is_root || entry.trashId) return null;
  if (state.checked.has(entry.path)) {
    const paths = state.entries
      .filter((item) => state.checked.has(item.path) && !item.is_root)
      .map((item) => item.path);
    return paths.length ? paths : null;
  }
  return [entry.path];
}

// 関数: 親フォルダーの仮想パスを返す。
function parentPath(path) {
  const index = path.lastIndexOf("/");
  return index < 0 ? "" : path.slice(0, index);
}

// 関数: 自分自身や配下へのドロップは不可。同じ親へのドロップはコピーだけ許可する。
function canDropInto(target, paths, mode) {
  if (!target) return false;
  if (paths.some((path) => target === path || target.startsWith(`${path}/`))) return false;
  return mode === "copy" || !paths.every((path) => parentPath(path) === target);
}

// 関数: 指・カーソルの下の要素から、落とし先になるフォルダー行を探す。
function folderDropTarget(element) {
  const treeRow = element?.closest(".tree-row[data-path]");
  if (treeRow) return treeRow;
  const row = element?.closest("#file-body tr[data-path]");
  if (!row) return null;
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  return entry?.is_dir && !entry.trashId ? row : null;
}

// 定数: 同じタブの再読み込みでも、最後のファイル操作を引き継ぐ。
const LAST_UNDO_KEY = "nook-last-file-action";
const LEGACY_DROP_UNDO_KEY = "nook-last-external-drop";
const undoButton = document.getElementById("undo-drop-button");
const dropExplorer = document.querySelector("main.explorer");
// 状態: 最後に成功した操作と、現在の外部ドロップ・取り消しの状態。
let lastUndo = readLastUndo();
let externalDropBusy = false;
let undoBusy = false;
let externalDropMark = null;
undoButton.disabled = !lastUndo;

// 関数: 保存が無効な環境では、現在の画面内だけで取り消しを扱う。
function readLastUndo() {
  try {
    const saved = sessionStorage.getItem(LAST_UNDO_KEY);
    if (saved) return JSON.parse(saved);
    const legacy = sessionStorage.getItem(LEGACY_DROP_UNDO_KEY);
    return legacy ? { batch: legacy, mode: "upload" } : null;
  } catch {
    return null;
  }
}

// 関数: 最後に完了した操作の記録とボタンの状態を更新する。
function rememberUndo(operation) {
  lastUndo = operation;
  undoButton.disabled = externalDropBusy || undoBusy || !operation;
  try {
    sessionStorage.setItem(LAST_UNDO_KEY, JSON.stringify(operation));
    sessionStorage.removeItem(LEGACY_DROP_UNDO_KEY);
  } catch {
    // 保存できない場合も開いている画面からは取り消せる。
  }
}

// 関数: フォルダー行を優先し、一覧内では現在のフォルダーか一覧を開いた元のフォルダーを使う。
function externalDropTarget(event) {
  const element = document.elementFromPoint(event.clientX, event.clientY);
  const folder = folderDropTarget(element);
  if (folder) return { path: folder.dataset.path, element: folder, marker: "drop-target" };
  if (state.mode === "trash" || !dropExplorer.contains(element)) return null;
  const path = state.mode === "folder" ? state.path : state.lastFolderPath;
  return path ? { path, element: dropExplorer, marker: "external-drop-target" } : null;
}

// 関数: 外部ドロップの着地点を強調する。Nook内のドラッグとは別に解除する。
function markExternalDrop(target) {
  if (target?.element === externalDropMark?.element) return;
  externalDropMark?.element.classList.remove(externalDropMark.marker);
  target?.element.classList.add(target.marker);
  externalDropMark = target;
}

// 関数: 追加結果から、コピー・動画確認・検索登録の各失敗をファイル名付きで表示する。
async function addDroppedFiles(items, destination) {
  const batch = newOperationId();
  const failures = [];
  const copiedPaths = [];
  const busy = { label: API_PROGRESS_LABELS["/api/paste"], progress: { done: 0, total: items.length } };
  const endBusy = beginBusy(busy);
  let added = 0;
  let index = null;
  externalDropBusy = true;
  undoButton.disabled = true;
  try {
    for (const item of items) {
      try {
        if (!item.file) throw new Error(nookText("フォルダーは追加できません"));
        const params = new URLSearchParams({ destination, name: item.file.name, batch });
        const response = await fetch(`/api/uploads/file?${params}`, {
          method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: item.file,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(nookMessage(result.error) || nookText`通信エラー (${response.status})`);
        added += 1;
        copiedPaths.push(result.path);
        rememberUndo({ batch, mode: "upload" });
        if (result.warning) failures.push({ stage: nookText("動画を確認中"), path: lastName(result.path), error: result.warning });
      } catch (error) {
        failures.push({ stage: TRANSFER_MODES.copy.label, path: item.name, error: error.message });
      } finally {
        busy.progress.done += 1;
        renderBusyProgress();
      }
    }

    const progressId = newOperationId();
    busy.label = nookText("エンベディング中");
    busy.progress = null;
    renderBusyProgress();
    const stop = watchProgress(`/api/file-operations/status?id=${progressId}`, (progress) => {
      busy.progress = progress;
      renderBusyProgress();
    });
    try {
      index = await callApi("/api/uploads/index", { batch, progress_id: progressId }, { background: true });
      added = index.added;
      if (added) rememberUndo({ batch, mode: "upload" });
      failures.push(...index.errors.map(({ path, error }) => ({ stage: nookText("RAG登録"), path: lastName(path), error })));
    } catch (error) {
      for (const path of copiedPaths) failures.push({ stage: nookText("RAG登録"), path: lastName(path), error: error.message });
    } finally {
      stop();
    }
  } finally {
    endBusy();
    externalDropBusy = false;
    undoButton.disabled = !lastUndo;
  }
  if (added) await loadView({ background: true });
  const summary = index
    ? nookText`${added}件を追加・検索登録 ${index.registered}件・対象外 ${index.unsupported}件`
    : nookText`${added}件を追加`;
  showSyncToast(summary, failures.length > 0, failures);
}

// 関数: 直前のファイル操作を取り消し、失敗した項目は記録に残す。
async function undoLastFileAction() {
  if (!lastUndo || undoBusy || externalDropBusy || document.querySelector("dialog[open]")) return;
  const operation = lastUndo;
  undoBusy = true;
  undoButton.disabled = true;
  try {
    const { results, remaining, warning } = await callApi("/api/undo", operation);
    if (!remaining && lastUndo === operation) rememberUndo(null);
    const succeeded = results.filter((result) => result.ok).length;
    if (succeeded) {
      invalidateTree();
      const removedFolder = state.mode === "folder" && results.find(({ ok, removed }) =>
        ok && removed && (state.path === removed || state.path.startsWith(`${removed}/`)));
      if (removedFolder) location.hash = pathToHash(parentPath(removedFolder.removed));
      else await loadView({ background: true });
    }
    const failures = results.filter((result) => !result.ok).map(({ path, error }) => ({
      stage: nookText("取り消し"), path: lastName(path), error,
    }));
    if (warning) failures.push({ stage: nookText("類似グループ"), path: "", error: warning });
    const message = results.length ? nookText`${succeeded}件の操作を取り消しました` : nookText("取り消せる操作はありません");
    showSyncToast(message, failures.length > 0, failures);
  } catch (error) {
    showStatus(nookMessage(error.message), true);
  } finally {
    undoBusy = false;
    undoButton.disabled = !lastUndo;
  }
}

undoButton.addEventListener("click", undoLastFileAction);
document.addEventListener("keydown", (event) => {
  if (!event.ctrlKey || event.shiftKey || event.altKey || event.metaKey || event.isComposing || event.key.toLowerCase() !== "z") return;
  if (event.target.closest?.("input, textarea, select, [contenteditable]:not([contenteditable='false'])") ||
      document.querySelector("dialog[open]") || drag || !lastUndo || externalDropBusy || undoBusy) return;
  event.preventDefault();
  undoLastFileAction();
});

document.addEventListener("dragover", (event) => {
  if (!event.dataTransfer?.types.includes("Files") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  const target = externalDropBusy || undoBusy ? null : externalDropTarget(event);
  event.dataTransfer.dropEffect = target ? "copy" : "none";
  markExternalDrop(target);
});
document.addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) markExternalDrop(null);
});
document.addEventListener("drop", (event) => {
  if (!event.dataTransfer?.types.includes("Files") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  markExternalDrop(null);
  const target = externalDropBusy || undoBusy ? null : externalDropTarget(event);
  if (!target) return;
  const dropped = [...event.dataTransfer.items].filter((item) => item.kind === "file");
  const items = dropped.length ? dropped.map((item) => {
    const entry = item.webkitGetAsEntry?.();
    const file = entry?.isDirectory ? null : item.getAsFile();
    return { file, name: file?.name ?? entry?.name ?? "" };
  }) : [...event.dataTransfer.files].map((file) => ({ file, name: file.name }));
  if (items.length) addDroppedFiles(items, target.path);
});

// 関数: 読み込み済みのサムネイルを優先し、用意できるまでは種類アイコンを表示する。
function dragPreviewCard(entry, { iconOnly = false } = {}) {
  const card = document.createElement("div");
  card.className = "drag-preview-card";
  const icon = entry.is_dir ? kindIcon(entry) : fileTypeIcon(entry, "drag-preview-type");
  icon.classList.add("drag-preview-type");
  card.append(icon);
  if (iconOnly) return card;

  const visible = elements.body.querySelector(`tr[data-path="${CSS.escape(entry.path)}"] img.thumb`);
  const cached = visible?.complete && visible.naturalWidth ? visible.currentSrc : "";
  const image = cached ? new Image() : thumbImage(entry, { eager: true });
  if (image) {
    image.className = "drag-preview-image";
    image.alt = "";
    image.hidden = true;
    const reveal = () => {
      image.hidden = false;
      card.classList.add("has-thumbnail");
    };
    image.addEventListener("load", reveal, { once: true });
    if (cached) image.src = cached;
    if (image.complete && image.naturalWidth) reveal();
    card.prepend(image);
  }
  return card;
}

// 関数: ドラッグを始める。一覧にないツリーの項目はフォルダーアイコンを表示する。
function startDrag(paths, x, y, cancel, copy = false, treeRow = null) {
  const stack = document.createElement("div");
  stack.className = "drag-preview-stack";
  for (const path of paths.slice(0, DRAG_PREVIEW_LIMIT)) {
    const entry = state.entries.find((item) => item.path === path);
    if (entry) stack.append(dragPreviewCard(entry));
    else if (treeRow) stack.append(dragPreviewCard({ path, name: treeRow.title, is_dir: true }, { iconOnly: true }));
  }
  const preview = stack.firstElementChild ?? stack;
  const operation = document.createElement("span");
  operation.className = "drag-preview-operation";
  const copyBadge = document.createElement("span");
  copyBadge.className = "drag-preview-copy";
  copyBadge.append(createIcon("content_copy"));
  preview.append(operation, copyBadge);
  const label = document.createElement("span");
  label.className = paths.length === 1 ? "drag-preview-name" : "drag-preview-count";
  label.textContent = paths.length === 1 ? (treeRow?.title || lastName(paths[0])) : nookText`${paths.length}件`;
  sidebar.ghost.replaceChildren(stack, label);
  sidebar.ghost.hidden = false;
  const previewRect = preview.getBoundingClientRect();
  const ghostRect = sidebar.ghost.getBoundingClientRect();
  const anchorX = previewRect.left + previewRect.width / 2 - ghostRect.left;
  const anchorY = previewRect.bottom - ghostRect.top - DRAG_PREVIEW_OVERLAP;
  const sourcePaths = new Set(paths);
  drag = { paths, sourcePaths, x, y, target: null, timer: null, anchorX, anchorY, cancel, operation, copyBadge, treeRow };
  updateDragMode(copy);
  for (const row of elements.body.rows) {
    if (sourcePaths.has(row.dataset.path)) row.classList.add("drag-source");
  }
  treeRow?.classList.add("drag-source");
  document.body.classList.add("dragging");
  moveDrag(x, y);
  drag.timer = requestAnimationFrame(autoScrollDrag);
}

// 関数: Ctrlの状態をドラッグ表示とドロップ操作に反映する。
function updateDragMode(copy) {
  const mode = copy ? "copy" : "move";
  if (drag.mode === mode) return;
  drag.mode = mode;
  drag.operation.textContent = TRANSFER_MODES[mode].label;
  drag.copyBadge.hidden = !copy;
}

// 関数: ドラッグ中の位置を更新し、落とし先を強調する。
function moveDrag(x, y) {
  if (!drag) return;
  drag.x = x;
  drag.y = y;
  sidebar.ghost.style.left = `${x - drag.anchorX}px`;
  sidebar.ghost.style.top = `${y - drag.anchorY}px`;
  const element = folderDropTarget(document.elementFromPoint(x, y));
  const target = element && canDropInto(element.dataset.path, drag.paths, drag.mode) ? element : null;
  if (target !== drag.target) {
    drag.target?.classList.remove("drop-target");
    target?.classList.add("drop-target");
    drag.target = target;
  }
}

// 関数: 画面の上下端に近づいたら一覧（ページ）やサイドバーを自動でスクロールする。
function autoScrollDrag() {
  if (!drag) return;
  const overSidebar = !sidebar.root.hidden && drag.x < sidebar.root.getBoundingClientRect().right;
  const top = overSidebar ? sidebar.root.getBoundingClientRect().top : sidebar.topBar.getBoundingClientRect().bottom;
  const bottom = window.innerHeight;
  let step = 0;
  if (drag.y < top + DRAG_EDGE) step = -DRAG_SCROLL_STEP * (1 - Math.max(0, drag.y - top) / DRAG_EDGE);
  else if (drag.y > bottom - DRAG_EDGE) step = DRAG_SCROLL_STEP * (1 - Math.max(0, bottom - drag.y) / DRAG_EDGE);
  if (step) {
    if (overSidebar) sidebar.root.scrollTop += step;
    else window.scrollBy(0, step);
    moveDrag(drag.x, drag.y); // 下の要素が変わるので落とし先を判定し直す
  }
  drag.timer = requestAnimationFrame(autoScrollDrag);
}

// 関数: ドラッグを終え、落とし先があればコピーまたは移動の確認を出す。
function endDrag(drop) {
  if (!drag) return;
  const { paths, target, mode } = drag;
  cancelAnimationFrame(drag.timer);
  target?.classList.remove("drop-target");
  sidebar.ghost.hidden = true;
  sidebar.ghost.replaceChildren();
  document.body.classList.remove("dragging");
  for (const row of elements.body.querySelectorAll("tr.drag-source")) row.classList.remove("drag-source");
  drag.treeRow?.classList.remove("drag-source");
  drag = null;
  dragSuppressClickUntil = performance.now() + 400;
  if (drop && target) transferEntries(paths, mode, target.dataset.path);
}

// イベント: Escやフォーカスを失ったときは移動せずにドラッグを終える。
document.addEventListener("keydown", (event) => {
  if (!drag || event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  drag.cancel();
}, true);
window.addEventListener("blur", () => drag?.cancel());

// イベント: カーソルを止めたままCtrlを押し離しても、表示と落とし先を更新する。
for (const type of ["keydown", "keyup"]) {
  document.addEventListener(type, (event) => {
    if (!drag || event.key !== "Control") return;
    updateDragMode(event.ctrlKey);
    moveDrag(drag.x, drag.y);
  }, true);
}

// 関数: 一覧とサイドバーで共通のマウスドラッグを監視する。
function prepareMouseDrag(event, paths, treeRow = null) {
  const startX = event.clientX;
  const startY = event.clientY;
  const move = (moveEvent) => {
    if (!(moveEvent.buttons & 1)) {
      finish(false);
      return;
    }
    if (!drag && Math.hypot(moveEvent.clientX - startX, moveEvent.clientY - startY) < DRAG_MOUSE_THRESHOLD) return;
    if (!drag) {
      startDrag(paths, moveEvent.clientX, moveEvent.clientY, () => finish(false), moveEvent.ctrlKey, treeRow);
      return;
    }
    updateDragMode(moveEvent.ctrlKey);
    moveDrag(moveEvent.clientX, moveEvent.clientY);
  };
  const up = (upEvent) => {
    if (upEvent.button !== 0) return;
    if (drag) {
      updateDragMode(upEvent.ctrlKey);
      moveDrag(upEvent.clientX, upEvent.clientY);
    }
    finish(true);
  };
  const finish = (drop) => {
    document.removeEventListener("mousemove", move);
    document.removeEventListener("mouseup", up);
    endDrag(drop);
  };
  document.addEventListener("mousemove", move);
  document.addEventListener("mouseup", up);
}

// イベント: 一覧のマウスドラッグ。Shiftは範囲選択に使う。
elements.body.addEventListener("mousedown", (event) => {
  if (event.shiftKey || event.button !== 0 || event.target.closest("input, button, a")) return;
  const row = event.target.closest("tr[data-path]");
  const paths = row && dragPathsFor(row);
  if (paths) prepareMouseDrag(event, paths);
});

// イベント: サイドバーで押したフォルダーをドラッグ元にする。
sidebar.tree.addEventListener("mousedown", (event) => {
  if (event.button !== 0 || event.sourceCapabilities?.firesTouchEvents ||
      state.mode === "trash" || event.target.closest("button, a, input")) return;
  const row = event.target.closest(".tree-row[data-path]");
  if (row?.dataset.path.includes("/")) prepareMouseDrag(event, [row.dataset.path], row);
});

// 状態: Shift＋ドラッグの範囲選択（始点はページ上の座標）。
let marquee = null;

// 関数: 範囲選択の四角を描き、四角にかかった（描画済みの）行・マスを選択にする。
function updateMarquee() {
  const left = Math.min(marquee.startX, marquee.x + window.scrollX);
  const top = Math.min(marquee.startY, marquee.y + window.scrollY);
  const right = Math.max(marquee.startX, marquee.x + window.scrollX);
  const bottom = Math.max(marquee.startY, marquee.y + window.scrollY);
  Object.assign(marquee.box.style, {
    left: `${left - window.scrollX}px`,
    top: `${top - window.scrollY}px`,
    width: `${right - left}px`,
    height: `${bottom - top}px`,
  });
  const selected = new Set();
  for (const row of elements.body.rows) {
    if (!row.dataset.path) continue;
    const rect = row.getBoundingClientRect();
    const rowLeft = rect.left + window.scrollX;
    const rowTop = rect.top + window.scrollY;
    if (rowLeft < right && rowLeft + rect.width > left && rowTop < bottom && rowTop + rect.height > top) {
      selected.add(row.dataset.path);
    }
  }
  state.checked = selected;
  refreshChecked();
}

// 関数: 範囲選択中に画面の上下端へ近づいたらページを自動でスクロールする。
function autoScrollMarquee() {
  if (!marquee) return;
  const top = sidebar.topBar.getBoundingClientRect().bottom;
  let step = 0;
  if (marquee.y < top + DRAG_EDGE) step = -DRAG_SCROLL_STEP * (1 - Math.max(0, marquee.y - top) / DRAG_EDGE);
  else if (marquee.y > window.innerHeight - DRAG_EDGE) {
    step = DRAG_SCROLL_STEP * (1 - Math.max(0, window.innerHeight - marquee.y) / DRAG_EDGE);
  }
  if (step) {
    window.scrollBy(0, step);
    updateMarquee();
  }
  marquee.timer = requestAnimationFrame(autoScrollMarquee);
}

// イベント: PCはShiftを押しながら一覧（行の上でも余白でも）をドラッグすると、四角で範囲選択する。
document.querySelector("main.explorer").addEventListener("mousedown", (event) => {
  if (IS_TOUCH || !event.shiftKey || event.button !== 0) return;
  if (event.target.closest("input, button, a, thead")) return;
  event.preventDefault(); // Shift＋クリックで文字が選択されないようにする
  const startX = event.clientX + window.scrollX;
  const startY = event.clientY + window.scrollY;
  const move = (moveEvent) => {
    if (!marquee) {
      if (Math.hypot(moveEvent.clientX + window.scrollX - startX, moveEvent.clientY + window.scrollY - startY) < DRAG_MOUSE_THRESHOLD) return;
      const box = document.createElement("div");
      box.className = "marquee";
      document.body.append(box);
      marquee = { startX, startY, x: moveEvent.clientX, y: moveEvent.clientY, box, timer: null };
      marquee.timer = requestAnimationFrame(autoScrollMarquee);
    }
    marquee.x = moveEvent.clientX;
    marquee.y = moveEvent.clientY;
    updateMarquee();
  };
  const up = () => {
    document.removeEventListener("mousemove", move);
    document.removeEventListener("mouseup", up);
    if (!marquee) return; // 動かしていなければShift＋クリック（範囲選択）として扱う
    cancelAnimationFrame(marquee.timer);
    marquee.box.remove();
    marquee = null;
    // 続くclickで選択し直したり、余白クリックで外したりしないようにする。
    dragSuppressClickUntil = performance.now() + 400;
  };
  document.addEventListener("mousemove", move);
  document.addEventListener("mouseup", up);
});

// イベント: 一覧の余白（行・見出しの外）をクリックしたら、チェックと強調を消す。
document.addEventListener("click", (event) => {
  if (performance.now() < dragSuppressClickUntil) return;
  const target = event.target;
  const inList = target.closest("main.explorer") && !target.closest("tr[data-path], thead, input, button, a");
  if (!inList && target !== document.body && target !== document.documentElement) return;
  if (state.checked.size === 0 && !state.highlight) return;
  state.checked = new Set();
  state.anchor = "";
  clearHighlight();
  refreshChecked();
});

// イベント: スマホは長押し（約0.5秒）でつかみ、そのまま指を動かして落とす。長押し前に動いたら普通のスクロール。
elements.body.addEventListener(
  "touchstart",
  (event) => {
    if (event.touches.length !== 1 || event.target.closest("input, button, a") || document.querySelector("dialog[open]")) return;
    const row = event.target.closest("tr[data-path]");
    const paths = row && dragPathsFor(row);
    if (!paths) return;
    const touch = event.touches[0];
    const startX = touch.clientX;
    const startY = touch.clientY;
    let lastX = startX;
    let lastY = startY;
    const timer = setTimeout(() => {
      if (document.querySelector("dialog[open]")) return;
      startDrag(paths, lastX, lastY, () => finish(false));
      navigator.vibrate?.(20);
    }, DRAG_LONG_PRESS);
    const move = (moveEvent) => {
      if (document.querySelector("dialog[open]")) {
        finish(false);
        return;
      }
      const point = moveEvent.touches[0];
      if (!point) return;
      lastX = point.clientX;
      lastY = point.clientY;
      if (drag) {
        moveEvent.preventDefault(); // つかんでいる間はスクロールさせない
        moveDrag(lastX, lastY);
      } else if (Math.hypot(lastX - startX, lastY - startY) > DRAG_TOUCH_SLOP) {
        finish(false); // 長押し前に動いたのでスクロールとして扱う
      }
    };
    const end = (endEvent) => {
      if (drag) endEvent.preventDefault(); // 続くclickで行を開かないようにする
      finish(endEvent.type === "touchend" && !document.querySelector("dialog[open]"));
    };
    const finish = (drop) => {
      clearTimeout(timer);
      document.removeEventListener("touchmove", move);
      document.removeEventListener("touchend", end);
      document.removeEventListener("touchcancel", end);
      endDrag(drop);
    };
    document.addEventListener("touchmove", move, { passive: false });
    document.addEventListener("touchend", end, { passive: false });
    document.addEventListener("touchcancel", end, { passive: false });
  },
  { passive: true },
);

// イベント: サムネイル画像などのブラウザ標準のドラッグを止める（行のドラッグと取り合わないため）。
elements.body.addEventListener("dragstart", (event) => event.preventDefault());

// イベント: つかんでいる間はページを一切動かさない（ヘッダーごと沈むのを防ぐ）。
// iPhoneは指を置いた時点で登録済みの処理だけを止められる対象にするため、後から足す処理ではなく常に登録しておく。
elements.body.addEventListener(
  "touchmove",
  (event) => {
    if (drag) event.preventDefault();
  },
  { passive: false },
);

// イベント: 長押しで出る端末のメニューを止める（行をつかむ操作に使うため）。
elements.body.addEventListener("contextmenu", (event) => {
  if (IS_TOUCH && event.target.closest("tr[data-path]")) event.preventDefault();
});

// イベント: ドラッグ直後のclickでは行を開かない。
document.addEventListener(
  "click",
  (event) => {
    if (performance.now() < dragSuppressClickUntil && event.target.closest("#file-body, #tree")) {
      event.preventDefault();
      event.stopPropagation();
    }
  },
  true,
);

// スクロール位置はブラウザに戻させず、履歴の移動ごとにこちらで戻す（hashchange）。
if ("scrollRestoration" in history) history.scrollRestoration = "manual";

// 履歴の最初の位置を記録する（再読み込みでは記録済みの位置を使う）。
if (Number.isInteger(history.state?.explorerIndex)) {
  state.historyIndex = history.state.explorerIndex;
} else {
  history.replaceState({ ...(history.state || {}), explorerIndex: 0 }, "");
  saveHistoryMaxIndex(0);
}

// イベント: PCはサイドバーのフォルダーを右クリックでメニューを出す（スマホは長押し。下の処理）。
sidebar.tree.addEventListener("contextmenu", (event) => {
  const row = event.target.closest(".tree-row[data-path]");
  if (!row) return;
  event.preventDefault(); // スマホの長押しで端末が出すメニューも止める
  if (IS_TOUCH) return;
  openTreeMenu(row.dataset.path, event.clientX, event.clientY);
});

// 定数: スマホでサイドバーの行を長押しとみなす時間（ミリ秒）と、取りやめる指の移動量（px）。
const TREE_LONG_PRESS = 500;
const TREE_LONG_PRESS_SLOP = 10;
// 状態: サイドバーの長押しでメニューを出した直後か（続くclickでフォルダーを開かない）。
let treeLongPressFired = false;

// イベント: スマホはサイドバーのフォルダー行を長押しすると、右クリックと同じメニューを出す。長押し前に動いたら普通のスクロール。
sidebar.tree.addEventListener("pointerdown", (event) => {
  if (event.pointerType === "mouse") return;
  const row = event.target.closest(".tree-row[data-path]");
  if (!row) return;
  treeLongPressFired = false;
  const startX = event.clientX;
  const startY = event.clientY;
  const timer = setTimeout(() => {
    finish();
    treeLongPressFired = true;
    navigator.vibrate?.(20);
    openTreeMenu(row.dataset.path, startX, startY);
  }, TREE_LONG_PRESS);
  const move = (moveEvent) => {
    if (Math.hypot(moveEvent.clientX - startX, moveEvent.clientY - startY) > TREE_LONG_PRESS_SLOP) finish();
  };
  const finish = () => {
    clearTimeout(timer);
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", finish);
    document.removeEventListener("pointercancel", finish);
  };
  document.addEventListener("pointermove", move);
  document.addEventListener("pointerup", finish);
  document.addEventListener("pointercancel", finish);
});

// イベント: 長押しでメニューを出した直後のclickでは、フォルダーを開いたり開閉したりしない。
sidebar.tree.addEventListener(
  "click",
  (event) => {
    if (!treeLongPressFired) return;
    treeLongPressFired = false;
    event.preventDefault();
    event.stopPropagation();
  },
  true,
);

// 関数: サイドバーのフォルダーのコピー・移動先を選ぶ。
function openTreeTransfer(path, mode) {
  const title = mode === "move" ? nookText("移動先を選ぶ") : nookText("コピー先を選ぶ");
  const parent = path.slice(0, path.lastIndexOf("/"));
  openFolderPicker(title, null, (destination) => transferEntries([path], mode, destination), {
    allowAll: false,
    canSelect: (destination) => destination !== path && !destination.startsWith(`${path}/`) &&
      (mode !== "move" || destination !== parent),
  });
}

// 関数: サイドバーのフォルダーのメニューを指定の位置に出す。
function openTreeMenu(path, x, y) {
  const isDestination = state.destination === path;
  const isRoot = !path.includes("/");
  const item = !path.includes("/")
    ? { label: nookText("共有フォルダー自体は宛先にできません"), disabled: true }
    : {
        label: isDestination ? nookText("宛先を解除") : nookText("宛先にする"),
        run: () => {
          setDestination(isDestination ? "" : path);
          showStatus(isDestination ? nookText("宛先を解除しました") : nookText`「${displayLocation(path)}」を宛先にしました`);
        },
      };
  openDestMenu(
    [
      item,
      { label: TRANSFER_MODES.copy.label, disabled: state.mode === "trash", run: () => openTreeTransfer(path, "copy") },
      { label: TRANSFER_MODES.move.label, disabled: isRoot || state.mode === "trash", run: () => openTreeTransfer(path, "move") },
      { label: nookText("フォルダーを追加"), run: () => addFolder(path) },
      // 共有フォルダー自体はリネーム・削除できない。
      {
        label: nookText("名前を変更"),
        disabled: !path.includes("/"),
        run: () => renameEntry({ name: lastName(path), path, is_dir: true }),
      },
      { label: nookText("フォルダーを削除"), disabled: !path.includes("/"), run: () => deleteFolder(path) },
    ],
    x,
    y,
  );
}

// 初期化: 今の宛先が履歴になければ足す（履歴を入れる前から宛先にしていた場合）。
if (state.destination && !loadDestinationHistory().includes(state.destination)) {
  saveDestinationHistory([state.destination, ...loadDestinationHistory()]);
}

// 定数: 引っ張って更新が発動する指の引き下げ量（画面の高さに対する割合）。
const PULL_REFRESH_THRESHOLD_RATIO = 0.25;
// 定数: 1/4まで引いてから、離して更新できるようになるまでの時間（ミリ秒、CSSの円のアニメーションと同じ）。
const PULL_REFRESH_CHARGE_MS = 600;
// 定数: 引っ張って更新の目印（リロードアイコンの丸）の大きさ（px、CSSの.pull-refreshと同じ）。
const PULL_REFRESH_SIZE = 54;
// 定数: ページを下げる量の上限（px）と、指の移動量に対する割合。
const PULL_REFRESH_MAX_OFFSET = 120;
const PULL_REFRESH_RATIO = 0.5;
// 定数: 再読み込み中に残すすき間（px）と、元へ戻すアニメーションの時間（ミリ秒、CSSと同じ）。
const PULL_REFRESH_HOLD_OFFSET = 56;
const PULL_REFRESH_RETURN_MS = 200;

// 関数: 引っ張って更新を受け付けない場面か（ビュワー・ダイアログを開いている間、行をつかんでいる間）。
function pullRefreshBlocked() {
  return Boolean(overlayEntry || comicState.entry || drag || document.querySelector("dialog[open]"));
}

// イベント: タッチ端末でページの一番上から下へ引っ張って離すと、ページ全体を再読み込みする。
// ホーム画面のアプリ表示にはブラウザ標準の引っ張って更新がないため自前で作る。
// 定数: iPhoneのホーム画面から開いた場合は、一覧の引っ張り更新を無効にする。
const disablePullRefresh = homePlatform === "iphone" &&
  (navigator.standalone === true || window.matchMedia("(display-mode: standalone), (display-mode: fullscreen)").matches);
document.documentElement.classList.toggle("no-pull-refresh", disablePullRefresh);

// iPhoneの沈み込み（バウンス）で出るすき間はページの外で要素を描けないため、一番上で下へ引いたときだけ標準の沈み込みを止め、
// 上部メニュー・一覧・サイドバーを自前で下げてすき間を作り、その中にリロードアイコンを出す。
if (IS_TOUCH && !disablePullRefresh) {
  const indicator = document.getElementById("pull-refresh");
  const root = document.documentElement;
  let pullTracking = false;
  let pullStartX = 0;
  let pullStartY = 0;
  let pullThreshold = 0; // 引き始めたときの画面の高さから決めた発動の引き下げ量（px）
  let pullFinger = 0;
  let pullDecided = false;
  let returnTimer = null;
  let chargeTimer = null; // 1/4を超えてから円が一周するまでの待ち
  let pullCharged = false; // 円が一周し終えた（離せば更新する）か
  const icon = indicator.querySelector(".overlay-icon");

  // 関数: ページを下げる量と目印の位置・矢印の回転・濃さを、指の移動量に合わせる（縁の円は回さない）。
  const renderPull = (offset) => {
    root.style.setProperty("--pull-offset", `${offset}px`);
    document.body.classList.toggle("pull-active", offset > 0);
    indicator.hidden = offset <= 0;
    if (offset <= 0) return;
    const y = Math.max(0, offset / 2 - PULL_REFRESH_SIZE / 2);
    indicator.style.transform = `translateY(${y}px)`;
    icon.style.transform = `rotate(${pullFinger * 3}deg)`;
    indicator.style.opacity = String(Math.min(1, pullFinger / pullThreshold));
  };

  // 関数: 円の一周の待ちを取り消して最初の状態に戻す。
  const resetCharge = () => {
    clearTimeout(chargeTimer);
    chargeTimer = null;
    pullCharged = false;
    indicator.classList.remove("is-charging", "is-ready");
  };

  // 関数: 1/4以上引いていれば円の一周を始め（一周し終えたら更新できる状態にする）、下回ったら取り消す。
  const updateCharge = () => {
    if (pullFinger < pullThreshold) {
      resetCharge();
      return;
    }
    if (chargeTimer || pullCharged) return;
    indicator.classList.add("is-charging");
    chargeTimer = setTimeout(() => {
      chargeTimer = null;
      pullCharged = true;
      indicator.classList.add("is-ready");
      navigator.vibrate?.(20);
    }, PULL_REFRESH_CHARGE_MS);
  };

  // 関数: 下げたページをアニメーションで元の位置へ戻す。
  const returnPull = () => {
    pullTracking = false;
    pullFinger = 0;
    resetCharge();
    document.body.classList.add("pull-returning");
    renderPull(0);
    document.body.classList.add("pull-active"); // 戻るアニメーションの間は下げる指定を残す
    clearTimeout(returnTimer);
    returnTimer = setTimeout(() => {
      document.body.classList.remove("pull-active", "pull-returning");
    }, PULL_REFRESH_RETURN_MS);
  };

  window.addEventListener(
    "touchstart",
    (event) => {
      pullTracking = false;
      if (indicator.classList.contains("is-loading")) return;
      if (event.touches.length !== 1 || window.scrollY > 0 || pullRefreshBlocked()) return;
      if (event.target.closest?.(".sidebar, .tool-menu, input, textarea")) return; // メニュー内や入力欄ではページを引っ張って更新しない
      pullTracking = true;
      pullDecided = false;
      pullFinger = 0;
      pullStartX = event.touches[0].clientX;
      pullStartY = event.touches[0].clientY;
      pullThreshold = window.innerHeight * PULL_REFRESH_THRESHOLD_RATIO;
    },
    { passive: true, capture: true },
  );

  // 標準の沈み込みを止められるよう、passive: falseで常に登録しておく（iPhoneは指を置いた後に足した処理では止められない）。
  document.addEventListener(
    "touchmove",
    (event) => {
      if (!pullTracking) return;
      if (event.touches.length !== 1 || pullRefreshBlocked()) {
        if (pullDecided) returnPull();
        else pullTracking = false;
        return;
      }
      const dx = event.touches[0].clientX - pullStartX;
      const dy = event.touches[0].clientY - pullStartY;
      if (!pullDecided) {
        if (Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
        // 最初の動きが上向き・横向きなら普通のスクロールとして扱い、以降は見ない。
        if (dy <= 0 || Math.abs(dx) > Math.abs(dy) || window.scrollY > 0) {
          pullTracking = false;
          return;
        }
        pullDecided = true;
        clearTimeout(returnTimer);
        document.body.classList.remove("pull-returning");
      }
      event.preventDefault(); // 一番上から下へ引いている間は標準の沈み込みを止める
      pullFinger = Math.max(0, dy);
      renderPull(Math.min(PULL_REFRESH_MAX_OFFSET, pullFinger * PULL_REFRESH_RATIO));
      updateCharge();
    },
    { passive: false },
  );

  // 関数: 指を離したら、1/4以上引いたまま円が一周し終えていれば再読み込み、そうでなければ元へ戻す。
  const endPull = () => {
    if (!pullTracking || !pullDecided) {
      pullTracking = false;
      return;
    }
    if (pullCharged && pullFinger >= pullThreshold && !pullRefreshBlocked()) {
      pullTracking = false;
      resetCharge();
      indicator.classList.add("is-loading");
      indicator.removeAttribute("aria-hidden");
      indicator.tabIndex = 0;
      document.body.classList.add("pull-returning");
      renderPull(PULL_REFRESH_HOLD_OFFSET);
      location.reload();
      return;
    }
    returnPull();
  };
  window.addEventListener("touchend", endPull, { passive: true, capture: true });
  window.addEventListener("touchcancel", () => (pullTracking && pullDecided ? returnPull() : (pullTracking = false)), {
    passive: true,
    capture: true,
  });
}

// 定数: 最後に開いていた表示（場所の#・スクロール位置・描いた行数）の保存先（localStorage、端末・ブラウザーごと）。
const LAST_VIEW_KEY = "explorer-last-view";
// 定数: スクロールが止まってから保存するまでの待ち（ミリ秒）。
const LAST_VIEW_SAVE_DELAY = 300;
// 状態: 起動時の復元が終わったか（終わるまでは保存しない。復元前の位置で上書きしないため）。
let lastViewReady = false;
let lastViewTimer = null;

// 関数: 今の表示の場所・スクロール位置・描いた行数を保存する（ビュワーを開いている間は一覧の位置が分からないので保存しない）。
function saveLastView() {
  if (!lastViewReady || overlayEntry || comicState.entry) return;
  // #が無いのは共有フォルダーの一覧（最上位）なので、その場所として保存する。
  const hash = location.hash || pathToHash("");
  writeSetting(LAST_VIEW_KEY, JSON.stringify({ hash, y: window.scrollY, rows: state.renderLimit }));
}

// イベント: スクロールが止まったとき・アプリを離れたときに今の表示を保存する。
window.addEventListener("scroll", () => {
  clearTimeout(lastViewTimer);
  lastViewTimer = setTimeout(saveLastView, LAST_VIEW_SAVE_DELAY);
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") saveLastView();
});
window.addEventListener("pagehide", saveLastView);

// 関数: URLに場所（#）もビュワーの指定も無く開いたとき、最後に開いていた表示とスクロール位置を戻す。
// 保存したフォルダーが読めない（削除・移動された）ときは戻さず普通に開く。
async function restoreLastView(background) {
  let saved = null;
  try {
    saved = JSON.parse(readSetting(LAST_VIEW_KEY) || "null");
  } catch {
    saved = null;
  }
  if (!saved || typeof saved.hash !== "string" || !saved.hash.startsWith("#")) return false;
  const query = location.search;
  history.replaceState(history.state, "", `${location.pathname}${query}${saved.hash}`);
  const hash = location.hash;
  const { mode, path } = parseHash();
  let folderData = null;
  if (mode === "folder") {
    try {
      folderData = await callApi(`/api/list?path=${encodeURIComponent(path)}`, undefined, { background });
    } catch {
      if (location.hash !== hash) return true;
      history.replaceState(history.state, "", `${location.pathname}${query}`);
      return false;
    }
  }
  if (location.hash !== hash) return true;
  await loadView({ background, folderData });
  if (location.hash !== hash) return true;
  const rows = Number(saved.rows) || 0;
  if (rows > state.renderLimit) appendRows(rows - state.renderLimit);
  window.scrollTo(0, Number(saved.y) || 0);
  return true;
}

// 初期化: ビュワー指定があればそれを開き、無ければ最後の表示を戻すか普通に開く。
(async () => {
  if (!openComicFromQuery()) {
    // iPhoneでは起動時の読込で背景を止めるモーダルを開かない。
    const background = homePlatform === "iphone";
    if (location.hash || !(await restoreLastView(background))) await loadView({ background });
  }
  lastViewReady = true;
  saveLastView();
})();

"use strict";

// HTMLに書いたアイコン（data-icon）へMaterial Symbolsのパスを入れる（icons.js）。
hydrateIcons();

// 定数: 画面要素。
const elements = {
  deleteButton: document.getElementById("delete-button"),
  copyButton: document.getElementById("copy-button"),
  moveButton: document.getElementById("move-button"),
  destinationButton: document.getElementById("destination-button"),
  starListButton: document.getElementById("star-list-button"),
  starListBadge: document.getElementById("star-list-badge"),
  starListAll: document.getElementById("star-list-all"),
  starLevelMenu: document.getElementById("star-level-menu"),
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
  searchUseKeys: document.getElementById("search-use-keys"),
  searchThreshold: document.getElementById("search-threshold"),
  searchSubmit: document.getElementById("search-submit"),
  searchProgress: document.getElementById("search-progress"),
  folderPickerRoot: document.getElementById("folder-picker-root"),
  searchTabs: document.getElementById("search-tabs"),
  ragIndexButton: document.getElementById("rag-index-button"),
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
// 定数: 検索結果のタブ（すべて・ファイル名・内容）。
const SEARCH_TABS = ["all", "name", "content"];

// 関数: 検索・類似検索の表示か。
function isSearchMode(mode = state.mode) {
  return mode === "search" || mode === "similar";
}

// 定数: ★一覧（#stars は★、#stars/N は数字の段階）と全ファイル一覧を表すURLのハッシュ。
const STARS_HASH = "#stars";
const ALL_HASH = "#all";
// 定数: ★の段階の上限（null＝なし、0＝★、1〜10＝数字）。
const MAX_STAR_LEVEL = 10;
// 定数: ★と排他的な検索の見本マーク。
const SEARCH_KEY_LEVEL = MAX_STAR_LEVEL + 1;
// 定数: 各表示の初期の並べ替え（★一覧は★を付けた新しい順）。
const DEFAULT_SORT = { name: { key: "name", direction: "asc" }, stars: { key: "starred", direction: "desc" } };
// 定数: 名前の比較（数字は数として比べる。9万件超の並べ替えでも速いよう使い回す）。
const NAME_COLLATOR = new Intl.Collator("ja", { numeric: true });

// 関数: ★一覧のハッシュを作る（★は #stars、数字は #stars/N）。
function starsHash(level) {
  return level ? `${STARS_HASH}/${level}` : STARS_HASH;
}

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

// 関数: 数字の段階の色付き丸バッジを作る。
function starBadge(level) {
  const badge = document.createElement("span");
  badge.className = "star-badge";
  badge.dataset.level = String(level);
  badge.textContent = level === SEARCH_KEY_LEVEL ? starLevelText(level) : String(level);
  return badge;
}

// 関数: 数字の段階では★の絵を隠し、同じ色のバッジを表示する。
function updateStarLevelBadge(button, badge, level) {
  const numbered = level >= 1;
  button.classList.toggle("has-star-level", numbered);
  badge.hidden = !numbered;
  if (numbered) {
    badge.dataset.level = String(level);
    badge.textContent = level === SEARCH_KEY_LEVEL ? starLevelText(level) : String(level);
  }
}

// 関数: ★の段階の表示（☆・★は文字、数字はバッジ）を作る。
function starSymbol(level) {
  return level >= 1 ? starBadge(level) : document.createTextNode(level === 0 ? "★" : "☆");
}

// 関数: ★の段階を保存し、一覧・検索結果の同じ項目へ反映する。
async function setStarLevel(entry, level) {
  await callApi("/api/stars", { action: "set", path: entry.path, level });
  const targets = new Set([entry]);
  for (const list of [state.entries, state.nameEntries, state.contentEntries]) {
    for (const item of list || []) if (item.path === entry.path) targets.add(item);
  }
  for (const item of targets) {
    item.starred = level !== null;
    item.star_level = level;
  }
  updateReferenceEntries((entries) => entries.map((item) => item.path === entry.path
    ? { ...item, starred: level !== null, star_level: level } : item));
  showStatus(level === null ? `「${entry.name}」の★を外しました` : `「${entry.name}」を${starLevelText(level)}にしました`);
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

// 状態: 表示中の階層・一覧・選択・宛先・並べ替え。
const state = {
  // 一覧の表示タイプ（list・grid2・grid3）。保存値がなければリスト。
  viewMode: (() => {
    try {
      return localStorage.getItem("explorer-view-mode") || "list";
    } catch {
      return "list";
    }
  })(),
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
  // エクスプローラー内の履歴の位置（戻る・進むボタンの押せる・押せないに使う）。
  historyIndex: 0,
  // 検索の条件（検索語・範囲・類似検索の元ファイル）。
  search: { q: "", scope: "", path: "" },
  // 検索結果のタブと、ファイル名・内容それぞれの結果。内容は後から届く（loading・done・error）。
  searchTab: "all",
  nameEntries: [],
  contentEntries: [],
  contentStatus: "done",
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
// 定数: 類似グループ表示の更新で台帳に問い合わせる1回のファイル数。
const GROUP_REFRESH_BATCH = 500;
// 定数: スピナーを出すまでの待ち時間（ミリ秒）。
const SPINNER_DELAY = 300;
// 定数: サムネイルを同時に読み込む数。
const THUMB_CONCURRENCY = 2;
// 状態: 通信中の数とスピナー表示タイマー。
let busyCount = 0;
let spinnerTimer = null;
// 定数: 中央のスピナーと、比較検索の実行中だけ表示する中止ボタン。
const spinner = document.getElementById("spinner");
const cancelComparisonButton = document.getElementById("cancel-comparison");
// 状態: 現在のタブから実行中の検索または同一ファイルの削除。
let activeComparison = null;
// 定数: 中止ボタンの進捗を問い合わせる間隔。
const COMPARISON_PROGRESS_INTERVAL = 500;

// 関数: 通信の開始・終了を数え、0.3秒を超えた通信中だけスピナーを出す。
function setBusy(started) {
  busyCount += started ? 1 : -1;
  if (busyCount > 0) {
    if (!spinnerTimer && spinner.hidden) {
      spinnerTimer = setTimeout(() => {
        spinner.hidden = false;
        if (!cancelComparisonButton.hidden) cancelComparisonButton.focus({ preventScroll: true });
      }, SPINNER_DELAY);
    }
    return;
  }
  busyCount = 0;
  clearTimeout(spinnerTimer);
  spinnerTimer = null;
  spinner.hidden = true;
}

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

// 関数: URLのハッシュを表示モードと仮想パスへ戻す。検索ではpathにハッシュ全体（表示の識別用）を入れる。
function parseHash() {
  if (location.hash === ALL_HASH) return { mode: "all", path: ALL_HASH };
  if (location.hash === SIMILAR_GROUPS_HASH) return { mode: "similarGroups", path: SIMILAR_GROUPS_HASH };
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
        search: {
          q: params.get("q") || "", scope: params.get("scope") || "", path: params.get("path") || "",
          result: params.get("result") || "",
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

// 関数: API呼び出し。エラー応答は例外にする。
async function callApi(url, body) {
  const options = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  let response;
  let data = {};
  setBusy(true);
  try {
    response = await fetch(url, options);
    try {
      data = await response.json();
    } catch {
      data = {};
    }
  } finally {
    setBusy(false);
  }
  if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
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
  ...Object.fromEntries(["zip", "rar", "7z"].map((item) => [item, "archive"])),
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

// 関数: 動画・画像のサムネイル画像を作る（画面に入ってから読み込む）。それ以外はnull。
function thumbImage(entry) {
  const kind = entryKind(entry);
  const extension = entry.name.split(".").pop().toLowerCase();
  const gridVariant = currentViewMode().variant;
  const variant = gridVariant || (kind === "video" || kind === "archive" ? listThumbVariant() : "");
  // 動画・画像と、中の最初の画像を使うZIP・RAR・7zが対象。グリッドではフォルダー（共有フォルダーは除く）も中身を並べた画像にする。
  const folderTile = entry.is_dir && Boolean(gridVariant) && !entry.is_root;
  if (!folderTile && kind !== "video" && kind !== "image" && !COMIC_EXTENSIONS.includes(extension)) return null;
  const image = document.createElement("img");
  image.className = "thumb";
  image.loading = "lazy";
  image.decoding = "async";
  image.alt = "";
  // 更新日時をURLに含め、ファイルが変わったときだけ読み直させる。読み込みは見えてから順番に行う。
  image.dataset.src =
    `/api/thumb?path=${encodeURIComponent(entry.path)}&v=${entry.mtime}` + (variant ? `&variant=${variant}` : "");
  thumbObserver.observe(image);
  return image;
}

// 状態: 読み込み待ちのサムネイルと、読み込み中の数。
const thumbQueue = new Set();
let thumbActive = 0;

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
    image.src = image.dataset.src;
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
          : Number.isInteger(file_count) && file_count >= 0 ? `${file_count.toLocaleString("ja-JP")}件` : "";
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
    showStatus(`${succeeded}件を${successLabel}しました`);
    return;
  }
  const details = failed.map((result) => `${pathLabel(result.path)}: ${result.error}`).join(" / ");
  showStatus(`${succeeded}件成功、${failed.length}件失敗 — ${details}`, true);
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
// 検索結果は、列見出しで並べ替えるまでファイル名一致を今の並べ替えで先頭に、内容一致をスコア順で後に並べる。
function sortedEntries() {
  if (state.similarGroups !== null) return state.entries;
  if (isSearchMode() && !state.searchSorted) {
    const byName = sortEntries(state.entries.filter((entry) => entry.match === "name"));
    const byScore = state.entries
      .filter((entry) => entry.match !== "name")
      .sort((left, right) => (right.score || 0) - (left.score || 0));
    return [...byName, ...byScore];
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
  const crumbs = [{ label: "ルート", path: "" }];
  if (state.mode === "stars") {
    crumbs.push({ label: `${starLevelText(state.starLevel)}一覧`, hash: state.path });
  } else if (state.mode === "all") {
    crumbs.push({ label: "ALL（全ファイル）", hash: ALL_HASH });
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
  // スマホで階層が深いときも、今いる場所が見えるよう右端へ寄せる。
  elements.breadcrumb.scrollLeft = elements.breadcrumb.scrollWidth;
}

// 関数: パンくずにグループ表示の状態と、元の一覧に戻るボタンを足す。
function appendSimilarGroupsCrumb() {
  const label = document.createElement("span");
  label.className = "similar-groups-label";
  label.textContent = "類似グループ";
  if (state.similarGroups) label.title = state.similarGroups.description;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "search-crumb-close";
  close.setAttribute("aria-label", "通常一覧に戻る");
  close.title = "通常一覧に戻る";
  close.append(createIcon("close", "overlay-icon"));
  close.addEventListener("click", closeSimilarGroups);
  elements.breadcrumb.append(label, close);
}

// 状態: 検索結果のパンくずを押してから検索のモーダルを開くまでの待ち（ダブルクリック・ダブルタップならパス入力にする）。
let searchCrumbTimer = null;

// 関数: 検索結果の表示中のパンくずを「検索: 言葉（範囲）」と✖にする。
// 言葉を1回押すとダブルクリック・ダブルタップか見分けてから検索のモーダルを開き、✖で検索をやめて検索前のフォルダーへ戻る。
function renderSearchCrumb() {
  const where = state.search.scope ? displayLocation(state.search.scope) : "全体";
  const query = state.search.result ? (state.search.q || "見本ファイル") : lastName(state.search.path);
  const label = state.mode === "search" ? `検索: ${state.search.q}（${where}）` : `似たもの: ${query}（${where}）`;
  const crumb = document.createElement("button");
  crumb.type = "button";
  crumb.className = "search-crumb";
  crumb.textContent = label;
  crumb.title = `${label}（押すと検索を開く）`;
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
  close.setAttribute("aria-label", "検索をやめる");
  close.title = "検索をやめる";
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
  input.setAttribute("aria-label", "移動するパス");
  input.placeholder = "共有フォルダー名・/mnt/…・\\\\ホスト\\共有名\\… のパス";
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
    showStatus(error.message, true);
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
  // 消える行のサムネイル待ちを片付ける。
  thumbObserver.disconnect();
  thumbQueue.clear();
  thumbDetailObserver.disconnect();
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
    const row = document.createElement("tr");
    row.dataset.path = entry.path;
    row.classList.toggle("checked", state.checked.has(entry.path));
    row.classList.toggle("highlight", entry.path === state.highlight);
    row.classList.toggle("destination", entry.path === state.destination);
    if (entry.is_root && !entry.available) row.classList.add("unavailable");

    // ★はファイルだけに付ける。
    const starCell = document.createElement("td");
    starCell.className = "col-star";
    if (!entry.is_dir) {
      const starButton = document.createElement("button");
      starButton.type = "button";
      starButton.className = "star-button";
      applyStarButton(starButton, entry);
      starButton.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleStar(entry, starButton);
      });
      starCell.append(starButton);
    }

    const checkCell = document.createElement("td");
    checkCell.className = "col-check";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = state.checked.has(entry.path);
    checkbox.setAttribute("aria-label", `${entry.name}を選択`);
    checkbox.addEventListener("change", () => {
      state.anchor = entry.path; // Shift＋クリックの範囲選択の起点
      toggleChecked(entry.path, checkbox.checked);
    });
    checkCell.append(checkbox);
    // チェック欄のどこを押しても開かず、チェックの切り替えにする。
    checkCell.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!entry.operationStatus && event.target !== checkbox) {
        checkbox.checked = !checkbox.checked;
        state.anchor = entry.path;
        toggleChecked(entry.path, checkbox.checked);
      }
    });

    const nameCell = document.createElement("td");
    nameCell.className = "col-name";
    nameCell.title = entry.name;
    const nameLine = document.createElement("div");
    nameLine.className = "name-line";
    nameLine.append(kindIcon(entry), ...highlightedName(entry));
    nameCell.append(nameLine);
    const similarResult = state.similarGroups !== null || state.mode === "similar";
    const listView = currentViewMode().id === "list";
    if (similarResult) {
      if (listView) {
        const folder = entry.location || parentPath(entry.path);
        nameCell.append(subLine("sub-line similar-location", displayLocation(folder)));
      }
      if (state.similarGroups === null && entry.hit) nameCell.append(subLine("sub-line hit-line", hitLabel(entry)));
    } else if ((state.mode === "stars" || state.mode === "all") && entry.location) {
      nameCell.append(subLine("sub-line", displayLocation(entry.location)));
    } else if (isSearchMode() && entry.location !== undefined) {
      nameCell.append(subLine("sub-line", searchLocation(entry.location)));
      if (entry.hit) nameCell.append(subLine("sub-line hit-line", hitLabel(entry)));
    }
    const meta = [entry.modified, formatSize(entry.size)].filter(Boolean).join("　");
    if (meta) nameCell.append(subLine("sub-line meta-line", meta));

    const modifiedCell = modifiedCellOf(entry.modified);
    const kindCell = cell("col-kind", entry.kind);
    const sizeCell = cell("col-size", formatSize(entry.size));
    const thumbCell = document.createElement("td");
    thumbCell.className = "col-thumb";
    const thumb = entry.operationStatus ? null : thumbImage(entry);
    if (thumb) thumbCell.append(thumb);
    else row.classList.add("no-thumb");
    const showThumbDetails = listView || similarResult;
    if (thumb && showThumbDetails && ["video", "archive"].includes(entryKind(entry))) {
      const query = new URLSearchParams({ path: entry.path, v: entry.mtime, size: entry.size });
      thumbCell.classList.add("thumb-detail-cell");
      thumbCell.dataset.detailUrl = `/api/thumb/detail?${query}`;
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
    menuButton.setAttribute("aria-label", `${entry.name}のメニュー`);
    menuButton.addEventListener("click", (event) => {
      event.stopPropagation();
      openRowMenu(entry, menuButton);
    });
    menuCell.append(menuButton);

    row.append(starCell, checkCell, nameCell, modifiedCell, kindCell, sizeCell, thumbCell, menuCell);
    if (entry.operationStatus) disableProcessedRow(row, entry.operationStatus);
    // スマホはタップで開く。PCはクリックで選択し、ダブルクリックで開く（エクスプローラーと同じ）。
    row.addEventListener("click", (event) => {
      if (entry.operationStatus) return;
      if (IS_TOUCH) openEntry(entry);
      else selectByClick(entry, event);
    });
    row.addEventListener("dblclick", (event) => {
      // ★・□・︙の連打では開かない。
      if (entry.operationStatus || IS_TOUCH || event.target.closest("input, button, a, td.col-check")) return;
      openEntry(entry);
    });
    return row;
  }
}

// 関数: 処理済みの行を残し、行の操作とサムネイルの新規読み込みを止める。
function disableProcessedRow(row, status) {
  delete row.dataset.path;
  row.classList.remove("checked", "highlight", "destination");
  row.classList.add("processed");
  row.setAttribute("aria-disabled", "true");
  row.querySelectorAll("input, button").forEach((control) => { control.disabled = true; });
  row.querySelector("input").checked = false;
  row.querySelector(".col-name").append(subLine("sub-line operation-status", status));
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
  if (location === scope) return `${lastName(scope)} 直下`;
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
  const parts = [`一致 ${Math.round((entry.score || 0) * 100)}%`];
  if (hit.member) parts.push(`書庫内: ${hit.member}`);
  if (hit.type === "video_frame" && typeof hit.time === "number") parts.push(formatTime(hit.time));
  if (hit.type === "comic_page" && typeof hit.page === "number") parts.push(`${hit.page + 1}/${hit.page_count}ページ`);
  if (hit.type === "pdf_page" && typeof hit.page === "number") parts.push(`${hit.page}/${hit.page_count}ページ`);
  if (hit.type === "text" && hit.text) parts.push(hit.text.replace(/\s+/g, " ").slice(0, 80));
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

// 関数: ★ボタンの表示を項目の状態に合わせる。
function applyStarButton(button, entry) {
  const level = starLevelOf(entry);
  button.replaceChildren(starSymbol(level));
  button.setAttribute("aria-pressed", String(level !== null));
  const label = `${entry.name}の★（${starLevelText(level)}）`;
  button.setAttribute("aria-label", label);
  button.title = label;
}

// 関数: 一覧の★の段階をメニューから選ぶ（RAG検索の★と共有）。
function toggleStar(entry, button) {
  openStarMenu(entry, button, () => applyStarButton(button, entry));
}

// 関数: ツールバーとすべて選択の状態を更新する。
function updateToolbar() {
  const checkedEntries = state.entries.filter((entry) => state.checked.has(entry.path));
  const selectableCount = state.entries.length - (state.similarGroups?.processed.size ?? 0);
  const hasRootChecked = checkedEntries.some((entry) => entry.is_root);
  // 宛先が未指定のときはコピー・移動できない。共有フォルダー自体は移動できない。
  // コピー・移動は長押し・右クリック（宛先の履歴）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.copyButton, checkedEntries.length === 0 || !state.destination);
  setSoftDisabled(elements.moveButton, checkedEntries.length === 0 || !state.destination || hasRootChecked);
  // 共有フォルダー自体は削除できない。
  // 削除ボタンは長押し（今のフォルダーの削除）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.deleteButton, checkedEntries.length === 0 || hasRootChecked);
  // ルート階層と★一覧は宛先にできない。今のフォルダーが宛先なら押された状態（もう一度押すと解除）。
  const isDestinationHere = state.mode === "folder" && Boolean(state.path) && state.path === state.destination;
  // 旗は長押し（宛先の履歴）を受けるため disabled にせず、薄く見せるだけにする。
  setSoftDisabled(elements.destinationButton, state.mode !== "folder" || !state.path);
  elements.destinationButton.setAttribute("aria-pressed", String(isDestinationHere));
  elements.destinationButton.title = isDestinationHere ? "宛先を解除" : "宛先にする";
  elements.breadcrumb.classList.toggle("destination-here", isDestinationHere);
  const allFiles = state.mode === "all";
  const listStarLevel = state.mode === "stars" ? state.starLevel : null;
  const starListLabel = allFiles ? "ALL（全ファイル）" : `${listStarLevel === null ? "★" : starLevelText(listStarLevel)}一覧`;
  elements.starListButton.setAttribute("aria-pressed", String(listStarLevel !== null || allFiles));
  elements.starListButton.setAttribute("aria-label", starListLabel);
  elements.starListButton.title = starListLabel;
  updateStarLevelBadge(elements.starListButton, elements.starListBadge, listStarLevel);
  elements.starListButton.classList.toggle("is-all-files", allFiles);
  elements.starListAll.hidden = !allFiles;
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
    if (entry.is_root && !entry.available) {
      showStatus(`${entry.name} は利用できません`, true);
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
  // 書庫はコミックビュワーで開く。
  if (COMIC_EXTENSIONS.includes(extension)) {
    openComic(entry, hit.type === "comic_page" && typeof hit.page === "number" ? hit.page : 0);
    return;
  }
  // それ以外はファイルそのものを新しいタブで開く（PDFは一致したページへ）。
  const page = hit.type === "pdf_page" && typeof hit.page === "number" ? `#page=${hit.page}` : "";
  window.open(`/api/file?path=${encodeURIComponent(entry.path)}${page}`, "_blank", "noopener");
}

// 定数: コミックビュワーでフォルダー内の画像として開く拡張子。
const IMAGE_COMIC_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "webp", "bmp"];
// 定数: 重ね表示で開く拡張子（動画・画像）。
const PREVIEW_EXTENSIONS = ["mp4", "mov", "mkv", "avi", "webm", "jpg", "jpeg", "png", "gif", "webp", "bmp"];

// 定数: タッチ操作の端末（スマホ・タブレット）かどうか。
const IS_TOUCH = window.matchMedia("(pointer: coarse)").matches;
// 定数: 動画として再生する拡張子。
const VIDEO_EXTENSIONS = ["mp4", "mov", "mkv", "avi", "webm"];
// 定数: 重ね表示の要素。
const overlay = {
  root: document.getElementById("media-overlay"),
  media: document.getElementById("overlay-media"),
  deleteButton: document.getElementById("overlay-delete"),
  renameButton: document.getElementById("overlay-rename"),
  infoButton: document.getElementById("overlay-info"),
  closeButton: document.getElementById("overlay-close"),
  prevButton: document.getElementById("overlay-prev"),
  nextButton: document.getElementById("overlay-next"),
  starButton: document.getElementById("overlay-star"),
  starBadge: document.getElementById("overlay-star-badge"),
  autoplayButton: document.getElementById("overlay-autoplay"),
  autoplayModeButton: document.getElementById("overlay-autoplay-mode"),
  speedButton: document.getElementById("overlay-speed"),
  copyButton: document.getElementById("overlay-copy"),
  moveButton: document.getElementById("overlay-move"),
  back10Button: document.getElementById("overlay-back10"),
  playButton: document.getElementById("overlay-play"),
  forward10Button: document.getElementById("overlay-forward10"),
  back30Button: document.getElementById("overlay-back30"),
  volumeLabel: document.getElementById("overlay-volume"),
  forward30Button: document.getElementById("overlay-forward30"),
  pipButton: document.getElementById("overlay-pip"),
  seekTrack: document.getElementById("overlay-seek-track"),
  seekFill: document.getElementById("overlay-seek-fill"),
  seekKnob: document.getElementById("overlay-seek-knob"),
  seekCurrent: document.getElementById("overlay-seek-current"),
  seekRemaining: document.getElementById("overlay-seek-remaining"),
  muteButton: document.getElementById("overlay-mute"),
  volumeSlider: document.getElementById("overlay-volume-slider"),
  screenButton: document.getElementById("overlay-screen"),
};
// 定数: コミックビュワー（画像・書庫）の左上の連続再生ボタン（重ね表示と同じ働き）。
const comicAutoplay = {
  toggle: document.getElementById("comic-autoplay"),
  mode: document.getElementById("comic-autoplay-mode"),
};
// 定数: コミックビュワー（画像・書庫）の前・次のコンテンツのボタン（動画プレビューの⏮⏭と同じ位置）。
const comicNav = {
  prev: document.getElementById("comic-prev"),
  next: document.getElementById("comic-next"),
};

// 定数: 再生操作で戻す・進める秒数（短い・長い）と、再生／一時停止アイコンの形。
const OVERLAY_SKIP_SECONDS = 10;
const OVERLAY_LONG_SKIP_SECONDS = 30;
const PLAY_ICON = "play_arrow_fill";
const PAUSE_ICON = "pause_fill";

// 関数: 再生／一時停止ボタンのアイコンと名前を動画の状態に合わせる。
function updatePlayButton() {
  const video = overlay.media.querySelector("video");
  const paused = !video || video.paused;
  setIcon(overlay.playButton.querySelector("svg"), paused ? PLAY_ICON : PAUSE_ICON);
  overlay.playButton.title = paused ? "再生" : "一時停止";
  overlay.playButton.setAttribute("aria-label", overlay.playButton.title);
}

// 関数: 重ね表示の★を表示中の項目に合わせる。
function updateOverlayStar() {
  const level = starLevelOf(overlayEntry);
  overlay.starButton.setAttribute("aria-pressed", String(level !== null));
  overlay.starButton.title = `★（${starLevelText(level)}）`;
  overlay.starButton.setAttribute("aria-label", overlay.starButton.title);
  updateStarLevelBadge(overlay.starButton, overlay.starBadge, level);
}
// 状態: 重ね表示中の項目。
let overlayEntry = null;
// 定数: 再生中・画像表示中にボタンを自動で消すまでの時間（ミリ秒）。
const CONTROLS_HIDE_DELAY = 3000;
// 定数: タップとみなす指の移動量の上限（px）。
const TAP_MOVE_LIMIT = 10;
// 状態: ボタンを自動で消すタイマー・ダイアログ表示中か・タッチ開始位置。
let controlsTimer = null;
let controlsPaused = false;
let touchStart = null;
// 状態: 自前のシークバーをドラッグ中か（ドラッグ中の位置の割合）。
let seekDragging = false;
let seekDragRatio = 0;

// 関数: 動画かどうかを拡張子で判定する。
function isVideoEntry(entry) {
  return VIDEO_EXTENSIONS.includes(entry.name.split(".").pop().toLowerCase());
}

// 関数: 前後に移る対象の並び（一覧の描画済みの並び。フォルダー・種類を問わず全項目）を返す。
function contentList() {
  return state.similarGroups?.processed.size ? state.sorted.filter((entry) => !entry.operationStatus) : state.sorted;
}

// 関数: 一覧の並び順で、種類を問わず前後の項目を返す（端はnull）。
function siblingMedia(entry) {
  const list = contentList();
  const index = entry ? list.findIndex((item) => item.path === entry.path) : -1;
  if (index < 0) return { prev: null, next: null };
  return { prev: list[index - 1] || null, next: list[index + 1] || null };
}

// 関数: 項目を表示するビュワーの種類（video・image・comic・generic）を返す。フォルダーと未対応の種類は汎用。
function viewerKind(entry) {
  if (entry.is_dir) return "generic";
  const extension = entry.name.includes(".") ? entry.name.split(".").pop().toLowerCase() : "";
  if (VIDEO_EXTENSIONS.includes(extension)) return "video";
  if (IMAGE_COMIC_EXTENSIONS.includes(extension)) return "image";
  if (COMIC_EXTENSIONS.includes(extension)) return "comic";
  return "generic";
}

// 関数: 項目を種類に合ったビュワーで表示する。同じ入れ物（動画・汎用／画像・書庫）なら差し替え、
// 違えば今のビュワーを閉じて開き直す（フルスクリーン・一覧の強調はそのまま）。
function showContent(entry) {
  const kind = viewerKind(entry);
  const inOverlay = kind === "video" || kind === "generic";
  if (inOverlay) {
    if (comicState.entry) closeComic({ switching: true });
    if (overlayEntry) {
      overlayEntry = entry;
      showOverlayMedia(entry);
    } else {
      openOverlay(entry, 0, { switching: true });
    }
    return;
  }
  if (overlayEntry) closeOverlay({ switching: true });
  if (!comicState.entry) startComic(entry, { switching: true });
  if (kind === "image") loadImageComic(entry);
  else loadComic(entry);
}

// 関数: 表示中の項目から前（-1）・次（1）の項目へ移る。端では知らせる。
function moveContent(step) {
  const current = overlayEntry || comicState.entry;
  if (!current) return;
  const { prev, next } = siblingMedia(current);
  const target = step < 0 ? prev : next;
  if (!target) {
    showStatus(step > 0 ? "最後の項目です" : "最初の項目です");
    return;
  }
  showContent(target);
}

// 関数: ⏮⏭の押せる・押せないを今の項目に合わせる。
function updateNavButtons() {
  const { prev, next } = overlayEntry ? siblingMedia(overlayEntry) : { prev: null, next: null };
  overlay.prevButton.disabled = !prev;
  overlay.nextButton.disabled = !next;
  updateOverlayStar();
  updateAutoplayButtons();
  // 宛先が未指定ならコピー・移動できない。
  // 共有フォルダー（ルート）は削除・リネーム・コピー・移動できず、フォルダーは詳細を出せない。
  const root = Boolean(overlayEntry?.is_root);
  setSoftDisabled(overlay.copyButton, !state.destination || root);
  setSoftDisabled(overlay.moveButton, !state.destination || root);
  overlay.deleteButton.disabled = root;
  overlay.renameButton.disabled = root;
  overlay.infoButton.disabled = Boolean(overlayEntry?.is_dir);
}

// 関数: 表示中の動画要素（なければnull）を返す。汎用ビュワーなどで隠して残している動画要素は含めない。
function overlayVideo() {
  return overlay.media.querySelector("video:not([hidden])");
}

// 関数: 隠しているものも含めた動画要素（使い回す用、なければnull）を返す。
function overlayVideoElement() {
  return overlay.media.querySelector("video");
}

// 関数: ボタンを表示する。autoHideなら3秒後に消すタイマーを数え直す。
function showControls(autoHide = true) {
  overlay.root.classList.remove("controls-hidden");
  clearTimeout(controlsTimer);
  controlsTimer = null;
  // シークバーをドラッグしている間は消さない（離したときに数え直す）。
  if (!autoHide || controlsPaused || seekDragging) return;
  const video = overlayVideo();
  // タッチ端末では一時停止中の動画は表示したままにする（PCはマウス停止から3秒で消す）。
  if (IS_TOUCH && video && video.paused) return;
  controlsTimer = setTimeout(hideControls, CONTROLS_HIDE_DELAY);
}

// 関数: ボタンを消す。
function hideControls() {
  clearTimeout(controlsTimer);
  controlsTimer = null;
  overlay.root.classList.add("controls-hidden");
}

// 定数: 動画の音量・ミュートの状態を残す場所（ブラウザごと）。
const VIDEO_VOLUME_KEY = "explorer-video-volume";
// 状態: 自動再生のために自動でミュートした動画（このときの変化は音量の設定として残さない）。
const autoMutedVideos = new WeakSet();

// 関数: 残した音量・ミュートの状態を動画に当てる（読めない環境では既定のまま）。
function applySavedVolume(video) {
  try {
    const saved = JSON.parse(localStorage.getItem(VIDEO_VOLUME_KEY) || "null");
    if (saved && Number.isFinite(saved.volume) && saved.volume >= 0 && saved.volume <= 1) video.volume = saved.volume;
    if (saved && typeof saved.muted === "boolean") video.muted = saved.muted;
  } catch {
    // 保存できない環境では既定の音量のまま
  }
}

// 関数: 音量・ミュートの状態を残す（自動再生のための自動ミュートは残さない）。
function saveVolume(video) {
  if (autoMutedVideos.has(video)) {
    autoMutedVideos.delete(video);
    return;
  }
  try {
    localStorage.setItem(VIDEO_VOLUME_KEY, JSON.stringify({ volume: video.volume, muted: video.muted }));
  } catch {
    // 保存できない環境では今回だけ有効
  }
}

// 関数: 動画を再生する。音ありを拒否されたらミュートで再生し直す。
function playVideo(video) {
  // どの動画か分かるよう、エラーには再生しようとした動画のパスを付ける。
  const entry = overlayEntry;
  const path = entry ? displayPath(entry.path) : "";
  // 修復の確認はプレビューでは出さない（一覧から開くときに調べる）。
  const fail = (error) => showStatus(`再生できません: ${path} ${error.message}`, true);
  video.play().catch((error) => {
    if (error.name !== "NotAllowedError" || video.muted) {
      fail(error);
      return;
    }
    // この直後の音量変化の通知は、音量の設定として残さない。
    autoMutedVideos.add(video);
    video.muted = true;
    video.play().catch(fail);
  });
}

// 定数: ︙メニューの「修復」を出す動画の拡張子（サーバーのREPAIR_VIDEO_SUFFIXESと同じ）。
const REPAIR_CHECK_EXTENSIONS = ["mp4", "m4v", "mov"];

// 関数: 修復できる動画を、確認してから直して一覧を読み直す。修復できたらtrue。
// infoはサーバーの判定（kind: remux＝MPEG-TSの詰め替え、transcode＝H.264への変換、video_codec: 映像の形式）。
async function confirmRepairVideo(entry, info) {
  const path = displayPath(entry.path);
  elements.repairMessage.textContent =
    info.kind === "transcode"
      ? `「${path}」は映像の形式（${info.video_codec}）がブラウザで再生できません。H.264へ変換して修復しますか？` +
        "画質が少し変わり、元のファイルは変換したものに置き換わります。長い動画は時間がかかります。"
      : `「${path}」は中身の形式（MPEG-TS）が合わず再生できません。画質を変えずにmp4へ詰め替えて修復しますか？元のファイルは修復したものに置き換わります。`;
  if ((await showDialog(elements.repairDialog)) !== "ok") return false;
  showStatus(info.kind === "transcode" ? "変換して修復中…（長い動画は時間がかかります）" : "修復中…");
  try {
    await callApi("/api/video/repair", { path: entry.path });
  } catch (error) {
    showStatus(`修復できません: ${path} ${error.message}`, true);
    return false;
  }
  showStatus(`「${entry.name}」を修復しました`);
  await loadView();
  return true;
}

// 関数: ︙メニューの「修復」。中身を調べ、直せる動画なら確認して修復し、対象外ならその旨を知らせる。
async function repairEntry(entry) {
  // 一括修復・一括分割の最中は二重に処理しないよう断る。
  if (repairRunning || splitRunning) {
    showStatus(BUSY_MESSAGE, true);
    return;
  }
  let info;
  try {
    info = await callApi(`/api/video/repairable?path=${encodeURIComponent(entry.path)}`);
  } catch (error) {
    showStatus(`修復できるか調べられません: ${displayPath(entry.path)} ${error.message}`, true);
    return;
  }
  if (!info.repairable) {
    showStatus(`「${entry.name}」は修復の対象ではありません`, true);
    return;
  }
  await confirmRepairVideo(entry, info);
}

// 関数: 仮想パス（先頭はルート番号）を、パンくずと同じ表記（先頭はルート名）にする。
function displayPath(virtualPath) {
  const parts = virtualPath.split("/");
  parts[0] = state.rootNames[Number(parts[0])] || parts[0];
  return parts.join("/");
}

// 定数: 再生速度を残す場所（ブラウザごと）と、メニューで選べる速度。
const VIDEO_SPEED_KEY = "explorer-video-speed";
const VIDEO_SPEED_CHOICES = [0.5, 1, 1.5, 2];

// 関数: 残した再生速度を返す（無い・読めない・範囲外なら1）。
function loadVideoSpeed() {
  try {
    const speed = Number(localStorage.getItem(VIDEO_SPEED_KEY));
    if (Number.isFinite(speed) && speed >= 0.0625 && speed <= 16) return speed;
  } catch {
    // 保存できない環境では等速
  }
  return 1;
}

// 関数: 再生速度を残す。
function saveVideoSpeed(speed) {
  try {
    localStorage.setItem(VIDEO_SPEED_KEY, String(speed));
  } catch {
    // 保存できない環境では今回だけ有効
  }
}

// 関数: 再生速度ボタンの文字を今の速度に合わせる。
function updateSpeedButton() {
  const speed = overlayVideo()?.playbackRate ?? loadVideoSpeed();
  overlay.speedButton.textContent = `${speed}x`;
  overlay.speedButton.title = `再生速度（${speed}x）`;
  overlay.speedButton.setAttribute("aria-label", overlay.speedButton.title);
}

// 関数: 動画に再生速度を当てる（別の動画に切り替えても続くよう、既定の速度にも入れる）。
function applyVideoSpeed(video, speed) {
  video.defaultPlaybackRate = speed;
  video.playbackRate = speed;
}

// 関数: 再生速度のメニューを速度ボタンの下に出す。選んだら当てて残す。
function openSpeedMenu() {
  const video = overlayVideo();
  if (!video) return;
  const current = video.playbackRate;
  const items = VIDEO_SPEED_CHOICES.map((speed) => ({
    label: `${speed}x`,
    content: checkedLabel(speed === current, `${speed}x`),
    pressed: speed === current,
    run: () => {
      const target = overlayVideo();
      if (!target) return;
      applyVideoSpeed(target, speed);
      saveVideoSpeed(speed);
      updateSpeedButton();
    },
  }));
  // 開いたクリックが外側のクリックとして閉じないよう、そのクリックの処理が済んでから開く。
  setTimeout(() => {
    const rect = overlay.speedButton.getBoundingClientRect();
    openDestMenu(items, rect.left, rect.bottom + 6);
  });
}

// イベント: 再生速度ボタンでメニューを出す。
overlay.speedButton.addEventListener("click", () => {
  showControls();
  openSpeedMenu();
});

// 関数: 動画要素を作り、再生・一時停止に合わせてボタンを出し入れする。
// 標準の操作バーは消し、自前のシークバー・PiPボタン（PCはミュート・音量・ウィンドウ表示⇔フルスクリーンも）を使う。
function createOverlayVideo() {
  const video = document.createElement("video");
  // PC・タッチ端末とも標準の操作バーは使わず、自前のシークバー・ボタンで操作する。
  // （標準のフルスクリーンボタンは動画単独のフルスクリーンにしか反応せず、ページ全体のフルスクリーンと噛み合わないため）
  video.controls = false;
  video.playsInline = true;
  for (const type of ["timeupdate", "durationchange", "loadedmetadata", "seeked", "emptied"]) {
    video.addEventListener(type, updateSeekBar);
  }
  // 前回の再生速度で始め、標準の操作で変えたときも残す。
  applyVideoSpeed(video, loadVideoSpeed());
  video.addEventListener("ratechange", () => {
    if (video.playbackRate > 0 && video.playbackRate !== video.defaultPlaybackRate) {
      video.defaultPlaybackRate = video.playbackRate;
      saveVideoSpeed(video.playbackRate);
    }
    updateSpeedButton();
  });
  // 前回の音量・ミュートで始め、変えたら残す。
  applySavedVolume(video);
  // PiPにする前がフルスクリーンだったかを覚え、PiPから戻したらその表示（フルスクリーン／ウィンドウ表示）へ戻す。
  // ブラウザーがフルスクリーンにさせないとき（操作の直後でないなど）はウィンドウ表示のまま。
  video.addEventListener("enterpictureinpicture", () => {
    // PiPボタン以外（ブラウザー側の操作）で入ったときだけ、ここで今の表示を覚える。
    if (video === overlayVideo() && pipWasFullscreen === null) pipWasFullscreen = Boolean(document.fullscreenElement);
  });
  video.addEventListener("leavepictureinpicture", () => {
    const wantFullscreen = pipWasFullscreen;
    pipWasFullscreen = null;
    if (!overlayEntry || video !== overlayVideo()) return;
    if (wantFullscreen && !document.fullscreenElement) requestViewerFullscreen().catch(() => {});
    updateScreenButton();
  });
  video.addEventListener("volumechange", () => {
    saveVolume(video);
    if (video === overlayVideo()) updateVolumeControls(video);
  });
  video.addEventListener("play", () => {
    updatePlayButton();
    showControls();
  });
  video.addEventListener("pause", () => {
    // 汎用・ほかのビュワーへ替えるために止めて隠したときは、ボタンの表示を変えない。
    if (video.hidden) return;
    updatePlayButton();
    // PCは一時停止中も3秒で消す。タッチ端末は出したまま。
    showControls(!IS_TOUCH);
  });
  video.addEventListener("seeking", () => showControls());
  // 連続再生がONなら、終わったら次の動画へ進む（この動画の連続再生はloopで繰り返す）。
  video.addEventListener("ended", playNextAutomatically);
  return video;
}

// 定数: 連続再生の設定の保存キーと、切り替えの順（この動画→全体→ランダム）。
const AUTOPLAY_KEY = "explorer-autoplay";
const AUTOPLAY_MODES = ["one", "list", "shuffle"];
const AUTOPLAY_LABELS = { one: "このコンテンツを連続再生", list: "全体を連続再生", shuffle: "全体をランダム再生" };
// 定数: 連続再生の切り替えボタンの絵（この動画は1回繰り返し、全体は再生リスト、ランダムはシャッフル）。
const AUTOPLAY_ICONS = {
  one: "repeat_one",
  list: "playlist_play",
  shuffle: "shuffle",
};
// 状態: 連続再生の設定（ON/OFF・切り替え）と、ランダム再生の残りの順番（一巡ごとに混ぜ直す）。
const autoplay = loadAutoplay();
let shuffleQueue = [];
let shuffleKey = "";

// 関数: 端末に保存した連続再生の設定を読む（なければOFF・この動画）。
function loadAutoplay() {
  try {
    const saved = JSON.parse(localStorage.getItem(AUTOPLAY_KEY) || "{}");
    return { on: saved.on === true, mode: AUTOPLAY_MODES.includes(saved.mode) ? saved.mode : "one" };
  } catch {
    return { on: false, mode: "one" };
  }
}

// 関数: 連続再生の設定を端末に保存する。
function saveAutoplay() {
  try {
    localStorage.setItem(AUTOPLAY_KEY, JSON.stringify(autoplay));
  } catch {
    // 保存できなくても今の表示では使える。
  }
}

// 関数: 連続再生のボタンの表示と、動画の繰り返し（この動画の連続再生）を設定に合わせる。
function updateAutoplayButtons() {
  // 動画・汎用の重ね表示と、コミックビュワー（画像・書庫）の左上の両方を合わせる。
  for (const [toggle, mode] of [
    [overlay.autoplayButton, overlay.autoplayModeButton],
    [comicAutoplay.toggle, comicAutoplay.mode],
  ]) {
    toggle.setAttribute("aria-pressed", String(autoplay.on));
    toggle.title = autoplay.on ? "連続再生をOFFにする" : "連続再生をONにする";
    toggle.setAttribute("aria-label", toggle.title);
    mode.disabled = !autoplay.on;
    mode.title = `${AUTOPLAY_LABELS[autoplay.mode]}（タップで切り替え）`;
    mode.setAttribute("aria-label", mode.title);
    setIcon(mode.querySelector("svg"), AUTOPLAY_ICONS[autoplay.mode]);
  }
  const video = overlayVideo();
  if (video) video.loop = autoplay.on && autoplay.mode === "one";
}

// 関数: 配列を混ぜた新しい配列を返す。
function shuffled(items) {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [result[index], result[other]] = [result[other], result[index]];
  }
  return result;
}

// 関数: ランダム再生の次の動画。一巡するまで同じ動画を出さず、一巡したら混ぜ直す。
function nextShuffled(list, current) {
  const key = `${state.mode}\n${state.path}`;
  if (key !== shuffleKey) {
    shuffleKey = key;
    shuffleQueue = [];
  }
  const paths = new Set(list.map((item) => item.path));
  shuffleQueue = shuffleQueue.filter((path) => paths.has(path) && path !== current.path);
  if (!shuffleQueue.length) shuffleQueue = shuffled([...paths].filter((path) => path !== current.path));
  if (!shuffleQueue.length) return current;
  const path = shuffleQueue.shift();
  return list.find((item) => item.path === path) || current;
}

// 関数: 連続再生（全体・ランダム）で次に表示する項目を返す。種類は問わず、最後の次は最初へ戻ってループ。
function nextAutoplayTarget(current) {
  const list = contentList();
  if (!list.length) return current;
  if (autoplay.mode === "shuffle") return nextShuffled(list, current);
  const index = list.findIndex((item) => item.path === current.path);
  return list[(index + 1) % list.length];
}

// 関数: 動画が終わったら、連続再生の設定に合わせて次の項目を表示する（種類に合ったビュワーで開く）。
function playNextAutomatically() {
  if (!autoplay.on || autoplay.mode === "one" || !overlayEntry) return;
  const next = nextAutoplayTarget(overlayEntry);
  if (next.path === overlayEntry.path) {
    const video = overlayVideo();
    video.currentTime = 0;
    playVideo(video);
    return;
  }
  showContent(next);
}

// 定数: 画像・汎用・書庫の1枚（1ページ群）を連続再生で表示しておく時間と、経過を数える間隔（ミリ秒）。
const SLIDE_DURATION = 5000;
const SLIDE_TICK = 250;
// 状態: 今の表示からの経過（ダイアログ表示中などは数えない）と、数えるタイマー。
let slideElapsed = 0;
let slideTimer = null;

// 関数: 連続再生の経過を0から数え直す（表示が変わったとき・手動で移ったとき・設定を変えたとき）。
function resetSlideTimer() {
  slideElapsed = 0;
  if (!slideTimer) slideTimer = setInterval(tickSlide, SLIDE_TICK);
}

// 関数: 連続再生の経過を数えてよい状態か（ONで、画像・汎用・展開済みの書庫を表示中、ダイアログ類が開いていない）。
function slideCounting() {
  if (!autoplay.on) return false;
  if (document.querySelector("dialog[open]") || !elements.destMenu.hidden) return false;
  if (overlayEntry) return !overlayVideo();
  if (comicState.entry) return comicState.count > 0 && !comicRendering && !comicState.editing && !comicState.picking;
  return false;
}

// 関数: 経過を数え、5秒たったら次の表示へ進める。ビュワーが閉じていればタイマーを止める。
function tickSlide() {
  if (!overlayEntry && !comicState.entry) {
    clearInterval(slideTimer);
    slideTimer = null;
    return;
  }
  if (!slideCounting()) return;
  slideElapsed += SLIDE_TICK;
  if (slideElapsed < SLIDE_DURATION) return;
  slideElapsed = 0;
  advanceSlide();
}

// 関数: 連続再生で次へ進める。書庫は次のページ群、最後のページなら次の項目（この1件の連続再生なら1ページ目）へ。
// 画像・汎用は次の項目へ（この1件の連続再生なら表示したまま）。
function advanceSlide() {
  const current = overlayEntry || comicState.entry;
  if (!current) return;
  const archive = comicState.entry && !comicState.images;
  if (archive) {
    const nextIndex = comicState.index + comicGroup(comicState.index).length;
    if (nextIndex < comicState.count) {
      comicState.index = nextIndex;
      renderComic();
      return;
    }
  }
  const next = autoplay.mode === "one" ? current : nextAutoplayTarget(current);
  if (next.path !== current.path) {
    showContent(next);
    return;
  }
  if (archive) {
    comicState.index = 0;
    renderComic();
  }
}

// 関数: 連続再生のON/OFFを切り替える（全ビュワー共通の設定）。
function toggleAutoplay() {
  autoplay.on = !autoplay.on;
  saveAutoplay();
  updateAutoplayButtons();
  resetSlideTimer();
  showStatus(autoplay.on ? `連続再生ON（${AUTOPLAY_LABELS[autoplay.mode]}）` : "連続再生OFF");
}

// 関数: 連続再生の切り替え（このコンテンツ→全体→ランダム）を進める。
function cycleAutoplayMode() {
  autoplay.mode = AUTOPLAY_MODES[(AUTOPLAY_MODES.indexOf(autoplay.mode) + 1) % AUTOPLAY_MODES.length];
  saveAutoplay();
  updateAutoplayButtons();
  resetSlideTimer();
  showStatus(AUTOPLAY_LABELS[autoplay.mode]);
}

// イベント: 連続再生のON/OFFと、切り替え（重ね表示・コミックビュワー共通）。
overlay.autoplayButton.addEventListener("click", toggleAutoplay);
overlay.autoplayModeButton.addEventListener("click", cycleAutoplayMode);
comicAutoplay.toggle.addEventListener("click", toggleAutoplay);
comicAutoplay.mode.addEventListener("click", cycleAutoplayMode);
// イベント: コミックビュワーの連続再生ボタンを押したら、ボタンの表示を3秒数え直す。
for (const button of [comicAutoplay.toggle, comicAutoplay.mode, comicNav.prev, comicNav.next]) {
  button.addEventListener("click", () => showComicControls(comicCardOpen()));
}
// イベント: コミックビュワーの⏮⏭で前・次のコンテンツへ移る。
comicNav.prev.addEventListener("click", () => moveContent(-1));
comicNav.next.addEventListener("click", () => moveContent(1));
// 起動時に、保存済みの連続再生の設定をボタンへ反映する。
updateAutoplayButtons();

// 関数: 重ね表示へ動画・画像を表示する。keepTimeは再生位置を引き継ぐ秒数。
function showOverlayMedia(entry, keepTime = 0) {
  overlay.root.classList.remove("has-generic");
  if (viewerKind(entry) === "generic") {
    showGenericMedia(entry);
    return;
  }
  // ブラウザは同じURLの動画を読んだ中身ごと覚えるので、修復などで中身が変わったら別URLにする（大きさ・日時を付ける）。
  const source = `/api/file?path=${encodeURIComponent(entry.path)}&v=${entry.size}-${entry.mtime}`;
  overlay.media.querySelector(".generic-view")?.remove();
  if (!isVideoEntry(entry)) {
    const image = document.createElement("img");
    image.src = source;
    image.alt = entry.name;
    overlay.media.replaceChildren(image);
    resetImageZoom();
    overlay.root.classList.remove("has-video");
    updateNavButtons();
    showControls();
    resetSlideTimer();
    return;
  }
  // iOSは時間が空くと音ありの自動再生を拒むため、再生済みの動画要素を使い回して許可を引き継ぐ。
  let video = overlayVideoElement();
  if (!video) {
    video = createOverlayVideo();
    overlay.media.replaceChildren(video);
  }
  video.hidden = false;
  video.src = source;
  overlay.root.classList.add("has-video");
  updatePlayButton();
  updateSpeedButton();
  if (keepTime) video.addEventListener("loadedmetadata", () => (video.currentTime = keepTime), { once: true });
  updateSeekBar();
  updateNavButtons();
  showControls();
  playVideo(video);
}

// 関数: 汎用ビュワーとして、種類アイコン（フォルダーはフォルダーの絵）とファイル名を画面中央に大きく出す。
// iOSの音ありの自動再生の許可を引き継ぐため、動画要素は止めて隠したまま残す。
function showGenericMedia(entry) {
  const video = overlayVideo();
  if (video) stashOverlayVideo(video);
  overlay.media.querySelector(":scope > img")?.remove();
  overlay.media.querySelector(".generic-view")?.remove();
  const view = document.createElement("div");
  view.className = "generic-view";
  const icon = fileTypeIcon(entry, "generic-icon");
  if (entry.is_dir) icon.src = "/vendor/file-icons/folder.svg";
  const name = document.createElement("div");
  name.className = "generic-name";
  name.textContent = entry.name;
  view.append(icon, name);
  overlay.media.append(view);
  resetImageZoom();
  overlay.root.classList.remove("has-video");
  overlay.root.classList.add("has-generic");
  overlay.volumeLabel.hidden = true;
  updateNavButtons();
  showControls();
  resetSlideTimer();
}

// 関数: 動画要素を止めて読み込みを外し、隠して残す（次の動画で使い回す）。
function stashOverlayVideo(video) {
  video.pause();
  video.removeAttribute("src");
  video.load();
  video.hidden = true;
}

// 関数: 前後の項目（種類を問わない）へ切り替える。
function moveOverlay(step) {
  moveContent(step);
}

// 関数: ダイアログ表示中は自動で消さず、閉じたら表示して数え直す。
async function withControlsPaused(task) {
  controlsPaused = true;
  showControls(false);
  try {
    return await task();
  } finally {
    controlsPaused = false;
    if (overlayEntry) showControls();
  }
}

// 定数: ピンチで拡大しているとみなす表示倍率。
const OVERLAY_ZOOM_THRESHOLD = 1.01;

// 関数: 重ね表示を実際の表示領域に合わせる。iPhoneのズーム・回転で下に余白や✖の見切れが出るのを防ぐ。
function fitOverlay() {
  const viewport = window.visualViewport;
  if (!viewport) return;
  // ピンチで拡大している間だけ、1本指で拡大範囲を動かせるようにする（拡大していないときはスワイプで動かさない）。
  overlay.root.classList.toggle("zoomed", viewport.scale > OVERLAY_ZOOM_THRESHOLD);
  const style = overlay.root.style;
  style.left = `${viewport.offsetLeft}px`;
  style.top = `${viewport.offsetTop}px`;
  style.width = `${viewport.width}px`;
  style.height = `${viewport.height}px`;
}

// 関数: 表示領域の変化への追従を開始・停止する。
function watchOverlayViewport(enabled) {
  const method = enabled ? "addEventListener" : "removeEventListener";
  window.visualViewport?.[method]("resize", fitOverlay);
  window.visualViewport?.[method]("scroll", fitOverlay);
  window[method]("resize", fitOverlay);
}

// 関数: 一覧の上に重ねて開き、可能ならフルスクリーンにする。startTimeは動画の再生を始める秒数。
// switchingはビュワーを替えて開くとき（フルスクリーンは今の状態のまま変えない）。
function openOverlay(entry, startTime = 0, { switching = false } = {}) {
  overlayEntry = entry;
  overlay.root.hidden = false;
  document.body.style.overflow = "hidden";
  fitOverlay();
  watchOverlayViewport(true);
  showOverlayMedia(entry, startTime);
  // Android・iPadは本物のフルスクリーン。iPhoneは非対応のため画面いっぱいの表示のまま。
  updateScreenButton();
  if (!switching) requestViewerFullscreen().catch(() => {});
}

// 関数: ビュワー用にページ全体をフルスクリーンにする（動画・汎用とコミックビュワーを行き来しても解除されない）。
function requestViewerFullscreen() {
  const root = document.documentElement;
  return root.requestFullscreen ? root.requestFullscreen() : Promise.reject(new Error("非対応のブラウザです"));
}

// 関数: フルスクリーン中にトースト・メニューを置く場所（ページ全体のフルスクリーンならbody）。
function fullscreenHost() {
  const element = document.fullscreenElement;
  return element && element !== document.documentElement ? element : document.body;
}

// 関数: 重ね表示・ビュワーを閉じた後、ページを1pxだけ動かして戻す。
// iPhoneのSafariは閉じた直後に上部メニュー（固定表示）のタップ判定がずれたまま残り、ボタンが反応しないことがあるため。
// 行へのスクロール（フルスクリーン解除後の次の描画）より後に行う。
function refreshTopBarHitTest() {
  const run = () =>
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        const y = window.scrollY;
        window.scrollTo(0, y > 0 ? y - 1 : y + 1);
        requestAnimationFrame(() => window.scrollTo(0, y));
      }),
    );
  if (document.fullscreenElement) document.addEventListener("fullscreenchange", run, { once: true });
  else run();
}

// 定数: スクロールが止まってからバウンス終了とみなすまでの時間（ミリ秒）。
const BOUNCE_SETTLE_DELAY = 200;
// 状態: スマホでページの端を越えたスクロール（バウンス）があったか、終了待ちのタイマー、指が触れているか。
let pageBounced = false;
let pageSettleTimer = null;
let pageTouching = false;

// 関数: ページの縦スクロールの最大値。
function pageScrollMax() {
  return Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
}

// 関数: バウンスが終わったら、ページの位置を正規の範囲（上端は0）へ戻し、上部メニューのタップ判定を更新する。
// 下端はブラウザが戻した位置を最下端とみなす（ツールバーの出入りで最大値が揺れるため、こちらでは動かさない）。
function settlePageBounce() {
  pageSettleTimer = null;
  if (!pageBounced || pageTouching) return;
  pageBounced = false;
  if (overlayEntry || comicState.entry) return;
  if (window.scrollY < 0) window.scrollTo(0, 0);
  refreshTopBarHitTest();
}

// 関数: スクロールが止まるのを待ってからバウンス終了の処理をする。
function schedulePageSettle() {
  clearTimeout(pageSettleTimer);
  pageSettleTimer = setTimeout(settlePageBounce, BOUNCE_SETTLE_DELAY);
}

// イベント: スマホでページの端のバウンスを見つけ、終わったら位置とタップ判定を直す。
if (IS_TOUCH) {
  window.addEventListener(
    "scroll",
    () => {
      const y = window.scrollY;
      if (y < 0 || y > pageScrollMax() + 1) pageBounced = true;
      if (pageBounced) schedulePageSettle();
    },
    { passive: true },
  );
  // ★メニューの外側タップを捨てる処理に止められないよう、捕捉段階で受け取る。
  window.addEventListener("touchstart", () => (pageTouching = true), { passive: true, capture: true });
  for (const type of ["touchend", "touchcancel"]) {
    window.addEventListener(
      type,
      () => {
        pageTouching = false;
        if (pageBounced) schedulePageSettle();
      },
      { passive: true, capture: true },
    );
  }
}

// 関数: 重ね表示を閉じて一覧へ戻る。
// switchingはほかのビュワーへ替えるとき（動画要素は止めて残し、フルスクリーン・一覧の強調はそのまま）。
function closeOverlay({ switching = false } = {}) {
  const shownPath = overlayEntry?.path;
  clearTimeout(controlsTimer);
  controlsTimer = null;
  seekDragging = false;
  overlayWindowedByButton = false;
  overlay.root.classList.remove("controls-hidden");
  const video = overlayVideoElement();
  if (switching && video) {
    // iOSの音ありの自動再生の許可を引き継ぐため、再生済みの動画要素は残して次の動画で使い回す。
    stashOverlayVideo(video);
    overlay.media.replaceChildren(video);
  } else {
    overlay.media.replaceChildren();
  }
  overlay.root.classList.remove("has-video", "has-generic", "zoomed");
  overlay.volumeLabel.hidden = true;
  resetImageZoom();
  overlay.root.hidden = true;
  watchOverlayViewport(false);
  overlayEntry = null;
  if (switching) return;
  document.body.style.overflow = "";
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  // 最後に表示していたファイルの行を強調して、どこにいたか分かるようにする。
  if (shownPath) highlightEntry(shownPath);
  refreshTopBarHitTest();
}

// イベント: ✖で閉じる。
overlay.closeButton.addEventListener("click", closeOverlay);

// イベント: 重ね表示の★の段階をメニューから選ぶ（一覧・RAG検索の★と共有）。
overlay.starButton.addEventListener("click", () => {
  const entry = overlayEntry;
  if (!entry) return;
  showControls();
  openStarMenu(entry, overlay.starButton, () => {
    // 一覧側の同じ項目にも反映する。
    renderTable();
    if (overlayEntry === entry) updateOverlayStar();
  });
});

// 関数: 表示中の動画を指定秒数だけ戻す（負）・進める（正）。先頭・末尾で止める。
function seekOverlay(seconds) {
  const video = overlayVideo();
  if (!video) return;
  const end = Number.isFinite(video.duration) ? video.duration : video.currentTime + Math.max(0, seconds);
  video.currentTime = Math.min(end, Math.max(0, video.currentTime + seconds));
  showControls();
}

// 関数: 秒数を「mm:ss」（1時間以上は「h:mm:ss」）にする。
function formatVideoTime(seconds) {
  const total = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = String(total % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${String(minutes).padStart(2, "0")}:${rest}`;
}

// 関数: 自前のシークバー（位置・ノブ・経過／残り時間）を今の再生位置に合わせる（ドラッグ中はその位置）。
function updateSeekBar() {
  const video = overlayVideo();
  updateVolumeControls(video);
  const duration = video && Number.isFinite(video.duration) ? video.duration : 0;
  const current = seekDragging ? seekDragRatio * duration : video?.currentTime || 0;
  const ratio = duration ? Math.min(1, Math.max(0, current / duration)) : 0;
  const percent = `${ratio * 100}%`;
  overlay.seekFill.style.width = percent;
  overlay.seekKnob.style.left = percent;
  overlay.seekCurrent.textContent = formatVideoTime(current);
  overlay.seekRemaining.textContent = `-${formatVideoTime(duration - current)}`;
  overlay.seekTrack.setAttribute("aria-valuemax", String(Math.floor(duration)));
  overlay.seekTrack.setAttribute("aria-valuenow", String(Math.floor(current)));
}

// 関数: 指の位置をシークバー上の割合（0〜1）にする。
function seekRatioAt(clientX) {
  const rect = overlay.seekTrack.querySelector(".overlay-seek-rail").getBoundingClientRect();
  return rect.width ? Math.min(1, Math.max(0, (clientX - rect.left) / rect.width)) : 0;
}

// 関数: ドラッグ中の位置へ動画を動かす。動かしている間は速いfastSeek（キーフレーム単位）、離したときは正確な位置にする。
function seekToDragRatio(precise) {
  const video = overlayVideo();
  if (!video || !Number.isFinite(video.duration)) return;
  const time = seekDragRatio * video.duration;
  if (!precise && typeof video.fastSeek === "function") video.fastSeek(time);
  else video.currentTime = time;
}

// イベント: シークバーを押した位置へ動かし、ドラッグに追従する。ドラッグ中はボタンを消さない。
overlay.seekTrack.addEventListener("pointerdown", (event) => {
  if (!overlayVideo()) return;
  event.preventDefault();
  overlay.seekTrack.setPointerCapture?.(event.pointerId);
  seekDragging = true;
  seekDragRatio = seekRatioAt(event.clientX);
  showControls(false);
  updateSeekBar();
  seekToDragRatio(false);
});
overlay.seekTrack.addEventListener("pointermove", (event) => {
  if (!seekDragging) return;
  seekDragRatio = seekRatioAt(event.clientX);
  updateSeekBar();
  seekToDragRatio(false);
});
for (const type of ["pointerup", "pointercancel"]) {
  overlay.seekTrack.addEventListener(type, () => {
    if (!seekDragging) return;
    seekToDragRatio(true);
    seekDragging = false;
    updateSeekBar();
    if (overlayEntry) showControls();
  });
}

// 関数: ピクチャーインピクチャーを使える端末か（標準のAPI、またはiPhoneのSafari独自のAPI）。
function pictureInPictureSupported() {
  const video = document.createElement("video");
  return (
    Boolean(document.pictureInPictureEnabled && video.requestPictureInPicture) ||
    Boolean(video.webkitSupportsPresentationMode?.("picture-in-picture"))
  );
}

// 初期化: タッチ端末のiボタンは右の縦列から外し、右下（シークバーの上）に置く（⏭とぶつからないように）。
if (IS_TOUCH) {
  const corner = document.createElement("div");
  corner.className = "overlay-corner overlay-fade";
  corner.append(overlay.infoButton);
  overlay.root.append(corner);
}

// 初期化: PiPボタンはPiPを使えるときだけ出す（PC・タッチ端末とも。標準の操作バーは使わない）。
overlay.pipButton.hidden = !pictureInPictureSupported();

// 関数: PCの下端バーのミュートボタン・音量スライダーを動画の音量に合わせる（動画がなければ何もしない）。
function updateVolumeControls(video) {
  if (IS_TOUCH || !video) return;
  const silent = video.muted || video.volume === 0;
  overlay.muteButton.replaceChildren(createIcon(silent ? "volume_off" : "volume_up", "overlay-icon"));
  overlay.muteButton.title = video.muted ? "ミュート解除" : "ミュート";
  overlay.muteButton.setAttribute("aria-label", overlay.muteButton.title);
  overlay.volumeSlider.value = String(Math.round((video.muted ? 0 : video.volume) * 100));
}

// イベント: ミュートボタンでミュートを切り替える（音量0のまま解除したときは少し音を出す）。
overlay.muteButton.addEventListener("click", () => {
  const video = overlayVideo();
  if (!video) return;
  video.muted = !video.muted;
  if (!video.muted && video.volume === 0) video.volume = OVERLAY_VOLUME_STEP;
  showOverlayVolume(video);
  showControls();
});

// イベント: 音量スライダーで音量を変える（動かしたらミュートは解除する。保存はvolumechangeで行う）。
overlay.volumeSlider.addEventListener("input", () => {
  const video = overlayVideo();
  if (!video) return;
  video.volume = Number(overlay.volumeSlider.value) / 100;
  video.muted = video.volume === 0;
  showOverlayVolume(video);
  showControls();
});

// 状態: 下端バーのボタンでウィンドウ表示にしたか（このときのフルスクリーン解除ではプレビューを閉じない）。
let overlayWindowedByButton = false;
// 状態: PiPにする前がフルスクリーンだったか（PiP中でなければnull）。
let pipWasFullscreen = null;

// 関数: PCの下端バーのウィンドウ表示⇔フルスクリーンのボタンを今の表示に合わせる。
function updateScreenButton() {
  const full = Boolean(document.fullscreenElement);
  overlay.screenButton.replaceChildren(createIcon(full ? "fullscreen_exit" : "fullscreen", "overlay-icon"));
  overlay.screenButton.title = full ? "ウィンドウ表示" : "フルスクリーン";
  overlay.screenButton.setAttribute("aria-label", overlay.screenButton.title);
}

// イベント: フルスクリーン中はプレビューを閉じずにウィンドウ表示へ、ウィンドウ表示中はフルスクリーンへ切り替える。
overlay.screenButton.addEventListener("click", () => {
  showControls();
  if (document.fullscreenElement) {
    overlayWindowedByButton = true;
    document.exitFullscreen().catch(() => {
      overlayWindowedByButton = false;
    });
  } else {
    requestViewerFullscreen().catch((error) => showStatus(`フルスクリーンにできません: ${error.message}`, true));
  }
});

// イベント: PCは動画をクリックすると再生／一時停止を切り替える（標準の操作バーの代わり）。
overlay.media.addEventListener("click", (event) => {
  if (IS_TOUCH || !overlayEntry || event.button !== 0) return;
  const video = overlayVideo();
  if (!video || event.target !== video) return;
  toggleOverlayPlay();
  showControls();
});

// イベント: PiPボタンで、表示中の動画をピクチャーインピクチャーにする（PiP中なら戻す）。
overlay.pipButton.addEventListener("click", async () => {
  const video = overlayVideo();
  if (!video) return;
  showControls();
  try {
    if (video.requestPictureInPicture && document.pictureInPictureEnabled) {
      if (document.pictureInPictureElement === video) await document.exitPictureInPicture();
      else {
        // PiPに入るとブラウザーが先にフルスクリーンを解くため、押した時点でPiP中の扱いにする（解けても閉じない）。
        pipWasFullscreen = Boolean(document.fullscreenElement);
        try {
          await video.requestPictureInPicture();
        } catch (error) {
          pipWasFullscreen = null;
          throw error;
        }
      }
    } else {
      const inPip = video.webkitPresentationMode === "picture-in-picture";
      video.webkitSetPresentationMode(inPip ? "inline" : "picture-in-picture");
    }
  } catch (error) {
    showStatus(`ピクチャーインピクチャーにできません: ${error.message}`, true);
  }
});

// 定数: キー・ホイール1回で変える音量、ホイール1刻みとみなす量（px）、音量表示を出しておく時間（ミリ秒）。
const OVERLAY_VOLUME_STEP = 0.05;
const OVERLAY_WHEEL_STEP_PIXELS = 100;
const OVERLAY_VOLUME_LABEL_DELAY = 1000;
// 状態: 音量表示を消すタイマー、ためているホイールの量とそのリセット用タイマー。
let overlayVolumeTimer = null;
let overlayWheelDelta = 0;
let overlayWheelTimer = null;

// 関数: 今の音量（ミュート中はその旨）を画面上部に短く出す。
function showOverlayVolume(video) {
  const percent = Math.round(video.volume * 100);
  overlay.volumeLabel.textContent = video.muted ? `ミュート（音量 ${percent}%）` : `音量 ${percent}%`;
  overlay.volumeLabel.hidden = false;
  clearTimeout(overlayVolumeTimer);
  overlayVolumeTimer = setTimeout(() => (overlay.volumeLabel.hidden = true), OVERLAY_VOLUME_LABEL_DELAY);
}

// 関数: 表示中の動画の音量を5%ずつ上げる（正）・下げる（負）。上げたときはミュートを解除する（保存はvolumechangeで行う）。
function changeOverlayVolume(step) {
  const video = overlayVideo();
  if (!video) return;
  video.volume = Math.round(Math.min(1, Math.max(0, video.volume + step * OVERLAY_VOLUME_STEP)) * 100) / 100;
  if (step > 0 && video.muted) video.muted = false;
  showOverlayVolume(video);
  showControls();
}

// 関数: 再生／一時停止を切り替える。
function toggleOverlayPlay() {
  const video = overlayVideo();
  if (!video) return;
  if (video.paused) playVideo(video);
  else video.pause();
}

// 定数: PCの画像プレビューの最大倍率（コミックビュワーと同じ）。
const IMAGE_MAX_SCALE = 4;
// 状態: PCの画像プレビューの拡大（倍率と、画像の左上を原点にした位置）と、左ドラッグで動かしている途中の情報。
const imageZoom = { scale: 1, x: 0, y: 0 };
let imageDrag = null;

// 関数: 表示中の画像要素（動画なら無し）。
function overlayImage() {
  return overlay.media.querySelector(":scope > img");
}

// 関数: 画像の拡大を当てる。画像の枠の外へ動き過ぎないよう位置を補正する。
function applyImageZoom() {
  const image = overlayImage();
  if (!image) return;
  const width = image.clientWidth;
  const height = image.clientHeight;
  imageZoom.x = Math.min(0, Math.max(width - width * imageZoom.scale, imageZoom.x));
  imageZoom.y = Math.min(0, Math.max(height - height * imageZoom.scale, imageZoom.y));
  const zoomed = imageZoom.scale > 1;
  image.style.transformOrigin = "0 0";
  image.style.transform = zoomed ? `translate(${imageZoom.x}px, ${imageZoom.y}px) scale(${imageZoom.scale})` : "";
  image.style.cursor = zoomed ? (imageDrag ? "grabbing" : "grab") : "";
}

// 関数: 画像の拡大を等倍に戻す。
function resetImageZoom() {
  imageZoom.scale = 1;
  imageZoom.x = 0;
  imageZoom.y = 0;
  imageDrag = null;
  applyImageZoom();
}

// イベント: PCの画像プレビューはCtrl＋ホイールでマウス位置を中心に等倍〜4倍で拡大縮小する（ブラウザのページ拡大は止める）。
overlay.root.addEventListener(
  "wheel",
  (event) => {
    if (IS_TOUCH || !event.ctrlKey || !overlayEntry) return;
    const image = overlayImage();
    if (!image || document.querySelector("dialog[open]")) return;
    event.preventDefault();
    const delta = wheelPixels(event);
    if (!delta) return;
    const scale = Math.min(IMAGE_MAX_SCALE, Math.max(1, imageZoom.scale * Math.exp(-delta * 0.0015)));
    const rect = overlay.media.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    // マウスの下の点が動かないように位置を合わせる。
    imageZoom.x = px - (px - imageZoom.x) * (scale / imageZoom.scale);
    imageZoom.y = py - (py - imageZoom.y) * (scale / imageZoom.scale);
    imageZoom.scale = scale;
    applyImageZoom();
  },
  { passive: false },
);

// イベント: 拡大中の画像は左ドラッグで動かす。
overlay.media.addEventListener("mousedown", (event) => {
  if (event.button !== 0 || imageZoom.scale <= 1 || !event.target.closest("img")) return;
  event.preventDefault();
  imageDrag = { x: event.clientX - imageZoom.x, y: event.clientY - imageZoom.y };
  applyImageZoom();
});
window.addEventListener("mousemove", (event) => {
  if (!imageDrag) return;
  imageZoom.x = event.clientX - imageDrag.x;
  imageZoom.y = event.clientY - imageDrag.y;
  applyImageZoom();
});
window.addEventListener("mouseup", () => {
  if (!imageDrag) return;
  imageDrag = null;
  applyImageZoom();
});

// イベント: 画面の大きさが変わったら拡大中の位置を補正し直す。
window.addEventListener("resize", () => {
  if (imageZoom.scale > 1) applyImageZoom();
});

// イベント: 動画プレビュー中のホイールで音量を上げ下げする（Ctrl付きはブラウザの拡大縮小に任せる）。
overlay.root.addEventListener(
  "wheel",
  (event) => {
    if (!overlayEntry || !overlayVideo() || event.ctrlKey) return;
    if (document.querySelector("dialog[open]") || !elements.destMenu.hidden) return;
    event.preventDefault();
    let pixels = event.deltaY;
    if (event.deltaMode === 1) pixels *= 16;
    else if (event.deltaMode === 2) pixels *= window.innerHeight;
    // マウスの1刻みが大きい環境でも1刻み＝1段にする（タッチパッドの細かい量はためて数える）。
    overlayWheelDelta += Math.max(-OVERLAY_WHEEL_STEP_PIXELS, Math.min(OVERLAY_WHEEL_STEP_PIXELS, pixels));
    clearTimeout(overlayWheelTimer);
    overlayWheelTimer = setTimeout(() => (overlayWheelDelta = 0), 200);
    while (Math.abs(overlayWheelDelta) >= OVERLAY_WHEEL_STEP_PIXELS) {
      const step = overlayWheelDelta < 0 ? 1 : -1;
      changeOverlayVolume(step);
      overlayWheelDelta += step * OVERLAY_WHEEL_STEP_PIXELS;
    }
  },
  { passive: false },
);

// イベント: 再生操作。10秒・30秒戻す・進める、再生／一時停止を切り替える。
overlay.back10Button.addEventListener("click", () => seekOverlay(-OVERLAY_SKIP_SECONDS));
overlay.forward10Button.addEventListener("click", () => seekOverlay(OVERLAY_SKIP_SECONDS));
overlay.back30Button.addEventListener("click", () => seekOverlay(-OVERLAY_LONG_SKIP_SECONDS));
overlay.forward30Button.addEventListener("click", () => seekOverlay(OVERLAY_LONG_SKIP_SECONDS));
overlay.playButton.addEventListener("click", toggleOverlayPlay);

// イベント: ⏮⏭で前後の同じ種類へ切り替える。
overlay.prevButton.addEventListener("click", () => moveOverlay(-1));
overlay.nextButton.addEventListener("click", () => moveOverlay(1));

// イベント: 自前ボタン以外のタップで表示・非表示を切り替える。指を動かした操作（シークなど）は表示して数え直す。
overlay.root.addEventListener(
  "touchstart",
  (event) => {
    const touch = event.changedTouches[0];
    touchStart = touch ? { x: touch.clientX, y: touch.clientY } : null;
  },
  { passive: true },
);
overlay.root.addEventListener(
  "touchend",
  (event) => {
    const touch = event.changedTouches[0];
    const start = touchStart;
    touchStart = null;
    if (!overlayEntry || !touch || !start) return;
    // 自前ボタンを押したときは3秒を数え直す。
    if (event.target.closest(".overlay-fade")) {
      showControls();
      return;
    }
    const moved = Math.hypot(touch.clientX - start.x, touch.clientY - start.y) > TAP_MOVE_LIMIT;
    if (moved || overlay.root.classList.contains("controls-hidden")) showControls();
    else hideControls();
  },
  { passive: true },
);

// イベント: 重ね表示から削除。成功したら閉じずに同じ種類の次（末尾なら前）を表示し、なければ閉じる。
overlay.deleteButton.addEventListener("click", async () => {
  const entry = overlayEntry;
  if (!entry || entry.operationStatus) return;
  const grouping = state.similarGroups;
  await withControlsPaused(async () => {
    elements.confirmMessage.textContent = `「${entry.name}」を完全に削除します。元に戻せません。`;
    elements.confirmList.replaceChildren();
    if ((await showDialog(elements.confirmDialog)) !== "ok") return;
    if (entry.operationStatus) return;
    // 削除前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    try {
      const data = await callApi("/api/delete", { paths: [entry.path] });
      if (!data.results[0].ok) throw new Error(data.results[0].error);
      state.checked.delete(entry.path);
      // 削除済みのファイルを読み続けないよう、再読み込み中は止めておく。
      overlayVideo()?.pause();
      await refreshAfterFileOperation(grouping, data.results, "削除");
      showStatus(`「${entry.name}」を削除しました`);
      // 削除中に✖で閉じられていたら何もしない。
      if (overlayEntry !== entry) return;
      const target = targetPath && state.entries.find((item) => item.path === targetPath);
      if (!target) {
        closeOverlay();
        return;
      }
      showContent(target);
    } catch (error) {
      showStatus(error.message, true);
      alert(error.message);
    }
  });
});

// イベント: 重ね表示から宛先へコピーする（薄いときは何もしない）。長押し・右クリックは宛先の履歴から選んでコピーする。
overlay.copyButton.addEventListener("click", () => {
  if (!isSoftDisabled(overlay.copyButton)) copyOverlayEntry();
});
attachSecondaryPress(overlay.copyButton, (button) => {
  if (overlayEntry && !overlayEntry.is_root) openTransferDestinations(button, "copy", copyOverlayEntry);
});

// 関数: 重ね表示のファイルを宛先へコピーする。
async function copyOverlayEntry() {
  const entry = overlayEntry;
  if (!entry) return;
  await withControlsPaused(() => transferEntries([entry.path], "copy"));
}

// イベント: 重ね表示から宛先へ移動する（薄いときは何もしない）。長押し・右クリックは宛先の履歴から選んで移動する。
overlay.moveButton.addEventListener("click", () => {
  if (!isSoftDisabled(overlay.moveButton)) moveOverlayEntry();
});
attachSecondaryPress(overlay.moveButton, (button) => {
  if (overlayEntry) openTransferDestinations(button, "move", moveOverlayEntry);
});

// 関数: 重ね表示のファイルを宛先へ移動する。成功したら削除と同じく次（末尾なら前）を表示し、なければ閉じる。
async function moveOverlayEntry() {
  const entry = overlayEntry;
  if (!entry) return;
  await withControlsPaused(async () => {
    // 移動前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    // 移動したファイルを読み続けないよう、確認中も止めておく。
    const video = overlayVideo();
    const wasPlaying = video && !video.paused;
    video?.pause();
    const moved = await transferEntries([entry.path], "move");
    if (!moved?.length) {
      if (wasPlaying && overlayEntry === entry) playVideo(video);
      return;
    }
    // 移動中に✖で閉じられていたら何もしない。
    if (overlayEntry !== entry) return;
    const target = targetPath && state.entries.find((item) => item.path === targetPath);
    if (!target) {
      closeOverlay();
      return;
    }
    showContent(target);
  });
}

// イベント: 重ね表示からリネーム。再生位置を保って表示を更新する。
// 関数: ファイルの詳細（パス・種類・コーデックなど）をダイアログで出す。閉じるまで待つ。
async function showFileInfo(entry) {
  if (!entry) return;
  elements.infoBody.replaceChildren(document.createTextNode("調べています…"));
  const closed = showDialog(elements.infoDialog);
  try {
    const data = await callApi(`/api/info?path=${encodeURIComponent(entry.path)}`);
    const nodes = [];
    for (const section of data.sections || []) {
      const title = document.createElement("h3");
      title.textContent = section.title;
      const table = document.createElement("table");
      table.className = "info-table";
      for (const [label, value] of section.items) {
        const row = table.insertRow();
        const head = document.createElement("th");
        head.textContent = label;
        const cell = row.insertCell();
        cell.textContent = value;
        row.prepend(head);
      }
      nodes.push(title, table);
    }
    elements.infoBody.replaceChildren(...nodes);
  } catch (error) {
    elements.infoBody.replaceChildren(document.createTextNode(`詳細を読み込めません: ${error.message}`));
  }
  await closed;
}

// イベント: 重ね表示の詳細（動画は再生したまま）。
overlay.infoButton.addEventListener("click", () => withControlsPaused(() => showFileInfo(overlayEntry)));

overlay.renameButton.addEventListener("click", async () => {
  const entry = overlayEntry;
  if (!entry) return;
  await withControlsPaused(async () => {
    elements.renameInput.value = entry.name;
    const dialogPromise = showDialog(elements.renameDialog);
    const dot = entry.name.lastIndexOf(".");
    elements.renameInput.focus();
    elements.renameInput.setSelectionRange(0, dot > 0 ? dot : entry.name.length);
    const answer = await dialogPromise;
    const newName = elements.renameInput.value.trim();
    if (answer !== "ok" || !newName || newName === entry.name) return;
    try {
      const data = await callApi("/api/rename", { path: entry.path, name: newName });
      renameReferenceEntry(entry.path, data.path);
      const video = overlayVideo();
      const time = video ? video.currentTime : 0;
      if (state.checked.delete(entry.path)) state.checked.add(data.path);
      overlayEntry = { ...entry, name: newName, path: data.path };
      showOverlayMedia(overlayEntry, time);
      await loadView();
      // 名前が変わると並び順も変わるので、⏮⏭を一覧に合わせ直す。
      if (overlayEntry) {
        overlayEntry = state.entries.find((item) => item.path === overlayEntry.path) || overlayEntry;
        updateNavButtons();
      }
      showStatus(`「${entry.name}」を「${newName}」に変更しました`);
    } catch (error) {
      showStatus(error.message, true);
      alert(error.message);
    }
  });
});

// イベント: PCはマウスを動かしたらボタンを表示して数え直す（タッチ由来の操作は除く）。
overlay.root.addEventListener("pointermove", (event) => {
  if (overlayEntry && event.pointerType === "mouse") showControls();
});

// 関数: 重ね表示の前後キーなら、戻すは-1・進めるは1を返す（それ以外は0）。
// ←→に加えA・Dも同じ扱い。日本語入力中でも効くよう物理キーで判定し、Ctrl・Alt・⌘付きのA・Dは除く。
function overlayKeyStep(event) {
  if (event.key === "ArrowLeft") return -1;
  if (event.key === "ArrowRight") return 1;
  if (event.ctrlKey || event.altKey || event.metaKey) return 0;
  if (event.target.closest?.("input, textarea, [contenteditable='true']")) return 0;
  if (event.code === "KeyA") return -1;
  if (event.code === "KeyD") return 1;
  return 0;
}

// イベント: PCのキー操作。動画は←→で30秒・ADで10秒戻す・進める（画像は前後）、Shift付きで前後、Escで閉じる。
// ダイアログ表示中は何もしない。動画の標準のシークより優先するため、捕捉段階で受け取る。
document.addEventListener(
  "keydown",
  (event) => {
    if (!overlayEntry || document.querySelector("dialog[open]") || !elements.destMenu.hidden) return;
    // プレビュー表示中はTabでボタンのフォーカスを動かさない。
    if (event.key === "Tab") {
      event.preventDefault();
      return;
    }
    // 動画はスペースで再生／一時停止（フォーカス中のボタンは押さない）、↑↓で音量を上げ下げする。
    if (overlayVideo() && (event.key === " " || event.key === "ArrowUp" || event.key === "ArrowDown")) {
      event.preventDefault();
      event.stopPropagation();
      if (event.key === " ") {
        if (!event.repeat) toggleOverlayPlay();
      } else {
        changeOverlayVolume(event.key === "ArrowUp" ? 1 : -1);
      }
      return;
    }
    const step = overlayKeyStep(event);
    if (step) {
      event.preventDefault();
      event.stopPropagation();
      // ←→は30秒、A・Dは10秒。
      const seconds = event.key.startsWith("Arrow") ? OVERLAY_LONG_SKIP_SECONDS : OVERLAY_SKIP_SECONDS;
      if (!event.shiftKey && overlayVideo()) seekOverlay(step * seconds);
      else moveOverlay(step);
      showControls();
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeOverlay();
    }
  },
  true,
);

// イベント: 動画プレビュー中はスペースを離したときにフォーカス中のボタンが押されないようにする。
document.addEventListener(
  "keyup",
  (event) => {
    if (event.key !== " " || !overlayEntry || !overlayVideo()) return;
    if (document.querySelector("dialog[open]") || !elements.destMenu.hidden) return;
    event.preventDefault();
    event.stopPropagation();
  },
  true,
);

// 関数: マウスの戻る(3)・進む(4)ボタンなら、戻すは-1・進めるは1を返す（それ以外は0）。
function mouseSideButtonStep(event) {
  if (event.button === 3) return -1;
  if (event.button === 4) return 1;
  return 0;
}

// イベント: 動画プレビュー中はマウスの戻る・進むボタンで30秒戻す・進める（ブラウザの戻る・進むは止める）。
for (const type of ["mousedown", "mouseup", "auxclick"]) {
  window.addEventListener(
    type,
    (event) => {
      const step = mouseSideButtonStep(event);
      if (!step || !overlayEntry || !overlayVideo()) return;
      event.preventDefault();
      event.stopPropagation();
      if (type === "mouseup" && !document.querySelector("dialog[open]")) seekOverlay(step * OVERLAY_LONG_SKIP_SECONDS);
    },
    true,
  );
}

// イベント: PCはフルスクリーン中のEscをブラウザが受け取るため、フルスクリーン解除で重ね表示も閉じる。
document.addEventListener("fullscreenchange", () => {
  // PCで動画自体がフルスクリーンになったら（別の経路で重なったとき）、それだけ解いてページ全体のフルスクリーンへ戻す。
  if (!IS_TOUCH && document.fullscreenElement instanceof HTMLVideoElement) {
    document.exitFullscreen().catch(() => {});
    return;
  }
  // フルスクリーン中はその外が見えないので、トーストをフルスクリーンの画面の中へ移す（解除で元へ戻す）。
  const toastStack = document.querySelector(".toast-stack");
  fullscreenHost().append(toastStack);
  updateScreenButton();
  // 下端バーのボタンでウィンドウ表示にしたとき・PiP中（別のウィンドウへ移ると解ける）は閉じない。
  // Esc等でフルスクリーンが解けたときだけ閉じる。
  const windowed = overlayWindowedByButton || pipWasFullscreen !== null || Boolean(document.pictureInPictureElement);
  overlayWindowedByButton = false;
  if (!IS_TOUCH && !document.fullscreenElement && overlayEntry && !windowed) closeOverlay();
  // コミックビュワーはフルスクリーン解除で閉じず、メニューのアイコンだけ合わせる。
  if (comicState.entry) renderComicMenu();
});

// 定数: コミックビュワーで開く書庫の拡張子。
const COMIC_EXTENSIONS = ["zip", "rar", "7z"];
// 定数: 今のページ群の後ろに展開済みで用意しておくページ数（前は2ページ）。
const COMIC_PRELOAD = 6;
// 定数: タップエリアの線どうしの最小間隔（px、コンボボックスが収まる大きさ）。
const TAP_AREA_MIN_WIDTH = 120;
const TAP_AREA_MIN_HEIGHT = 48;
// 定数: タップエリア設定の保存キー（端末のブラウザに縦持ち・横持ち別で保存）。
const TAP_AREA_STORAGE_KEY = "comic-tap-areas-v1";
// 定数: 9エリアの真ん中の番号（メニューで固定）。
const TAP_AREA_CENTER = 4;
// 定数: コミックビュワーの要素。
const comic = {
  root: document.getElementById("comic-overlay"),
  pages: document.getElementById("comic-pages"),
  stage: document.getElementById("comic-stage"),
  counter: document.getElementById("comic-counter"),
  menu: document.getElementById("comic-menu"),
  editor: document.getElementById("comic-tap-editor"),
  editorClose: document.getElementById("comic-tap-close"),
  desktop: document.getElementById("comic-desktop"),
  picker: document.getElementById("comic-picker"),
  pickerCount: document.getElementById("comic-picker-count"),
  pickerClose: document.getElementById("comic-picker-close"),
  pickerList: document.getElementById("comic-picker-list"),
};
// PC・スマホとも右端の縦一列（動画プレビューと同じ配置）と中央カードを使う。上部横一列のメニューは使わない。
comic.menu.hidden = true;
comic.desktop.hidden = false;
// 状態: 表示中の書庫・ページ数・先頭ページ（0始まり）・見開きか・見開きの組の始まりの偶奇・横フィットか・タッチ開始位置。
// 偶奇が1なら表紙単独＋2-3ページ…、0なら1-2ページ…の組になる（シングルで1ページ進めて戻すと切り替わる）。
// imagesはフォルダー内の画像で開いたときの画像の並び（書庫で開いたときはnull）。entryはそのとき表示中の画像。
const comicState = {
  entry: null, count: 0, index: 0, spread: false, parity: 1, fitWidth: false, editing: false, picking: false,
  images: null,
};
// 状態: ボタンを自動で消すタイマー。
let comicControlsTimer = null;
// 定数: ホーム画面から開いている（アドレスバーなしの全画面）かどうか。
const IS_STANDALONE =
  window.matchMedia("(display-mode: standalone)").matches ||
  window.matchMedia("(display-mode: fullscreen)").matches ||
  window.navigator.standalone === true;

// 定数: コミックビュワーのアイコン（Material Symbolsの名前）。
const COMIC_ICONS = {
  spread: "menu_book",
  fitHeight: "fit_page_height",
  fitWidth: "fit_page_width",
  tapArea: "touch_app",
  // ページ選択（ページが並んだ形）。
  pages: "view_week",
  // PC用のタップエリア設定（3×3の格子）。
  tapAreaGrid: "grid_on",
  fullscreen: "fullscreen",
  exitFullscreen: "fullscreen_exit",
  close: "close",
  prevZip: "skip_previous",
  nextZip: "skip_next",
  star: "star",
  rename: "edit",
  copyTo: "content_copy",
  moveTo: "drive_file_move",
  delete: "delete",
  info: "info",
};
// 定数: 拡大の上限（等倍〜4倍）。
const COMIC_MAX_SCALE = 4;
// 定数: 押してから離すまでの移動がこれを超えたら、タップでなくドラッグとして扱う（px）。
const COMIC_TAP_MOVE_LIMIT = 10;

// 定数: メニューの項目（並び順どおりに上部へ並べる）。タップエリアの選択肢もここから作る。
const COMIC_MENU_ITEMS = [
  {
    id: "prevZip",
    // idは保存済みのタップエリア設定と合わせるため据え置く（中身は種類を問わない前後の項目）。
    label: "前のコンテンツ",
    icon: () => COMIC_ICONS.prevZip,
    disabled: () => !siblingMedia(comicState.entry).prev,
    // ボタンは⏮⏭と重なるので中央カードには出さない（タップエリアへの割り当てでは使える）。
    hidden: () => true,
    run: () => moveContent(-1),
  },
  {
    id: "nextZip",
    label: "次のコンテンツ",
    icon: () => COMIC_ICONS.nextZip,
    disabled: () => !siblingMedia(comicState.entry).next,
    hidden: () => true,
    run: () => moveContent(1),
  },
  {
    id: "spread",
    label: "見開き／シングル",
    icon: () => COMIC_ICONS.spread,
    pressed: () => comicState.spread,
    // 画像は1枚ずつ表示するので見開きは出さない。
    hidden: () => Boolean(comicState.images),
    run: () => toggleComicSpread(),
  },
  {
    id: "fit",
    label: "横／縦フィット",
    icon: () => (comicState.fitWidth ? COMIC_ICONS.fitWidth : COMIC_ICONS.fitHeight),
    title: () => (comicState.fitWidth ? "横フィット（縦フィットにする）" : "縦フィット（横フィットにする）"),
    run: () => toggleComicFit(),
  },
  {
    id: "pages",
    label: "ページ選択",
    icon: () => COMIC_ICONS.pages,
    disabled: () => !comicState.count,
    // 画像は1枚ずつ表示するのでページ選択は出さない。
    hidden: () => Boolean(comicState.images),
    run: () => openComicPicker(),
  },
  {
    id: "tapArea",
    label: "タップエリア設定",
    icon: () => (IS_TOUCH ? COMIC_ICONS.tapArea : COMIC_ICONS.tapAreaGrid),
    run: () => openTapEditor(),
  },
  {
    id: "fullscreen",
    label: "フルスクリーン／普通",
    icon: () => (document.fullscreenElement ? COMIC_ICONS.exitFullscreen : COMIC_ICONS.fullscreen),
    title: () => (document.fullscreenElement ? "普通の表示にする" : "フルスクリーンにする"),
    // ホーム画面から開いている（すでに全画面）ときは出さない。
    available: () => !IS_STANDALONE,
    run: () => toggleComicFullscreen(),
  },
  {
    id: "star",
    label: "ブックマーク（★）",
    className: "star-toggle",
    icon: () => COMIC_ICONS.star,
    title: () => {
      const level = starLevelOf(comicState.entry);
      return `★（${starLevelText(level)}）`;
    },
    pressed: () => starLevelOf(comicState.entry) !== null,
    badge: () => Math.max(starLevelOf(comicState.entry) ?? 0, 0),
    run: () => toggleComicStar(),
  },
  {
    id: "copyTo",
    label: "宛先へコピー",
    icon: () => COMIC_ICONS.copyTo,
    disabled: () => !state.destination,
    run: () => transferComic("copy"),
    // 長押し・右クリックは宛先の履歴から選んでコピーする（薄いときも動く）。
    secondary: (button) => openTransferDestinations(button, "copy", () => transferComic("copy")),
  },
  {
    id: "moveTo",
    label: "宛先へ移動",
    icon: () => COMIC_ICONS.moveTo,
    disabled: () => !state.destination,
    run: () => transferComic("move"),
    // 長押し・右クリックは宛先の履歴から選んで移動する（薄いときも動く）。
    secondary: (button) => openTransferDestinations(button, "move", () => transferComic("move")),
  },
  {
    id: "info",
    label: "詳細",
    icon: () => COMIC_ICONS.info,
    disabled: () => !comicState.entry,
    run: () => showFileInfo(comicState.entry),
  },
  {
    id: "rename",
    label: "リネーム",
    icon: () => COMIC_ICONS.rename,
    run: () => renameComic(),
  },
  {
    id: "delete",
    label: "削除",
    className: "danger",
    icon: () => COMIC_ICONS.delete,
    run: () => deleteComic(),
  },
  {
    id: "close",
    label: "閉じる",
    icon: () => COMIC_ICONS.close,
    run: () => closeComic(),
  },
];

// 関数: 使えるメニュー項目を返す。
function comicMenuItems() {
  return COMIC_MENU_ITEMS.filter((item) => !item.available || item.available());
}

// 関数: タップエリアに割り当てられる機能の一覧（なし・次・前・メニュー＋メニュー全項目）を返す。
function tapAreaActions() {
  return [
    { id: "none", label: "-", run: () => {} },
    { id: "next", label: "次ページ", run: () => moveComic(1) },
    { id: "prev", label: "前ページ", run: () => moveComic(-1) },
    { id: "menu", label: "メニュー", run: () => toggleComicControls() },
    ...comicMenuItems(),
  ];
}

// 関数: 既定のタップエリア（線の位置は割合、cellsは左上から右下へ9つ）を返す。Penpotのデザインに合わせる。
function defaultTapArea(orientation) {
  const lines =
    orientation === "landscape" ? { x1: 0.28, x2: 0.72, y1: 0.22, y2: 0.78 } : { x1: 0.22, x2: 0.73, y1: 0.32, y2: 0.82 };
  // デスクトップは左列すべて次・右列すべて前、スマホは中段の左右が前・下段の左右が次。
  const cells = IS_TOUCH
    ? ["none", "spread", "none", "prev", "menu", "prev", "next", "fit", "next"]
    : ["next", "spread", "prev", "next", "menu", "prev", "next", "fit", "prev"];
  return { ...lines, cells };
}

// 関数: 今の画面の向き（landscape・portrait）を返す。
function comicOrientation() {
  return window.matchMedia("(orientation: landscape)").matches ? "landscape" : "portrait";
}

// 関数: 保存済みのタップエリアを読む。読めない・壊れている値は既定に戻し、真ん中はメニューに固定する。
function loadTapArea(orientation) {
  const fallback = defaultTapArea(orientation);
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(TAP_AREA_STORAGE_KEY) || "{}")[orientation];
  } catch {
    saved = null;
  }
  const area = { ...fallback };
  if (saved && typeof saved === "object") {
    for (const key of ["x1", "x2", "y1", "y2"]) {
      if (Number.isFinite(saved[key]) && saved[key] > 0 && saved[key] < 1) area[key] = saved[key];
    }
    if (Array.isArray(saved.cells) && saved.cells.length === 9) area.cells = [...saved.cells];
  }
  if (!(area.x1 < area.x2) || !(area.y1 < area.y2)) Object.assign(area, fallback);
  const known = new Set(tapAreaActions().map((action) => action.id));
  area.cells = area.cells.map((id, index) => (known.has(id) ? id : fallback.cells[index]));
  area.cells[TAP_AREA_CENTER] = "menu";
  return area;
}

// 関数: タップエリアを保存する（保存できない環境では今回だけ有効）。
function saveTapArea(orientation, area) {
  try {
    const all = JSON.parse(localStorage.getItem(TAP_AREA_STORAGE_KEY) || "{}");
    all[orientation] = area;
    localStorage.setItem(TAP_AREA_STORAGE_KEY, JSON.stringify(all));
  } catch {
    showStatus("タップエリアを保存できませんでした", true);
  }
}

// 関数: 線の割合を、画面の大きさに対して最小間隔を保つ範囲へ収める。
function clampTapArea(area) {
  const rect = comic.root.getBoundingClientRect();
  const minX = Math.min(TAP_AREA_MIN_WIDTH / Math.max(rect.width, 1), 1 / 3);
  const minY = Math.min(TAP_AREA_MIN_HEIGHT / Math.max(rect.height, 1), 1 / 3);
  area.x1 = Math.min(Math.max(area.x1, minX), 1 - 2 * minX);
  area.x2 = Math.min(Math.max(area.x2, area.x1 + minX), 1 - minX);
  area.y1 = Math.min(Math.max(area.y1, minY), 1 - 2 * minY);
  area.y2 = Math.min(Math.max(area.y2, area.y1 + minY), 1 - minY);
  return area;
}

// 関数: 画面上の位置（割合）から9エリアの番号を返す。
function tapAreaIndex(area, fx, fy) {
  const column = fx < area.x1 ? 0 : fx < area.x2 ? 1 : 2;
  const row = fy < area.y1 ? 0 : fy < area.y2 ? 1 : 2;
  return row * 3 + column;
}

// 関数: ページ画像のURLを返す。書庫の更新日時を含め、変わったときだけ読み直させる。
// 展開のキーがあればサーバーはNASに触らず一時フォルダーから返す（パスは展開が消えていたときの予備）。
// 普段は表示用の縮小画像（size=screen）を使い、fullなら元の画像を要求する。
function comicPageUrl(page, full = false, small = false) {
  // フォルダー内の画像は、元の画像か、サーバーがローカルに作る縮小版（表示用・ページ選択用）。
  if (comicState.images) {
    const image = comicState.images[page];
    const path = encodeURIComponent(image.path);
    if (full) return `/api/file?path=${path}&v=${image.mtime}`;
    return `/api/comic/image?path=${path}&v=${image.mtime}&size=${small ? "thumb" : "screen"}`;
  }
  const entry = comicState.entry;
  const key = comicState.key ? `&key=${comicState.key}` : "";
  // 元の画像・表示用の縮小版・ページ選択用の小画像（small）を選ぶ。
  const size = full ? "" : small ? "&size=thumb" : "&size=screen";
  return `/api/comic/page?path=${encodeURIComponent(entry.path)}&page=${page}&v=${entry.mtime}${key}${size}`;
}

// 関数: 指定ページから表示するページ番号の一覧（見開きなら最大2枚）を返す。
function comicGroup(index) {
  const { count, spread, parity } = comicState;
  if (!spread || index + 1 >= count || (index - parity) % 2 !== 0) return [index];
  return [index, index + 1];
}

// 関数: 前のページ群の先頭を返す（なければ-1）。
function comicPrevIndex(index) {
  const last = index - 1;
  if (last < 0) return -1;
  return last >= 1 && comicGroup(last - 1).length === 2 ? last - 1 : last;
}

// 関数: SVGアイコン要素を作る（★は押下時に塗り版を出す）。
function comicIcon(name) {
  return createIcon(name, "overlay-icon", name === COMIC_ICONS.star ? "star_fill" : "");
}

// 定数: PCで動画プレビューと同じ右端の縦一列に置く項目（動画と同じ順: ✖・🗑・✏・★・コピー・移動）。
const COMIC_DESKTOP_SIDE_IDS = ["close", "delete", "rename", "star", "copyTo", "moveTo", "info"];
// 関数: メニューのボタンを定義から作り直す（アイコン・押下状態を今の状態に合わせる）。
// PCは動画プレビューと同じ機能を右端の縦一列に置き、残り（前・次の書庫を左端から定義順）は中央カードに入れる。
function renderComicMenu() {
  const items = comicMenuItems().filter((item) => !item.hidden?.());
  const side = document.createElement("div");
  side.className = "overlay-actions overlay-fade";
  // タッチ端末のiボタンは縦列から外し、右下（シークバーの位置の上）に置く（動画プレビューと同じ）。
  const corner = document.createElement("div");
  corner.className = "overlay-corner overlay-fade";
  for (const id of COMIC_DESKTOP_SIDE_IDS) {
    const item = items.find((candidate) => candidate.id === id);
    if (!item) continue;
    const button = comicMenuButton(item, id === "close" ? "overlay-button overlay-close" : "overlay-button");
    if (IS_TOUCH && id === "info") corner.append(button);
    else side.append(button);
  }
  const card = document.createElement("div");
  card.className = "comic-card overlay-fade";
  // カードの余白をクリックしたら、中央のクリックと同じくアイコンを消す。
  card.addEventListener("click", (event) => {
    if (event.target === card) hideComicControls();
  });
  for (const item of items) {
    if (!COMIC_DESKTOP_SIDE_IDS.includes(item.id)) card.append(comicMenuButton(item, "overlay-button"));
  }
  comic.desktop.replaceChildren(side, card, ...(corner.childElementCount ? [corner] : []));
  // ⏮⏭は先頭・末尾で押せなくする（一覧の並びの前後の項目）。
  const { prev, next } = siblingMedia(comicState.entry);
  comicNav.prev.disabled = !prev;
  comicNav.next.disabled = !next;
}

// 関数: メニュー項目のボタンを作る。baseClassは配置・見た目のクラス。
function comicMenuButton(item, baseClass) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `${baseClass} comic-menu-${item.id} ${item.className || ""}`.trim();
  const title = item.title ? item.title() : item.label;
  button.title = title;
  button.setAttribute("aria-label", title);
  if (item.pressed) button.setAttribute("aria-pressed", String(item.pressed()));
  // 展開中（ページ数が未確定）や端の前後ZIPは押せなくする。
  const disabled = Boolean(item.disabled?.());
  // 別の操作（長押し・右クリック）がある項目は disabled にせず薄く見せるだけにする。
  if (item.secondary) {
    setSoftDisabled(button, disabled);
    attachSecondaryPress(button, item.secondary);
  } else {
    button.disabled = disabled;
  }
  // ★の数字の段階は絵の代わりに色付きバッジを出す。
  const badge = item.badge?.();
  button.append(badge ? starBadge(badge) : comicIcon(item.icon()));
  button.addEventListener("click", () => {
    if (isSoftDisabled(button)) return;
    item.run();
    // 中央カードのボタンはカードを出したまま、右端の縦一列のボタンはカードの表示を変えずに3秒を数え直す。
    if (comicState.entry && !comicState.editing && !comicState.picking) showComicControls(comicCardOpen());
  });
  return button;
}

// 関数: 今のページ群を表示し、ページ番号・メニュー・先読みを更新する。
function renderComic() {
  // 展開中（ページ数が未確定）はメニューの表示だけ合わせる。
  if (!comicState.count) {
    renderComicMenu();
    return;
  }
  const group = comicGroup(comicState.index);
  if (comicState.images) comicState.entry = comicState.images[comicState.index];
  const token = ++comicRenderToken;
  const { spread, fitWidth, count } = { spread: group.length === 2, fitWidth: comicState.fitWidth, count: comicState.count };
  const entries = group.map(comicImage);
  renderComicMenu();
  // 連続再生の5秒は、新しいページを表示してから数え始める。
  comicRendering = true;
  // 展開（デコード）が終わるまでは前のページを表示したままにし、終わってからまとめて切り替える。
  Promise.all(entries.map((item) => item.ready)).then(() => {
    // 待っている間に別のページへ移った・閉じた場合は表示しない。
    if (token !== comicRenderToken || !comicState.entry) return;
    comicRendering = false;
    resetSlideTimer();
    comic.pages.classList.toggle("spread", spread);
    comic.pages.classList.toggle("fit-width", fitWidth);
    // 右綴じのため、若いページを右に置く（右から左へ並べる）。
    comic.stage.replaceChildren(...entries.map((item) => item.image));
    comicShownPages = group;
    // 倍率は保ったまま、新しいページの右上（右綴じの読み始め）を表示する。
    alignComicTopRight();
    comic.counter.textContent = `${group.map((page) => page + 1).join("-")} / ${count}`;
    upgradeComicToFull();
  });
  // 前2ページ〜先6ページを展開済みで用意し、範囲外は捨てる（メモリを使いすぎないため）。
  const start = Math.max(0, comicState.index - 2);
  const end = Math.min(comicState.count, comicState.index + group.length + COMIC_PRELOAD);
  for (const [cacheKey, item] of comicImages) {
    if (item.page < start || item.page >= end) comicImages.delete(cacheKey);
  }
  for (let page = start; page < end; page += 1) comicImage(page);
}

// 状態: 展開済みのページ画像（キーは「展開のキー（なければパス）|ページ番号」）と、最新の描画要求の番号。
const comicImages = new Map();
let comicRenderToken = 0;
// 状態: ページを読み込み中で、まだ前のページを表示しているか（連続再生の経過を数えない）。
let comicRendering = false;
// 状態: 表示中のページ番号と、元の画像へ差し替え中の縮小画像の要素（元の画像への差し替え判定用）。
let comicShownPages = [];
const comicUpgrading = new WeakSet();
// 定数: 元の画像に差し替える倍率と、縮小画像を引き伸ばしてよい上限（これを超えるとぼやけるため）。
const COMIC_FULL_SCALE = 1.5;
const COMIC_SCREEN_STRETCH_LIMIT = 1.2;

// 関数: 拡大中、または縮小画像では画素が足りない表示（大画面の横フィットなど）なら、表示中のページを元の画像に差し替える。
// 元の画像の展開が終わるまでは縮小画像を表示したままにし、その間にページが変わったら差し替えない。
function upgradeComicToFull() {
  if (!comicState.entry || !comicShownPages.length) return;
  const token = comicRenderToken;
  const scale = comicZoom.getTransform().scale;
  [...comic.stage.children].forEach((current, position) => {
    if (current.dataset.full === "1" || comicUpgrading.has(current) || !current.naturalWidth) return;
    const shownWidth = current.getBoundingClientRect().width * (window.devicePixelRatio || 1);
    const needsFull = scale > COMIC_FULL_SCALE || shownWidth > current.naturalWidth * COMIC_SCREEN_STRETCH_LIMIT;
    if (!needsFull) return;
    comicUpgrading.add(current); // 二重に要求しない（縮小画像の要素は先読み用に使い回すので印は付けない）
    const page = comicShownPages[position];
    const full = new Image();
    full.decoding = "async";
    full.alt = current.alt;
    full.dataset.full = "1";
    full.src = comicPageUrl(page, true);
    full
      .decode()
      .then(() => {
        if (token !== comicRenderToken || !current.isConnected) return;
        current.replaceWith(full);
      })
      .catch(() => {})
      .finally(() => comicUpgrading.delete(current));
  });
}

// 関数: ページ画像の要素を返す（なければ作って読み込み・展開を始める）。readyは展開が終わると解決する。
function comicImage(page) {
  const images = comicState.images;
  const cacheKey = images
    ? `image|${images[page].path}|${images[page].mtime}`
    : `${comicState.key || comicState.entry.path}|${page}`;
  let item = comicImages.get(cacheKey);
  if (!item) {
    const image = new Image();
    image.decoding = "async";
    image.alt = `${page + 1}ページ`;
    image.src = comicPageUrl(page);
    // 読めない・展開できない画像も、ページ送りが止まらないよう完了扱いにする。
    item = { page, image, ready: image.decode().catch(() => {}) };
    comicImages.set(cacheKey, item);
  }
  return item;
}

// 関数: 展開済みのページ画像を捨てる（書庫を開き直す・閉じるとき）。
function clearComicImages() {
  comicImages.clear();
  comicRenderToken += 1;
}

// 関数: 次（step=1）・前（step=-1）のページ群へ移る。
function moveComic(step) {
  // 画像は1枚ずつ表示し、ページ送りの操作（タップエリア・←→）は前後の項目への移動にする。
  if (comicState.images) {
    moveContent(step);
    return;
  }
  const { index, count } = comicState;
  if (!count) return;
  const target = step > 0 ? index + comicGroup(index).length : comicPrevIndex(index);
  if (target < 0 || target >= count) {
    showStatus(step > 0 ? "最後のページです" : "最初のページです");
    return;
  }
  comicState.index = target;
  renderComic();
}

// 関数: 見開き・シングルを切り替える。見開きにしたときは今のページから組を作る。
function toggleComicSpread() {
  if (comicState.images) return; // 画像は見開きにしない（タップエリアに割り当てていても何もしない）
  comicState.spread = !comicState.spread;
  if (comicState.spread) comicState.parity = comicState.index % 2;
  renderComic();
}

// 関数: 縦フィット（全体表示）・横フィット（幅いっぱい・上下スクロール）を切り替える。
function toggleComicFit() {
  comicState.fitWidth = !comicState.fitWidth;
  renderComic();
}

// 関数: フルスクリーン・普通の表示を切り替える。非対応のブラウザ（iPhone）はホーム画面に追加する手順を案内する。
function toggleComicFullscreen() {
  if (!document.fullscreenEnabled) {
    alert(
      "このブラウザはフルスクリーンに対応していません。\n" +
        "Safariの共有ボタン →「ホーム画面に追加」を選び、ホーム画面のアイコンから開くと、アドレスバーなしの全画面で表示できます。",
    );
    return;
  }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else requestViewerFullscreen().catch((error) => showStatus(`フルスクリーンにできません: ${error.message}`, true));
}

// 関数: ボタンとページ番号を表示し、3秒後に消す。withCardなら中央カードも出す
// （PCはマウスを動かしたときは右端の縦一列・左上・⏮⏭だけ出し、中央カードはメニューエリアのクリックで出す）。
function showComicControls(withCard = true) {
  comic.root.classList.remove("controls-hidden");
  if (withCard) comic.root.classList.add("comic-card-open");
  clearTimeout(comicControlsTimer);
  comicControlsTimer = setTimeout(hideComicControls, CONTROLS_HIDE_DELAY);
}

// 関数: ボタンとページ番号（中央カードも）を消す。
function hideComicControls() {
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.add("controls-hidden");
  comic.root.classList.remove("comic-card-open");
}

// 関数: 中央カードを表示中か（スマホは他のボタンと一緒に出すので、ボタンの表示中ならtrue）。
function comicCardOpen() {
  if (IS_TOUCH) return !comic.root.classList.contains("controls-hidden");
  return comic.root.classList.contains("comic-card-open") && !comic.root.classList.contains("controls-hidden");
}

// 関数: ボタンの表示・非表示を切り替える（「メニュー」エリアのタップ）。PCは中央カードの出し消しで判断する。
function toggleComicControls() {
  if (comicCardOpen()) hideComicControls();
  else showComicControls();
}

// 関数: ブラウザのピンチ拡大中かどうか。
function isComicZoomed() {
  return (window.visualViewport?.scale || 1) > 1.01;
}

// 関数: コミックビュワーを表示領域に合わせる（iPhoneのズーム・回転対策、動画の重ね表示と同じ）。
function fitComic() {
  const viewport = window.visualViewport;
  // ピンチ拡大中は合わせ直さない（合わせると拡大が打ち消される）。
  if (!viewport || isComicZoomed()) return;
  const style = comic.root.style;
  style.left = `${viewport.offsetLeft}px`;
  style.top = `${viewport.offsetTop}px`;
  style.width = `${viewport.width}px`;
  style.height = `${viewport.height}px`;
  if (comicState.editing) renderTapEditor();
}

// 関数: 表示領域の変化への追従を開始・停止する。
function watchComicViewport(enabled) {
  const method = enabled ? "addEventListener" : "removeEventListener";
  window.visualViewport?.[method]("resize", fitComic);
  window.visualViewport?.[method]("scroll", fitComic);
  window[method]("resize", fitComic);
}

// 関数: 書庫をコミックビュワーで開く。スマホは操作の直後にフルスクリーンにしてから展開を待つ
// （展開を待ってからでは、ブラウザがフルスクリーンを拒むため）。PC・スマホとも常にシングルで始める。
async function openComic(entry, startPage = 0) {
  startComic(entry);
  await loadComic(entry, startPage);
}

// 関数: 画像をコミックビュワーで1枚だけ開く（前後は一覧の並びの項目へ移る）。
async function openImageComic(entry) {
  startComic(entry);
  await loadImageComic(entry);
}

// 関数: コミックビュワーの画面を出して状態を初期化する（書庫・画像共通）。
// switchingはほかのビュワーから替えて開くとき（フルスクリーンは今の状態のまま変えない）。
function startComic(entry, { switching = false } = {}) {
  Object.assign(comicState, {
    images: null,
    entry,
    count: 0,
    index: 0,
    spread: false,
    parity: 1,
    fitWidth: false,
    editing: false,
    picking: false,
  });
  comic.root.hidden = false;
  comic.editor.hidden = true;
  // PCはアイコンを出さずに始める（メニューエリアのクリックで出す）。
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.toggle("controls-hidden", !IS_TOUCH);
  resetComicZoom();
  document.body.style.overflow = "hidden";
  document.documentElement.classList.add("comic-open");
  fitComic();
  watchComicViewport(true);
  // ビュワーを替えても解除されないよう、ページ全体をフルスクリーンにする。
  if (IS_TOUCH && !switching) requestViewerFullscreen().catch(() => {});
}

// 状態: タップエリアの機能を実行中か（その間に開いた画像・書庫ではメニューを出さない）。
let comicTapQuiet = false;

// 関数: 画像を1枚だけのページとして表示する（ページ送りはなく、前後は一覧の並びの項目へ移る）。
function loadImageComic(entry) {
  Object.assign(comicState, { entry, images: [entry], count: 1, index: 0, parity: 1, key: "" });
  comic.root.classList.remove("comic-loading");
  comic.root.classList.add("comic-images");
  clearComicImages();
  renderComic();
  // タップエリアの機能で移ったときは、スマホでもメニューを出さない（消えたまま）。
  if (comicTapQuiet && IS_TOUCH) return;
  if (IS_TOUCH || !comic.root.classList.contains("controls-hidden")) showComicControls(comicCardOpen());
}

// 関数: 画像の並びの中の、表示中の画像の情報を差し替える（リネーム・★の後）。
function replaceComicImage(oldPath, entry) {
  const images = comicState.images;
  const position = images ? images.findIndex((item) => item.path === oldPath) : -1;
  if (position >= 0) images[position] = entry;
}

// 関数: 書庫を展開して1ページ目を表示する。前後のZIPへ移るときは見開き・フィット・倍率・フルスクリーンを保つ。
async function loadComic(entry, startPage = 0) {
  // タップエリアの機能で移ったときは、展開中・展開後ともメニューを出さない（「展開中…」だけ出す）。
  const quiet = comicTapQuiet && IS_TOUCH;
  Object.assign(comicState, { entry, images: null, count: 0, index: 0, parity: 1, key: "" });
  comic.stage.replaceChildren();
  clearComicImages();
  comic.counter.textContent = "展開中…";
  // 展開中はアイコンを消していても「展開中…」を見せる。
  comic.root.classList.add("comic-loading");
  comic.root.classList.remove("comic-images");
  // スマホは展開中ずっと表示する。PCは今の表示・非表示を保つ（出さずに始める）。
  if (IS_TOUCH && !quiet) {
    comic.root.classList.remove("controls-hidden");
    clearTimeout(comicControlsTimer);
  }
  renderComicMenu();
  let data;
  try {
    data = await callApi(`/api/comic?path=${encodeURIComponent(entry.path)}`);
  } catch (error) {
    if (comicState.entry === entry) {
      comic.root.classList.remove("comic-loading");
      closeComic();
    }
    showStatus(error.message, true);
    return;
  }
  // 展開中に✖で閉じられた・別の書庫を開いた場合は何もしない。
  if (comicState.entry !== entry) return;
  comic.root.classList.remove("comic-loading");
  comicState.count = data.pages;
  comicState.key = typeof data.key === "string" ? data.key : "";
  // 内容検索で一致したページから開く（ページ数の範囲に収める）。
  if (startPage > 0) comicState.index = Math.min(startPage, Math.max(data.pages - 1, 0));
  renderComic();
  if (quiet) return;
  // PCは表示中のときだけ3秒を数え直す（消えているときは出さない）。
  if (IS_TOUCH || !comic.root.classList.contains("controls-hidden")) showComicControls(comicCardOpen());
}

// switchingはほかのビュワーへ替えるとき（フルスクリーン・一覧の強調はそのまま）。
function closeComic({ switching = false } = {}) {
  const shownPath = comicState.entry?.path;
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.remove("controls-hidden", "comic-loading", "comic-images");
  comic.stage.replaceChildren();
  clearComicImages();
  resetComicZoom();
  comic.editor.hidden = true;
  closeComicPicker();
  comic.root.hidden = true;
  document.documentElement.classList.remove("comic-open");
  watchComicViewport(false);
  comicState.entry = null;
  comicState.images = null;
  comicState.editing = false;
  comicRendering = false;
  if (switching) return;
  document.body.style.overflow = "";
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  // 最後に表示していた書庫（前後のZIPで移っていれば移った先）の行を強調する。
  if (shownPath) highlightEntry(shownPath);
  refreshTopBarHitTest();
}

// 定数: 慣性で動いているとみなす、最後の移動からの時間（ミリ秒）。
const COMIC_INERTIA_IDLE = 100;
// 状態: 画像の拡大・慣性つき移動（anvaka/panzoom）。倍率は等倍〜4倍。
// ダブルタップ拡大と部品のキー操作は使わず、タッチ開始は止めない（タップ後のクリックを発生させるため）。
const comicZoom = panzoom(comic.stage, {
  minZoom: 1,
  maxZoom: COMIC_MAX_SCALE,
  zoomDoubleClickSpeed: 1,
  filterKey: () => true,
  onTouch: () => false,
  // PCのホイールは自前で処理する（上下移動・右ボタン＋ホイールで拡大）ので、部品の拡大は使わない。
  beforeWheel: () => !comicState.entry || comicState.editing || !IS_TOUCH,
});
// 状態: クリック判定用の押した位置。
let comicPointerStart = null;
// 状態: 指・マウスを離した後の慣性で動いているか、と最後に動いた時刻。
let comicInertia = false;
let comicLastMoveAt = 0;

// 関数: 画像が枠からはみ出す範囲だけ動けるよう位置を補正する（大きい向きは枠を覆う範囲、小さい向きは中央）。
// 慣性で動いている間も毎回呼ばれるので、画像の端で止まる（跳ね返りは無し）。
function clampComicTransform() {
  const transform = comicZoom.getTransform();
  const frameWidth = comic.pages.clientWidth;
  const frameHeight = comic.pages.clientHeight;
  const width = comic.stage.offsetWidth * transform.scale;
  const height = comic.stage.offsetHeight * transform.scale;
  transform.x = width >= frameWidth ? Math.min(0, Math.max(frameWidth - width, transform.x)) : (frameWidth - width) / 2;
  transform.y =
    height >= frameHeight ? Math.min(0, Math.max(frameHeight - height, transform.y)) : (frameHeight - height) / 2;
}
comicZoom.on("pan", clampComicTransform);
comicZoom.on("zoom", clampComicTransform);
comicZoom.on("zoom", () => upgradeComicToFull());
comicZoom.on("panstart", () => (comicInertia = false));
comicZoom.on("panend", () => {
  // 離した時点ではまだ動いていないので、次に実際に動いたときから慣性中とみなす。
  comicInertia = true;
  comicLastMoveAt = 0;
});
// 状態: 前回の表示位置（実際に動いたときだけ「慣性で動いている」とみなすため）。
let comicLastPosition = { x: 0, y: 0 };
comicZoom.on("transform", () => {
  const { x, y } = comicZoom.getTransform();
  // 端で止まっている・等倍で動けないときは、慣性の計算が続いていても動いていない扱いにする。
  const moved = Math.abs(x - comicLastPosition.x) > 0.5 || Math.abs(y - comicLastPosition.y) > 0.5;
  comicLastPosition = { x, y };
  if (comicInertia && moved) comicLastMoveAt = performance.now();
});

// 関数: 慣性で動いている最中かどうか。
function isComicInertiaMoving() {
  return comicInertia && performance.now() - comicLastMoveAt < COMIC_INERTIA_IDLE;
}

// 関数: 慣性を止める（部品の一時停止・再開で止まる）。
function stopComicInertia() {
  comicZoom.pause();
  comicZoom.resume();
  comicInertia = false;
}

// 関数: 倍率を保ったまま、表示位置をページの右上（右綴じの読み始め）へ寄せる。
function alignComicTopRight() {
  stopComicInertia();
  const scale = comicZoom.getTransform().scale;
  const frameWidth = comic.pages.clientWidth;
  const width = comic.stage.offsetWidth * scale;
  // 縦フィットで枠より狭いページは左右中央、はみ出すときは右端（右綴じの読み始め）に合わせる。
  comicZoom.moveTo(width < frameWidth ? (frameWidth - width) / 2 : frameWidth - width, 0);
}

// 関数: 等倍・原点に戻す。
function resetComicZoom() {
  stopComicInertia();
  comicZoom.zoomAbs(0, 0, 1);
  comicZoom.moveTo(0, 0);
}

// イベント: iPhoneのSafariはtouch-actionだけではページ全体の拡大を止めきれないため、ジェスチャーを止める。
for (const type of ["gesturestart", "gesturechange", "gestureend"]) {
  comic.root.addEventListener(type, (event) => event.preventDefault());
}

// 関数: ダイアログ表示中はボタンを自動で消さず、閉じたら表示して数え直す。
async function withComicControlsPaused(task) {
  // 中央カードの表示は始める前の状態に戻す（右端の縦一列から操作したときにカードを出さない）。
  const card = comicCardOpen();
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.remove("controls-hidden");
  try {
    return await task();
  } finally {
    if (comicState.entry && !comicState.editing) showComicControls(card);
  }
}

// 関数: 表示中の書庫の★の段階をメニューから選ぶ（一覧・RAG検索の★と共有）。
// メニューは見えている★ボタンの下（タップエリアから開いたなど見えなければ画面中央）に出す。
function toggleComicStar() {
  const entry = comicState.entry;
  if (!entry || !comicState.count) return;
  const anchor = [...comic.root.querySelectorAll(".star-toggle")].find(
    (button) => button.getBoundingClientRect().width && !comic.root.classList.contains("controls-hidden"),
  );
  openStarMenu(entry, anchor, () => {
    renderTable();
    if (comicState.entry === entry) renderComicMenu();
  });
}

// 関数: 表示中の書庫の名前を変える。表示中のページはそのまま（展開はファイル番号で引き継がれる）。
async function renameComic() {
  const entry = comicState.entry;
  if (!entry || !comicState.count) return;
  await withComicControlsPaused(async () => {
    elements.renameInput.value = entry.name;
    const dialogPromise = showDialog(elements.renameDialog);
    const dot = entry.name.lastIndexOf(".");
    elements.renameInput.focus();
    elements.renameInput.setSelectionRange(0, dot > 0 ? dot : entry.name.length);
    const answer = await dialogPromise;
    const newName = elements.renameInput.value.trim();
    if (answer !== "ok" || !newName || newName === entry.name) return;
    try {
      const data = await callApi("/api/rename", { path: entry.path, name: newName });
      renameReferenceEntry(entry.path, data.path);
      if (state.checked.delete(entry.path)) state.checked.add(data.path);
      // 名前変更中に閉じられた・別の書庫へ移った場合は表示を変えない。
      if (comicState.entry === entry) {
        comicState.entry = { ...entry, name: newName, path: data.path };
        replaceComicImage(entry.path, comicState.entry);
      }
      await loadView();
      if (comicState.entry?.path === data.path) {
        const renamed = state.entries.find((item) => item.path === data.path);
        if (renamed) {
          replaceComicImage(data.path, renamed);
          comicState.entry = renamed;
        }
        renderComicMenu();
      }
      showStatus(`「${entry.name}」を「${newName}」に変更しました`);
    } catch (error) {
      showStatus(error.message, true);
      alert(error.message);
    }
  });
}

// 関数: 表示中の書庫を宛先へコピー・移動する。移動したら削除と同じく次の書庫（末尾なら前）を開き、なければ閉じる。
async function transferComic(mode) {
  const entry = comicState.entry;
  if (!entry) return;
  await withComicControlsPaused(async () => {
    // 移動前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    const done = await transferEntries([entry.path], mode);
    if (mode !== "move" || !done?.length || comicState.entry !== entry) {
      if (comicState.entry) renderComicMenu();
      return;
    }
    // 次の項目（種類を問わない）を合ったビュワーで開く。
    const target = targetPath && state.entries.find((item) => item.path === targetPath);
    if (target) showContent(target);
    else closeComic();
  });
}

// 関数: 表示中の書庫を削除する。成功したら閉じずに次の書庫（末尾なら前）を開き、なければ閉じる。
async function deleteComic() {
  const entry = comicState.entry;
  if (!entry || entry.operationStatus) return;
  const grouping = state.similarGroups;
  await withComicControlsPaused(async () => {
    elements.confirmMessage.textContent = `「${entry.name}」を完全に削除します。元に戻せません。`;
    elements.confirmList.replaceChildren();
    if ((await showDialog(elements.confirmDialog)) !== "ok") return;
    if (entry.operationStatus) return;
    // 削除前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    try {
      const data = await callApi("/api/delete", { paths: [entry.path] });
      if (!data.results[0].ok) throw new Error(data.results[0].error);
      state.checked.delete(entry.path);
      await refreshAfterFileOperation(grouping, data.results, "削除");
      showStatus(`「${entry.name}」を削除しました`);
      // 削除中に✖で閉じられた・別の書庫へ移った場合は何もしない。
      if (comicState.entry !== entry) return;
      // 次の項目（種類を問わない）を合ったビュワーで開く。
      const target = targetPath && state.entries.find((item) => item.path === targetPath);
      if (target) showContent(target);
      else closeComic();
    } catch (error) {
      showStatus(error.message, true);
      alert(error.message);
    }
  });
}

// ===== ページ選択（小さい画像を1列に並べ、タップでそのページへ飛ぶ） =====

// 定数: 画面に入りそうになったページ選択の小画像を読み込む監視（一覧の中のスクロールが基準）。
const comicPickerObserver = new IntersectionObserver(
  (records) => {
    for (const record of records) {
      if (!record.isIntersecting) continue;
      const image = record.target;
      image.src = image.dataset.src;
      comicPickerObserver.unobserve(image);
    }
  },
  { root: comic.pickerList, rootMargin: "400px" },
);

// 関数: ページ選択を開く。今のページを強調してそこへスクロールし、左上に「今のページ / 全ページ数」を出す。
function openComicPicker() {
  const { count } = comicState;
  if (!count || comicState.images) return; // 画像は1枚ずつ表示するのでページ選択はない
  comicState.picking = true;
  hideComicControls();
  const current = comicShownPages.length ? comicShownPages : [comicState.index];
  comic.pickerCount.textContent = `${current.map((page) => page + 1).join("-")} / ${count}`;
  const fragment = document.createDocumentFragment();
  let currentItem = null;
  for (let page = 0; page < count; page += 1) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "comic-picker-item";
    item.dataset.page = String(page);
    const image = document.createElement("img");
    image.alt = `${page + 1}ページ`;
    image.decoding = "async";
    image.dataset.src = comicPageUrl(page, false, true);
    const label = document.createElement("span");
    label.className = "comic-picker-number";
    label.textContent = String(page + 1);
    item.append(image, label);
    if (current.includes(page)) {
      item.classList.add("current");
      currentItem ||= item;
    }
    fragment.append(item);
  }
  comic.pickerList.replaceChildren(fragment);
  comic.picker.hidden = false;
  comic.pickerList.querySelectorAll("img").forEach((image) => comicPickerObserver.observe(image));
  currentItem?.scrollIntoView({ block: "center", inline: "center" });
}

// 関数: ページ選択を閉じる（小画像は捨ててメモリを空ける）。
function closeComicPicker() {
  comicState.picking = false;
  stopPickerInertia();
  pickerDrag = null;
  comicPickerObserver.disconnect();
  comic.picker.hidden = true;
  comic.pickerList.replaceChildren();
}

// 関数: 指定ページへ飛ぶ。見開きでは、そのページを含む組の先頭から表示する。
function jumpComicPage(page) {
  const start = page > 0 && comicGroup(page - 1).length === 2 ? page - 1 : page;
  comicState.index = start;
  closeComicPicker();
  renderComic();
}

// イベント: 小画像のタップでそのページへ飛び、✖で閉じる。
comic.pickerList.addEventListener("click", (event) => {
  const item = event.target.closest(".comic-picker-item");
  if (item) jumpComicPage(Number(item.dataset.page));
});
comic.pickerClose.addEventListener("click", closeComicPicker);

// ===== PCのページ選択: ホイールで左右スクロール、ドラッグで慣性つきスクロール（スマホは標準のスクロール） =====

// 定数: ドラッグとみなす移動量（px）、慣性の減衰（1ミリ秒あたりの残り率）と止める速さ（px/ミリ秒）、速さを測る直近の時間（ミリ秒）。
const PICKER_DRAG_THRESHOLD = 6;
const PICKER_FRICTION = 0.997;
const PICKER_MIN_SPEED = 0.02;
const PICKER_VELOCITY_WINDOW = 100;
// 状態: ドラッグ中の情報・慣性の描画要求・ドラッグ直後のクリックを止めるか。
let pickerDrag = null;
let pickerInertiaFrame = 0;
let pickerSuppressClick = false;

// 関数: 慣性スクロールを止める。
function stopPickerInertia() {
  cancelAnimationFrame(pickerInertiaFrame);
  pickerInertiaFrame = 0;
}

// 関数: 離したときの速さ（px/ミリ秒）で動かし続け、徐々に減速して止める。
function startPickerInertia(velocityX, velocityY) {
  stopPickerInertia();
  let vx = velocityX;
  let vy = velocityY;
  let last = performance.now();
  const step = (now) => {
    const elapsed = Math.min(50, now - last);
    last = now;
    comic.pickerList.scrollLeft -= vx * elapsed;
    comic.pickerList.scrollTop -= vy * elapsed;
    const decay = Math.pow(PICKER_FRICTION, elapsed);
    vx *= decay;
    vy *= decay;
    if (Math.hypot(vx, vy) < PICKER_MIN_SPEED) {
      pickerInertiaFrame = 0;
      return;
    }
    pickerInertiaFrame = requestAnimationFrame(step);
  };
  pickerInertiaFrame = requestAnimationFrame(step);
}

// イベント: ホイールを下へ回すと列が左から右へ流れ、左から先のページが現れる（横にはみ出すときだけ）。
comic.pickerList.addEventListener(
  "wheel",
  (event) => {
    if (IS_TOUCH) return;
    const list = comic.pickerList;
    if (list.scrollWidth <= list.clientWidth + 1) return; // 縦1列のときは標準の上下スクロール
    event.preventDefault();
    stopPickerInertia();
    const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaMode === 2 ? event.deltaY * list.clientWidth : event.deltaY;
    list.scrollLeft -= delta + event.deltaX;
  },
  { passive: false },
);

// イベント: マウスの左ボタンでつかんで動かす（6px以上動いたらドラッグ扱い、離した速さで慣性を続ける）。
comic.pickerList.addEventListener("pointerdown", (event) => {
  if (event.pointerType !== "mouse" || event.button !== 0) return;
  stopPickerInertia();
  pickerSuppressClick = false;
  pickerDrag = {
    id: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    scrollLeft: comic.pickerList.scrollLeft,
    scrollTop: comic.pickerList.scrollTop,
    moving: false,
    samples: [{ x: event.clientX, y: event.clientY, time: performance.now() }],
  };
});
comic.pickerList.addEventListener("pointermove", (event) => {
  if (!pickerDrag || event.pointerId !== pickerDrag.id) return;
  const dx = event.clientX - pickerDrag.startX;
  const dy = event.clientY - pickerDrag.startY;
  if (!pickerDrag.moving) {
    if (Math.hypot(dx, dy) < PICKER_DRAG_THRESHOLD) return;
    pickerDrag.moving = true;
    comic.pickerList.setPointerCapture(event.pointerId);
    comic.pickerList.classList.add("dragging");
  }
  comic.pickerList.scrollLeft = pickerDrag.scrollLeft - dx;
  comic.pickerList.scrollTop = pickerDrag.scrollTop - dy;
  const now = performance.now();
  pickerDrag.samples.push({ x: event.clientX, y: event.clientY, time: now });
  while (pickerDrag.samples.length > 2 && now - pickerDrag.samples[0].time > PICKER_VELOCITY_WINDOW) pickerDrag.samples.shift();
});

// 関数: ドラッグを終える。動かしていたら直後のクリックを止め、直近の速さで慣性を始める。
function endPickerDrag(event) {
  if (!pickerDrag || event.pointerId !== pickerDrag.id) return;
  const drag = pickerDrag;
  pickerDrag = null;
  comic.pickerList.classList.remove("dragging");
  if (!drag.moving) return;
  pickerSuppressClick = event.type === "pointerup";
  const first = drag.samples[0];
  const now = performance.now();
  const elapsed = now - first.time;
  if (event.type === "pointerup" && elapsed > 0 && elapsed <= PICKER_VELOCITY_WINDOW * 2) {
    startPickerInertia((event.clientX - first.x) / elapsed, (event.clientY - first.y) / elapsed);
  }
}
comic.pickerList.addEventListener("pointerup", endPickerDrag);
comic.pickerList.addEventListener("pointercancel", endPickerDrag);

// イベント: ドラッグ直後のクリックではページへ飛ばない（捕捉段階で止める）。画像の標準のドラッグも止める。
comic.pickerList.addEventListener(
  "click",
  (event) => {
    if (!pickerSuppressClick) return;
    pickerSuppressClick = false;
    event.stopPropagation();
    event.preventDefault();
  },
  true,
);
comic.pickerList.addEventListener("dragstart", (event) => event.preventDefault());

// 状態: タップエリア設定で編集中の向きと内容。
let tapEditor = { orientation: "portrait", area: null };

// 関数: タップエリア設定を開く（表示中のページの上に半透明で重ねる）。
function openTapEditor() {
  comicState.editing = true;
  hideComicControls();
  comic.editor.hidden = false;
  renderTapEditor();
}

// 関数: タップエリア設定を閉じてビュワーへ戻る（変更はその都度保存済み）。
function closeTapEditor() {
  comicState.editing = false;
  comic.editor.hidden = true;
  comic.editor.querySelectorAll(".tap-line, .tap-cell").forEach((element) => element.remove());
  showComicControls();
}

// 関数: 線4本と9エリアのコンボボックスを、今の向きの設定で描き直す。
function renderTapEditor() {
  const orientation = comicOrientation();
  const area = clampTapArea(loadTapArea(orientation));
  tapEditor = { orientation, area };
  comic.editor.querySelectorAll(".tap-line, .tap-cell").forEach((element) => element.remove());
  const actions = tapAreaActions();
  // 9エリアそれぞれにコンボボックスを置く。真ん中はメニューで固定。
  for (let index = 0; index < 9; index += 1) {
    const cell = document.createElement("div");
    cell.className = "tap-cell";
    cell.dataset.index = String(index);
    const select = document.createElement("select");
    select.setAttribute("aria-label", `エリア${index + 1}の機能`);
    for (const action of actions) select.add(new Option(action.label, action.id));
    select.value = area.cells[index];
    select.disabled = index === TAP_AREA_CENTER;
    select.addEventListener("change", () => {
      tapEditor.area.cells[index] = select.value;
      saveTapArea(tapEditor.orientation, tapEditor.area);
    });
    cell.append(select);
    comic.editor.append(cell);
  }
  // 線: 青＝左・赤＝右（縦線）、紫＝上・緑＝下（横線）。
  for (const key of ["x1", "x2", "y1", "y2"]) {
    const line = document.createElement("div");
    line.className = `tap-line tap-line-${key}`;
    line.addEventListener("pointerdown", (event) => startTapLineDrag(event, key, line));
    comic.editor.append(line);
  }
  layoutTapEditor();
}

// 関数: 線とエリアを今の割合の位置へ置く。
function layoutTapEditor() {
  const { x1, x2, y1, y2 } = tapEditor.area;
  const columns = [0, x1, x2, 1];
  const rows = [0, y1, y2, 1];
  comic.editor.querySelectorAll(".tap-cell").forEach((cell) => {
    const index = Number(cell.dataset.index);
    const column = index % 3;
    const row = Math.floor(index / 3);
    Object.assign(cell.style, {
      left: `${columns[column] * 100}%`,
      width: `${(columns[column + 1] - columns[column]) * 100}%`,
      top: `${rows[row] * 100}%`,
      height: `${(rows[row + 1] - rows[row]) * 100}%`,
    });
  });
  for (const key of ["x1", "x2", "y1", "y2"]) {
    const line = comic.editor.querySelector(`.tap-line-${key}`);
    if (key.startsWith("x")) line.style.left = `${tapEditor.area[key] * 100}%`;
    else line.style.top = `${tapEditor.area[key] * 100}%`;
  }
}

// 関数: 線のドラッグを始める（指・マウス共通）。離したら保存する。
function startTapLineDrag(event, key, line) {
  event.preventDefault();
  line.setPointerCapture(event.pointerId);
  const rect = comic.root.getBoundingClientRect();
  const move = (moveEvent) => {
    const ratio = key.startsWith("x")
      ? (moveEvent.clientX - rect.left) / rect.width
      : (moveEvent.clientY - rect.top) / rect.height;
    // 動かす線だけを変え、反対側の線は動かさずに最小間隔の範囲へ収める。
    const area = tapEditor.area;
    const minX = Math.min(TAP_AREA_MIN_WIDTH / rect.width, 1 / 3);
    const minY = Math.min(TAP_AREA_MIN_HEIGHT / rect.height, 1 / 3);
    if (key === "x1") area.x1 = Math.min(Math.max(ratio, minX), area.x2 - minX);
    if (key === "x2") area.x2 = Math.min(Math.max(ratio, area.x1 + minX), 1 - minX);
    if (key === "y1") area.y1 = Math.min(Math.max(ratio, minY), area.y2 - minY);
    if (key === "y2") area.y2 = Math.min(Math.max(ratio, area.y1 + minY), 1 - minY);
    layoutTapEditor();
  };
  const end = () => {
    line.removeEventListener("pointermove", move);
    line.removeEventListener("pointerup", end);
    line.removeEventListener("pointercancel", end);
    saveTapArea(tapEditor.orientation, tapEditor.area);
  };
  line.addEventListener("pointermove", move);
  line.addEventListener("pointerup", end);
  line.addEventListener("pointercancel", end);
}

// イベント: タップエリア設定の✖でビュワーへ戻る。
comic.editorClose.addEventListener("click", closeTapEditor);

// 定数: タップとみなす押している時間の上限（ミリ秒）。
const COMIC_TAP_MAX_DURATION = 500;
// 定数: タッチのタップを、touchendが来なかったときに実行するまでの待ち時間（ミリ秒）。
const COMIC_TAP_FALLBACK_DELAY = 100;
// 状態: 押している指・マウスの番号（2本目が来たらピンチなのでタップにしない）と、touchend待ちのタップ。
const comicActivePointers = new Set();
let comicPendingTap = null;

// 関数: touchend待ちのタップを実行する（予備のタイマーも止める）。
function flushComicPendingTap() {
  const pending = comicPendingTap;
  if (!pending) return false;
  comicPendingTap = null;
  clearTimeout(pending.timer);
  runComicTap(pending.x, pending.y);
  return true;
}

// 関数: 画面上の位置に割り当てたタップエリアの機能を実行する。
function runComicTap(clientX, clientY) {
  // メニュー表示中のタップ（カード・ボタン以外）はメニューを消すだけにする。
  // PCはマウスを動かすだけで右端の縦一列などが出るので、中央カードを出しているときだけ消すだけにする。
  if (comicCardOpen()) {
    hideComicControls();
    return;
  }
  const rect = comic.root.getBoundingClientRect();
  const fx = (clientX - rect.left) / rect.width;
  const fy = (clientY - rect.top) / rect.height;
  const area = loadTapArea(comicOrientation());
  const id = area.cells[tapAreaIndex(area, fx, fy)];
  const action = tapAreaActions().find((item) => item.id === id);
  if (!action) return;
  // タップエリアの機能（次・前ページ・見開き・フィットなど）ではメニューを出さない。
  // これで次・前の画像・書庫へ移ったときも出さない（メニューエリアのタップは toggleComicControls が出す）。
  comicTapQuiet = action.id !== "menu";
  try {
    action.run();
  } finally {
    comicTapQuiet = false;
  }
}

// イベント: 押した位置・時刻を記録する
// （panzoomはこの直後のtouchstart・mousedownで慣性を止め、押下の伝わりも止めるため捕捉段階で受ける）。
comic.pages.addEventListener(
  "pointerdown",
  (event) => {
    // マウスは左ボタンだけタップとして扱う（右ボタン＋ホイールの拡大後に離してもページを送らない）。
    if (event.pointerType === "mouse" && event.button !== 0) return;
    comicActivePointers.add(event.pointerId);
    if (comicActivePointers.size > 1) {
      if (comicPointerStart) comicPointerStart.multi = true;
    } else {
      comicPointerStart = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        time: performance.now(),
        multi: false,
      };
    }
    comicInertia = false;
  },
  true,
);

// イベント: 離した瞬間にタップを判定して、すぐ実行する（clickを待つとスマホでは遅れるため）。
// 1本指・移動10px未満・0.5秒未満の場合をタップとする（慣性で動いている途中のタップも、慣性を止めて実行する）。
comic.pages.addEventListener(
  "pointerup",
  (event) => {
    comicActivePointers.delete(event.pointerId);
    const start = comicPointerStart;
    if (!start || start.id !== event.pointerId) return;
    comicPointerStart = null;
    if (start.multi || comicState.editing || !comicState.count) return;
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) >= COMIC_TAP_MOVE_LIMIT) return;
    if (performance.now() - start.time >= COMIC_TAP_MAX_DURATION) return;
    if (event.pointerType === "mouse") {
      runComicTap(event.clientX, event.clientY);
      return;
    }
    // タッチは直後のtouchendで実行する（画像がまだ画面にあるうちにclickの合成を止めるため）。
    flushComicPendingTap();
    comicPendingTap = {
      x: event.clientX,
      y: event.clientY,
      timer: setTimeout(flushComicPendingTap, COMIC_TAP_FALLBACK_DELAY),
    };
  },
  true,
);

// イベント: 指・マウスの操作が取り消されたら記録を捨てる。
comic.pages.addEventListener(
  "pointercancel",
  (event) => {
    comicActivePointers.delete(event.pointerId);
    if (comicPointerStart?.id === event.pointerId) comicPointerStart = null;
  },
  true,
);

// イベント: タップと判定したタッチは、続いて合成されるclickを止めてから実行する
// （閉じた後の一覧や、開いた削除確認のボタンにclickが当たるのを防ぐ）。
comic.pages.addEventListener(
  "touchend",
  (event) => {
    if (!comicPendingTap) return;
    event.preventDefault();
    flushComicPendingTap();
  },
  { capture: true, passive: false },
);

// イベント: clickではタップを処理しない（pointerup・touchendで処理済み）。
comic.pages.addEventListener("click", () => {});

// イベント: PCはマウスを動かしたら右端の縦一列・左上・⏮⏭を出して3秒を数え直す（動画プレビューと同じ）。
// 中央カードの表示は変えない（メニューエリアのクリックで出す）。設定・ページ選択の表示中は除く。
comic.root.addEventListener("pointermove", (event) => {
  if (!comicState.entry || comicState.editing || comicState.picking || event.pointerType !== "mouse") return;
  showComicControls(false);
});

// イベント: マウスの戻る・進むボタンで、書庫は前・次のページ、画像は前・次のコンテンツへ移る（ブラウザの戻る・進むは止める）。
for (const type of ["mousedown", "mouseup", "auxclick"]) {
  window.addEventListener(
    type,
    (event) => {
      const step = mouseSideButtonStep(event);
      if (!step || !comicState.entry || comicState.editing || comicState.picking) return;
      event.preventDefault();
      event.stopPropagation();
      if (type !== "mouseup" || document.querySelector("dialog[open]")) return;
      if (comicState.images) moveContent(step);
      else moveComic(step);
    },
    true,
  );
}

// 状態: PCで右ボタンを押しているか・右ボタン＋ホイールで拡大したか（離したときの右クリックメニューを止める）。
let comicRightDown = false;
let comicRightWheelUsed = false;

// イベント: 右ボタンの押下・解放を記録する。
comic.root.addEventListener("mousedown", (event) => {
  if (event.button !== 2) return;
  comicRightDown = true;
  comicRightWheelUsed = false;
});
window.addEventListener("mouseup", (event) => {
  if (event.button === 2) comicRightDown = false;
});
window.addEventListener("blur", () => (comicRightDown = false));

// イベント: 右ボタン＋ホイールで拡大した後は、右クリックメニューを出さない。
comic.root.addEventListener("contextmenu", (event) => {
  if (!comicRightWheelUsed) return;
  event.preventDefault();
  comicRightWheelUsed = false;
});

// 関数: ホイールの回転量をpxにそろえる（行・ページ単位の環境もあるため）。
function wheelPixels(event) {
  if (event.deltaMode === 1) return event.deltaY * 16;
  if (event.deltaMode === 2) return event.deltaY * comic.pages.clientHeight;
  return event.deltaY;
}

// イベント: PCのホイール。右ボタンを押しながらならカーソル位置を中心に拡大・縮小（等倍〜4倍）、
// 押していなければ画像が縦にはみ出すときだけ上下に動かす（収まっているときは何もしない）。
comic.pages.addEventListener(
  "wheel",
  (event) => {
    if (IS_TOUCH || !comicState.entry || comicState.editing) return;
    event.preventDefault();
    const delta = wheelPixels(event);
    if (!delta) return;
    stopComicInertia();
    // 右ボタン＋ホイール、またはCtrl＋ホイールで拡大縮小する（Ctrlのときはブラウザのページ拡大を止める）。
    if (comicRightDown || event.ctrlKey) {
      const rect = comic.pages.getBoundingClientRect();
      comicZoom.zoomTo(event.clientX - rect.left, event.clientY - rect.top, Math.exp(-delta * 0.0015));
      if (comicRightDown) comicRightWheelUsed = true;
      return;
    }
    const transform = comicZoom.getTransform();
    const frameHeight = comic.pages.clientHeight;
    const height = comic.stage.offsetHeight * transform.scale;
    if (height <= frameHeight + 0.5) return;
    const y = Math.min(0, Math.max(frameHeight - height, transform.y - delta));
    comicZoom.moveTo(transform.x, y);
  },
  { passive: false },
);

// イベント: PCのキー操作（動画プレビューに合わせる）。Shift＋←→・Shift＋A/Dで前・次のコンテンツ、
// 書庫の←→・A/Dはページ送り（右綴じなので←・Aで次）、画像の←→・A/Dは前・次のコンテンツ（←・Aで前）、Escで閉じる（設定中は設定を閉じる）。
document.addEventListener("keydown", (event) => {
  if (!comicState.entry || document.querySelector("dialog[open]") || !elements.destMenu.hidden) return;
  if (event.key === "Escape") {
    event.preventDefault();
    if (comicState.picking) closeComicPicker();
    else if (comicState.editing) closeTapEditor();
    else closeComic();
    return;
  }
  if (comicState.editing || comicState.picking) return;
  const step = overlayKeyStep(event);
  if (!step) return;
  event.preventDefault();
  if (event.shiftKey || comicState.images) moveContent(step);
  else moveComic(-step);
});

// 定数: エクスプローラー内の履歴の最大位置を残す場所（タブごと）。
const HISTORY_MAX_KEY = "explorer-history-max";

// 関数: エクスプローラー内の履歴の最大位置を返す。
function historyMaxIndex() {
  try {
    return Number(sessionStorage.getItem(HISTORY_MAX_KEY)) || 0;
  } catch {
    return state.historyIndex;
  }
}

// 関数: エクスプローラー内の履歴の最大位置を記録する（新しく移ると、その先の進む履歴は無くなる）。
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

// 定数: 大きな類似グループ結果をブラウザーに保存するデータベースとストア。
const SIMILAR_GROUPS_DB = "delver-similar-groups";
const SIMILAR_GROUPS_STORE = "results";

// 状態: 検索直後に、履歴の移動先へ渡すグループ結果。
let pendingSimilarGroups = null;

// 関数: IndexedDBの読み書きを行い、確定後に結果を返す。
function withSimilarGroupsStore(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(SIMILAR_GROUPS_DB, 1);
    open.onupgradeneeded = () => open.result.createObjectStore(SIMILAR_GROUPS_STORE);
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      try {
        const transaction = db.transaction(SIMILAR_GROUPS_STORE, mode);
        transaction.onabort = () => {
          db.close();
          reject(transaction.error ?? new Error("類似グループの読み書きが中断されました"));
        };
        let readResult;
        try {
          readResult = action(transaction.objectStore(SIMILAR_GROUPS_STORE));
        } catch (error) {
          transaction.abort();
          throw error;
        }
        transaction.oncomplete = () => {
          db.close();
          resolve(readResult?.());
        };
      } catch (error) {
        db.close();
        reject(error);
      }
    };
  });
}

// 関数: 最新の結果と、操作済みの行の初期状態をまとめて置き換える。
function saveSimilarGroups(result) {
  return withSimilarGroupsStore("readwrite", (store) => {
    store.put(result, "latest");
    store.put({ id: result.id, entries: new Map() }, "processed");
  });
}

// 関数: 結果本体と削除・移動済みの行を同じ時点の状態で読む。
function readSimilarGroups() {
  return withSimilarGroupsStore("readonly", (store) => {
    const latest = store.get("latest");
    const operations = store.get("processed");
    return () => {
      const result = latest.result;
      return result ? {
        result,
        processed: operations.result?.id === result.id ? (operations.result.entries ?? new Map()) : new Map(),
      } : null;
    };
  });
}

// 関数: 一覧本体を読み書きせず、同じ検索結果の操作済みの行だけを追加する。
function saveSimilarGroupOperations(id, entries) {
  return withSimilarGroupsStore("readwrite", (store) => {
    const request = store.get("processed");
    request.onsuccess = () => {
      const operations = request.result;
      if (operations?.id !== id) return;
      for (const entry of entries) operations.entries.set(entry.path, entry);
      store.put(operations, "processed");
    };
  });
}

// 関数: 保存済みの結果を表示し、初回表示に必要なら共有フォルダー名を取得する。
async function loadSimilarGroupsView() {
  const index = state.historyIndex;
  const entering = state.mode !== "similarGroups";
  const pending = pendingSimilarGroups;
  pendingSimilarGroups = null;
  const isCurrent = () => location.hash === SIMILAR_GROUPS_HASH && state.historyIndex === index;
  let saved;
  try {
    saved = pending ? { result: pending, processed: new Map() } : await readSimilarGroups();
    if (!isCurrent()) return;
    await loadRootNames();
  } catch (error) {
    if (isCurrent()) showStatus(`類似グループを開けません: ${error.message}`, true);
  }
  if (!isCurrent()) return;
  state.mode = "similarGroups";
  state.path = SIMILAR_GROUPS_HASH;
  state.checked.clear();
  state.anchor = "";
  state.highlight = "";
  state.renderLimit = 0;
  if (saved) {
    const { result, processed } = saved;
    state.lastFolderPath = result.folderPath;
    state.similarGroups = { ...result, hash: SIMILAR_GROUPS_HASH, processed, refreshVersion: 0 };
    if (pending && entering && index > 0) history.replaceState({ ...history.state, similarGroupsFrom: result.originHash }, "");
    renderSimilarGroups(result.groups.flat());
  } else {
    state.similarGroups = null;
    state.entries = [];
    renderBreadcrumb();
    renderSearchTabs();
    renderTable();
    if (saved === null) showStatus("このブラウザーに保存された類似グループはありません");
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

// 関数: 現在のグループにあるパスだけを再取得し、別の画面へ移った場合は結果を捨てる。
async function refreshSimilarGroups(grouping) {
  const paths = grouping.groups.flat().map((entry) => entry.path).filter((path) => !grouping.processed.has(path));
  const entries = [];
  const version = ++grouping.refreshVersion;
  const isActive = () => state.similarGroups === grouping && location.hash === grouping.hash && grouping.refreshVersion === version;
  try {
    for (let offset = 0; offset < paths.length; offset += GROUP_REFRESH_BATCH) {
      const data = await callApi("/api/search/group-entries", { paths: paths.slice(offset, offset + GROUP_REFRESH_BATCH) });
      if (!isActive()) return;
      for (const entry of data.entries) entries.push(entry);
      if (data.star_error) showStatus(`★を読み込めません: ${data.star_error}`, true);
    }
    if (!isActive()) return;
    renderSimilarGroups(entries);
  } catch (error) {
    if (isActive()) showStatus(error.message, true);
  }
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
async function refreshAfterFileOperation(grouping, succeeded, label) {
  if (!grouping) {
    if (succeeded.length) {
      const paths = new Set(succeeded.map((result) => result.path));
      updateReferenceEntries((entries) => entries.filter((entry) => !paths.has(entry.path)));
    }
    if (state.similarGroups?.hash !== location.hash) await loadView();
    return;
  }
  if (!succeeded.length) return;
  const changed = new Set(succeeded.map((result) => result.path));
  const status = `${label}済み`;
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
      await saveSimilarGroupOperations(grouping.id, processed);
    } catch (error) {
      showStatus(`類似グループの操作結果を保存できません: ${error.message}`, true);
    }
  }
  if (!isActive && location.hash !== SIMILAR_GROUPS_HASH) await loadView();
}

// 関数: ソートや表示に使う共有フォルダー名を初回だけ読む。
async function loadRootNames() {
  if (state.rootNames.length) return;
  const roots = await callApi("/api/list?path=");
  state.rootNames = roots.entries.map((entry) => entry.name);
}

// 関数: 現在の表示（階層または★一覧）を読み込んで描画する。
async function loadView() {
  closeRowMenu();
  if (location.hash === SIMILAR_GROUPS_HASH) {
    if (pendingSimilarGroups || !state.similarGroups) await loadSimilarGroupsView();
    else await refreshSimilarGroups(state.similarGroups);
    return;
  }
  pendingSimilarGroups = null;
  state.similarGroups = null;
  const { mode, path, search, starLevel } = parseHash();
  try {
    await loadRootNames();
    let data;
    if (mode === "stars") data = { ...(await callApi(`/api/stars?level=${starLevel}`)), path };
    else if (mode === "all") data = { ...(await callApi("/api/all")), path };
    else if (mode === "search") {
      const params = new URLSearchParams({ q: search.q, scope: search.scope });
      data = { ...(await callApi(`/api/search/name?${params}`)), path };
    } else if (mode === "similar") data = { entries: [], path };
    else data = await callApi(`/api/list?path=${encodeURIComponent(path)}`);
    if (mode !== state.mode || path !== state.path) {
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
    if (isSearchMode(mode)) {
      state.search = search;
      // 選んだ検索先と、検索前に開いていたフォルダーを区別する。
      state.lastFolderPath = history.state?.searchOriginFolder ?? (state.lastFolderPath || search.scope);
      state.nameEntries = data.entries;
      state.nameTruncated = Boolean(data.truncated);
      state.contentEntries = [];
      state.contentStatus = "loading";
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
    if (data.star_error) showStatus(`★を読み込めません: ${data.star_error}`, true);
  } catch (error) {
    state.mode = mode;
    state.path = path;
    state.entries = [];
    state.checked.clear();
    if (isSearchMode(mode)) {
      state.search = search;
      state.nameEntries = [];
      state.contentEntries = [];
      // ファイル名検索に失敗しても、内容検索は続ける。
      state.contentStatus = "loading";
    }
    showStatus(error.message, true);
  }
  renderBreadcrumb();
  renderSearchTabs();
  renderTable();
  syncTreeAfterLoad();
  if (isSearchMode(mode)) loadContentResults();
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
    const saved = referenceSearchSnapshot(result);
    state.contentStatus = saved ? "done" : "error";
    state.contentEntries = saved?.entries ?? [];
    refreshSearchEntries();
    if (!saved) showStatus("検索の見本を指定し直してください", true);
    else if (!saved.entries.length) showStatus("一致する項目はありません");
    return;
  }
  const url =
    state.mode === "search"
      ? `/api/search/content?${new URLSearchParams({ q, scope })}`
      : `/api/search/similar?${new URLSearchParams({ path, scope })}`;
  renderSearchTabs();
  // 類似検索はタブを出さないので、検索中であることを知らせる（初回はモデルの読み込みで時間がかかる）。
  if (state.mode === "similar") showStatus("似たものを検索中…");
  let data = null;
  let errorMessage = "";
  try {
    const response = await fetch(url);
    data = await response.json().catch(() => ({}));
    if (!response.ok) errorMessage = data.error || `通信エラー (${response.status})`;
  } catch (error) {
    errorMessage = error.message;
  }
  if (token !== state.searchToken || state.path !== viewPath || state.similarGroups !== null) return;
  if (errorMessage) {
    state.contentStatus = "error";
    showStatus(errorMessage, true);
  } else {
    state.contentStatus = "done";
    state.contentEntries = Array.isArray(data.entries) ? data.entries : [];
  }
  refreshSearchEntries();
  if (!state.nameEntries.length && !state.contentEntries.length && !errorMessage) {
    showStatus("一致する項目はありません");
  }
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
    state.contentStatus === "loading" ? "検索中…" : state.contentStatus === "error" ? "エラー" : String(state.contentEntries.length);
  const nameCount = `${state.nameEntries.length}${state.nameTruncated ? "+" : ""}`;
  const labels = { all: "すべて", name: `ファイル名 ${nameCount}`, content: `内容 ${contentCount}` };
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
    showStatus("宛先を保存できませんでした（このページを開いている間だけ有効）", true);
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
    showStatus("宛先のフォルダーが削除されたため、宛先を解除しました");
  }
}

// 定数: コピー・移動の表示名とAPI。
const TRANSFER_MODES = {
  copy: { label: "コピー", api: "/api/paste" },
  move: { label: "移動", api: "/api/move" },
};

// 関数: 項目を宛先へコピー・移動する。確認モーダルで選んでから実行し、成功した項目の結果一覧を返す（中止はnull）。
// destinationを渡すと宛先の代わりにそこへ送る（ドラッグ＆ドロップ。宛先の設定は変えない）。
async function transferEntries(paths, mode, destination = state.destination) {
  const { label, api } = TRANSFER_MODES[mode];
  const grouping = state.similarGroups;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return null;
  if (!destination) {
    showStatus("先に宛先のフォルダーを指定してください", true);
    return null;
  }
  elements.transferTitle.textContent = `${label}の確認`;
  elements.transferMessage.textContent = `${paths.length}件を「${displayLocation(destination)}」へ${label}します。`;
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
  showStatus(`${label}中…`);
  try {
    const data = await callApi(api, { sources: paths, destination });
    const succeeded = data.results.filter((result) => result.ok);
    if (mode === "move") {
      for (const result of succeeded) {
        state.checked.delete(result.path);
        followDestination(result.path, result.new_path);
      }
    }
    // フォルダーが増減するのでツリーも読み直す。
    if (succeeded.length) invalidateTree();
    if (mode === "move") await refreshAfterFileOperation(grouping, succeeded, label);
    else await loadView();
    reportResults(data.results, label);
    return succeeded;
  } catch (error) {
    showStatus(error.message, true);
    return null;
  }
}

// 関数: 確認ダイアログを出し、OKなら完全削除する。
async function deleteEntries(paths) {
  const grouping = state.similarGroups;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return;
  elements.confirmMessage.textContent = `${paths.length}件を完全に削除します。元に戻せません。`;
  elements.confirmList.replaceChildren(
    ...paths.map((path) => {
      const item = document.createElement("li");
      item.textContent = state.mode !== "folder" ? displayLocation(path) : lastName(path);
      return item;
    }),
  );
  const answer = await showDialog(elements.confirmDialog);
  if (answer !== "ok") return;
  if (grouping) paths = paths.filter((path) => !grouping.processed.has(path));
  if (!paths.length) return;
  showStatus("削除中…");
  try {
    const data = await callApi("/api/delete", { paths });
    const succeeded = data.results.filter((result) => result.ok);
    // 削除した項目（またはその中）が宛先なら解除する。
    dropDestinationUnder(succeeded.map((result) => result.path));
    invalidateTree();
    await refreshAfterFileOperation(grouping, succeeded, "削除");
    reportResults(data.results, "削除");
  } catch (error) {
    showStatus(error.message, true);
  }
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
    renameReferenceEntry(entry.path, data.path);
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
    showStatus(`「${entry.name}」を「${newName}」に変更しました`);
  } catch (error) {
    showStatus(error.message, true);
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
  state.menuEntry = entry;
  const isRoot = Boolean(entry.is_root);
  elements.rowMenu.querySelector('[data-action="delete"]').disabled = isRoot;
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
  winopen.title = entry.is_dir ? "フォルダーを開く（Windowsのエクスプローラー）" : "エクスプローラーで表示（所在フォルダーで選んだ状態）";
  winopen.querySelector("span").textContent = entry.is_dir ? "Windowsでフォルダーを開く" : "Windowsでファイルを表示";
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
      showStatus("共有フォルダー自体は移動できません", true);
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
  if (button.dataset.action === "copy") transferEntries([entry.path], "copy");
  if (button.dataset.action === "move") transferEntries([entry.path], "move");
  if (button.dataset.action === "delete") deleteEntries([entry.path]);
  if (button.dataset.action === "rename") renameEntry(entry);
  if (button.dataset.action === "similar") {
    // 検索結果からは同じ検索先、通常の一覧では現在のフォルダーを使う。
    navigateSearch(similarHash(entry.path, isSearchMode() ? state.search.scope : state.lastFolderPath));
  }
  if (button.dataset.action === "locate") openLocation(entry);
  if (button.dataset.action === "mkdir") addFolder(entry.path);
  if (button.dataset.action === "winopen") openInWindows(entry.path);
  if (button.dataset.action === "info") showFileInfo(entry);
  if (button.dataset.action === "repair") {
    if (state.menuRepairPaths) startRepairBatch(state.menuRepairPaths, `選んだ${state.menuRepairPaths.length}件`);
    else repairEntry(entry);
  }
});

// 関数: フォルダーの中に名前を入れてフォルダーを作る（名前の変更ダイアログを使い回す）。
// 作った後は移動せず、今の一覧の中に作ったときはその行を強調する。
async function addFolder(parentPath) {
  const title = document.getElementById("rename-title");
  const ok = document.getElementById("rename-ok");
  title.textContent = "フォルダーを追加";
  ok.textContent = "追加";
  elements.renameInput.value = "新しいフォルダー";
  const dialogPromise = showDialog(elements.renameDialog);
  elements.renameInput.focus();
  elements.renameInput.select();
  const answer = await dialogPromise;
  title.textContent = "名前の変更";
  ok.textContent = "変更";
  const name = elements.renameInput.value.trim();
  if (answer !== "ok" || !name) return;
  try {
    const data = await callApi("/api/mkdir", { path: parentPath, name });
    // ツリー全体ではなく親だけ読み直し、親と上位を開いて新しいフォルダーをすぐ見せる。
    tree.children.delete(parentPath);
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
    showStatus(`「${displayLocation(parentPath)}」に「${name}」を追加しました`);
  } catch (error) {
    showStatus(error.message, true);
  }
}

// 関数: フォルダーをPCのWindowsエクスプローラーで開く（ファイルは選んだ状態で所在フォルダーを開く。スマホから押してもPC側で開く）。
async function openInWindows(path) {
  try {
    const data = await callApi("/api/open-windows", { path });
    showStatus(`Windowsのエクスプローラーで開きました: ${data.windows_path}`);
  } catch (error) {
    showStatus(error.message, true);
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
      { label: "フォルダーを追加", disabled: !usable, run: () => addFolder(path) },
      { label: "フォルダーを開く（Windows）", disabled: !usable, run: () => openInWindows(path) },
      { label: "このフォルダーを削除", disabled: !usable || !path.includes("/"), run: () => deleteCurrentFolder() },
    ],
    event.clientX,
    event.clientY,
  );
});

// 定数: 似たものを検索できる（内容を登録できる）拡張子。
const SIMILAR_EXTENSIONS = [
  "txt", "jpg", "jpeg", "png", "gif", "webp", "bmp", "mp4", "mov", "mkv", "avi", "webm", "pdf", "zip", "rar", "7z",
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

// 定数: 新しいタブでファイルをエクスプローラーのビュワーで開くときのURLクエリ名（comicは以前の書庫用）。
const OPEN_ENTRY_QUERY = "open";
const OPEN_COMIC_QUERY = "comic";

// 関数: エクスプローラーのビュワー（コミックビュワー・動画プレビュー）で開く種類か。
function opensInViewer(entry) {
  const extension = entry.name.split(".").pop().toLowerCase();
  return [IMAGE_COMIC_EXTENSIONS, PREVIEW_EXTENSIONS, COMIC_EXTENSIONS].some((list) => list.includes(extension));
}

// 関数: 項目を新しいタブで開く。フォルダーはそのフォルダー、画像・動画・書庫は所在フォルダー＋ビュワー、他はファイル本体。
function openEntryInNewTab(entry) {
  let url;
  if (entry.is_dir) {
    url = `/${pathToHash(entry.path)}`;
  } else if (opensInViewer(entry)) {
    const parent = entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : "";
    url = `/?${new URLSearchParams({ [OPEN_ENTRY_QUERY]: entry.path })}${pathToHash(parent)}`;
  } else {
    url = `/api/file?path=${encodeURIComponent(entry.path)}`;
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
    if (entry && opensInViewer(entry)) openEntry(entry);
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
let searchFiles = [];
let searchDraftReady = false;
let searchDraftHash = "";
let referenceRequest = null;
let latestReferenceSearch = null;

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
    useKeys: elements.searchUseKeys.checked,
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
  elements.searchUseKeys.checked = saved?.useKeys === true;
  elements.searchThreshold.value = typeof saved?.threshold === "string" ? saved.threshold : String(loadSimilarityThreshold());
  elements.searchAdvanced.open = saved?.advanced === true;
  searchDraftHash = saved?.hash ?? "";
  searchDraftReady = true;
}

// 関数: 検索に入る前のフォルダーと、一時アップロードで得た結果を履歴に記録する。
function navigateSearch(hash, snapshot = null) {
  if (location.hash === hash) {
    loadView();
    return;
  }
  const origin = state.lastFolderPath;
  location.hash = hash;
  if (snapshot) latestReferenceSearch = snapshot;
  try {
    history.replaceState({ ...history.state, searchOriginFolder: origin, referenceSearch: snapshot }, "");
  } catch (error) {
    showStatus(`検索結果を履歴に保存できません: ${error.message}`, true);
  }
}

// 関数: 見本の実ファイルではなく、その検索で返った一覧だけを履歴から復元する。
function referenceSearchSnapshot(result) {
  if (latestReferenceSearch?.id === result) return latestReferenceSearch;
  const saved = history.state?.referenceSearch;
  return saved?.id === result ? saved : null;
}

// 関数: 操作で変わった見本検索の一覧だけを履歴に反映する。
function updateReferenceEntries(update) {
  if (state.mode !== "similar" || state.path !== location.hash || !state.search.result) return;
  const saved = referenceSearchSnapshot(state.search.result);
  if (!saved) return;
  latestReferenceSearch = { ...saved, entries: update(saved.entries) };
  try {
    history.replaceState({ ...history.state, referenceSearch: latestReferenceSearch }, "");
  } catch (error) {
    showStatus(`検索結果を履歴に保存できません: ${error.message}`, true);
  }
}

// 関数: 見本検索結果で名前を変えた行に、新しい名前とパスを反映する。
function renameReferenceEntry(oldPath, newPath) {
  updateReferenceEntries((entries) => entries.map((entry) => entry.path === oldPath
    ? { ...entry, path: newPath, name: lastName(newPath), location: parentPath(newPath) } : entry));
}

// 関数: 検索先の名前をボタンに出す。空のパスは共有フォルダーのルート。
function setSearchFolder(path) {
  searchFolder = path;
  const label = path ? displayLocation(path) : "ルート（全共有フォルダー）";
  elements.searchScope.textContent = label;
  elements.searchScope.title = `検索先: ${label}`;
  elements.searchScope.setAttribute("aria-label", elements.searchScope.title);
}

// 関数: 見本を一覧に並べ、個別に取り除けるようにする。
function renderSearchFiles() {
  const files = searchFiles.map((file) => ({ name: file.name, remove: () => {
    searchFiles = searchFiles.filter((item) => item !== file);
  } }));
  if (searchReferencePath) files.unshift({ name: lastName(searchReferencePath), remove: () => { searchReferencePath = ""; } });
  elements.searchFilesList.replaceChildren(...files.map(({ name, remove }) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "外す";
    button.setAttribute("aria-label", `見本から ${name} を外す`);
    button.addEventListener("click", () => { remove(); renderSearchFiles(); });
    item.append(name, button);
    return item;
  }));
  elements.searchFilesList.hidden = files.length === 0;
}

// 関数: ファイル選択・ドロップで渡された見本を今回の一覧に足す。
function addSearchFiles(files) {
  for (const file of files) {
    if (!searchFiles.some((other) => other.name === file.name && other.size === file.size && other.lastModified === file.lastModified)) {
      searchFiles.push(file);
    }
  }
  renderSearchFiles();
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
  renderSearchFiles();
  elements.searchDialog.showModal();
  elements.searchInput.focus();
  elements.searchInput.select();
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
elements.searchFilesInput.addEventListener("change", () => {
  addSearchFiles(elements.searchFilesInput.files);
  elements.searchFilesInput.value = "";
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
  const useKeys = elements.searchUseKeys.checked;
  if (!path && !useKeys && !searchFiles.length) {
    if (!q) return;
    const hash = searchHash(q, scope);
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
    elements.searchProgress.textContent = "しきい値は0以上1以下で入力してください";
    return;
  }
  const form = new FormData();
  form.append("options", JSON.stringify({ q, scope, path, use_keys: useKeys, threshold }));
  for (const file of searchFiles) form.append("files", file);
  const request = new AbortController();
  referenceRequest = request;
  elements.searchSubmit.disabled = true;
  elements.searchProgress.hidden = false;
  elements.searchProgress.textContent = "見本を使って検索中…";
  try {
    const response = await fetch("/api/search/references", { method: "POST", body: form, signal: request.signal });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
    if (request.signal.aborted || !elements.searchDialog.open) return;
    const id = crypto.getRandomValues(new Uint32Array(4)).join("-");
    const hash = SIMILAR_HASH + new URLSearchParams({ scope, q, path, result: id });
    searchDraftHash = hash;
    rememberSearchFolder(scope);
    elements.searchDialog.close();
    navigateSearch(hash, { id, entries: data.entries });
  } catch (error) {
    if (!request.signal.aborted) elements.searchProgress.textContent = error.message;
  } finally {
    if (referenceRequest === request) {
      referenceRequest = null;
      elements.searchSubmit.disabled = false;
    }
  }
});

// イベント: 検索先の選択をツリー、このフォルダー、最近の検索先の順に出す。
elements.searchScope.addEventListener("click", (event) => {
  event.stopPropagation();
  if (!elements.destMenu.hidden && elements.searchDialog.contains(elements.destMenu)) {
    closeDestMenu();
    return;
  }
  const current = state.lastFolderPath;
  const items = [
    { label: "フォルダーから選ぶ…", content: iconLabel("folder_open", "フォルダーから選ぶ…"),
      run: () => openFolderPicker("検索先を選ぶ", null, setSearchFolder) },
    { label: "このフォルダー", pressed: searchFolder === current, run: () => setSearchFolder(current) },
    ...loadSearchFolderHistory().filter((path) => path !== current).map((path) => ({
      label: path ? displayLocation(path) : "ルート（全共有フォルダー）",
      pressed: path === searchFolder,
      run: () => setSearchFolder(path),
    })),
  ];
  const rect = elements.searchScope.getBoundingClientRect();
  openDestMenu(items, rect.left, rect.bottom + 6, { host: elements.searchDialog });
});

// イベント: 検索結果のタブを切り替える。
elements.searchTabs.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-tab]");
  if (!button || !SEARCH_TABS.includes(button.dataset.tab) || button.dataset.tab === state.searchTab) return;
  state.searchTab = button.dataset.tab;
  state.renderLimit = 0;
  refreshSearchEntries();
});

// イベント: メニュー外のクリックやEscで閉じる。
document.addEventListener("click", (event) => {
  if (!elements.rowMenu.hidden && !elements.rowMenu.contains(event.target)) closeRowMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeRowMenu();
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
    showStatus("コピーする項目を選んでください", true);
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
    showStatus("移動する項目を選んでください", true);
    return;
  }
  if (state.entries.some((entry) => entry.is_root && state.checked.has(entry.path))) {
    showStatus("共有フォルダー自体は移動できません", true);
    return;
  }
  openTransferDestinations(button, "move", () => transferEntries(paths, "move"));
});
elements.destinationButton.addEventListener("click", () => {
  // 今のフォルダーを宛先にする。宛先のフォルダーでもう一度押すと解除する。
  if (state.mode !== "folder" || !state.path) return;
  const clear = state.destination === state.path;
  setDestination(clear ? "" : state.path);
  showStatus(clear ? "宛先を解除しました" : `「${displayLocation(state.path)}」を宛先にしました`);
});
// 関数: 宛先メニュー（履歴・サイドバーの右クリック共通）に項目を並べて、指定の位置に出す。
// itemsは { label, pressed, disabled, run } の配列。
// options.gridなら上部★メニューと同じ4列のマス目にする（item.className・item.contentで見た目を変えられる）。
function openDestMenu(items, x, y, options = {}) {
  const menu = elements.destMenu;
  menu.classList.toggle("star-grid", Boolean(options.grid));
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
  if (!options.grid && menu.children.length > DEST_MENU_VISIBLE) {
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
let destMenuSwallowing = false;

// 定数: ファイルに付けられる★・★1〜★10・カギと、解除する☆。
const STAR_LEVEL_CHOICES = [...Array(MAX_STAR_LEVEL + 1).keys(), SEARCH_KEY_LEVEL, null];

// 関数: ★の段階を選ぶメニューを、押したボタンの下（無ければ画面中央）に出す。選んだら設定してafterを呼ぶ。
function openStarMenu(entry, anchor, after) {
  const current = starLevelOf(entry);
  const items = STAR_LEVEL_CHOICES.map((level) => ({
    label: level === null ? "☆（解除）" : level === SEARCH_KEY_LEVEL ? "🗝️（検索の見本）" : starLevelText(level),
    className: "star-level-choice",
    content: level === null ? document.createTextNode("☆") : starSymbol(level),
    pressed: level === current,
    run: async () => {
      if (level === starLevelOf(entry)) return;
      try {
        await setStarLevel(entry, level);
      } catch (error) {
        showStatus(error.message, true);
        // プレビュー・ビュワー表示中は下の表示が見えないので知らせる。
        if (overlayEntry || comicState.entry) alert(error.message);
      }
      after?.();
    },
  }));
  // 開いたクリックが外側のクリックとして閉じないよう、そのクリックの処理が済んでから開く。
  setTimeout(() => {
    const rect = anchor?.getBoundingClientRect();
    if (rect && rect.width) openDestMenu(items, rect.left, rect.bottom + 6, { grid: true });
    else openDestMenu(items, window.innerWidth / 2 - 110, window.innerHeight / 4, { grid: true });
  });
}

// 関数: 開いているポップアップメニューと閉じる関数の組を返す（外側に触れたら閉じる対象）。
function openPopups() {
  return [
    [elements.destMenu, closeDestMenu],
    [elements.bookmarkMenu, closeBookmarkMenu],
    [elements.starLevelMenu, closeStarLevelMenu],
    [elements.toolMenu, () => setToolMenuOpen(false)],
    [elements.rowMenu, closeRowMenu],
  ].filter(([menu]) => !menu.hidden);
}

// イベント: ポップアップメニューの外側に触れたら、閉じるだけにする（下の一覧・ボタン・ページめくりなどに渡さない）。
// iPhoneは余白のタップでclickが出ないため、触れた瞬間（pointerdown）に閉じる。
window.addEventListener(
  "pointerdown",
  (event) => {
    destMenuSwallowing = false;
    const popups = openPopups();
    if (popups.length === 0 || popups.some(([menu]) => menu.contains(event.target))) return;
    popups.forEach(([, close]) => close());
    destMenuSwallowing = true;
    event.stopPropagation();
  },
  true,
);
for (const type of ["pointerup", "mouseup", "touchend"]) {
  window.addEventListener(
    type,
    (event) => {
      if (destMenuSwallowing) event.stopPropagation();
    },
    true,
  );
}
window.addEventListener(
  "click",
  (event) => {
    if (!destMenuSwallowing) return;
    destMenuSwallowing = false;
    event.preventDefault();
    event.stopPropagation();
  },
  true,
);

// 関数: 履歴から選んだフォルダーがあるか確かめて宛先にする。無ければ履歴から外す。宛先にできたらtrue。
async function chooseDestinationFromHistory(path) {
  try {
    const data = await callApi(`/api/locate?path=${encodeURIComponent(displayPath(path))}`);
    if (data.path !== path || !data.is_dir) throw new Error("not a folder");
  } catch {
    removeDestinationHistory([path]);
    showStatus(`見つかりません: ${displayPath(path)}（履歴から外しました）`, true);
    return false;
  }
  setDestination(path);
  showStatus(`「${displayLocation(path)}」を宛先にしました`);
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
    : [{ label: "宛先の履歴はありません", disabled: true }];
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
  const title = mode === "move" ? "移動先を選ぶ" : "コピー先を選ぶ";
  openDestinationHistory(anchor, afterChosen, [
    {
      label: "フォルダーから選ぶ…",
      content: iconLabel("folder_open", "フォルダーから選ぶ…"),
      run: () => openFolderPicker(title, afterChosen),
    },
  ]);
}

// イベント: 旗の長押し（スマホ）・右クリック（PC）で宛先の履歴を出す（旗が薄いときも出す）。
attachSecondaryPress(elements.destinationButton, (button) => openDestinationHistory(button));

// イベント: 宛先メニューの外のクリック・Esc・スクロールで閉じる。
document.addEventListener("click", (event) => {
  if (!elements.destMenu.hidden && !elements.destMenu.contains(event.target)) closeDestMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeDestMenu();
});
window.addEventListener("scroll", closeDestMenu, { passive: true });

// 関数: 今いるフォルダーを確認のうえ中身ごと削除し、親フォルダーへ移る。共有フォルダー自体・最上位・★/ALL/検索では削除しない。
async function deleteCurrentFolder() {
  const path = state.path;
  if (state.mode !== "folder" || !path || !path.includes("/")) {
    showStatus("このフォルダーは削除できません", true);
    return;
  }
  await deleteFolder(path, true);
}

// 関数: 確認してフォルダーを中身ごと削除する。今開いているフォルダー（またはその中）を消したら、消したフォルダーの親へ移る。
// onlyCurrentなら、確認中に別のフォルダーへ移っていたときは何もしない（今のフォルダーを消す操作のため）。
async function deleteFolder(path, onlyCurrent = false) {
  if (!path.includes("/")) {
    showStatus("共有フォルダー自体は削除できません", true);
    return;
  }
  elements.confirmMessage.textContent = `フォルダー「${lastName(path)}」を中身ごと完全に削除します。元に戻せません。`;
  const item = document.createElement("li");
  item.textContent = displayPath(path);
  elements.confirmList.replaceChildren(item);
  const answer = await showDialog(elements.confirmDialog);
  if (answer !== "ok") return;
  if (onlyCurrent && (state.mode !== "folder" || state.path !== path)) return;
  showStatus("削除中…");
  try {
    const data = await callApi("/api/delete", { paths: [path] });
    const result = data.results[0];
    if (!result?.ok) {
      reportResults(data.results, "削除");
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
    showStatus(`フォルダー「${lastName(path)}」を削除しました`);
  } catch (error) {
    showStatus(error.message, true);
  }
}

// イベント: 削除の長押し（スマホ）・右クリック（PC）で今いるフォルダーを削除する（薄いときも動く）。
attachSecondaryPress(elements.deleteButton, () => deleteCurrentFolder());
// イベント: 普通のクリックは選択項目の削除（薄いときは何もしない）。
elements.deleteButton.addEventListener("click", () => {
  if (!isSoftDisabled(elements.deleteButton)) deleteEntries([...state.checked]);
});
elements.starListButton.addEventListener("click", (event) => {
  // ★・1〜10・ALLの選択を出す（もう一度押すと閉じる）。
  event.stopPropagation();
  if (elements.starLevelMenu.hidden) openStarLevelMenu();
  else closeStarLevelMenu();
});

// 定数: 上部★メニューの選択肢（★・1〜10・カギ・全ファイル）。
const STAR_MENU_CHOICES = [...Array(MAX_STAR_LEVEL + 1).keys(), SEARCH_KEY_LEVEL, "all"];

// 関数: ★メニューを作る（初回のみ）。
function buildStarLevelMenu() {
  for (const choice of STAR_MENU_CHOICES) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "star-level-choice";
    button.setAttribute("role", "menuitem");
    button.dataset.choice = String(choice);
    const label = choice === "all" ? "ALL（全ファイル）" : `${starLevelText(choice)}一覧`;
    button.title = label;
    button.setAttribute("aria-label", label);
    if (choice === "all") button.textContent = "ALL";
    else button.append(starSymbol(choice));
    elements.starLevelMenu.append(button);
  }
}

// 関数: ★メニューを★ボタンの下に出す。表示中の一覧の選択肢は押された状態にする。
function openStarLevelMenu() {
  const current = state.mode === "all" ? "all" : state.mode === "stars" ? String(state.starLevel) : "";
  for (const button of elements.starLevelMenu.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.choice === current));
  }
  const menu = elements.starLevelMenu;
  menu.hidden = false;
  const rect = elements.starListButton.getBoundingClientRect();
  const width = menu.offsetWidth;
  menu.style.top = `${rect.bottom + 6}px`;
  menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - width - 8))}px`;
}

// 関数: ★メニューを閉じる。
function closeStarLevelMenu() {
  elements.starLevelMenu.hidden = true;
}

buildStarLevelMenu();
elements.starLevelMenu.addEventListener("click", (event) => {
  event.stopPropagation();
  const button = event.target.closest("button[data-choice]");
  if (!button) return;
  closeStarLevelMenu();
  const choice = button.dataset.choice;
  const folder = history.state?.starFolderPath ?? state.lastFolderPath;
  if (state.mode === "stars" && choice === String(state.starLevel)) {
    location.hash = pathToHash(folder);
    return;
  }
  const hash = choice === "all" ? ALL_HASH : starsHash(Number(choice));
  if (location.hash === hash) return;
  location.hash = hash;
  // ★一覧を再読み込みしても、絞り込みを解除したときの戻り先を使えるようにする。
  history.replaceState({ ...history.state, starFolderPath: folder }, "");
});
document.addEventListener("click", (event) => {
  if (!elements.starLevelMenu.hidden && !elements.starLevelMenu.contains(event.target)) closeStarLevelMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeStarLevelMenu();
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
    throw new Error("このブラウザーではブックマークを保存できません");
  }
  if (!text) return [];
  let list;
  try {
    list = JSON.parse(text);
  } catch {
    throw new Error("ブックマークの保存内容が壊れています");
  }
  if (!Array.isArray(list)) throw new Error("ブックマークの保存内容が壊れています");
  return list.filter((item) => item && typeof item === "object" && typeof item.id === "string");
}

// 関数: ブックマークを保存する。保存できなければエラー。
function saveBookmarks(list) {
  try {
    localStorage.setItem(BOOKMARKS_KEY, JSON.stringify(list));
  } catch {
    throw new Error("ブックマークを保存できませんでした");
  }
}

// 関数: ブックマークの名前を検証する（前後の空白は除く）。
function bookmarkName(value) {
  const name = typeof value === "string" ? value.trim() : "";
  if (!name) throw new Error("ブックマークの名前を入力してください");
  if (name.length > BOOKMARK_NAME_MAX) throw new Error(`ブックマークの名前は${BOOKMARK_NAME_MAX}文字までです`);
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
  if (!target) throw new Error("ブックマークが見つかりません");
  if (body.action === "rename") {
    target.name = bookmarkName(body.name);
    saveBookmarks(bookmarks);
    return target;
  }
  if (body.action === "delete") {
    saveBookmarks(bookmarks.filter((item) => item !== target));
    return {};
  }
  throw new Error("ブックマークの操作が不正です");
}

// 関数: ブックマークの場所の表示名（空は共有フォルダーの一覧）。
function bookmarkPlace(path) {
  return path ? displayPath(path) : "共有フォルダーの一覧";
}

// 関数: ブックマークのダイアログを出す。名前だけ編集でき、フォルダー・選択・強調は表示のみ。
// 戻り値は { action: "ok" | "delete" | "cancel", name }。
async function showBookmarkDialog({ title, name, path, checked, highlight, okLabel, deletable }) {
  elements.bookmarkTitle.textContent = title;
  elements.bookmarkName.value = name;
  elements.bookmarkOk.textContent = okLabel;
  elements.bookmarkDelete.hidden = !deletable;
  const rows = [
    ["フォルダー", bookmarkPlace(path)],
    ["選択", checked.length ? `${checked.length}件: ${checked.map(lastName).join("、")}` : "なし"],
    ["強調", highlight ? lastName(highlight) : "なし"],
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
    title: "ブックマークを追加",
    name: path ? lastName(path) : "共有フォルダー",
    path,
    checked,
    highlight,
    okLabel: "追加",
    deletable: false,
  });
  if (answer.action !== "ok") return;
  try {
    updateBookmarks({ action: "add", name: answer.name, path, checked, highlight });
    showStatus(`ブックマーク「${answer.name}」を追加しました`);
  } catch (error) {
    showStatus(error.message, true);
  }
}

// 関数: ブックマークの名前を変える・削除する（右クリック・長押し）。
async function editBookmark(bookmark) {
  const answer = await showBookmarkDialog({
    title: "ブックマークの編集",
    name: bookmark.name,
    path: bookmark.path,
    checked: bookmark.checked || [],
    highlight: bookmark.highlight || "",
    okLabel: "保存",
    deletable: true,
  });
  try {
    if (answer.action === "ok" && answer.name !== bookmark.name) {
      updateBookmarks({ action: "rename", id: bookmark.id, name: answer.name });
      showStatus(`ブックマークの名前を「${answer.name}」にしました`);
    } else if (answer.action === "delete") {
      elements.confirmMessage.textContent = `ブックマーク「${bookmark.name}」を削除します（フォルダーやファイルは消えません）。`;
      elements.confirmList.replaceChildren();
      if ((await showDialog(elements.confirmDialog)) !== "ok") return;
      updateBookmarks({ action: "delete", id: bookmark.id });
      showStatus(`ブックマーク「${bookmark.name}」を削除しました`);
    }
  } catch (error) {
    showStatus(error.message, true);
  }
}

// 関数: ブックマークのフォルダーへ移り、読み込み後に選択と強調を戻す。フォルダーが無ければ移らない。
async function openBookmark(bookmark) {
  if (bookmark.path) {
    try {
      const data = await callApi(`/api/locate?path=${encodeURIComponent(displayPath(bookmark.path))}`);
      if (data.path !== bookmark.path || !data.is_dir) throw new Error("not a folder");
    } catch {
      showStatus(`見つかりません: ${bookmarkPlace(bookmark.path)}`, true);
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
    showStatus(`ブックマークを読み込めません: ${error.message}`, true);
    return;
  }
  const add = bookmarkMenuItem("＋ 新規追加", "今のフォルダー・選択・強調をブックマークに追加");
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
// イベント: メニューの外のクリック・Escで閉じる。
document.addEventListener("click", (event) => {
  if (!elements.bookmarkMenu.hidden && !elements.bookmarkMenu.contains(event.target)) closeBookmarkMenu();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeBookmarkMenu();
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
    if (isSearchMode()) state.searchSorted = true;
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
// 状態: 同期の完了待ちタイマー。
let syncPollTimer = null;

// 関数: ⋮メニューを開閉する。
function setToolMenuOpen(open) {
  elements.toolMenu.hidden = !open;
  elements.toolMenuButton.setAttribute("aria-expanded", String(open));
}

// 関数: 同期の実行中表示を切り替える（実行中は押せない）。
function setSyncRunning(running) {
  elements.syncButton.disabled = running;
  elements.syncButton.textContent = running ? "同期中…" : "同期";
  syncRunning = running;
  updateBackgroundSpinner();
}

// 状態: 同期・RAG登録それぞれが実行中か（どちらかの間はツールバーのスピナーを出す）。
let syncRunning = false;
let ragRunning = false;
// 状態: 一括修復・一括分割の実行中か。
let repairRunning = false;
let splitRunning = false;
// 定数: 修復・分割の処理中に断るときの文言（サーバーと同じ）。
const BUSY_MESSAGE = "処理中です（修復・分割）。終わってからやり直してください";

// 関数: ツールバーの小さなスピナーを、同期・RAG登録・一括修復・一括分割の実行中に合わせて出し消しする。
function updateBackgroundSpinner() {
  const spinnerElement = document.getElementById("sync-spinner");
  spinnerElement.hidden = !(syncRunning || ragRunning || repairRunning || splitRunning);
  spinnerElement.title = [syncRunning && "同期中", ragRunning && "RAG登録中", repairRunning && "修復中", splitRunning && "分割中"]
    .filter(Boolean)
    .join("・");
}

// 関数: 同期の結果を✖で閉じるまで残る表示で出す（ほかの表示はこの下に出る）。
function showSyncToast(message, isError = false) {
  elements.syncToastMessage.textContent = message;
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

// 関数: 同期の結果を知らせる（読めないフォルダーがあればエラー色）。
function showSyncResult(data) {
  if (data.error) {
    showSyncToast(`同期に失敗しました: ${data.error}`, true);
    return;
  }
  const result = data.result || {};
  const changes = result.added || result.changed || result.removed
    ? `追加${result.added}・更新${result.changed}・削除${result.removed}` : "変更なし";
  const failed = result.walk_errors ? `（読めないフォルダー${result.walk_errors}件）` : "";
  const rag = result.rag?.result;
  const ragError = result.rag?.error;
  const registration = ragError ? `／RAG登録失敗: ${ragError}` : rag
    ? `／RAG 新規${rag.indexed}・再利用${rag.reused}・解除${rag.removed}・失敗${rag.failed}` : "";
  showSyncToast(`同期完了: ${changes}${failed}${registration}`, Boolean(result.walk_errors || ragError || rag?.failed));
}

// 関数: 同期の状態を取得する（待ち中の問い合わせは画面を操作中表示にしない）。
async function fetchSyncState(method = "GET") {
  const response = await fetch("/api/sync", { method });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
  return data;
}

// 関数: 同期の完了を待ち、終わったら結果を出して今の一覧を読み直す。
function waitSync(ledgerRefreshed = false) {
  clearTimeout(syncPollTimer);
  syncPollTimer = setTimeout(async () => {
    let data;
    try {
      data = await fetchSyncState();
    } catch (error) {
      setSyncRunning(false);
      showSyncToast(`同期に失敗しました: ${error.message}`, true);
      return;
    }
    if (data.running) {
      if (data.registering && !ledgerRefreshed) {
        elements.syncButton.textContent = "同期後のRAG登録中…";
        loadView();
      }
      waitSync(ledgerRefreshed || data.registering);
      return;
    }
    setSyncRunning(false);
    showSyncResult(data);
    loadView();
  }, SYNC_POLL_INTERVAL);
}

// ===== ⋮メニュー（RAG登録） =====

// 状態: RAG登録の完了待ちタイマー。
let ragPollTimer = null;

// 関数: RAG登録の実行中表示（進み具合付き）を切り替える。
function setRagRunning(running, progress = null) {
  ragRunning = running;
  elements.ragIndexButton.disabled = running;
  const count = progress && progress.total ? ` ${progress.done}/${progress.total}` : "";
  elements.ragIndexButton.textContent = running ? `RAG登録中…${count}` : "RAG登録";
  updateBackgroundSpinner();
}

// 関数: RAG登録の結果を知らせる（失敗があればエラー色）。
function showRagResult(data) {
  if (data.error) {
    showSyncToast(`RAG登録に失敗しました: ${data.error}`, true);
    return;
  }
  const result = data.result || {};
  const first = (result.errors || [])[0];
  const detail = first ? `（例: ${first.path.split(/[\\/]/).pop()}: ${first.error}）` : "";
  showSyncToast(
    `RAG登録完了: 新規${result.indexed || 0}・再利用${result.reused || 0}・失敗${result.failed || 0}・解除${result.removed || 0}${detail}`,
    Boolean(result.failed),
  );
}

// 関数: RAG登録の状態を取得する。
async function fetchRagState(method = "GET") {
  const response = await fetch("/api/rag/index", { method });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
  return data;
}

// 関数: RAG登録の完了を待ち、終わったら結果を出す（検索結果の表示中は検索し直す）。
function waitRag() {
  clearTimeout(ragPollTimer);
  ragPollTimer = setTimeout(async () => {
    let data;
    try {
      data = await fetchRagState();
    } catch (error) {
      setRagRunning(false);
      showSyncToast(`RAG登録に失敗しました: ${error.message}`, true);
      return;
    }
    if (data.running) {
      setRagRunning(true, data.progress);
      waitRag();
      return;
    }
    setRagRunning(false);
    showRagResult(data);
    if (isSearchMode()) loadView();
  }, SYNC_POLL_INTERVAL);
}

// イベント: RAG登録を選ぶと、台帳との差分の登録を始めて完了を待つ。
elements.ragIndexButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  setRagRunning(true);
  elements.syncToast.hidden = true;
  showStatus("RAG登録を始めました（台帳にあるファイルが対象。先に同期すると新しいファイルも入ります）");
  try {
    const data = await fetchRagState("POST");
    if (data.running) waitRag();
    else {
      setRagRunning(false);
      showRagResult(data);
    }
  } catch (error) {
    setRagRunning(false);
    showSyncToast(`RAG登録に失敗しました: ${error.message}`, true);
  }
});

// 初期化: 開いた時点でRAG登録中なら、実行中表示にして完了を待つ。
fetchRagState()
  .then((data) => {
    if (data.running) {
      setRagRunning(true, data.progress);
      waitRag();
    }
  })
  .catch(() => {
    // 状態が取れなくても一覧の表示は続ける
  });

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
  if (!repairOverallToast) repairOverallToast = createProgressToast();
  const counts = `修復${data.repaired}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.scanning) setProgressToast(repairOverallToast, "修復する動画を調べています…", 0);
  else setProgressToast(repairOverallToast, `修復中 ${data.done}/${data.total}（${counts}）`, data.total ? data.done / data.total : 0);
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
    setProgressToast(toast, `修復中 ${item.name}`, item.progress || 0);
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
  elements.repairBatchButton.textContent = running ? "修復中…" : "修復";
  updateBackgroundSpinner();
  if (!running) clearRepairToasts();
}

// 関数: 一括修復の結果を出す（失敗があればエラー色で✖まで残し、なければ数秒で消える表示）。
function showRepairResult(data) {
  const message = `修復完了: 修復${data.repaired}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.error) {
    showSyncToast(`修復が途中で止まりました: ${data.error}（${message}）`, true);
    return;
  }
  const first = (data.errors || [])[0];
  if (data.failed) {
    const detail = first ? `（例: ${first.path.split("/").pop()}: ${first.error}）` : "";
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
  if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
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
      showSyncToast(`修復の進み具合を取得できません: ${error.message}`, true);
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
    showStatus("修復する項目を選ぶか、フォルダーを開いてください", true);
    return;
  }
  startRepairBatch(paths, state.checked.size ? `選んだ${paths.length}件` : `「${displayPath(state.path)}」`);
});

// 関数: 一括修復を確認してから裏で始め、進み具合をトーストで出す（上部⋮・複数選択の︙メニューの「修復」）。
// scopeは確認の文言に入れる対象の説明。修復中なら断る。
async function startRepairBatch(paths, scope) {
  if (repairRunning || splitRunning) {
    showStatus(BUSY_MESSAGE, true);
    return;
  }
  elements.repairMessage.textContent =
    `${scope}の配下の動画のうち、直せるものをまとめて修復します（問題のない動画・動画以外はスキップします）。` +
    "中身がMPEG-TSのものは画質を変えずにmp4へ詰め替え、映像がブラウザで再生できないものはH.264へ変換します（画質が少し変わります）。" +
    "元のファイルは修復したものに置き換わります。";
  if ((await showDialog(elements.repairDialog)) !== "ok") return;
  try {
    const data = await fetchRepairBatch("POST", { paths });
    setRepairRunning(true);
    renderRepairBatch(data);
    waitRepairBatch();
  } catch (error) {
    showStatus(`修復を始められません: ${error.message}`, true);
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
  if (!splitOverallToast) splitOverallToast = createProgressToast();
  const counts = `分割${data.split}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.scanning) setProgressToast(splitOverallToast, "分割する動画を調べています…", 0);
  else setProgressToast(splitOverallToast, `分割中 ${data.done}/${data.total}（${counts}）`, data.total ? data.done / data.total : 0);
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
    setProgressToast(toast, `場面を検出中 ${item.name}`, item.progress || 0);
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
  elements.splitBatchButton.textContent = running ? "分割中…" : "10分以上の動画を分割";
  updateBackgroundSpinner();
  if (!running) clearSplitToasts();
}

// 関数: 一括分割の結果を出す（失敗があればエラー色で✖まで残し、なければ数秒で消える表示）。
function showSplitResult(data) {
  const message = `分割完了: 分割${data.split}・スキップ${data.skipped}・失敗${data.failed}`;
  if (data.error) {
    showSyncToast(`分割が途中で止まりました: ${data.error}（${message}）`, true);
    return;
  }
  const first = (data.errors || [])[0];
  if (data.failed) {
    const detail = first ? `（例: ${first.path.split("/").pop()}: ${first.error}）` : "";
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
  if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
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
      showSyncToast(`分割の進み具合を取得できません: ${error.message}`, true);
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
    showStatus("テーマを保存できませんでした（このページを開いている間だけ有効）", true);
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
    showStatus("設定を保存できませんでした（このページを開いている間だけ有効）", true);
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
    showStatus("しきい値は0以上1以下で入力してください", true);
    return;
  }
  try {
    localStorage.setItem(SIMILARITY_THRESHOLD_KEY, String(threshold));
  } catch {
    input.value = String(loadSimilarityThreshold());
    showStatus("しきい値を保存できませんでした", true);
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
    ? "選択がないため、すべての共有フォルダーのすべてのファイルが対象です。"
    : `選んだ${paths.length}件（フォルダーはサブフォルダーも含む配下すべて）が対象です。`;
  elements.splitMessage.textContent =
    `${scope}10分以上の動画を場面の切れ目で分割し、動画名のフォルダーへ「元の名前_001」などの名前で書き出します。` +
    "分割できた動画は元の動画を削除します（元に戻せません）。切れ目がない動画・同じ名前のフォルダーがある動画・10分未満の動画・動画以外はスキップします。";
  if ((await showDialog(elements.splitDialog)) !== "ok") return;
  try {
    const data = await fetchSplitBatch("POST", { paths, all });
    setSplitRunning(true);
    renderSplitBatch(data);
    waitSplitBatch();
  } catch (error) {
    showStatus(`分割を始められません: ${error.message}`, true);
  }
});

// 関数: 比較対象を、選択・現在のフォルダー・全共有フォルダーの順で決める。
function comparisonScope() {
  const paths = [...state.checked];
  const path = state.mode === "folder" ? state.path : state.lastFolderPath;
  const description = paths.length
    ? `選択した${paths.length}件（フォルダーは配下も含む）`
    : path ? `「${displayLocation(path)}」とその配下` : "すべての共有フォルダーとその配下";
  return { path, paths, description };
}

// 関数: 中止ボタンに、現在の作業または完了した件数・割合を表示する。
function renderComparisonProgress(comparison) {
  const action = comparison.stopRequested ? "中止中…" : `${comparison.action}を中止`;
  const progress = comparison.progress;
  let status = "";
  if (["sizes", "vectors", "compare", "delete"].includes(progress?.stage)) {
    const { done, total } = progress;
    const percent = total ? Math.floor((done * 100) / total) : 100;
    const phases = { sizes: "サイズ確認中 ", vectors: "ベクトル読込中 " };
    const phase = phases[progress.stage] || "";
    status = `${phase}${percent}%(${done}/${total})`;
  } else if (progress) {
    const labels = { collect: "集計中…", finish: "結果整理中…" };
    status = labels[progress.stage] || "";
  }
  cancelComparisonButton.textContent = status ? `${action} ${status}` : action;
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
async function runComparison(url, scope, action = "検索") {
  if (activeComparison) throw new Error("検索または削除を実行中です");
  const comparison = { id: "", action, stopRequested: false, progress: null, progressTimer: null };
  activeComparison = comparison;
  try {
    const { id } = await callApi("/api/comparisons/start-with-progress", {});
    if (!id) throw new Error("処理IDを取得できません");
    comparison.id = id;
    renderComparisonProgress(comparison);
    cancelComparisonButton.hidden = false;
    if (!spinner.hidden) cancelComparisonButton.focus({ preventScroll: true });
    pollComparisonProgress(comparison);
    const result = await callApi(url, { ...scope, comparison_id: id });
    if (action === "検索" && (result.cancelled || comparison.stopRequested)) {
      showStatus(result.cancelled ? "検索を中止しました" : "検索結果を表示せず終了しました");
      return null;
    }
    return result;
  } finally {
    clearTimeout(comparison.progressTimer);
    activeComparison = null;
    cancelComparisonButton.hidden = true;
    cancelComparisonButton.disabled = false;
    cancelComparisonButton.textContent = "検索を中止";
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
    showStatus(`${comparison.action}の中止を要求できません: ${error.message}`, true);
  }
});

// イベント: 上部⋮の「同一ファイルの削除」。検索前と削除前の両方で確認する。
elements.duplicatesButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  const { path, paths, description } = comparisonScope();
  const showShareName = paths.length > 0 || !path;
  elements.duplicatesMessage.textContent = `${description}から同一ファイルを検索します。同期済みのファイルが対象で、件数やサイズによって時間がかかります。`;
  elements.duplicatesList.hidden = true;
  elements.duplicatesList.replaceChildren();
  elements.duplicatesOk.textContent = "検索する";
  elements.duplicatesOk.classList.remove("danger");
  elements.duplicatesButton.disabled = true;
  try {
    if ((await showDialog(elements.duplicatesDialog)) !== "ok") return;
    showStatus("同一ファイルを検索中…");
    const preview = await runComparison("/api/duplicates/scope-preview", { path, paths });
    if (!preview) return;
    if (!preview.groups.length) {
      showStatus("同一ファイルはありません");
      return;
    }

    let count = 0;
    const list = document.createDocumentFragment();
    for (const [keeper, ...candidates] of preview.groups) {
      const group = document.createElement("li");
      group.textContent = `残す: ${showShareName ? displayLocation(keeper) : keeper}`;
      const targets = document.createElement("ul");
      for (const candidate of candidates) {
        const item = document.createElement("li");
        item.textContent = `削除: ${showShareName ? displayLocation(candidate) : candidate}`;
        targets.append(item);
        count += 1;
      }
      group.append(targets);
      list.append(group);
    }
    elements.duplicatesMessage.textContent = `以下の候補${count}件を完全に削除します。元に戻せません。`;
    elements.duplicatesList.replaceChildren(list);
    elements.duplicatesList.hidden = false;
    elements.duplicatesOk.textContent = "完全に削除";
    elements.duplicatesOk.classList.add("danger");
    showStatus("");
    if ((await showDialog(elements.duplicatesDialog)) !== "ok") return;
    const grouping = state.similarGroups;
    showStatus("同一ファイルを削除中…");
    const data = await runComparison("/api/duplicates/delete", { token: preview.token }, "削除");
    const deleted = data.results.filter((result) => result.ok);
    dropDestinationUnder(deleted.map((result) => result.path));
    invalidateTree();
    await refreshAfterFileOperation(grouping, deleted, "削除");
    if (data.cancelled) {
      const failed = data.results.length - deleted.length;
      const error = failed ? `、失敗${failed}件` : "";
      showStatus(`削除を中止しました。削除済み${deleted.length}件${error}`, Boolean(failed));
    } else {
      reportResults(data.results, "削除", displayLocation);
    }
  } catch (error) {
    showStatus(error.message, true);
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
  elements.similarGroupsMessage.textContent = `${description}の登録済み画像・動画を、種類ごとに全組み合わせで比較します。しきい値は${threshold}です。件数によって時間がかかります。`;
  elements.similarGroupsButton.disabled = true;
  try {
    if ((await showDialog(elements.similarGroupsDialog)) !== "ok") return;
    if (!isCurrent()) return;
    showStatus("類似ファイルを比較中…");
    const data = await runComparison("/api/search/scope-groups", { path, paths, threshold });
    if (!data) return;
    if (!isCurrent()) return;
    if (data.threshold !== threshold) throw new Error("検索に適用されたしきい値を確認できません");
    const result = {
      id: crypto.getRandomValues(new Uint32Array(4)).join("-"),
      groups: data.groups,
      originHash: grouping?.originHash ?? (hash === SIMILAR_GROUPS_HASH ? pathToHash(path) : hash),
      folderPath: path,
      description,
      previousView,
    };
    try {
      await saveSimilarGroups(result);
    } catch (error) {
      throw new Error(`類似グループを保存できません: ${error.message}`, { cause: error });
    }
    if (!isCurrent()) return;
    pendingSimilarGroups = result;
    if (hash === SIMILAR_GROUPS_HASH) {
      await loadSimilarGroupsView();
      window.scrollTo(0, 0);
    } else {
      location.hash = SIMILAR_GROUPS_HASH;
    }
    if (data.star_error) showStatus(`★を読み込めません: ${data.star_error}`, true);
    const count = data.groups.length;
    showStatus(count ? `${count}グループを表示しました` : "類似グループはありません");
  } catch (error) {
    showStatus(error.message, true);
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

// イベント: 同期を選ぶと、サーバーで台帳の同期を始めて完了を待つ。
elements.syncButton.addEventListener("click", async () => {
  setToolMenuOpen(false);
  setSyncRunning(true);
  // 前回の同期の結果は消す。
  elements.syncToast.hidden = true;
  try {
    const data = await fetchSyncState("POST");
    if (data.running) waitSync();
    else {
      setSyncRunning(false);
      showSyncResult(data);
    }
  } catch (error) {
    setSyncRunning(false);
    showSyncToast(`同期に失敗しました: ${error.message}`, true);
  }
});

// イベント: ⋮メニューの外のクリックやEscで閉じる。
document.addEventListener("click", (event) => {
  if (!elements.toolMenu.hidden && !elements.toolMenu.contains(event.target)) setToolMenuOpen(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") setToolMenuOpen(false);
});

// 初期化: 開いた時点で同期中なら、実行中表示にして完了を待つ。
fetchSyncState()
  .then((data) => {
    if (data.running) {
      setSyncRunning(true);
      waitSync();
    }
  })
  .catch(() => {
    // 同期の状態が取れなくても一覧の表示は続ける
  });

// ===== 表示タイプ（リスト・2x2グリッド・3x3グリッド） =====

// 定数: 表示タイプの循環順・名前・アイコン（SVGの中身）・グリッド用サムネイルの種類。
const VIEW_MODES = [
  { id: "list", label: "リスト", icon: "view_list", variant: "" },
  { id: "grid2", label: "2x2グリッド", icon: "grid_view", variant: "grid2" },
  {
    id: "grid3",
    label: "3x3グリッド",
    icon: "apps",
    variant: "grid3",
  },
];
// 定数: 表示タイプの保存キー（端末のブラウザ）。
const VIEW_MODE_KEY = "explorer-view-mode";
// 定数: リストのサムネイル設定の保存キーと倍率の変更幅・上限、分割表示の名前。
const LIST_THUMB_SCALE_KEY = "explorer-list-thumb-scale";
const LIST_THUMB_SCALE_STEP = 0.25;
const LIST_THUMB_SCALE_MAX = 3;
const LIST_THUMB_TILE_LABELS = new Map([["grid2", "2×2"], ["grid3", "3×3"]]);

// 関数: 保存されている倍率または分割表示を読む。旧設定の数値も使う。
function loadListThumbMode() {
  try {
    const saved = localStorage.getItem(LIST_THUMB_SCALE_KEY);
    if (LIST_THUMB_TILE_LABELS.has(saved)) return saved;
    const scale = Number(saved);
    if (scale >= 1 && scale <= LIST_THUMB_SCALE_MAX && Number.isInteger(scale / LIST_THUMB_SCALE_STEP)) return scale;
  } catch {
    // ストレージを読めない場合も等倍で表示する。
  }
  return 1;
}

// 状態: リストに適用するサムネイルの倍率または分割表示。
let listThumbMode = loadListThumbMode();

// 関数: リスト内の動画・書庫に使う分割画像の種類を返す。
function listThumbVariant() {
  return LIST_THUMB_TILE_LABELS.has(listThumbMode) ? listThumbMode : "";
}

// 関数: サムネイルの倍率と、見出しに出す現在の表示を更新する。
function applyThumbDisplay() {
  const variant = listThumbVariant();
  const scale = variant ? LIST_THUMB_SCALE_MAX : listThumbMode;
  document.body.style.setProperty("--list-thumb-scale", String(scale));
  const label = variant ? LIST_THUMB_TILE_LABELS.get(variant) : `x${scale}`;
  elements.listThumbScaleButton.textContent = label;
  elements.listThumbScaleButton.setAttribute("aria-label", `サムネイル表示 ${label}`);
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

// 関数: リスト・2×2・3×3の順に次の表示を返す。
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
  elements.viewButton.title = `表示: ${mode.label}（押すと${next.label}）`;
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

// イベント: サムネイル列の見出しで、x1〜x3・2×2・3×3の順に切り替える。
elements.listThumbScaleButton.addEventListener("click", () => {
  const previousVariant = listThumbVariant();
  if (typeof listThumbMode === "number" && listThumbMode < LIST_THUMB_SCALE_MAX) {
    setListThumbMode(listThumbMode + LIST_THUMB_SCALE_STEP);
  } else if (previousVariant === "grid3") {
    setListThumbMode(1);
  } else {
    setListThumbMode(previousVariant === "grid2" ? "grid3" : "grid2");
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

// 状態: 読み込んだ子フォルダー（パス→[{name, path}]）・展開中のパス・読み込み中のパス。
const tree = {
  children: new Map(),
  expanded: new Set(), // ページを開くたびに全部閉じた状態から始め、今いるフォルダーだけ開く（保存した状態は使わない）
  loading: new Set(),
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
  tree.loading.add(path);
  try {
    const response = await fetch(`/api/list?path=${encodeURIComponent(path)}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `通信エラー (${response.status})`);
    tree.children.set(path, folderChildren(data.entries || []));
  } catch {
    tree.children.set(path, []); // 読めないフォルダーは空として扱う（次に読み直すまで）
  } finally {
    tree.loading.delete(path);
  }
  renderTree();
  renderFolderPicker();
}

// 関数: 一覧の項目からフォルダーだけを名前順で取り出す。
function folderChildren(entries) {
  return entries
    .filter((entry) => entry.is_dir && !(entry.is_root && !entry.available))
    .map((entry) => ({ name: entry.name, path: entry.path }))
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
  if (expanded) item.setAttribute("aria-expanded", "true");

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
  // 読み込んで子が無いと分かったフォルダーは＞を出さない。
  toggle.classList.toggle("empty", Array.isArray(children) && children.length === 0);
  toggle.setAttribute("aria-label", expanded ? `${node.name}を折り畳む` : `${node.name}を展開`);
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    view.toggle(node.path);
  });

  const name = document.createElement("span");
  name.className = "tree-name";
  name.textContent = node.name;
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
function openFolderPicker(title, afterChosen, chooseFolder = null) {
  folderPickerView = {
    expanded: new Set(),
    showCurrent: false,
    showDestination: !chooseFolder,
    toggle(path) {
      if (this.expanded.has(path)) this.expanded.delete(path);
      else this.expanded.add(path);
      renderFolderPicker();
    },
    select(path) {
      elements.folderPickerDialog.close("chosen");
      if (chooseFolder) {
        chooseFolder(path);
        return;
      }
      setDestination(path);
      showStatus(`「${displayLocation(path)}」を宛先にしました`);
      afterChosen?.();
    },
  };
  elements.folderPickerTitle.textContent = title;
  elements.folderPickerRoot.hidden = !chooseFolder;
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
  sidebar.button.title = open ? "サイドバーを閉じる" : "サイドバーを開く";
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

// 状態: ドラッグ中の情報（運ぶパス・指またはカーソルの位置・落とし先の要素・自動スクロールのタイマー）。
let drag = null;
// 状態: ドラッグ直後のclickを止める期限（行を開かないため）。
let dragSuppressClickUntil = 0;

// 関数: 行からドラッグで運ぶパスを返す（チェック済みの行ならチェックした全部、共有フォルダー自体は運べない）。
function dragPathsFor(row) {
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  if (!entry || entry.is_root) return null;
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

// 関数: 落とせるフォルダーか（運ぶもの自身・その中、全部と同じ親のフォルダーは不可。サーバーの移動と同じ判定）。
function canDropInto(target, paths) {
  if (!target) return false;
  if (paths.some((path) => target === path || target.startsWith(`${path}/`))) return false;
  return !paths.every((path) => parentPath(path) === target);
}

// 関数: 指・カーソルの下にある落とし先（サイドバーの行か一覧のフォルダー行）を返す。
function dropTargetAt(x, y) {
  const element = document.elementFromPoint(x, y);
  const treeRow = element?.closest(".tree-row[data-path]");
  if (treeRow) return treeRow;
  const row = element?.closest("#file-body tr[data-path]");
  if (!row) return null;
  const entry = state.entries.find((item) => item.path === row.dataset.path);
  return entry?.is_dir ? row : null;
}

// 関数: ドラッグを始める（札を出す）。
function startDrag(paths, x, y) {
  drag = { paths, x, y, target: null, timer: null };
  sidebar.ghost.textContent = paths.length === 1 ? lastName(paths[0]) : `${paths.length}件`;
  sidebar.ghost.hidden = false;
  document.body.classList.add("dragging");
  moveDrag(x, y);
  drag.timer = requestAnimationFrame(autoScrollDrag);
}

// 関数: ドラッグ中の位置を更新し、落とし先を強調する。
function moveDrag(x, y) {
  if (!drag) return;
  drag.x = x;
  drag.y = y;
  sidebar.ghost.style.left = `${x}px`;
  sidebar.ghost.style.top = `${y}px`;
  const element = dropTargetAt(x, y);
  const target = element && canDropInto(element.dataset.path, drag.paths) ? element : null;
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

// 関数: ドラッグを終える。落とし先があれば移動の確認モーダルを出す（宛先の設定は変えない）。
function endDrag(drop) {
  if (!drag) return;
  const { paths, target } = drag;
  cancelAnimationFrame(drag.timer);
  target?.classList.remove("drop-target");
  sidebar.ghost.hidden = true;
  document.body.classList.remove("dragging");
  drag = null;
  dragSuppressClickUntil = performance.now() + 400;
  if (drop && target) transferEntries(paths, "move", target.dataset.path);
}

// イベント: マウスは押してそのまま動かすとつかむ。
elements.body.addEventListener("mousedown", (event) => {
  // Shiftを押しながらのドラッグは範囲選択の四角にする（移動のドラッグは始めない）。
  if (event.shiftKey) return;
  if (event.button !== 0 || event.target.closest("input, button, a")) return;
  const row = event.target.closest("tr[data-path]");
  const paths = row && dragPathsFor(row);
  if (!paths) return;
  const startX = event.clientX;
  const startY = event.clientY;
  const move = (moveEvent) => {
    if (!drag && Math.hypot(moveEvent.clientX - startX, moveEvent.clientY - startY) < DRAG_MOUSE_THRESHOLD) return;
    if (!drag) startDrag(paths, moveEvent.clientX, moveEvent.clientY);
    moveDrag(moveEvent.clientX, moveEvent.clientY);
  };
  const up = () => {
    document.removeEventListener("mousemove", move);
    document.removeEventListener("mouseup", up);
    endDrag(true);
  };
  document.addEventListener("mousemove", move);
  document.addEventListener("mouseup", up);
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
    if (event.touches.length !== 1 || event.target.closest("input, button, a")) return;
    const row = event.target.closest("tr[data-path]");
    const paths = row && dragPathsFor(row);
    if (!paths) return;
    const touch = event.touches[0];
    const startX = touch.clientX;
    const startY = touch.clientY;
    let lastX = startX;
    let lastY = startY;
    const timer = setTimeout(() => {
      startDrag(paths, lastX, lastY);
      navigator.vibrate?.(20);
    }, DRAG_LONG_PRESS);
    const move = (moveEvent) => {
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
      finish(endEvent.type === "touchend");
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

// 関数: サイドバーのフォルダーのメニュー（宛先にする／解除・追加・名前の変更・削除）を指定の位置に出す（共有フォルダー自体は宛先・変更・削除不可）。
function openTreeMenu(path, x, y) {
  const isDestination = state.destination === path;
  const item = !path.includes("/")
    ? { label: "共有フォルダー自体は宛先にできません", disabled: true }
    : {
        label: isDestination ? "宛先を解除" : "宛先にする",
        run: () => {
          setDestination(isDestination ? "" : path);
          showStatus(isDestination ? "宛先を解除しました" : `「${displayLocation(path)}」を宛先にしました`);
        },
      };
  openDestMenu(
    [
      item,
      { label: "フォルダーを追加", run: () => addFolder(path) },
      // 共有フォルダー自体はリネーム・削除できない。
      {
        label: "名前を変更",
        disabled: !path.includes("/"),
        run: () => renameEntry({ name: lastName(path), path, is_dir: true }),
      },
      { label: "フォルダーを削除", disabled: !path.includes("/"), run: () => deleteFolder(path) },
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
// iPhoneの沈み込み（バウンス）で出るすき間はページの外で要素を描けないため、一番上で下へ引いたときだけ標準の沈み込みを止め、
// 上部メニュー・一覧・サイドバーを自前で下げてすき間を作り、その中にリロードアイコンを出す。
if (IS_TOUCH) {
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
      if (event.target.closest?.(".sidebar, input, textarea")) return; // サイドバーの中・入力欄では更新しない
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
async function restoreLastView() {
  let saved = null;
  try {
    saved = JSON.parse(readSetting(LAST_VIEW_KEY) || "null");
  } catch {
    saved = null;
  }
  if (!saved || typeof saved.hash !== "string" || !saved.hash.startsWith("#")) return false;
  const query = location.search;
  history.replaceState(history.state, "", `${location.pathname}${query}${saved.hash}`);
  const { mode, path } = parseHash();
  if (mode === "folder") {
    try {
      await callApi(`/api/list?path=${encodeURIComponent(path)}`);
    } catch {
      history.replaceState(history.state, "", `${location.pathname}${query}`);
      return false;
    }
  }
  await loadView();
  const rows = Number(saved.rows) || 0;
  if (rows > state.renderLimit) appendRows(rows - state.renderLimit);
  window.scrollTo(0, Number(saved.y) || 0);
  return true;
}

// 初期化: ビュワー指定があればそれを開き、無ければ最後の表示を戻すか普通に開く。
(async () => {
  if (!openComicFromQuery()) {
    if (location.hash || !(await restoreLastView())) await loadView();
  }
  lastViewReady = true;
  saveLastView();
})();

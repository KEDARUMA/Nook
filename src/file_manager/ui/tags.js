// 定数: タグの絞り込みURLと、名前から色を決める配色。
const TAGS_HASH = "#tags?";
const TAG_COLORS = ["#3475d1", "#2d8e74", "#a66a2a", "#9256bd", "#c44865", "#247d9d", "#6c802f", "#bd5133"];
const TAG_SEGMENTER = typeof Intl.Segmenter === "function" ? new Intl.Segmenter("ja", { granularity: "grapheme" }) : null;

// 定数: ファイルと絞り込みで共用する選択リストと、タグの外観エディター。
const tagUI = Object.fromEntries([
  "filter-button", "menu", "menu-title", "menu-list", "menu-status", "menu-folder", "menu-scope",
  "menu-create", "search", "sort", "editor", "editor-title", "editor-form", "editor-name",
  "editor-color", "editor-secondary-color", "editor-secondary-field", "editor-text-color", "editor-pattern",
  "editor-auto", "editor-preview", "editor-status", "editor-save", "editor-close",
].map((key) => [key, document.getElementById(`tag-${key}`)]));

// 状態: タグ一覧・割り当て・タグごとのアイテム数と、開いているダイアログの選択。
let tagCatalog = new Map();
let tagAssignments = new Map();
let tagUsageCounts = new Map();
let tagSelection = new Set();
let tagScope = "";
let tagEntry = null;
let tagPaths = [];
let tagEditing = null;
let tagAutomaticColor = true;
let tagMenuVersion = 0;
let tagDataVersion = 0;
let tagMenuBusy = false;
let tagEditorBusy = false;

// 関数: タグAPIを呼び出す。エラーは開いているタグ画面で表示する。
async function fetchTags(selected = [], body = null, scope = "") {
  const params = new URLSearchParams(selected.map((id) => ["tag", id]));
  if (selected.length && scope) params.set("scope", scope);
  const response = await fetch(params.size ? `/api/tags?${params}` : "/api/tags", body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  } : {});
  const data = await response.json();
  if (!response.ok) throw new Error(nookMessage(data.error) || nookText("タグを読み込めません"));
  return data;
}

// 関数: 古い取得結果で、後から保存されたタグを上書きしない。
async function refreshTags(selected = [], body = null, scope = "") {
  const version = ++tagDataVersion;
  const data = await fetchTags(selected, body, scope);
  if (body || version === tagDataVersion) {
    if (body) tagDataVersion += 1;
    tagCatalog = new Map(data.tags.map((tag) => [tag.id, tag]));
    tagAssignments = new Map(Object.entries(data.assignments));
    tagUsageCounts = new Map();
    for (const ids of tagAssignments.values()) {
      for (const id of ids) tagUsageCounts.set(id, (tagUsageCounts.get(id) ?? 0) + 1);
    }
  }
  return data;
}

// 関数: 表示中のファイルに付いたタグを付与順で返す。
function tagsForFile(path) {
  return (tagAssignments.get(path) ?? []).map((id) => tagCatalog.get(id)).filter(Boolean);
}

// 関数: 前後の空白を除いたタグ名から、自動色を選ぶ。
function automaticTagColor(name) {
  const sum = Array.from(name.trim().normalize("NFC")).reduce((total, char) => total + char.codePointAt(0), 0);
  return TAG_COLORS[sum % TAG_COLORS.length];
}

// 関数: サムネイルでだけ、絵文字を途中で切らずに最大7文字まで表示する。
function compactTagName(name) {
  const chars = TAG_SEGMENTER ? Array.from(TAG_SEGMENTER.segment(name), (item) => item.segment) : Array.from(name);
  return chars.length > 7 ? `${chars.slice(0, 7).join("")}…` : name;
}

// 関数: タグの矩形を、選択リスト・一覧・エディターで共用する。
function tagChip(tag, compact = false) {
  const chip = document.createElement("span");
  chip.className = "file-tag";
  chip.dataset.pattern = tag.pattern;
  chip.style.setProperty("--tag-color", tag.color);
  chip.style.setProperty("--tag-color-secondary", tag.secondaryColor ?? "");
  chip.style.color = tag.textColor ?? "";
  chip.title = tag.name;
  chip.textContent = compact ? compactTagName(tag.name) : tag.name;
  return chip;
}

// 状態: サムネイルの幅が変わったとき、3行に収まるタグ数を測り直す。
const tagRackWidths = new WeakMap();
const tagRackContents = new WeakMap();
const tagRackObserver = new ResizeObserver((records) => {
  for (const { target, contentRect } of records) {
    if (!(contentRect.width > 0) || tagRackWidths.get(target) === contentRect.width) continue;
    tagRackWidths.set(target, contentRect.width);
    fitThumbnailTags(target, tagRackContents.get(target));
  }
});

// 関数: 4行目以降を外し、残り件数も3行目に収める。
function fitThumbnailTags(rack, chips) {
  rack.classList.remove("tag-rack-overflow");
  rack.replaceChildren(...chips);
  const limit = chips[0].offsetTop + chips[0].offsetHeight * 3;
  const overflow = chips.findIndex((chip) => chip.offsetTop >= limit);
  if (overflow < 0) return;
  rack.classList.add("tag-rack-overflow");
  rack.replaceChildren(...chips.slice(0, overflow));
  const more = document.createElement("span");
  more.className = "file-tag file-tag-more";
  rack.append(more);
  let visible = overflow;
  more.textContent = `+${chips.length - visible}`;
  while (visible > 0 && more.offsetTop >= limit) {
    chips[--visible].remove();
    more.textContent = `+${chips.length - visible}`;
  }
  if (more.offsetTop < limit - chips[0].offsetHeight) {
    more.classList.add("file-tag-more-on-third-row");
  }
  more.title = nookText`ほか${chips.length - visible}件`;
}

// 関数: グリッド用の重ね表示、またはリスト用の独立列を作る。
function fileTagCell(entry, compact) {
  const cell = document.createElement("td");
  cell.className = "col-tags";
  const tags = entry.is_dir ? [] : tagsForFile(entry.path);
  if (!tags.length) return cell;
  const rack = document.createElement("div");
  rack.className = "file-tags";
  const chips = tags.map((tag) => tagChip(tag, compact));
  rack.append(...chips);
  cell.append(rack);
  if (compact) {
    tagRackContents.set(rack, chips);
    tagRackObserver.observe(rack);
  }
  return cell;
}

// 関数: 旧★リンクも、タグのメニューでは同じ選択として扱う。
function activeTagFilters() {
  if (location.hash.startsWith(TAGS_HASH)) return new URLSearchParams(location.hash.slice(TAGS_HASH.length)).getAll("tag");
  const previous = location.hash.match(/^#stars(?:\/(\d+))?$/);
  return previous ? [`legacy-${Number(previous[1] || 0)}`] : [];
}

// 関数: 旧URLのタグ表示は、これまでと同じ全共有フォルダーを対象にする。
function activeTagScope() {
  return location.hash.startsWith(TAGS_HASH) ? new URLSearchParams(location.hash.slice(TAGS_HASH.length)).get("scope") ?? "" : "";
}

// 関数: 検索と同じ形式で、対象フォルダーをボタンに表示する。
function setTagScope(path) {
  tagScope = path;
  const label = path ? displayLocation(path) : nookText("ルート（全共有フォルダー）");
  tagUI["menu-scope"].textContent = label;
  tagUI["menu-scope"].title = nookText`対象フォルダー: ${label}`;
  tagUI["menu-scope"].setAttribute("aria-label", tagUI["menu-scope"].title);
}

// 関数: タグ画面の読み込みやエラーを、画面を閉じずに知らせる。
function setTagNotice(element, message) {
  element.textContent = message;
  element.hidden = !message;
}

// 関数: 背景のプレビューがフルスクリーンでも、ダイアログを同じ表示領域に出す。
function showTagDialog(dialog) {
  const fullscreen = document.fullscreenElement;
  (fullscreen && fullscreen !== document.documentElement ? fullscreen : document.body).append(dialog);
  dialog.showModal();
}

// 関数: 入力したタグ名と並べ替えに応じて、色・柄付きのメニューリストを描く。
function renderTagMenu() {
  const query = tagUI.search.value.trim().normalize("NFKC").toLocaleLowerCase();
  const order = tagUI.sort.value;
  const tags = [...tagCatalog.values()].filter((tag) => tag.name.normalize("NFKC").toLocaleLowerCase().includes(query));
  tags.sort((a, b) => {
    const name = NAME_COLLATOR.compare(a.name, b.name);
    if (order === "frequency") return (tagUsageCounts.get(b.id) ?? 0) - (tagUsageCounts.get(a.id) ?? 0) || name;
    if (order === "recent") return b.usedAt - a.usedAt || name;
    return order === "desc" ? -name : name;
  });
  const focused = document.activeElement?.dataset.tagOption;
  const assignedCounts = new Map();
  for (const path of tagPaths) {
    for (const id of tagAssignments.get(path) ?? []) assignedCounts.set(id, (assignedCounts.get(id) ?? 0) + 1);
  }
  const rows = tags.map((tag) => {
    const row = document.createElement("li");
    const label = document.createElement("label");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.dataset.tagOption = tag.id;
    const count = assignedCounts.get(tag.id) ?? 0;
    check.checked = tagEntry ? count === tagPaths.length : tagSelection.has(tag.id);
    check.indeterminate = Boolean(tagEntry && count > 0 && count < tagPaths.length);
    check.disabled = tagMenuBusy;
    label.append(check, tagChip(tag));
    row.append(label);
    if (tagEntry) {
      const style = document.createElement("button");
      style.type = "button";
      style.textContent = nookText("編集");
      style.setAttribute("aria-label", nookText`${tag.name}を編集`);
      style.disabled = tagMenuBusy;
      style.addEventListener("click", () => openTagEditor(tag));
      row.append(style);
    }
    return row;
  });
  tagUI["menu-list"].replaceChildren(...rows);
  if (focused) [...tagUI["menu-list"].querySelectorAll("input")].find((input) => input.dataset.tagOption === focused)?.focus({ preventScroll: true });
  tagUI["menu-create"].disabled = tagMenuBusy;
  tagUI["menu-scope"].disabled = tagMenuBusy;
}

// 関数: 選択中のファイルから開いた場合は、同時に選んだファイルを対象として固定する。
function tagEditPaths(entry) {
  if (!entry) return [];
  if (!state.checked.has(entry.path)) return [entry.path];
  const paths = state.entries
    .filter((item) => !item.is_dir && !item.operationStatus && state.checked.has(item.path))
    .map((item) => item.path);
  return [...new Set([entry.path, ...paths])];
}

// 関数: 同じタグメニューを、絞り込みまたは選択ファイルの編集として開く。
async function openTagMenu(entry = null) {
  if (tagUI.menu.open || entry?.is_dir) return;
  const version = ++tagMenuVersion;
  tagEntry = entry;
  tagPaths = tagEditPaths(entry);
  tagSelection = new Set(activeTagFilters());
  setTagScope(tagSelection.size ? activeTagScope() : state.lastFolderPath || "");
  tagUI["menu-title"].textContent = tagPaths.length > 1 ? nookText`タグを編集（${tagPaths.length}件）` : entry ? nookText("タグを編集") : nookText("タグで絞り込む");
  tagUI["menu-title"].title = tagPaths.length === 1 ? entry.name : "";
  tagUI.search.value = "";
  tagUI["menu-folder"].hidden = Boolean(entry);
  tagUI["menu-create"].hidden = !entry;
  tagMenuBusy = true;
  setTagNotice(tagUI["menu-status"], nookText("タグを読み込み中…"));
  renderTagMenu();
  showTagDialog(tagUI.menu);
  try {
    await refreshTags();
    if (version === tagMenuVersion) setTagNotice(tagUI["menu-status"], "");
  } catch (error) {
    if (version === tagMenuVersion) setTagNotice(tagUI["menu-status"], error.message);
  } finally {
    if (version === tagMenuVersion) {
      tagMenuBusy = false;
      renderTagMenu();
      if (tagUI.menu.open) tagUI.search.focus({ preventScroll: true });
    }
  }
}

// 関数: メニューを開いたまま一覧を更新し、全解除で元の表示に戻す。
async function updateTagFilter() {
  const route = { ...history.state };
  let hash;
  if (tagSelection.size) {
    if (!activeTagFilters().length) {
      route.tagFilterReturn = { hash: location.hash, sort: { ...state.sort }, rows: state.renderLimit, y: window.scrollY };
    }
    const params = new URLSearchParams([...tagSelection].sort().map((id) => ["tag", id]));
    if (tagScope) params.set("scope", tagScope);
    hash = TAGS_HASH + params;
  } else {
    if (!activeTagFilters().length) return;
    hash = route.tagFilterReturn?.hash ?? pathToHash(route.starFolderPath ?? state.lastFolderPath);
  }
  const url = new URL(location.href);
  url.hash = hash;
  if (location.hash === url.hash) return;
  const original = tagSelection.size ? null : route.tagFilterReturn;
  if (!tagSelection.size) delete route.tagFilterReturn;
  history.replaceState(route, "", url);
  const load = loadView({ background: true });
  const version = viewLoadVersion;
  await load;
  if (original && version === viewLoadVersion && location.hash === url.hash) {
    state.sort = original.sort;
    renderTable();
    if (original.rows > state.renderLimit) appendRows(original.rows - state.renderLimit);
    window.scrollTo(0, original.y);
  }
}

// 関数: 保存済みの割り当てを表示中のすべての項目に反映する。
function renderTagChanges() {
  if (state.mode === "tags" || state.mode === "stars") loadView();
  else renderTable();
  if (overlayEntry) updateOverlayTags();
  if (comicState.entry) renderComicMenu();
}

// イベント: 付け外しと絞り込みを、チェックを切り替えた時点で反映する。
tagUI["menu-list"].addEventListener("change", async (event) => {
  const input = event.target.closest("[data-tag-option]");
  if (!input || tagMenuBusy) return;
  if (!tagEntry) {
    const id = input.dataset.tagOption;
    if (input.checked) {
      tagSelection.add(id);
      fetchTags([], { action: "use", ids: [id] }).catch((error) => {
        if (tagUI.menu.open && !tagEntry) setTagNotice(tagUI["menu-status"], error.message);
      });
    } else {
      tagSelection.delete(id);
    }
    updateTagFilter();
    return;
  }
  const version = tagMenuVersion;
  tagMenuBusy = true;
  renderTagMenu();
  try {
    await refreshTags([], { action: "assign", paths: tagPaths, id: input.dataset.tagOption, checked: input.checked });
    setTagNotice(tagUI["menu-status"], "");
    renderTagChanges();
  } catch (error) {
    setTagNotice(tagUI["menu-status"], error.message);
  } finally {
    if (version === tagMenuVersion) {
      tagMenuBusy = false;
      renderTagMenu();
      if (tagUI.menu.open) [...tagUI["menu-list"].querySelectorAll("input")].find((item) => item.dataset.tagOption === input.dataset.tagOption)?.focus({ preventScroll: true });
    }
  }
});
tagUI["filter-button"].addEventListener("click", () => openTagMenu());
tagUI.search.addEventListener("input", renderTagMenu);
tagUI.sort.addEventListener("change", renderTagMenu);
tagUI["menu-scope"].addEventListener("click", (event) => {
  openSearchScopeMenu(event, tagUI["menu-scope"], tagUI.menu, tagScope, (path) => {
    setTagScope(path);
    updateTagFilter();
  });
});
tagUI.menu.addEventListener("close", () => {
  if (tagUI.menu.open) return;
  tagMenuVersion += 1;
  if (tagUI.menu.contains(elements.destMenu)) closeDestMenu();
  document.body.append(tagUI.menu);
});

// 関数: 新規作成、または既存タグの外観を変更する。
function openTagEditor(tag = null) {
  tagEditing = tag;
  tagAutomaticColor = !tag;
  tagUI["editor-title"].textContent = tag ? nookText("タグの外観") : nookText("新規タグ");
  tagUI["editor-name"].value = tag?.name ?? tagUI.search.value.trim();
  tagUI["editor-name"].readOnly = Boolean(tag);
  tagUI["editor-color"].value = tag?.color ?? automaticTagColor(tagUI["editor-name"].value);
  tagUI["editor-secondary-color"].value = tag?.secondaryColor ?? tagUI["editor-secondary-color"].defaultValue;
  tagUI["editor-text-color"].value = tag?.textColor ?? "#ffffff";
  tagUI["editor-pattern"].value = tag?.pattern ?? "solid";
  setTagNotice(tagUI["editor-status"], "");
  renderTagPreview();
  showTagDialog(tagUI.editor);
}

// 関数: 入力中の名前・色・背景を、実際のタグと同じ表示にする。
function renderTagPreview() {
  const name = tagUI["editor-name"].value.trim();
  if (tagAutomaticColor) tagUI["editor-color"].value = automaticTagColor(name);
  tagUI["editor-secondary-field"].hidden = !tagUI["editor-pattern"].selectedOptions[0].hasAttribute("data-secondary");
  tagUI["editor-preview"].replaceChildren(tagChip({
    name, color: tagUI["editor-color"].value, pattern: tagUI["editor-pattern"].value,
    textColor: tagUI["editor-text-color"].value, secondaryColor: tagUI["editor-secondary-color"].value,
  }));
}

tagUI["menu-create"].addEventListener("click", () => openTagEditor());
tagUI["editor-name"].addEventListener("input", renderTagPreview);
tagUI["editor-pattern"].addEventListener("change", renderTagPreview);
tagUI["editor-text-color"].addEventListener("input", renderTagPreview);
tagUI["editor-secondary-color"].addEventListener("input", renderTagPreview);
tagUI["editor-color"].addEventListener("input", () => {
  tagAutomaticColor = false;
  renderTagPreview();
});
tagUI["editor-auto"].addEventListener("click", () => {
  tagAutomaticColor = true;
  renderTagPreview();
});
tagUI["editor-close"].addEventListener("click", () => tagUI.editor.close());
tagUI.editor.addEventListener("close", () => {
  if (!tagUI.editor.open) document.body.append(tagUI.editor);
});
tagUI.menu.addEventListener("cancel", (event) => {
  if (tagMenuBusy && tagEntry) event.preventDefault();
});
tagUI.editor.addEventListener("cancel", (event) => {
  if (tagEditorBusy) event.preventDefault();
});
tagUI["editor-form"].addEventListener("submit", async (event) => {
  event.preventDefault();
  if (tagEditorBusy) return;
  tagEditorBusy = true;
  tagUI["editor-save"].disabled = true;
  tagUI["editor-close"].disabled = true;
  try {
    await refreshTags([], {
      action: tagEditing ? "style" : "create", id: tagEditing?.id, paths: tagPaths,
      name: tagUI["editor-name"].value, color: tagUI["editor-color"].value, pattern: tagUI["editor-pattern"].value,
      textColor: tagUI["editor-text-color"].value, secondaryColor: tagUI["editor-secondary-color"].value,
    });
    if (!tagEditing) tagUI.search.value = "";
    tagUI.editor.close();
    renderTagMenu();
    renderTagChanges();
  } catch (error) {
    setTagNotice(tagUI["editor-status"], error.message);
  } finally {
    tagEditorBusy = false;
    tagUI["editor-save"].disabled = false;
    tagUI["editor-close"].disabled = false;
  }
});

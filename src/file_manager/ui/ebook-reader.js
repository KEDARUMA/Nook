// 状態: 本文のビュワーと、コミックビュワーで選べる目次。
let bookView;
let bookFile;
let bookSpread = false;
let facingView;
let facingAnchor;
let bookJobs = Promise.resolve();
let bookToc = [];
let fontSize = 100;
let opening = false;
let bookCanPan = false;
const bookInputDocuments = new WeakSet();
let lastBookPointerMove = 0;

// 関数: コミックビュワー本体へ、読み込み結果または閉じる操作を通知する。
function notifyComicViewer(type, message) {
  window.parent.postMessage({ type, message }, location.origin);
}

// 関数: 目次の見出しを階層順に並べる。
function flattenBookToc(items, depth = 0) {
  const chapters = [];
  for (const item of items) {
    if (item.href) chapters.push({ label: item.label, depth, destination: item.href });
    if (item.subitems) chapters.push(...flattenBookToc(item.subitems, depth + 1));
  }
  return chapters;
}

// 関数: 文字サイズを変えられる本文に表示設定を適用する。
function resizeBookText(step) {
  fontSize = Math.min(200, Math.max(75, fontSize + step));
  const style = `:root { font-size: ${fontSize}% !important; }`;
  bookView.renderer.setStyles(style);
  facingView?.renderer?.setStyles(style);
  facingAnchor = null;
}

// 関数: 左右キーとEscを、コミックビュワー共通のキー操作に渡す。
function handleBookKey(event) {
  if (event.target.closest?.("input, textarea, select, [contenteditable='true']")) return;
  let step = 0;
  if (event.key === "ArrowLeft") step = -1;
  else if (event.key === "ArrowRight") step = 1;
  else if (!event.ctrlKey && !event.altKey && !event.metaKey) {
    if (event.code === "KeyA") step = -1;
    if (event.code === "KeyD") step = 1;
  }
  if (!step && event.key !== "Escape") return;
  event.preventDefault();
  notifyComicViewer("nook-ebook-key", { key: event.key, step, shiftKey: event.shiftKey });
}

// 関数: ページ内の座標を、電子書籍全体の座標に換算する。
function bookPointer(doc, event) {
  const frame = doc === document ? null : doc.defaultView.frameElement;
  const rect = frame?.getBoundingClientRect();
  return {
    x: rect ? rect.left + event.clientX * rect.width / doc.defaultView.innerWidth : event.clientX,
    y: rect ? rect.top + event.clientY * rect.height / doc.defaultView.innerHeight : event.clientY,
  };
}

// 関数: 本文のクリック・ドラッグ・ホイールをコミックビュワーに渡す。
function bindBookInput(doc) {
  if (bookInputDocuments.has(doc)) return;
  bookInputDocuments.add(doc);
  let pointerId = null;
  let rightWheelUsed = false;
  const sendPointer = (event) => notifyComicViewer("nook-ebook-gesture", {
    ...bookPointer(doc, event), type: event.type, id: event.pointerId, mouse: event.pointerType === "mouse",
    screenX: event.screenX, screenY: event.screenY,
  });
  const cancel = (event) => {
    if (pointerId !== event.pointerId) return;
    pointerId = null;
    notifyComicViewer("nook-ebook-gesture", { type: "pointercancel", id: event.pointerId });
  };
  doc.addEventListener("keydown", handleBookKey);
  doc.addEventListener("pointerdown", (event) => {
    if (event.button === 2) rightWheelUsed = false;
    if (!event.isPrimary || event.button !== 0) {
      notifyComicViewer("nook-ebook-gesture", { type: "pointercancel", id: pointerId });
      pointerId = null;
      return;
    }
    if (event.target.closest?.("a[href], button, input, textarea, select, [contenteditable='true']")) return;
    pointerId = event.pointerId;
    if (bookCanPan && event.pointerType === "mouse") {
      event.target.setPointerCapture?.(pointerId);
      event.preventDefault();
    }
    sendPointer(event);
  });
  doc.addEventListener("pointercancel", cancel);
  doc.addEventListener("lostpointercapture", cancel);
  doc.addEventListener("pointerup", (event) => {
    if (pointerId !== event.pointerId) return;
    sendPointer(event);
    pointerId = null;
  });
  doc.addEventListener("pointermove", (event) => {
    if (pointerId === event.pointerId) sendPointer(event);
    const now = performance.now();
    if (event.pointerType !== "mouse" || event.buttons || now - lastBookPointerMove < 125) return;
    lastBookPointerMove = now;
    notifyComicViewer("nook-ebook-pointer");
  });
  doc.addEventListener("wheel", (event) => {
    const right = Boolean(event.buttons & 2);
    if (right) rightWheelUsed = true;
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? window.innerHeight : 1;
    event.preventDefault();
    notifyComicViewer("nook-ebook-wheel", {
      ...bookPointer(doc, event), delta: event.deltaY * unit, zoom: right || event.ctrlKey,
    });
  }, { passive: false });
  doc.addEventListener("contextmenu", (event) => {
    if (rightWheelUsed) event.preventDefault();
    rightWheelUsed = false;
  });
}

// 関数: 決まった寸法で1ページを組む。固定レイアウトの本も1枠に1ページだけ収める。
async function createBookPage(file, facing = false) {
  const book = await NookFoliate.makeBook(file);
  if (book.rendition?.layout === "pre-paginated") book.rendition.spread = "none";
  const view = document.createElement("foliate-view");
  if (facing) view.classList.add("book-facing");
  document.getElementById("book-content").append(view);
  view.addEventListener("external-link", (event) => event.preventDefault());
  view.addEventListener("load", (event) => bindBookInput(event.detail.doc));
  await view.open(book);
  if (!view.isFixedLayout) {
    view.renderer.setAttribute("max-column-count", "1");
    view.renderer.setAttribute("max-inline-size", "1200px");
    view.renderer.setStyles(`:root { font-size: ${fontSize}% !important; }`);
  }
  return view;
}

// 関数: ページ送りや見開きの更新を順番に実行する。
function queueBookJob(task) {
  bookJobs = bookJobs.then(task).catch((error) => notifyComicViewer("nook-ebook-command-error", error.message));
  return bookJobs;
}

// 関数: レイアウトに合わせて、指定した方向の端にいるか判定する。
function bookPageAtEdge(view, next) {
  if (!view.isFixedLayout) return next ? view.renderer.atEnd : view.renderer.atStart;
  return view.renderer.index === (next ? view.book.sections.length - 1 : 0);
}

// 関数: 共通のページ送りボタンに、前後のページがあるか伝える。
function notifyBookPageState() {
  const anchor = bookView.lastLocation?.cfi;
  const paired = bookSpread && anchor && facingAnchor === anchor;
  const next = paired
    ? facingView.classList.contains("book-facing-visible") && !bookPageAtEdge(facingView, true)
    : !bookPageAtEdge(bookView, true);
  notifyComicViewer("nook-ebook-page-state", { previous: !bookPageAtEdge(bookView, false), next });
}

// 関数: 見開きのもう一方に、現在の次のページを表示する。
async function updateFacingPage() {
  const anchor = bookView.lastLocation?.cfi;
  if (!bookSpread || !anchor || anchor === facingAnchor) return;
  facingView ??= await createBookPage(bookFile, true);
  await facingView.goTo(anchor);
  const before = facingView.lastLocation?.cfi;
  await facingView.next();
  facingView.classList.toggle("book-facing-visible", Boolean(before && facingView.lastLocation?.cfi !== before));
  facingAnchor = anchor;
  notifyBookPageState();
}

// 関数: 見開きなら2ページ、シングルなら1ページを送る。
async function turnBook(step) {
  if (bookSpread && step > 0) {
    await updateFacingPage();
    if (!facingView?.classList.contains("book-facing-visible")) return;
    if (bookPageAtEdge(facingView, true)) return;
  }
  const turn = step < 0 ? () => bookView.prev() : () => bookView.next();
  await turn();
  if (bookSpread) await turn();
  await updateFacingPage();
}

// 関数: 親画面から受け取ったファイルを開き、検索ヒットの章または先頭を表示する。
async function readBook(file, chapter, spread, page) {
  bookFile = file;
  bookSpread = Boolean(spread);
  const content = document.getElementById("book-content");
  content.style.setProperty("--book-page-width", `${page.width}px`);
  content.style.setProperty("--book-page-gap", `${page.gap}px`);
  content.classList.toggle("book-spread", bookSpread);
  bookView = await createBookPage(file);
  content.dir = bookView.book.dir === "rtl" ? "rtl" : "ltr";
  bookView.addEventListener("relocate", (event) => {
    const { fraction, tocItem, section } = event.detail;
    const chapter = bookToc.findIndex(({ destination }) => destination === (tocItem?.href ?? section?.current));
    notifyComicViewer("nook-ebook-progress", { fraction, chapter });
    notifyBookPageState();
    if (bookSpread) queueBookJob(updateFacingPage);
  });
  if (!bookView.book.sections.length) throw new Error("電子書籍にページがありません");
  bookToc = flattenBookToc(bookView.book.toc ?? []);
  if (!bookToc.length && bookView.book.sections.length > 1) {
    bookToc = bookView.book.sections.map((_, index) => ({ label: String(index + 1), depth: 0, destination: index }));
  }
  if (!bookView.isFixedLayout) resizeBookText(0);
  await bookView.goTo(Math.min(chapter, bookView.book.sections.length - 1));
  notifyComicViewer("nook-ebook-open", {
    toc: bookToc.map(({ label, depth }) => ({ label, depth })),
    resizable: !bookView.isFixedLayout,
  });
}

// 関数: 先頭を含め、指定した件数を全体から等間隔で選ぶ。
function sampleBookParts(parts, count) {
  if (parts.length <= count) return parts;
  return Array.from({ length: count }, (_, index) => parts[Math.floor(index * parts.length / count)]);
}

// 関数: 固定レイアウトのページに含まれる画像を読み出す。
async function fixedPageImage(section) {
  const pageUrl = await section.load();
  if (!pageUrl?.startsWith("blob:")) return null;
  const response = await fetch(pageUrl);
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  const image = page.querySelector("img, image");
  const src = image?.getAttribute("src") || image?.getAttribute("href") || image?.getAttribute("xlink:href");
  if (!src?.startsWith("blob:") && !src?.startsWith("data:image/")) return null;
  const data = await fetch(src);
  return createImageBitmap(await data.blob());
}

// 関数: 見本1枚に入る文字を、ページの横幅に合わせて折り返す。
function drawBookSample(context, text, width, height) {
  const inset = Math.round(width * 0.1);
  const lineHeight = Math.round(width * 0.077);
  context.fillStyle = "#f5eedc";
  context.fillRect(0, 0, width, height);
  context.fillStyle = "#28211b";
  context.font = `${Math.round(width * 0.052)}px serif`;
  let line = "";
  let y = inset + lineHeight;
  for (const letter of text) {
    if (context.measureText(line + letter).width > width - inset * 2) {
      context.fillText(line, inset, y);
      if (y + lineHeight > height - inset) return;
      line = "";
      y += lineHeight;
    }
    line += letter;
  }
  context.fillText(line, inset, y);
}

// 関数: EPUB・MOBI・AZW3の本文を抽出し、選んだページや抜粋を1枚の画像にする。
async function createBookThumbnail(file, columns) {
  const book = await NookFoliate.makeBook(file);
  const count = columns * columns;
  const fixed = book.rendition?.layout === "pre-paginated";
  const sections = book.sections.filter((section) => section.linear !== "no");
  const ordered = (sections.length ? sections : book.sections).map((section, index) => ({ section, index }));
  const selected = sampleBookParts(ordered, count);
  const alternatives = [];
  const samples = [];
  try {
    for (const item of [...selected, ...ordered.filter((candidate) => !selected.includes(candidate))]) {
      if (!selected.includes(item) && samples.length >= count) break;
      const { section, index } = item;
      if (fixed) {
        const bitmap = await fixedPageImage(section).catch(() => null);
        if (bitmap) {
          samples.push({ index, start: 0, content: bitmap });
          continue;
        }
      }
      const page = await section.createDocument?.();
      if (!page?.body) continue;
      page.body.querySelectorAll("style, script").forEach((element) => element.remove());
      const text = page.body.textContent.replace(/\s+/g, " ").trim();
      const characterLimit = 190;
      if (!text) continue;
      const starts = Array.from({ length: Math.ceil(text.length / characterLimit) }, (_, index) => index * characterLimit);
      const snippets = sampleBookParts(starts, fixed ? 1 : count).map((start) => ({
        index, start, content: text.slice(start, start + characterLimit),
      }));
      if (ordered.length >= count) {
        samples.push(snippets[0]);
        alternatives.push(...snippets.slice(1));
      } else {
        samples.push(...snippets);
      }
    }
    if (!samples.length) return "";
    if (samples.length < count) samples.push(...sampleBookParts(alternatives, count - samples.length));
    samples.sort((a, b) => a.index - b.index || a.start - b.start);
    const canvas = document.createElement("canvas");
    const width = 210;
    const height = 294;
    canvas.width = columns * width;
    canvas.height = columns * height;
    const context = canvas.getContext("2d");
    context.fillStyle = "#171717";
    context.fillRect(0, 0, canvas.width, canvas.height);
    sampleBookParts(samples, count).forEach(({ content }, index) => {
      context.save();
      context.translate((index % columns) * width, Math.floor(index / columns) * height);
      if (typeof content === "string") {
        drawBookSample(context, content, width - 2, height - 2);
      } else {
        const scale = Math.min((width - 2) / content.width, (height - 2) / content.height);
        context.drawImage(content, 0, 0, content.width * scale, content.height * scale);
      }
      context.restore();
    });
    return canvas.toDataURL("image/jpeg", 0.82);
  } finally {
    for (const { content } of samples) {
      if (typeof content !== "string") content.close();
    }
    book.destroy?.();
  }
}

window.addEventListener("message", async (event) => {
  if (event.source !== window.parent || event.origin !== location.origin) return;
  const { type, file, chapter, columns, action, value, spread, page } = event.data ?? {};
  if (type === "nook-ebook-command" && action === "pan") {
    bookCanPan = Boolean(value);
    return;
  }
  if (type === "nook-ebook-command" && bookView?.renderer) {
    queueBookJob(async () => {
      if (action === "turn") await turnBook(value);
      if (action === "chapter" && bookToc[value]) await bookView.goTo(bookToc[value].destination);
      if (action === "font" && !bookView.isFixedLayout) {
        resizeBookText(value);
        await new Promise(requestAnimationFrame);
        await updateFacingPage();
      }
      if (action === "spread") {
        bookSpread = Boolean(value);
        document.getElementById("book-content").classList.toggle("book-spread", bookSpread);
        facingAnchor = null;
        await updateFacingPage();
        notifyBookPageState();
      }
    });
    return;
  }
  if (opening) return;
  if (!(file instanceof File)) return;
  if (type === "nook-ebook-thumbnail" && [2, 3].includes(columns)) {
    opening = true;
    const source = await createBookThumbnail(file, columns).catch(() => "");
    notifyComicViewer(type, source);
    return;
  }
  if (type !== "nook-ebook-load") return;
  opening = true;
  try {
    await readBook(file, chapter, spread, page);
  } catch (error) {
    const message = error.message === "NOOK_BOOK_DRM" ? "DRM付きの電子書籍は開けません" : error.message;
    notifyComicViewer("nook-ebook-error", message);
  }
});
bindBookInput(document);

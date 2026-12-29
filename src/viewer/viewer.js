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
  tagButton: document.getElementById("overlay-tags"),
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
  previousPage: document.getElementById("comic-page-prev"),
  nextPage: document.getElementById("comic-page-next"),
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
  overlay.playButton.title = paused ? nookText("再生") : nookText("一時停止");
  overlay.playButton.setAttribute("aria-label", overlay.playButton.title);
}

// 関数: 表示中のファイルにタグが付いているか、編集ボタンに反映する。
function updateOverlayTags() {
  overlay.tagButton.setAttribute("aria-pressed", String(tagsForFile(overlayEntry?.path).length > 0));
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

// 関数: ランダム再生中は再生順、それ以外は一覧順で前後の項目を返す。
function playbackNeighbors(entry, step = 0) {
  return entry && autoplay.on && autoplay.mode === "shuffle"
    ? shuffledNeighbors(entry, step)
    : siblingMedia(entry);
}

// 関数: 項目を表示するビュワーの種類（video・image・comic・generic）を返す。フォルダーと未対応の種類は汎用。
function viewerKind(entry) {
  if (entry.is_dir) return "generic";
  const extension = entry.name.includes(".") ? entry.name.split(".").pop().toLowerCase() : "";
  if (VIDEO_EXTENSIONS.includes(extension)) return "video";
  if (IMAGE_COMIC_EXTENSIONS.includes(extension)) return "image";
  if (COMIC_EXTENSIONS.includes(extension) || EBOOK_EXTENSIONS.includes(extension) || extension === "pdf") return "comic";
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
  const { prev, next } = playbackNeighbors(current, step);
  const target = step < 0 ? prev : next;
  if (!target) {
    showStatus(step > 0 ? nookText("最後の項目です") : nookText("最初の項目です"));
    return;
  }
  showContent(target);
}

// 関数: ⏮⏭の押せる・押せないを今の項目に合わせる。
function updateNavButtons() {
  const { prev, next } = playbackNeighbors(overlayEntry);
  overlay.prevButton.disabled = !prev;
  overlay.nextButton.disabled = !next;
  updateOverlayTags();
  updateAutoplayButtons();
  // 宛先が未指定ならコピー・移動できない。
  // 共有フォルダー（ルート）は削除・リネーム・コピー・移動できず、フォルダーは詳細を出せない。
  const root = Boolean(overlayEntry?.is_root);
  const trash = Boolean(overlayEntry?.trashId);
  setSoftDisabled(overlay.copyButton, trash || !state.destination || root);
  setSoftDisabled(overlay.moveButton, trash || !state.destination || root);
  overlay.deleteButton.disabled = trash || root;
  overlay.renameButton.disabled = trash || root;
  overlay.tagButton.disabled = trash;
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
  const fail = (error) => showStatus(nookText`再生できません: ${path} ${nookMessage(error.message)}`, true);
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
// infoはサーバーの判定（詰め替え・H.264変換・時刻補正・動きの補間と映像の形式）。
async function confirmRepairVideo(entry, info) {
  const path = displayPath(entry.path);
  elements.repairMessage.textContent =
    {
      motion: nookText`「${path}」は3コマ周期で動きに偏りがあります。対象の区間を補間して滑らかにしますか？` +
        nookText("音声はそのままコピーします。映像の見え方が変わる場合があり、検証後に元のファイルを置き換えます。"),
      retime: nookText`「${path}」はフレーム間隔が繰り返し乱れています。音声をそのままコピーし、映像を等間隔に並べ直しますか？` +
        nookText("映像を再エンコードするため画質が変わる場合があり、検証後に元のファイルを置き換えます。"),
      transcode: nookText`「${path}」は映像の形式（${info.video_codec}）がブラウザで再生できません。H.264へ変換して修復しますか？` +
        nookText("画質が少し変わり、元のファイルは変換したものに置き換わります。長い動画は時間がかかります。"),
      remux: nookText`「${path}」は中身の形式（MPEG-TS）が合わず再生できません。画質を変えずにmp4へ詰め替えて修復しますか？元のファイルは修復したものに置き換わります。`,
    }[info.kind];
  if ((await showDialog(elements.repairDialog)) !== "ok") return false;
  showStatus(info.kind === "remux" ? nookText("修復中…") : nookText("映像を再エンコードして修復中…（長い動画は時間がかかります）"));
  try {
    await callApi("/api/video/repair", { path: entry.path, kind: info.kind });
  } catch (error) {
    showStatus(nookText`修復できません: ${path} ${nookMessage(error.message)}`, true);
    return false;
  }
  showStatus(nookText`「${entry.name}」を修復しました`);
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
    info = await callApi(`/api/video/repairable?${new URLSearchParams({ path: entry.path, motion: "1" })}`);
  } catch (error) {
    showStatus(nookText`修復できるか調べられません: ${displayPath(entry.path)} ${nookMessage(error.message)}`, true);
    return;
  }
  if (!info.repairable) {
    showStatus(nookText`「${entry.name}」は修復の対象ではありません`, true);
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
  overlay.speedButton.title = nookText`再生速度（${speed}x）`;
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
const AUTOPLAY_LABELS = { one: nookText("このコンテンツを連続再生"), list: nookText("全体を連続再生"), shuffle: nookText("全体をランダム再生") };
// 定数: 連続再生の切り替えボタンの絵（この動画は1回繰り返し、全体は再生リスト、ランダムはシャッフル）。
const AUTOPLAY_ICONS = {
  one: "repeat_one",
  list: "playlist_play",
  shuffle: "shuffle",
};
// 状態: 連続再生の設定と、ビュワーを開いている間のランダム再生順・現在位置。
const autoplay = loadAutoplay();
let shufflePlayback = null;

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
    toggle.title = autoplay.on ? nookText("連続再生をOFFにする") : nookText("連続再生をONにする");
    toggle.setAttribute("aria-label", toggle.title);
    mode.disabled = !autoplay.on;
    mode.title = nookText`${AUTOPLAY_LABELS[autoplay.mode]}（タップで切り替え）`;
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

// 関数: シャッフルした順番で前後を調べ、移動時だけ現在位置を更新する。
function shuffledNeighbors(current, step) {
  const key = `${state.mode}\n${state.path}`;
  if (shufflePlayback?.key !== key || shufflePlayback.order[shufflePlayback.index] !== current.path) {
    shufflePlayback = { key, order: [current.path], index: 0 };
  }
  const { order, index } = shufflePlayback;
  const entries = new Map(contentList().map((item) => [item.path, item]));
  entries.delete(current.path);

  // 一覧から消えた項目は飛ばし、残りがなければ次の一巡を末尾に追加する。
  let prevIndex = index - 1;
  while (prevIndex >= 0 && !entries.has(order[prevIndex])) prevIndex -= 1;
  let nextIndex = index + 1;
  while (nextIndex < order.length && !entries.has(order[nextIndex])) nextIndex += 1;
  if (nextIndex === order.length && entries.size) {
    for (const path of shuffled([...entries.keys()])) order.push(path);
  }

  const prev = entries.get(order[prevIndex]);
  const next = entries.get(order[nextIndex]);
  if (step < 0 && prev) shufflePlayback.index = prevIndex;
  if (step > 0 && next) shufflePlayback.index = nextIndex;
  return { prev, next };
}

// 関数: 連続再生（全体・ランダム）で次に表示する項目を返す。種類は問わず、最後の次は最初へ戻ってループ。
function nextAutoplayTarget(current) {
  if (autoplay.mode === "shuffle") return shuffledNeighbors(current, 1).next || current;
  const list = contentList();
  if (!list.length) return current;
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

// 関数: 連続再生の切り替えを保存し、現在のビュワーの前後ボタンに反映する。
function applyAutoplaySettings() {
  saveAutoplay();
  if (overlayEntry) {
    updateNavButtons();
  } else {
    updateAutoplayButtons();
    if (comicState.entry) renderComicMenu();
  }
  resetSlideTimer();
}

// 関数: 連続再生のON/OFFを切り替える（全ビュワー共通の設定）。
function toggleAutoplay() {
  autoplay.on = !autoplay.on;
  applyAutoplaySettings();
  showStatus(autoplay.on ? nookText`連続再生ON（${AUTOPLAY_LABELS[autoplay.mode]}）` : nookText("連続再生OFF"));
}

// 関数: 連続再生の切り替え（このコンテンツ→全体→ランダム）を進める。
function cycleAutoplayMode() {
  autoplay.mode = AUTOPLAY_MODES[(AUTOPLAY_MODES.indexOf(autoplay.mode) + 1) % AUTOPLAY_MODES.length];
  applyAutoplaySettings();
  showStatus(AUTOPLAY_LABELS[autoplay.mode]);
}

// イベント: 連続再生のON/OFFと、切り替え（重ね表示・コミックビュワー共通）。
overlay.autoplayButton.addEventListener("click", toggleAutoplay);
overlay.autoplayModeButton.addEventListener("click", cycleAutoplayMode);
comicAutoplay.toggle.addEventListener("click", toggleAutoplay);
comicAutoplay.mode.addEventListener("click", cycleAutoplayMode);
// イベント: コミックビュワーの連続再生ボタンを押したら、ボタンの表示を3秒数え直す。
for (const button of [comicAutoplay.toggle, comicAutoplay.mode, ...Object.values(comicNav)]) {
  button.addEventListener("click", () => showComicControls());
}
// イベント: コミックビュワーの⏮⏭で前・次のコンテンツへ移る。
comicNav.prev.addEventListener("click", () => moveContent(-1));
comicNav.next.addEventListener("click", () => moveContent(1));
comicNav.previousPage.addEventListener("click", () => moveComic(-1));
comicNav.nextPage.addEventListener("click", () => moveComic(1));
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
  const source = itemReadUrl("/api/file", entry, { v: `${entry.size}-${entry.mtime}` });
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
  return root.requestFullscreen ? root.requestFullscreen() : Promise.reject(new Error(nookText("非対応のブラウザです")));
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
  shufflePlayback = null;
  document.body.style.overflow = "";
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  // 最後に表示していたファイルの行を強調して、どこにいたか分かるようにする。
  if (shownPath) highlightEntry(shownPath);
  refreshTopBarHitTest();
}

// イベント: ✖で閉じる。
overlay.closeButton.addEventListener("click", closeOverlay);

// イベント: プレビューからファイルのタグを編集する。
overlay.tagButton.addEventListener("click", () => {
  const entry = overlayEntry;
  if (!entry) return;
  showControls();
  openTagMenu(entry);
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
  overlay.muteButton.title = video.muted ? nookText("ミュート解除") : nookText("ミュート");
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
  overlay.screenButton.title = full ? nookText("ウィンドウ表示") : nookText("フルスクリーン");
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
    requestViewerFullscreen().catch((error) => showStatus(nookText`フルスクリーンにできません: ${nookMessage(error.message)}`, true));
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
    showStatus(nookText`ピクチャーインピクチャーにできません: ${nookMessage(error.message)}`, true);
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
  overlay.volumeLabel.textContent = video.muted ? nookText`ミュート（音量 ${percent}%）` : nookText`音量 ${percent}%`;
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
    elements.confirmMessage.textContent = nookText`「${entry.name}」をゴミ箱に入れます。`;
    elements.confirmList.replaceChildren();
    if ((await showDeleteConfirmation(nookText("ゴミ箱に入れる"))) !== "ok") return;
    if (entry.operationStatus) return;
    // 削除前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    try {
      const data = await callApi("/api/delete", { paths: [entry.path] });
      if (!data.results[0].ok) throw new Error(nookMessage(data.results[0].error));
      state.checked.delete(entry.path);
      // 削除済みのファイルを読み続けないよう、再読み込み中は止めておく。
      overlayVideo()?.pause();
      await refreshAfterFileOperation(grouping, data.results, "削除済み");
      showStatus(nookText`「${entry.name}」を削除しました`);
      // 削除中に✖で閉じられていたら何もしない。
      if (overlayEntry !== entry) return;
      const target = targetPath && state.entries.find((item) => item.path === targetPath);
      if (!target) {
        closeOverlay();
        return;
      }
      showContent(target);
    } catch (error) {
      showStatus(nookMessage(error.message), true);
      alert(nookMessage(error.message));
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
  elements.infoBody.replaceChildren(document.createTextNode(nookText("調べています…")));
  const closed = showDialog(elements.infoDialog);
  try {
    const data = await callApi(itemReadUrl("/api/info", entry));
    const nodes = [];
    for (const section of data.sections || []) {
      const title = document.createElement("h3");
      title.textContent = nookText(section.title);
      const table = document.createElement("table");
      table.className = "info-table";
      for (const [label, value] of section.items) {
        const row = table.insertRow();
        const head = document.createElement("th");
        head.textContent = nookText(label);
        const cell = row.insertCell();
        cell.textContent = label === "種類" ? nookText(value) : value;
        row.prepend(head);
      }
      nodes.push(title, table);
    }
    elements.infoBody.replaceChildren(...nodes);
  } catch (error) {
    elements.infoBody.replaceChildren(document.createTextNode(nookText`詳細を読み込めません: ${nookMessage(error.message)}`));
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
      showStatus(nookText`「${entry.name}」を「${newName}」に変更しました`);
    } catch (error) {
      showStatus(nookMessage(error.message), true);
      alert(nookMessage(error.message));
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
const COMIC_EXTENSIONS = ["zip", "rar", "7z", "cbz", "cbr"];
// 定数: 本文を電子書籍の表示フレームで開く拡張子。
const EBOOK_EXTENSIONS = ["epub", "azw3", "mobi"];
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
  tag: "tag",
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
    label: nookText("前のコンテンツ"),
    icon: () => COMIC_ICONS.prevZip,
    disabled: () => !playbackNeighbors(comicState.entry).prev,
    // ボタンは⏮⏭と重なるので中央カードには出さない（タップエリアへの割り当てでは使える）。
    hidden: () => true,
    run: () => moveContent(-1),
  },
  {
    id: "nextZip",
    label: nookText("次のコンテンツ"),
    icon: () => COMIC_ICONS.nextZip,
    disabled: () => !playbackNeighbors(comicState.entry).next,
    hidden: () => true,
    run: () => moveContent(1),
  },
  {
    id: "spread",
    label: nookText("見開き／シングル"),
    icon: () => COMIC_ICONS.spread,
    pressed: () => comicState.spread,
    // 画像は1枚ずつ表示するので見開きは出さない。
    hidden: () => Boolean(comicState.images),
    disabled: () => Boolean(comicState.ebookFrame && !comicState.ebookToc),
    run: () => toggleComicSpread(),
  },
  {
    id: "fit",
    label: nookText("横／縦フィット"),
    icon: () => (comicState.fitWidth ? COMIC_ICONS.fitWidth : COMIC_ICONS.fitHeight),
    title: () => {
      if (comicState.fitWidth === null && !comicState.ebookFrame) return nookText("横／縦フィット");
      return comicState.fitWidth ? nookText("横フィット（縦フィットにする）") : nookText("縦フィット（横フィットにする）");
    },
    disabled: () => Boolean(comicState.ebookFrame && !comicState.ebookToc),
    run: () => toggleComicFit(),
  },
  {
    id: "pages",
    label: nookText("ページ選択"),
    icon: () => comicState.ebookFrame ? "view_list" : COMIC_ICONS.pages,
    title: () => nookText(comicState.ebookFrame ? "目次" : "ページ選択"),
    disabled: () => comicState.ebookFrame ? !comicState.ebookToc?.length : !comicState.count,
    // 画像は1枚ずつ表示するのでページ選択は出さない。
    hidden: () => Boolean(comicState.images),
    run: () => comicState.ebookFrame ? openEbookToc() : openComicPicker(),
  },
  {
    id: "fontSmaller",
    label: nookText("文字を小さく"),
    text: "A−",
    available: () => Boolean(comicState.ebookFrame),
    disabled: () => !comicState.ebookResizable,
    run: () => sendEbookCommand("font", -10),
  },
  {
    id: "fontLarger",
    label: nookText("文字を大きく"),
    text: "A+",
    available: () => Boolean(comicState.ebookFrame),
    disabled: () => !comicState.ebookResizable,
    run: () => sendEbookCommand("font", 10),
  },
  {
    id: "tapArea",
    label: nookText("タップエリア設定"),
    icon: () => (IS_TOUCH ? COMIC_ICONS.tapArea : COMIC_ICONS.tapAreaGrid),
    run: () => openTapEditor(),
  },
  {
    id: "fullscreen",
    label: nookText("フルスクリーン／普通"),
    icon: () => (document.fullscreenElement ? COMIC_ICONS.exitFullscreen : COMIC_ICONS.fullscreen),
    title: () => (document.fullscreenElement ? nookText("普通の表示にする") : nookText("フルスクリーンにする")),
    // ホーム画面から開いている（すでに全画面）ときは出さない。
    available: () => !IS_STANDALONE,
    run: () => toggleComicFullscreen(),
  },
  {
    id: "star",
    label: nookText("タグを編集"),
    className: "tag-toggle",
    icon: () => COMIC_ICONS.tag,
    pressed: () => tagsForFile(comicState.entry?.path).length > 0,
    run: () => openTagMenu(comicState.entry),
  },
  {
    id: "copyTo",
    label: nookText("宛先へコピー"),
    icon: () => COMIC_ICONS.copyTo,
    disabled: () => !state.destination,
    run: () => transferComic("copy"),
    // 長押し・右クリックは宛先の履歴から選んでコピーする（薄いときも動く）。
    secondary: (button) => openTransferDestinations(button, "copy", () => transferComic("copy")),
  },
  {
    id: "moveTo",
    label: nookText("宛先へ移動"),
    icon: () => COMIC_ICONS.moveTo,
    disabled: () => !state.destination,
    run: () => transferComic("move"),
    // 長押し・右クリックは宛先の履歴から選んで移動する（薄いときも動く）。
    secondary: (button) => openTransferDestinations(button, "move", () => transferComic("move")),
  },
  {
    id: "info",
    label: nookText("詳細"),
    icon: () => COMIC_ICONS.info,
    disabled: () => !comicState.entry,
    run: () => showFileInfo(comicState.entry),
  },
  {
    id: "rename",
    label: nookText("リネーム"),
    icon: () => COMIC_ICONS.rename,
    run: () => renameComic(),
  },
  {
    id: "delete",
    label: nookText("削除"),
    className: "danger",
    icon: () => COMIC_ICONS.delete,
    run: () => deleteComic(),
  },
  {
    id: "close",
    label: nookText("閉じる"),
    icon: () => COMIC_ICONS.close,
    run: () => closeComic(),
  },
];

// 定数: ゴミ箱のプレビューではファイル自体を変更する操作を出さない。
const COMIC_TRASH_EDIT_ITEMS = new Set(["star", "copyTo", "moveTo", "rename", "delete"]);
// 関数: 使えるメニュー項目を返す。
function comicMenuItems() {
  return COMIC_MENU_ITEMS.filter((item) =>
    (!comicState.entry?.trashId || !COMIC_TRASH_EDIT_ITEMS.has(item.id)) && (!item.available || item.available()));
}

// 関数: タップエリアに割り当てられる機能の一覧（なし・次・前・メニュー＋メニュー全項目）を返す。
function tapAreaActions() {
  return [
    { id: "none", label: "-", run: () => {} },
    { id: "next", label: nookText("次ページ"), run: () => moveComic(1) },
    { id: "prev", label: nookText("前ページ"), run: () => moveComic(-1) },
    { id: "menu", label: nookText("メニュー"), run: () => toggleComicControls() },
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
  const known = new Set(["none", "next", "prev", "menu", ...COMIC_MENU_ITEMS.map((item) => item.id)]);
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
    showStatus(nookText("タップエリアを保存できませんでした"), true);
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
    if (full) return itemReadUrl("/api/file", image, { v: image.mtime });
    return itemReadUrl("/api/comic/image", image, { v: image.mtime, size: small ? "thumb" : "screen" });
  }
  const entry = comicState.entry;
  // 元の画像・表示用の縮小版・ページ選択用の小画像（small）を選ぶ。
  const options = { page, v: entry.mtime };
  if (comicState.key) options.key = comicState.key;
  if (!full) options.size = small ? "thumb" : "screen";
  return itemReadUrl("/api/comic/page", entry, options);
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

// 関数: 書庫のメニューに使うSVGアイコン要素を作る。
function comicIcon(name) {
  return createIcon(name, "overlay-icon");
}

// 定数: PCで動画プレビューと同じ右端の縦一列に置く項目（動画と同じ順: ✖・🗑・✏・★・コピー・移動）。
const COMIC_DESKTOP_SIDE_IDS = ["close", "delete", "rename", "star", "copyTo", "moveTo", "info"];
// 定数: 電子書籍の中央操作を上段と下段に分け、文字サイズのボタンを隣に置く。
const EBOOK_MENU_ROWS = [
  ["spread", "fit", "pages", "tapArea"],
  ["fontSmaller", "fontLarger", "fullscreen"],
];
// 関数: メニューのボタンを定義から作り直す（アイコン・押下状態を今の状態に合わせる）。
// 動画プレビューと同じ機能は右端に置き、閲覧用の操作は中央に入れる。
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
  // ボタン間の余白をクリックしたら、中央のクリックと同じくアイコンを消す。
  card.addEventListener("click", (event) => {
    if (!event.target.closest("button")) hideComicControls();
  });
  if (comicState.ebookFrame) {
    for (const ids of EBOOK_MENU_ROWS) {
      const row = document.createElement("div");
      row.className = "ebook-menu-row";
      for (const id of ids) {
        const item = items.find((candidate) => candidate.id === id);
        if (item) row.append(comicMenuButton(item, "overlay-button"));
      }
      card.append(row);
    }
  } else {
    for (const item of items) {
      if (!COMIC_DESKTOP_SIDE_IDS.includes(item.id)) card.append(comicMenuButton(item, "overlay-button"));
    }
  }
  comic.desktop.replaceChildren(side, card, ...(corner.childElementCount ? [corner] : []));
  // 前後に移れる項目があるときだけ⏮⏭を有効にする。
  const { prev, next } = playbackNeighbors(comicState.entry);
  comicNav.prev.disabled = !prev;
  comicNav.next.disabled = !next;
  updateComicPageButtons();
}

// 関数: ページ送りを本文の有無と先頭・末尾に合わせて更新する。
function updateComicPageButtons() {
  const { images, count, index, ebookFrame, ebookPageState } = comicState;
  comicNav.previousPage.hidden = comicNav.nextPage.hidden = Boolean(images);
  comicNav.previousPage.disabled = ebookFrame ? !ebookPageState?.previous : !count || comicPrevIndex(index) < 0;
  comicNav.nextPage.disabled = ebookFrame ? !ebookPageState?.next : !count || index + comicGroup(index).length >= count;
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
  if (item.text) {
    button.textContent = item.text;
    button.classList.add("comic-font-button");
  } else {
    button.append(comicIcon(item.icon()));
  }
  button.addEventListener("click", () => {
    if (isSoftDisabled(button)) return;
    item.run();
    if (comicState.entry && !comicState.editing && !comicState.picking) showComicControls();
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
    comic.pages.classList.toggle("fit-width", fitWidth === true);
    comic.pages.classList.toggle("fit-page", fitWidth === null);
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
    image.alt = nookText`${page + 1}ページ`;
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
  if (comicState.ebookFrame) {
    sendEbookCommand("turn", step);
    return;
  }
  // 画像は1枚ずつ表示し、ページ送りの操作（タップエリア・←→）は前後の項目への移動にする。
  if (comicState.images) {
    moveContent(step);
    return;
  }
  const { index, count } = comicState;
  if (!count) return;
  const target = step > 0 ? index + comicGroup(index).length : comicPrevIndex(index);
  if (target < 0 || target >= count) {
    showStatus(step > 0 ? nookText("最後のページです") : nookText("最初のページです"));
    return;
  }
  comicState.index = target;
  renderComic();
}

// 関数: 見開き・シングルを切り替える。見開きにしたときは今のページから組を作る。
function toggleComicSpread() {
  if (comicState.images || (comicState.ebookFrame && !comicState.ebookToc)) return;
  comicState.spread = !comicState.spread;
  if (comicState.ebookFrame) {
    layoutEbook();
    sendEbookCommand("spread", comicState.spread);
    renderComicMenu();
    return;
  }
  if (comicState.spread) comicState.parity = comicState.index % 2;
  renderComic();
}

// 関数: 横・縦フィットを切り替える。全体表示からは先に横フィットへ切り替える。
function toggleComicFit() {
  comicState.fitWidth = !comicState.fitWidth;
  if (comicState.ebookFrame) {
    comicState.ebookZoom = 1;
    layoutEbook();
    comicState.ebookViewport.scrollTo(0, 0);
    renderComicMenu();
    return;
  }
  renderComic();
}

// 関数: フルスクリーン・普通の表示を切り替える。非対応のブラウザ（iPhone）はホーム画面に追加する手順を案内する。
function toggleComicFullscreen() {
  if (!document.fullscreenEnabled) {
    alert(
      nookText("このブラウザはフルスクリーンに対応していません。\n") +
        nookText("Safariの共有ボタン →「ホーム画面に追加」を選び、ホーム画面のアイコンから開くと、アドレスバーなしの全画面で表示できます。"),
    );
    return;
  }
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else requestViewerFullscreen().catch((error) => showStatus(nookText`フルスクリーンにできません: ${nookMessage(error.message)}`, true));
}

// 関数: 中央メニュー・前後ボタン・ページ番号を同時に表示し、3秒後に消す。
function showComicControls() {
  comic.root.classList.remove("controls-hidden");
  clearTimeout(comicControlsTimer);
  comicControlsTimer = setTimeout(hideComicControls, CONTROLS_HIDE_DELAY);
}

// 関数: ボタンとページ番号（中央カードも）を消す。
function hideComicControls() {
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.add("controls-hidden");
}

// 関数: ビュワーの操作ボタンを表示中か。
function comicCardOpen() {
  return !comic.root.classList.contains("controls-hidden");
}

// 関数: ボタンの表示・非表示を切り替える（「メニュー」エリアのタップ）。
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
  if (!viewport && comicState.ebookFrame) layoutEbook();
  // ピンチ拡大中は合わせ直さない（合わせると拡大が打ち消される）。
  if (!viewport || isComicZoomed()) return;
  const style = comic.root.style;
  style.left = `${viewport.offsetLeft}px`;
  style.top = `${viewport.offsetTop}px`;
  style.width = `${viewport.width}px`;
  style.height = `${viewport.height}px`;
  if (comicState.ebookFrame) layoutEbook();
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

// 関数: スマホで別の画像・作品を開くたびに、全体表示の倍率と位置へ戻す。
function resetMobileComicFit() {
  if (!IS_TOUCH) return;
  comicState.fitWidth = null;
  resetComicZoom();
}

// 関数: 画像を1枚だけのページとして表示する（ページ送りはなく、前後は一覧の並びの項目へ移る）。
function loadImageComic(entry) {
  clearEbookFrame();
  resetMobileComicFit();
  Object.assign(comicState, { entry, images: [entry], count: 1, index: 0, parity: 1, key: "" });
  comic.root.classList.remove("comic-loading");
  comic.root.classList.add("comic-images");
  clearComicImages();
  renderComic();
  // タップエリアの機能で移ったときは、スマホでもメニューを出さない（消えたまま）。
  if (comicTapQuiet && IS_TOUCH) return;
  if (IS_TOUCH || comicCardOpen()) showComicControls();
}

// 関数: 画像の並びの中の、表示中の画像の情報を差し替える（リネーム・★の後）。
function replaceComicImage(oldPath, entry) {
  const images = comicState.images;
  const position = images ? images.findIndex((item) => item.path === oldPath) : -1;
  if (position >= 0) images[position] = entry;
}

// 関数: 書庫を展開して指定ページを表示する。スマホでは新しい作品を全体表示で開く。
async function loadComic(entry, startPage = 0) {
  clearEbookFrame();
  // タップエリアの機能で移ったときは、展開中・展開後ともメニューを出さない（「展開中…」だけ出す）。
  const quiet = comicTapQuiet && IS_TOUCH;
  Object.assign(comicState, { entry, images: null, count: 0, index: 0, parity: 1, key: "" });
  comic.stage.replaceChildren();
  clearComicImages();
  const extension = entry.name.split(".").pop().toLowerCase();
  const ebook = EBOOK_EXTENSIONS.includes(extension);
  if (!ebook) resetMobileComicFit();
  comic.counter.textContent = nookText(ebook || extension === "pdf" ? "読み込み中…" : "展開中…");
  // 展開中はアイコンを消していても「展開中…」を見せる。
  comic.root.classList.add("comic-loading");
  comic.root.classList.remove("comic-images");
  // スマホは展開中ずっと表示する。PCは今の表示・非表示を保つ（出さずに始める）。
  if (IS_TOUCH && !quiet) {
    comic.root.classList.remove("controls-hidden");
    clearTimeout(comicControlsTimer);
  }
  renderComicMenu();
  if (ebook) {
    openEbookFrame(entry, startPage);
    renderComicMenu();
    return;
  }
  let data;
  try {
    data = await callApi(itemReadUrl("/api/comic", entry));
  } catch (error) {
    if (comicState.entry === entry) {
      comic.root.classList.remove("comic-loading");
      closeComic();
    }
    showStatus(nookMessage(error.message), true);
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
  if (IS_TOUCH || comicCardOpen()) showComicControls();
}

// switchingはほかのビュワーへ替えるとき（フルスクリーン・一覧の強調はそのまま）。
function closeComic({ switching = false } = {}) {
  const shownPath = comicState.entry?.path;
  clearEbookFrame();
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
  shufflePlayback = null;
  document.body.style.overflow = "";
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  // 最後に表示していた書庫（前後のZIPで移っていれば移った先）の行を強調する。
  if (shownPath) highlightEntry(shownPath);
  refreshTopBarHitTest();
}

// 関数: 電子書籍のフレームを破棄し、読み込み中なら中止する。
function clearEbookFrame() {
  comicState.ebookRequest?.abort();
  comicState.ebookViewport?.remove();
  comicState.ebookRequest = comicState.ebookFrame = null;
  comicState.ebookViewport = null;
  comicState.ebookPointer = null;
  comicState.ebookCanPan = false;
  comicState.ebookToc = null;
  comicState.ebookPageState = null;
  comicState.ebookCurrent = -1;
  comicState.ebookResizable = false;
  comic.root.classList.remove("comic-ebook");
}

// 定数: 組版に使う1ページの大きさと見開きの綴じ目。
const EBOOK_PAGE_WIDTH = 680;
const EBOOK_PAGE_HEIGHT = 960;
const EBOOK_PAGE_GAP = 18;

// 関数: 組版済みのページを、縦・横フィットと倍率に合わせて表示する。
function layoutEbook() {
  const { ebookViewport: viewport, ebookFrame: frame, ebookZoom, spread, fitWidth } = comicState;
  const width = spread ? EBOOK_PAGE_WIDTH * 2 + EBOOK_PAGE_GAP : EBOOK_PAGE_WIDTH;
  const height = EBOOK_PAGE_HEIGHT;
  const wideScale = viewport.clientWidth / width;
  const baseScale = fitWidth ? wideScale : Math.min(wideScale, viewport.clientHeight / height);
  const scale = baseScale * ebookZoom;
  const shownWidth = width * scale;
  const shownHeight = height * scale;
  const sheet = frame.parentElement;
  sheet.style.width = `${shownWidth}px`;
  sheet.style.height = `${shownHeight}px`;
  sheet.style.marginTop = `${Math.max(0, (viewport.clientHeight - shownHeight) / 2)}px`;
  frame.style.width = `${width}px`;
  frame.style.height = `${height}px`;
  frame.style.transform = `scale(${scale})`;
  const canPan = shownWidth > viewport.clientWidth + 1 || shownHeight > viewport.clientHeight + 1;
  if (comicState.ebookCanPan !== canPan) {
    comicState.ebookCanPan = canPan;
    sendEbookCommand("pan", canPan);
  }
}

// 関数: 本文と余白のクリックを共通処理し、ドラッグでは表示範囲を移動する。
function handleEbookPointer(point) {
  const { ebookViewport: viewport, editing, picking, ebookToc, ebookCanPan } = comicState;
  if (!viewport || editing || picking || !ebookToc) return;
  const { type, id, screenX, screenY, clientX, clientY, mouse } = point;
  if (type === "pointerdown") {
    comicState.ebookPointer = {
      id, screenX, screenY, time: performance.now(), moved: false, pan: mouse && ebookCanPan,
      left: viewport.scrollLeft, top: viewport.scrollTop,
    };
    return;
  }
  const start = comicState.ebookPointer;
  if (!start || (id !== start.id && id != null)) return;
  if (type === "pointercancel") {
    comicState.ebookPointer = null;
    return;
  }
  const dx = screenX - start.screenX;
  const dy = screenY - start.screenY;
  start.moved ||= Math.hypot(dx, dy) >= COMIC_TAP_MOVE_LIMIT;
  if (start.moved && start.pan) viewport.scrollTo(start.left - dx, start.top - dy);
  if (type !== "pointerup") return;
  comicState.ebookPointer = null;
  if (!start.moved && performance.now() - start.time < COMIC_TAP_MAX_DURATION) {
    runComicTap(clientX, clientY, mouse);
  }
}

// 関数: 通常ホイールは上下移動、修飾操作はカーソル位置を基準に拡大・縮小する。
function wheelEbook(delta, zoom, x, y) {
  const { ebookViewport: viewport, ebookFrame: frame } = comicState;
  if (!delta || !viewport) return;
  if (!zoom) {
    viewport.scrollTop += delta;
    return;
  }
  const before = frame.getBoundingClientRect();
  const fx = (x - before.left) / before.width;
  const fy = (y - before.top) / before.height;
  comicState.ebookZoom = Math.max(1, Math.min(COMIC_MAX_SCALE, comicState.ebookZoom * Math.exp(-delta * 0.0015)));
  layoutEbook();
  const after = frame.getBoundingClientRect();
  viewport.scrollLeft += after.left + fx * after.width - x;
  viewport.scrollTop += after.top + fy * after.height - y;
}

// 関数: サーバーで形式を確認した電子書籍を表示フレーム用に取得する。
async function fetchEbookFile(entry, signal) {
  const url = itemReadUrl("/api/file", entry, { ebook: 1 });
  const response = await fetch(url, { signal });
  if (!response.ok) {
    const { error } = await response.json();
    throw new Error(error || response.statusText);
  }
  return new File([await response.blob()], entry.name);
}

// 状態: 一覧の描き直しで電子書籍を再読込しないよう、合成済みサムネイルを保持する。
const ebookGridThumbs = new Map();

// 関数: 読書用と同じ隔離フレームに電子書籍を渡し、本文の見本を受け取る。
function ebookGridThumbnail(entry, columns) {
  const key = JSON.stringify([entry.path, entry.mtime, columns, entry.trashId]);
  if (ebookGridThumbs.has(key)) return ebookGridThumbs.get(key);
  const preview = new Promise((resolve) => {
    const request = new AbortController();
    const frame = document.createElement("iframe");
    frame.hidden = true;
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin");
    frame.src = "/ebook-reader";
    const finish = (src = "") => {
      if (request.signal.aborted) return;
      clearTimeout(timer);
      request.abort();
      window.removeEventListener("message", receive);
      frame.remove();
      if (!src) ebookGridThumbs.delete(key);
      resolve(src);
    };
    const receive = (event) => {
      if (event.source !== frame.contentWindow || event.origin !== location.origin) return;
      if (event.data?.type === "nook-ebook-thumbnail") {
        const src = event.data.message;
        finish(typeof src === "string" && src.startsWith("data:image/jpeg;") ? src : "");
      }
    };
    const timer = setTimeout(finish, 20000);
    window.addEventListener("message", receive);
    frame.addEventListener("load", async () => {
      try {
        const file = await fetchEbookFile(entry, request.signal);
        frame.contentWindow?.postMessage({ type: "nook-ebook-thumbnail", file, columns }, location.origin);
      } catch {
        finish();
      }
    }, { once: true });
    document.body.append(frame);
  });
  ebookGridThumbs.set(key, preview);
  if (ebookGridThumbs.size > 48) ebookGridThumbs.delete(ebookGridThumbs.keys().next().value);
  return preview;
}

// 関数: 書籍を取得して、専用の表示フレームに渡す。
function openEbookFrame(entry, chapter) {
  const request = new AbortController();
  const viewport = document.createElement("div");
  viewport.className = "comic-ebook-viewport";
  const sheet = document.createElement("div");
  sheet.className = "comic-ebook-sheet";
  const frame = document.createElement("iframe");
  comicState.ebookRequest = request;
  comicState.ebookFrame = frame;
  comicState.ebookViewport = viewport;
  comicState.ebookZoom = 1;
  frame.className = "comic-ebook-frame";
  frame.title = entry.name;
  frame.setAttribute("sandbox", "allow-scripts allow-same-origin");
  frame.src = "/ebook-reader";
  frame.addEventListener("load", async () => {
    try {
      const file = await fetchEbookFile(entry, request.signal);
      const page = { width: EBOOK_PAGE_WIDTH, gap: EBOOK_PAGE_GAP };
      frame.contentWindow?.postMessage({ type: "nook-ebook-load", file, chapter, spread: comicState.spread, page }, location.origin);
    } catch (error) {
      if (request.signal.aborted) return;
      closeComic();
      showStatus(nookMessage(error.message), true);
    }
  }, { once: true });
  let rightWheelUsed = false;
  viewport.addEventListener("pointerdown", (event) => {
    if (event.button === 2) rightWheelUsed = false;
    if (!event.isPrimary || event.button !== 0) {
      handleEbookPointer({ type: "pointercancel" });
      return;
    }
    if (event.pointerType === "mouse" && comicState.ebookCanPan) {
      viewport.setPointerCapture(event.pointerId);
      event.preventDefault();
    }
    handleViewportPointer(event);
  });
  // 関数: 本文フレームの外側の余白でも同じタップ領域を使う。
  const handleViewportPointer = (event) => handleEbookPointer({
    type: event.type, id: event.pointerId, mouse: event.pointerType === "mouse",
    screenX: event.screenX, screenY: event.screenY, clientX: event.clientX, clientY: event.clientY,
  });
  for (const type of ["pointermove", "pointerup", "pointercancel"]) {
    viewport.addEventListener(type, handleViewportPointer);
  }
  viewport.addEventListener("lostpointercapture", (event) => {
    handleEbookPointer({ type: "pointercancel", id: event.pointerId });
  });
  viewport.addEventListener("wheel", (event) => {
    if (event.ctrlKey || (event.buttons & 2)) {
      event.preventDefault();
      if (event.buttons & 2) rightWheelUsed = true;
      wheelEbook(wheelPixels(event), true, event.clientX, event.clientY);
    }
  }, { passive: false });
  viewport.addEventListener("contextmenu", (event) => {
    if (rightWheelUsed) event.preventDefault();
    rightWheelUsed = false;
  });
  comic.root.classList.add("comic-ebook");
  sheet.append(frame);
  viewport.append(sheet);
  comic.root.prepend(viewport);
  layoutEbook();
}

// 関数: 現在の電子書籍にページ送り・目次移動・文字サイズ変更を伝える。
function sendEbookCommand(action, value) {
  comicState.ebookFrame?.contentWindow?.postMessage({ type: "nook-ebook-command", action, value }, location.origin);
}

// イベント: 現在表示中の電子書籍からの通知だけを受け取る。
window.addEventListener("message", (event) => {
  const frame = comicState.ebookFrame;
  if (!frame || event.source !== frame.contentWindow || event.origin !== location.origin) return;
  const { type, message } = event.data ?? {};
  if (type === "nook-ebook-open") {
    comicState.ebookToc = message.toc;
    comicState.ebookResizable = message.resizable;
    sendEbookCommand("pan", comicState.ebookCanPan);
    comic.root.classList.remove("comic-loading");
    renderComicMenu();
    if (IS_TOUCH || comicCardOpen()) showComicControls();
    frame.focus();
  } else if (type === "nook-ebook-progress") {
    comicState.ebookCurrent = message.chapter;
    comic.counter.textContent = Number.isFinite(message.fraction) ? `${Math.round(message.fraction * 100)}%` : "";
  } else if (type === "nook-ebook-page-state") {
    comicState.ebookPageState = message;
    updateComicPageButtons();
  } else if (type === "nook-ebook-gesture") {
    const rect = frame.getBoundingClientRect();
    const scale = rect.width / frame.clientWidth;
    handleEbookPointer({ ...message, clientX: rect.left + message.x * scale, clientY: rect.top + message.y * scale });
  } else if (type === "nook-ebook-wheel") {
    if (comicState.editing || comicState.picking) return;
    const rect = frame.getBoundingClientRect();
    const scale = rect.width / frame.clientWidth;
    wheelEbook(message.delta, message.zoom, rect.left + message.x * scale, rect.top + message.y * scale);
  } else if (type === "nook-ebook-pointer") {
    if (!comicState.editing && !comicState.picking) showComicControls();
  } else if (type === "nook-ebook-key") {
    handleComicKey(message);
  } else if (type === "nook-ebook-command-error") {
    showStatus(nookMessage(message), true);
  } else if (type === "nook-ebook-close" || type === "nook-ebook-error") {
    closeComic();
    if (type === "nook-ebook-error") showStatus(nookMessage(message || "電子書籍を開けません"), true);
  }
});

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
  clearTimeout(comicControlsTimer);
  comicControlsTimer = null;
  comic.root.classList.remove("controls-hidden");
  try {
    return await task();
  } finally {
    if (comicState.entry && !comicState.editing) showComicControls();
  }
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
      showStatus(nookText`「${entry.name}」を「${newName}」に変更しました`);
    } catch (error) {
      showStatus(nookMessage(error.message), true);
      alert(nookMessage(error.message));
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
    elements.confirmMessage.textContent = nookText`「${entry.name}」をゴミ箱に入れます。`;
    elements.confirmList.replaceChildren();
    if ((await showDeleteConfirmation(nookText("ゴミ箱に入れる"))) !== "ok") return;
    if (entry.operationStatus) return;
    // 削除前の並びで次の表示先を決めておく。
    const { prev, next } = siblingMedia(entry);
    const targetPath = (next || prev)?.path;
    try {
      const data = await callApi("/api/delete", { paths: [entry.path] });
      if (!data.results[0].ok) throw new Error(nookMessage(data.results[0].error));
      state.checked.delete(entry.path);
      await refreshAfterFileOperation(grouping, data.results, "削除済み");
      showStatus(nookText`「${entry.name}」を削除しました`);
      // 削除中に✖で閉じられた・別の書庫へ移った場合は何もしない。
      if (comicState.entry !== entry) return;
      // 次の項目（種類を問わない）を合ったビュワーで開く。
      const target = targetPath && state.entries.find((item) => item.path === targetPath);
      if (target) showContent(target);
      else closeComic();
    } catch (error) {
      showStatus(nookMessage(error.message), true);
      alert(nookMessage(error.message));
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
    image.alt = nookText`${page + 1}ページ`;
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
  comicState.ebookFrame?.focus();
}

// 関数: コミックのページ選択と同じ画面で、電子書籍の目次を開く。
function openEbookToc() {
  if (!comicState.ebookToc?.length) return;
  comicState.picking = true;
  hideComicControls();
  comic.pickerCount.textContent = nookText("目次");
  const items = comicState.ebookToc.map(({ label, depth }, index) => {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "comic-picker-item comic-ebook-chapter";
    item.dataset.page = String(index);
    item.style.paddingInlineStart = `${0.8 + Math.min(depth, 5) * 0.9}rem`;
    item.textContent = label;
    item.classList.toggle("current", index === comicState.ebookCurrent);
    return item;
  });
  comic.pickerList.replaceChildren(...items);
  comic.picker.hidden = false;
  const current = items[comicState.ebookCurrent] || items[0];
  current.focus({ preventScroll: true });
  current.scrollIntoView({ block: "nearest" });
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
  if (!item) return;
  if (comicState.ebookFrame) {
    sendEbookCommand("chapter", Number(item.dataset.page));
    closeComicPicker();
  } else {
    jumpComicPage(Number(item.dataset.page));
  }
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
  if (comicState.ebookFrame) comic.editorClose.focus();
}

// 関数: タップエリア設定を閉じてビュワーへ戻る（変更はその都度保存済み）。
function closeTapEditor() {
  comicState.editing = false;
  comic.editor.hidden = true;
  comic.editor.querySelectorAll(".tap-line, .tap-cell").forEach((element) => element.remove());
  showComicControls();
  comicState.ebookFrame?.focus();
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
    select.setAttribute("aria-label", nookText`エリア${index + 1}の機能`);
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
// 状態: touchend待ちのタップ。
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
function runComicTap(clientX, clientY, mouse = false) {
  // タッチで表示した操作メニューは、本文をタップすると閉じる。
  if (!mouse && comicCardOpen()) {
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
    comicInertia = false;
    if (!event.isPrimary) {
      if (comicPointerStart) comicPointerStart.multi = true;
      return;
    }
    // 画像の差し替えなどで終了通知が届かなかった場合も、次の主ポインターで判定をやり直す。
    comicPointerStart = {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      time: performance.now(),
      multi: false,
    };
  },
  true,
);

// イベント: 離した瞬間にタップを判定して、すぐ実行する（clickを待つとスマホでは遅れるため）。
// 1本指・移動10px未満・0.5秒未満の場合をタップとする（慣性で動いている途中のタップも、慣性を止めて実行する）。
comic.pages.addEventListener(
  "pointerup",
  (event) => {
    const start = comicPointerStart;
    if (!start || start.id !== event.pointerId) return;
    comicPointerStart = null;
    if (start.multi || comicState.editing || !comicState.count) return;
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) >= COMIC_TAP_MOVE_LIMIT) return;
    if (performance.now() - start.time >= COMIC_TAP_MAX_DURATION) return;
    if (event.pointerType === "mouse") {
      runComicTap(event.clientX, event.clientY, true);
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

// イベント: ドラッグ以外のマウス移動で全操作を表示する。
comic.root.addEventListener("pointermove", (event) => {
  if (!comicState.entry || comicState.editing || comicState.picking || event.pointerType !== "mouse" || event.buttons) return;
  showComicControls();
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
function handleComicKey(event) {
  if (!comicState.entry || document.querySelector("dialog[open]") || !elements.destMenu.hidden) return;
  if (event.key === "Escape") {
    event.preventDefault?.();
    if (comicState.picking) closeComicPicker();
    else if (comicState.editing) closeTapEditor();
    else closeComic();
    return;
  }
  if (comicState.editing || comicState.picking) return;
  const step = event.step ?? overlayKeyStep(event);
  if (!step) return;
  event.preventDefault?.();
  if (event.shiftKey || comicState.images) moveContent(step);
  else moveComic(-step);
}
document.addEventListener("keydown", handleComicKey);


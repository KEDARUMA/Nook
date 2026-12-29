"""Eventトリマーの保存設定・進捗と、元動画を置き換える前の編集処理。"""

import csv
import json
import math
import os
import re
import subprocess
import threading
import uuid
from fractions import Fraction
from glob import escape
from pathlib import Path

# 状態: 設定・進捗の読み書きと、同一サーバーでの二重実行を直列化する。
LOCK = threading.RLock()
ACTIVE: dict[Path, threading.Event] = {}
# 定数: 出力は元の拡張子と対応するコンテナーにする。
FORMATS = {
    ".mp4": "mp4",
    ".mov": "mov",
    ".mkv": "matroska",
    ".avi": "avi",
    ".webm": "webm",
}
# 定数: サーバー専用の保存ファイル名。入力されたファイル名は表示にだけ使う。
STORED_NAME = re.compile(r"[0-9a-f]{32}\.[a-z0-9]+")


class StopRequested(Exception):
    """利用者がEventトリマーの停止を要求した。"""


def check_stop(cancel: threading.Event) -> None:
    """次の処理や上書きに進む前に停止要求を確認する。"""
    if cancel.is_set():
        raise StopRequested()


def state_path(ledger_path: Path) -> Path:
    """設定・進捗を台帳と同じ場所に保存する。"""
    return ledger_path.with_name("event-trimmer.json")


def load(path: Path) -> dict:
    """最後に確定した設定と進捗を読む。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"settings": [], "job": None}


def save(path: Path, data: dict) -> None:
    """設定や進捗を途中の内容が見えない形で保存する。"""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def settings_values(body: dict) -> dict:
    """保存できる見本パス・しきい値・削除時刻の組を検証する。"""
    reference = body.get("reference")
    scope = body.get("scope")
    threshold = body.get("threshold", 0.99)
    start, end = body.get("start"), body.get("end")
    if not isinstance(reference, str) or not reference or len(reference) > 4096:
        raise ValueError("見本ファイルを指定してください")
    if scope is not None and (not isinstance(scope, str) or len(scope) > 4096):
        raise ValueError("対象ディレクトリが不正です")
    try:
        valid = all(not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
                    for value in (threshold, start, end))
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError("しきい値と開始・終了時刻を数値で入力してください")
    if not 0 <= threshold <= 1 or not 0 <= start < end:
        raise ValueError("しきい値は0～1、時刻は0以上で終了を開始より後にしてください")
    return {"reference": reference, "scope": scope, "threshold": threshold, "start": start, "end": end}


def reference_directory(ledger_path: Path) -> Path:
    """アップロードした見本と事前に作ったベクトルの保存先。"""
    return ledger_path.with_name("event-trimmer-references")


def reference_file(ledger_path: Path, name: str) -> Path:
    """サーバーが発行したファイル名だけを保存領域内のパスにする。"""
    if not STORED_NAME.fullmatch(name):
        raise ValueError("保存された見本の識別子が不正です")
    directory = reference_directory(ledger_path)
    if directory.is_symlink():
        raise ValueError("見本の保存先がリンクになっています")
    return directory / name


def embedding_name(setting_id: str) -> str:
    """新モデルの見本ベクトルを旧キャッシュとは異なる名前で保存する。"""
    return f"{uuid.uuid5(uuid.NAMESPACE_URL, f'embeddinggemma2-256:{setting_id}').hex}.json"


def store_reference(ledger_path: Path, suffix: str, stream, length: int) -> str:
    """選択・ドロップされた見本を、全バイト受け取ってから公開する。"""
    name = f"{uuid.uuid4().hex}{suffix}"
    path = reference_file(ledger_path, name)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    temporary = path.with_suffix(".upload")
    try:
        with temporary.open("xb") as output:
            while length:
                chunk = stream.read(min(length, 1024 * 1024))
                if not chunk:
                    raise ValueError("見本ファイルの受信が途中で終わりました")
                output.write(chunk)
                length -= len(chunk)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return name


def update_job(path: Path, **changes) -> None:
    """現在の実行情報だけを更新し、他の端末で変更した設定を保持する。"""
    with LOCK:
        data = load(path)
        data["job"].update(changes)
        save(path, data)


def probe(path: Path) -> dict:
    """コンテナー、全トラック、チャプターと長さを取得する。"""
    completed = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-show_chapters", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=60,
    )
    return json.loads(completed.stdout)


def _keyframes(source: Path, time_base: str) -> list[Fraction]:
    """映像のキーフレームを丸める前の表示時刻で取得する。"""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts,flags",
         "-of", "csv=p=0", str(source)],
        capture_output=True, text=True, check=True, timeout=120,
    )
    unit = Fraction(time_base)
    return sorted({
        int(row[0]) * unit for row in csv.reader(result.stdout.splitlines())
        if len(row) >= 2 and "K" in row[1] and "D" not in row[1] and row[0] != "N/A"
    })


def _edit_prefix(temporary: Path) -> Path:
    """連結リストで安全に参照でき、再起動後も見つけられる一時ファイルの接頭辞。"""
    return temporary.with_name(temporary.name.removeprefix(".") + "-")


def cleanup_edit(temporary: Path) -> None:
    """上書き前の出力、分割片とリストを通常終了時・再起動時に掃除する。"""
    prefix = _edit_prefix(temporary)
    for part in prefix.parent.glob(escape(prefix.name) + "*"):
        part.unlink(missing_ok=True)
    temporary.unlink(missing_ok=True)


def _track_signature(streams: list[dict]) -> tuple:
    """映像とすべての音声トラックの順序・コーデック・主要な属性を照合する。"""
    return tuple(tuple(stream.get(key) for key in (
        "codec_type", "codec_name", "width", "height", "pix_fmt", "channels", "sample_rate",
    )) for stream in streams)


def _stream_packets(path: Path, interval: str, selector: str = "v:0") -> list[dict]:
    """指定範囲のパケットの時刻、フラグと圧縮データのハッシュを取得する。"""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", selector, "-read_intervals", interval,
         "-show_entries", "packet=pts,flags,data_hash", "-show_data_hash", "sha256", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=120,
    )
    return json.loads(result.stdout).get("packets", [])


def _track_tail(path: Path, stream: dict, end: Fraction) -> tuple[dict, set[str]]:
    """トラック末尾の最後の再生パケットと、それより後ろの非表示パケットを返す。"""
    packets = _stream_packets(path, f"{max(0.0, float(end) - 2):.6f}%", str(stream["index"]))
    visible = max(
        (packet for packet in packets if "pts" in packet and "D" not in packet["flags"]),
        key=lambda packet: packet["pts"], default={},
    )
    discarded = {
        packet["data_hash"] for packet in packets
        if visible and "pts" in packet and packet["pts"] > visible["pts"] and "D" in packet["flags"]
    }
    return visible, discarded


def _copy_prefix_cut(
    source: Path, temporary: Path, cut: Fraction, data: dict, video: dict, muxer: str, ffmpeg: list[str], run,
) -> bool:
    """残すキーフレームへシークし、出力の先頭がそのパケットと一致するか照合する。"""
    pts = int(cut / Fraction(video["time_base"]))
    source_packets = _stream_packets(source, f"%{float(cut + 1):.6f}")
    expected = next((
        packet.get("data_hash") for packet in source_packets
        if packet.get("pts") == pts and "K" in packet["flags"] and "D" not in packet["flags"]
    ), None)
    if expected is None:
        return False
    tracks = [(stream, _track_span(stream, data["format"])[1]) for stream in data["streams"]]
    video_end = _track_span(video, data["format"])[1]
    _, hidden = _track_tail(source, video, video_end)
    duration = max(end for _, end in tracks) - cut
    # PTSが再生終了を超える非表示フレームを、再生対象としてコピーし直さない。
    limit = ["-t", f"{float(duration):.6f}"] if hidden else []
    run([
        *ffmpeg, "-seek_timestamp", "1", "-ss", f"{float(cut):.6f}", "-i", str(source),
        "-map", "0", "-c", "copy", *limit, "-f", muxer, str(temporary),
    ], float(duration), 0, 0.95)
    first = next(iter(_stream_packets(temporary, "%+#1")), {})
    if first.get("data_hash") != expected or "K" not in first["flags"] or "D" in first["flags"]:
        return False
    if hidden:
        for stream, end in tracks:
            original_last, original_hidden = _track_tail(source, stream, end)
            edited_tail = _stream_packets(temporary, f"{max(0.0, float(end - cut) - 2):.6f}%", str(stream["index"]))
            visible = {packet["data_hash"] for packet in edited_tail if "D" not in packet["flags"]}
            if original_last.get("data_hash") not in visible or original_hidden & visible:
                raise ValueError("再生対象だった末尾の映像または音声を維持できません")
    return True


def copy_edit(source: Path, temporary: Path, start: float, end: float, run) -> None:
    """削除の境界をキーフレームに合わせ、残る部分の映像と音声をコピーする。"""
    data = probe(source)
    streams = data["streams"]
    videos = [stream for stream in streams if stream["codec_type"] == "video"]
    if (len(videos) != 1 or any(stream["codec_type"] not in {"video", "audio"} for stream in streams)
            or data.get("chapters") or videos[0].get("disposition", {}).get("attached_pic")):
        raise ValueError("追加トラックまたはチャプター付きのため元動画を保持しました")
    video = videos[0]
    keyframes = _keyframes(source, video["time_base"])
    start, end = Fraction(str(start)), Fraction(str(end))
    container = data["format"]
    video_duration = video.get("duration")
    raw_duration = video_duration or container.get("duration")
    if not raw_duration:
        raise ValueError("動画の長さを確認できません")
    duration = Fraction(raw_duration)
    if start == 0:
        # 先頭を捨てる場合は、最初の映像キーフレームを再生の起点にしない。
        origin = Fraction(container.get("start_time", "0"))
        if video_duration:
            duration += Fraction(video.get("start_time", str(origin))) - origin
        left = Fraction(0)
    else:
        if not keyframes or abs(keyframes[0]) > Fraction(1, 100):
            raise ValueError("映像の開始キーフレームを確認できません")
        origin = keyframes[0]
        left = min((point - origin for point in keyframes if point - origin >= start), default=duration)
    if end > duration:
        raise ValueError("削除範囲が動画の長さを超えています")
    right = duration if end == duration else max(
        (point - origin for point in keyframes if 0 < point - origin <= end), default=Fraction(0),
    )
    if start == 0 and right == 0:
        # 先頭から削除する場合だけ、指定範囲内に境界がなければ次のキーフレームを使う。
        right = next((point - origin for point in keyframes if end < point - origin < duration), Fraction(0))
    if right <= left:
        if start == 0:
            raise ValueError("動画の先頭より後にカットできるキーフレームがありません")
        raise ValueError("指定範囲内に削除できるキーフレーム区間がありません")
    if duration - (right - left) < Fraction(1, 10):
        raise ValueError("削除後に残る映像が0.1秒未満です")

    muxer = FORMATS[source.suffix.casefold()]
    remaining = float(duration - (right - left))
    cut_start, cut_end = origin + left, origin + right
    ffmpeg = ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-y"]
    if left == 0 and muxer in {"mp4", "mov"}:
        if not _copy_prefix_cut(source, temporary, cut_end, data, video, muxer, ffmpeg, run):
            raise ValueError("編集結果の先頭が選んだキーフレームと一致しません")
        validate_edit(temporary, data, cut_start, cut_end)
        return

    boundaries = [point + origin for point in (left, right) if 0 < point < duration]
    prefix = _edit_prefix(temporary)
    listing = prefix.with_name(prefix.name + "parts.csv")
    manifest = prefix.with_name(prefix.name + "parts.ffconcat")
    run([
        *ffmpeg, "-copyts", "-i", str(source), "-map", "0", "-c", "copy",
        "-avoid_negative_ts", "disabled", "-f", "segment", "-segment_format", muxer,
        "-segment_format_options", "avoid_negative_ts=disabled", "-reference_stream", "v:0",
        "-segment_times", ",".join(f"{float(point):.6f}" for point in boundaries),
        "-segment_time_delta", "0.000002", "-reset_timestamps", "1", "-segment_list", str(listing),
        str(prefix.with_name(prefix.name + "%d" + source.suffix.casefold())),
    ], float(duration), 0, 0.65)
    parts = list(csv.reader(listing.read_text(encoding="utf-8").splitlines()))
    if len(parts) != len(boundaries) + 1 or any(
        abs(Fraction(part[1]) - point) > Fraction(2, 1_000_000) for part, point in zip(parts[1:], boundaries)
    ):
        raise ValueError("分割位置が予定したキーフレームと一致しません")
    # 削除区間より前と後にある分割片だけを、元の順序で連結する。
    keep = ([] if left == 0 else [parts[0][0]]) + ([] if right == duration else [parts[-1][0]])
    manifest.write_text("ffconcat version 1.0\n" + "".join(f"file '{part}'\n" for part in keep), encoding="ascii")
    run([
        *ffmpeg, "-f", "concat", "-safe", "1", "-auto_convert", "0", "-i", str(manifest), "-i", str(source),
        "-map", "0", "-map_metadata", "1", "-c", "copy", "-f", muxer, str(temporary),
    ], remaining, 0.65, 0.35)
    validate_edit(temporary, data, cut_start, cut_end)


def _track_span(stream: dict, container: dict) -> tuple[Fraction, Fraction]:
    """トラックの再生開始・終了を求め、長さがなければコンテナーの終了を使う。"""
    start = Fraction(stream.get("start_time", container.get("start_time", "0")))
    if stream.get("duration"):
        return start, start + Fraction(stream["duration"])
    return start, Fraction(container.get("start_time", "0")) + Fraction(container["duration"])


def validate_edit(path: Path, source: dict, cut_start: Fraction, cut_end: Fraction) -> None:
    """元トラックと削除区間が重なる分だけ短くなったことを照合する。"""
    data = probe(path)
    if _track_signature(data["streams"]) != _track_signature(source["streams"]):
        raise ValueError("編集結果のトラック構成またはコーデックが一致しません")
    for original, edited in zip(source["streams"], data["streams"]):
        start, end = _track_span(original, source["format"])
        removed = max(0, min(end, cut_end) - max(start, cut_start))
        expected = end - start - removed
        edited_start, edited_end = _track_span(edited, data["format"])
        actual = edited_end - edited_start
        if actual <= 0 or abs(actual - expected) > Fraction(15, 100):
            kind = "映像" if original["codec_type"] == "video" else "音声"
            raise ValueError(f"編集後の{kind}トラック{original['index']}の長さが予定と一致しません"
                             f"（予定{float(expected):.3f}秒、実測{float(actual):.3f}秒）")

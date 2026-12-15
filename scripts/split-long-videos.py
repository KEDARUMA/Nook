"""長い動画を場面ごとに分割し、動画名のフォルダーへ配置する（RAGのインデックスには触らない）。

対象はファイル台帳（file_ledger.sqlite3）から取り出し、場面検出の結果も台帳へ保存して使い回す。

使い方（WSLのvenvで実行）:
    python scripts/split-long-videos.py /mnt/share2/media            # 確認だけ（動画は変更しない）
    python scripts/split-long-videos.py /mnt/share2/media --execute  # 分割して元動画を削除

インデックス更新と同時には実行しないこと。
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

# 定数: rag を読み込むためのソースフォルダー。
SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from file_manager import ledger  # noqa: E402
from file_manager.video_split import (  # noqa: E402,F401  分割の中身（ファイルマネージャーの一括分割と共用）
    MIN_SCENE_SECONDS,
    MIN_VIDEO_SECONDS,
    SPLIT_THRESHOLD,
    VideoPlan,
    merge_short_scenes,
    output_directory,
    plan_video,
    process,
    segment_name,
    split_command,
    split_video,
)

# 定数: 同時に処理する動画の本数。
WORKERS = 6


def main(argv: list[str] | None = None) -> int:
    """台帳を更新して対象を取り出し、並行して処理し、結果を台帳と画面へ反映する。"""
    parser = argparse.ArgumentParser(description="長い動画を場面ごとに分割する")
    parser.add_argument("folder", type=Path, help="対象フォルダー（WSLのパス）")
    parser.add_argument("--execute", action="store_true", help="実際に分割して元動画を削除する")
    parser.add_argument("--ledger", type=Path, default=ledger.DEFAULT_LEDGER_PATH, help="ファイル台帳の場所")
    parser.add_argument("--no-scan", action="store_true", help="台帳を更新せず、記録済みの内容だけで処理する")
    args = parser.parse_args(argv)
    if not args.folder.is_dir():
        print(f"フォルダーが見つかりません: {args.folder}", file=sys.stderr)
        return 2

    mode = "実行" if args.execute else "確認だけ（動画は変更しません）"
    print(f"モード: {mode}  対象: {args.folder}  条件: {MIN_VIDEO_SECONDS / 60:.0f}分以上・しきい値{SPLIT_THRESHOLD:g}", flush=True)
    connection = ledger.connect(args.ledger)
    try:
        if not args.no_scan:
            summary = ledger.update_ledger(connection, [args.folder], progress=lambda text: print(text, flush=True))
            print(
                "台帳を更新しました: ファイル{files}件（追加{added}・変更{changed}・削除{removed}）、"
                "動画の情報{probed}本を調査（読めない{probe_errors}本）".format(**summary),
                flush=True,
            )
        results: list[VideoPlan] = [
            VideoPlan(path, 0.0, status="エラー", message=f"動画の情報を取得できません: {error}")
            for path, error in ledger.probe_errors(connection, args.folder)
        ]
        pending = []
        for video in ledger.long_videos(connection, args.folder, MIN_VIDEO_SECONDS):
            plan = VideoPlan(video.path, video.duration, video.size, video.mtime_ns)
            plan.raw_scenes = ledger.load_scenes(connection, video, SPLIT_THRESHOLD)
            pending.append(plan)
        reused = sum(1 for plan in pending if plan.raw_scenes is not None)
        print(f"対象の動画: {len(pending)}本（保存済みの場面検出を使う {reused}本）", flush=True)

        with ProcessPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(process, (plan, args.execute)) for plan in pending]
            # 終わった順に、完了数/全体を付けて1本ずつ表示する。台帳への書き込みはこのプロセスだけで行う。
            for done, future in enumerate(as_completed(futures), 1):
                plan = future.result()
                video = ledger.VideoInfo(plan.path, plan.size, plan.mtime_ns, plan.duration)
                if plan.detected and plan.raw_scenes is not None:
                    ledger.save_scenes(connection, video, SPLIT_THRESHOLD, plan.raw_scenes)
                if plan.status == "完了":
                    ledger.record_split(connection, plan.path, plan.segments)
                print(
                    f"[{done}/{len(pending)}] [{plan.status}] {plan.path} ({plan.duration / 60:.1f}分) {plan.message}",
                    flush=True,
                )
                results.append(plan)
    finally:
        connection.close()

    for plan in results:
        if plan.status == "エラー" and plan.duration == 0.0:
            print(f"[エラー] {plan.path} {plan.message}", flush=True)
    counts: dict[str, int] = {}
    for plan in results:
        counts[plan.status] = counts.get(plan.status, 0) + 1
    print("集計: " + "、".join(f"{status} {count}本" for status, count in counts.items()), flush=True)
    return 1 if counts.get("失敗") or counts.get("エラー") else 0


if __name__ == "__main__":
    raise SystemExit(main())

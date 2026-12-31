"""ファイルマネージャーのRAG登録プロセス（ファイルマネージャーから起動される内部用。手で起動するものではない）。

ファイルマネージャーから引き継いだロックを持ったまま登録し、進み具合と結果を状態JSONへ書く。
"""

from __future__ import annotations

import argparse
import logging
import os
import time
from pathlib import Path

import server  # 漫画のページ展開をビューアーと同じ順にするため共有する
from file_manager.content_search import job

LOGGER = logging.getLogger("explorer_rag_worker")
# 定数: 進み具合を状態JSONへ書く間隔（秒）。
PROGRESS_INTERVAL = 1.0


def main() -> int:
    """登録を最後まで実行し、結果を状態JSONへ残す。"""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="ファイルマネージャーRAG登録（内部用）")
    parser.add_argument("--root", type=Path, action="append", default=[], help="登録する共有フォルダー")
    parser.add_argument("--ledger", type=Path, required=True, help="ファイル台帳")
    parser.add_argument("--state", type=Path, required=True, help="登録状態DB")
    parser.add_argument("--lock-fd", type=int, required=True, help="引き継いだロックのfd")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--pending-only", action="store_true", help="同期で変更されたパスだけを登録する")
    scope.add_argument("--include-unregistered", action="store_true", help="同期時に台帳全体と登録状況を照合する")
    arguments = parser.parse_args()

    from file_manager.content_search import indexer

    status_file = job.status_path(arguments.state)
    last_write = 0.0

    def report(progress: dict) -> None:
        """同期では、処理するファイルが切り替わるたびに進捗を書く。"""
        nonlocal last_write
        now = time.monotonic()
        if (not arguments.include_unregistered and now - last_write < PROGRESS_INTERVAL
                and progress["done"] not in (0, progress["total"])):
            return
        last_write = now
        job.write_status(status_file, {**job.IDLE_STATUS, "running": True, "progress": dict(progress),
                                       "pending_only": arguments.pending_only,
                                       "include_unregistered": arguments.include_unregistered})

    LOGGER.info("RAG登録開始: pid=%s roots=%s", os.getpid(), arguments.root)
    result, error = None, ""
    try:
        result = indexer.run_index(
            arguments.root, arguments.ledger, arguments.state, server._extract_comic, report,
            pending_only=arguments.pending_only, include_unregistered=arguments.include_unregistered,
        )
        error = result.get("error", "")
        LOGGER.info("RAG登録完了: %s", {key: value for key, value in result.items() if key != "errors"})
    except Exception as exception:  # noqa: BLE001  失敗理由を画面へ返すため全例外を受ける
        LOGGER.exception("RAG登録に失敗しました")
        error = server._message(exception)
    job.write_status(status_file, {**job.IDLE_STATUS, "result": result, "error": error})
    # 結果を書いてからロックを放す。
    os.close(arguments.lock_fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""ファイル台帳（file_ledger.sqlite3）を差分更新する（RAGのインデックスには触らない）。

使い方（WSLのvenvで実行）:
    python scripts/update-ledger.py                      # 設定の FILE_MANAGER_ROOTS すべて
    python scripts/update-ledger.py /mnt/share2/media      # 指定フォルダーだけ
    python scripts/update-ledger.py --full               # 全件走査（ファイルの中身の更新も拾う）

通常は更新日時が変わったフォルダーの直下だけ読み、ファイルの増減を反映する。
フォルダーの記録がない起点フォルダーは自動で全件走査する。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 定数: rag のソースフォルダー。
RAG_ROOT = Path(__file__).resolve().parents[1]
if str(RAG_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(RAG_ROOT / "src"))

from file_manager import ledger
from rag import env_file  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """指定フォルダー（省略時は検索ルートすべて）の台帳を更新し、集計を表示する。"""
    parser = argparse.ArgumentParser(description="ファイル台帳を差分更新する")
    parser.add_argument("folders", nargs="*", type=Path, help="対象フォルダー（WSLのパス）。省略時は検索ルートすべて")
    parser.add_argument("--ledger", type=Path, default=ledger.DEFAULT_LEDGER_PATH, help="ファイル台帳の場所")
    parser.add_argument("--full", action="store_true", help="全件走査してサイズ・更新日時の変化も反映する")
    args = parser.parse_args(argv)
    folders = args.folders or env_file.search_roots()
    if not folders:
        print(f"検索ルート（FILE_MANAGER_ROOTS）が設定されていません: {env_file.ENV_PATH}", file=sys.stderr)
        return 2
    missing = [folder for folder in folders if not folder.is_dir()]
    if missing:
        print("フォルダーが見つかりません: " + ", ".join(map(str, missing)), file=sys.stderr)
        return 2
    connection = ledger.connect(args.ledger)
    try:
        summary = ledger.update_ledger(
            connection, folders, progress=lambda text: print(text, flush=True), full=args.full
        )
    finally:
        connection.close()
    print(
        "台帳を更新しました: ファイル{files}件（追加{added}・変更{changed}・削除{removed}）、"
        "動画の情報{probed}本を調査（読めない{probe_errors}本）、読めないフォルダー{walk_errors}件、"
        "読んだフォルダー{scanned_dirs}件（全件走査{full_scans}件）".format(**summary),
        flush=True,
    )
    return 1 if summary["walk_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

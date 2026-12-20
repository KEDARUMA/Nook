"""RAG登録を別プロセスで動かすための起動・状態の受け渡し（標準ライブラリのみ。Linux専用）。

ファイルマネージャーを再起動・停止しても登録が続くよう、登録は独立したプロセス（新しいセッション）で動かす。
二重起動はロックファイル（flock）で防ぎ、進み具合と結果は状態JSONで受け渡す。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

# 定数: ロックファイル・状態JSON・ログの名前（登録状態DBと同じ場所に置く）。
LOCK_NAME = "explorer_rag_index.lock"
STATUS_NAME = "explorer_rag_index.json"
LOG_NAME = "logs/explorer-rag-index.log"
# 定数: 登録前（一度も実行していない）の状態。
IDLE_STATUS = {"running": False, "progress": None, "result": None, "error": ""}


def lock_path(state_path: Path) -> Path:
    """ロックファイルの場所。"""
    return state_path.with_name(LOCK_NAME)


def status_path(state_path: Path) -> Path:
    """状態JSONの場所。"""
    return state_path.with_name(STATUS_NAME)


def log_path(state_path: Path) -> Path:
    """登録プロセスのログの場所。"""
    return state_path.parent / LOG_NAME


def write_status(path: Path, status: dict) -> None:
    """状態JSONを書き換える（読み手が途中の内容を見ないよう、一時ファイルから置き換える）。"""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _load_status(path: Path) -> dict:
    """状態JSONを読む。ない・壊れているときは未実行の状態を返す。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(IDLE_STATUS)
    return {**IDLE_STATUS, **data} if isinstance(data, dict) else dict(IDLE_STATUS)


def _try_lock(path: Path, *, wait: bool = False) -> int | None:
    """登録ロックを取り、待たない指定で取得できなければNoneを返す。"""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except OSError:
        os.close(fd)
        raise
    return fd


def read_status(state_path: Path) -> dict:
    """登録の状態を返す。実行中のはずなのにロックが空いていれば、途中で終わったと知らせる。"""
    status = _load_status(status_path(state_path))
    if not status["running"]:
        return status
    fd = _try_lock(lock_path(state_path))
    if fd is None:
        return status
    os.close(fd)
    return {**status, "running": False,
            "error": f"RAG登録が途中で終了しました（ログ: {log_path(state_path)}）"}


def start(
    roots: list[Path], ledger_path: Path, state_path: Path, worker: Path, *, pending_only: bool = False,
    include_unregistered: bool = False,
) -> dict:
    """登録を起動する。同期からの登録は、先行処理と自身の終了を待つ。

    ロックは起動側で取ってから子へfdごと引き継ぐので、起動直後の確認や連打でも二重に起動しない。
    """
    wait = pending_only or include_unregistered
    fd = _try_lock(lock_path(state_path), wait=wait)
    if fd is None:
        return read_status(state_path)
    try:
        status = {**IDLE_STATUS, "running": True, "pending_only": pending_only,
                  "include_unregistered": include_unregistered}
        write_status(status_path(state_path), status)
        log = log_path(state_path)
        log.parent.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, str(worker), "--ledger", str(ledger_path), "--state", str(state_path),
                   "--lock-fd", str(fd)]
        for root in roots:
            command += ["--root", str(root)]
        if pending_only:
            command.append("--pending-only")
        if include_unregistered:
            command.append("--include-unregistered")
        try:
            with log.open("ab") as output:
                process = subprocess.Popen(
                    command, cwd=str(worker.parent), stdin=subprocess.DEVNULL, stdout=output,
                    stderr=subprocess.STDOUT, pass_fds=(fd,), start_new_session=True,
                )
            if wait:
                process.wait()
                status = _load_status(status_path(state_path))
                if status["running"]:
                    status = {**IDLE_STATUS, "error": f"RAG登録が途中で終了しました（ログ: {log}）"}
                    write_status(status_path(state_path), status)
                return status
            # 終わった子が残らないよう裏で待つ（起動側が先に終われば、子はOSが引き取る）。
            threading.Thread(target=process.wait, name="rag-index-reaper", daemon=True).start()
        except OSError as error:
            status = {**IDLE_STATUS, "error": f"RAG登録を起動できませんでした: {error}"}
            write_status(status_path(state_path), status)
        return status
    finally:
        # 子はロックを持ったまま。親の分だけ閉じる。
        os.close(fd)

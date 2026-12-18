"""ファイルマネージャーとRAG画面が共有するタグの保存処理。"""

import json
import uuid
from contextlib import contextmanager
from pathlib import Path


# 定数: 旧形式の★・1〜10・検索用カギに対応する識別子。
SEARCH_KEY_LEVEL = 11
LEGACY_IDS = frozenset(f"legacy-{level}" for level in range(SEARCH_KEY_LEVEL + 1))


@contextmanager
def locked(path: Path):
    """別のサーバープロセスからの読み出し・更新・保存も直列化する。"""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def load(path: Path) -> dict:
    """旧形式とタグ付きの形式を読み、壊れたファイルを上書きさせない。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": 1, "stars": []}
    except (OSError, ValueError) as error:
        raise RuntimeError(f"タグの保存ファイルを読み込めません: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("stars"), list) or not isinstance(data.get("tags", {}), dict):
        raise RuntimeError("タグの保存ファイルの形式が正しくありません")
    if any(not isinstance(item, dict) or ("tag_ids" in item and (
        not isinstance(item["tag_ids"], list) or any(not isinstance(value, str) for value in item["tag_ids"])
    )) for item in data["stars"]):
        raise RuntimeError("ファイルへのタグ割り当ての形式が正しくありません")
    return data


def save(path: Path, data: dict) -> None:
    """一時ファイルに全体を書き、同じディレクトリで保存結果を確定する。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def assigned_ids(record: dict) -> list[str]:
    """複数タグの割り当てと、タグ導入前の単一の★・数値・カギを共通形式で返す。"""
    if "tag_ids" in record:
        return record["tag_ids"]
    level = record.get("level")
    if type(level) is not int or not 0 <= level <= SEARCH_KEY_LEVEL:
        level = 0
    return [f"legacy-{level}"]

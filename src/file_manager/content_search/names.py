"""ファイル台帳からのファイル名・フォルダー名検索。標準ライブラリのみで動く。

空白区切りの語をすべて含む名前（AND部分一致）を探す。大文字小文字・全角半角・ひらがなカタカナは区別しない。
"""

from __future__ import annotations

import os
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

from .state import under_condition, under_params

# 定数: 一覧へ入れないサムネイル置き場の名前。
THUMB_DIR_NAME = ".thumb"
# 定数: ファイル名検索で返す件数の上限（多すぎる場合は打ち切ったことを知らせる）。
MAX_NAME_RESULTS = 1000
# 定数: カタカナ（ァ〜ヶ）をひらがなへ寄せる差分。
_KATAKANA_OFFSET = ord("ァ") - ord("ぁ")


def _fold_char(char: str) -> str:
    """1文字（後ろの濁点などを含む）を比較用に正規化する（NFKC→小文字→カタカナをひらがな）。"""
    folded = unicodedata.normalize("NFKC", char).casefold()
    return "".join(
        chr(ord(item) - _KATAKANA_OFFSET) if "ァ" <= item <= "ヶ" else item for item in folded
    )


def _is_mark(char: str) -> bool:
    """直前の文字と合わせて1文字になる記号（濁点・半濁点・結合文字）か。"""
    return char in _SOUND_MARKS or unicodedata.combining(char) != 0


# 定数: 直前の文字と合わせて正規化する濁点・半濁点（半角・結合用）。
_SOUND_MARKS = {"ﾞ", "ﾟ", "゙", "゚"}


def normalize(text: str) -> tuple[str, list[tuple[int, int]]]:
    """比較用の文字列と、その各文字が元の何文字目から何文字目まで（[開始, 終了)）から来たかの対応を返す。

    半角カナの濁点など、後ろの記号は直前の文字とまとめて正規化する（ｶﾞ→が）。
    """
    folded: list[str] = []
    origins: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        end = index + 1
        while end < len(text) and _is_mark(text[end]):
            end += 1
        for item in _fold_char(text[index:end]):
            folded.append(item)
            origins.append((index, end))
        index = end
    return "".join(folded), origins


def split_terms(query: str) -> list[str]:
    """検索語を空白（全角含む）で分け、比較用に正規化する。"""
    return [normalize(term)[0] for term in query.split() if normalize(term)[0]]


# 定数: カタカナをひらがなへ置き換える表（文字列全体の高速な正規化用）。
_KATAKANA_TABLE = {code: code - _KATAKANA_OFFSET for code in range(ord("ァ"), ord("ヶ") + 1)}


def quick_fold(text: str) -> str:
    """文字列全体を比較用に正規化する（一致範囲は出さない。絞り込み用）。"""
    return unicodedata.normalize("NFKC", text).casefold().translate(_KATAKANA_TABLE)


def match_ranges(name: str, terms: list[str]) -> list[list[int]] | None:
    """全語を含むなら、元の名前上の一致範囲（[開始, 終了)）を返す。含まなければNone。"""
    # 大半の名前は一致しないので、先に全体の正規化で絞り、一致したものだけ文字ごとの対応を作る。
    quick = quick_fold(name)
    if not all(term in quick for term in terms):
        return None
    folded, origins = normalize(name)
    ranges: list[list[int]] = []
    for term in terms:
        position = folded.find(term)
        if position < 0:
            return None
        while position >= 0:
            end = position + len(term) - 1
            ranges.append([origins[position][0], origins[end][1]])
            position = folded.find(term, position + len(term))
    # 重なる範囲をまとめる。
    ranges.sort()
    merged: list[list[int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


@dataclass
class NameHit:
    """名前が一致した1項目（台帳パス・フォルダーか・大きさ・日時・一致範囲）。"""

    path: str
    is_dir: bool
    size: int | None
    mtime_ns: int | None
    ranges: list[list[int]] = field(default_factory=list)


def _is_hidden(rest: str) -> bool:
    """サムネイル置き場の中か（検索結果に出さない）。"""
    return THUMB_DIR_NAME in rest.split(os.sep)


def search_names(
    ledger: sqlite3.Connection, scope_keys: Iterable[str], query: str, limit: int = MAX_NAME_RESULTS
) -> tuple[list[NameHit], bool]:
    """範囲の配下（範囲自身は除く）から名前が一致するファイル・フォルダーを探す。戻り値は（一致, 打ち切ったか）。"""
    terms = split_terms(query)
    if not terms:
        return [], False
    hits: list[NameHit] = []
    truncated = False
    seen_dirs: set[str] = set()

    def add_dir(path: str, mtime_ns: int | None) -> None:
        """フォルダーの一致を1回だけ足す。"""
        nonlocal truncated
        if path in seen_dirs:
            return
        seen_dirs.add(path)
        ranges = match_ranges(os.path.basename(path), terms)
        if ranges is None:
            return
        if len(hits) >= limit:
            truncated = True
            return
        hits.append(NameHit(path, True, None, mtime_ns, ranges))

    for scope in scope_keys:
        prefix = scope + os.sep
        # 同期で記録したフォルダー（空のものを含む）。読めなかった印（負の値）は日時なし。
        dir_rows = ledger.execute(
            f"SELECT path, mtime_ns FROM dirs WHERE {under_condition()}", under_params(scope)
        ).fetchall()
        for path, mtime_ns in dir_rows:
            if path == scope or _is_hidden(path[len(prefix):]):
                continue
            add_dir(path, mtime_ns if mtime_ns >= 0 else None)
        rows = ledger.execute(
            f"SELECT path, size, mtime_ns FROM files WHERE {under_condition()}", under_params(scope)
        )
        for path, size, mtime_ns in rows:
            rest = path[len(prefix):]
            if path == scope or _is_hidden(rest):
                continue
            # 古い台帳でフォルダーの記録がなくても、ファイルの親からフォルダーを拾う。
            parts = rest.split(os.sep)
            for depth in range(1, len(parts)):
                add_dir(prefix + os.sep.join(parts[:depth]), None)
            ranges = match_ranges(parts[-1], terms)
            if ranges is None:
                continue
            if len(hits) >= limit:
                # 上限を超えたら打ち切ったことだけ知らせて探すのをやめる。
                return hits, True
            hits.append(NameHit(path, False, size, mtime_ns, ranges))
    return hits, truncated

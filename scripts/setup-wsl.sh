#!/usr/bin/env bash
set -Eeuo pipefail

# 定数: 専用WSLユーザーとVHDX内のランタイム配置。
RAG_USER="nook"
RUNTIME_ROOT="/home/${RAG_USER}/runtime"
VENV_ROOT="${RUNTIME_ROOT}/.venv"

if [[ "$(id -u)" -ne 0 ]]; then
    echo "rootユーザーで実行してください。" >&2
    exit 2
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd -P)"
LOCK_FILE="${PROJECT_ROOT}/requirements.lock"
# 関数: Nookと同じ設定ローダーで、マウント先と対象フォルダーを読む。
read_config() {
    PYTHONPATH="${PROJECT_ROOT}/src" /usr/bin/python3 -B - "$1" <<'PY'
import sys
from rag import env_file

if not env_file.ENV_PATH.is_file():
    sys.exit(f"環境ごとの設定がありません: {env_file.ENV_PATH}（nook.config.example.json をコピーしてください）")
key = sys.argv[1]
if not env_file.explorer_roots() and not env_file.storage_entries():
    sys.exit(f"ストレージの接続先が設定されていません: {env_file.ENV_PATH}")
if key in ("mount_sources", "mount_targets"):
    column = 0 if key == "mount_sources" else 1
    values = [entry[column] for entry in env_file.share_mounts()]
elif key == "search":
    values = env_file.search_roots()
else:
    values = env_file.explorer_roots()
print("\x1f".join(map(str, values)))
PY
}

# 定数: 入力用Windows共有とWSL内のマウント先（同じ順に対応）、および検索対象フォルダー。
share_devices="$(read_config mount_sources)"
share_mounts="$(read_config mount_targets)"
search_roots="$(read_config search)"
file_manager_roots="$(read_config file_manager)"
IFS=$'\x1f' read -r -a SHARE_DEVICES <<< "${share_devices}"
IFS=$'\x1f' read -r -a SHARE_MOUNTS <<< "${share_mounts}"
IFS=$'\x1f' read -r -a SEARCH_TARGETS <<< "${search_roots}"
IFS=$'\x1f' read -r -a FILE_MANAGER_ROOTS <<< "${file_manager_roots}"

if [[ "${#SHARE_DEVICES[@]}" -ne "${#SHARE_MOUNTS[@]}" ]]; then
    echo "SMB共有の接続元とマウント先の件数が一致しません。" >&2
    exit 2
fi

if [[ ! -f "${LOCK_FILE}" ]]; then
    echo "依存関係lockがありません: ${LOCK_FILE}" >&2
    exit 2
fi

export DEBIAN_FRONTEND=noninteractive
apt-get -qq update
apt-get -qq install -y python3.12-venv ffmpeg libarchive-tools fuse3

if ! id -u "${RAG_USER}" >/dev/null 2>&1; then
    adduser --disabled-password --gecos "" "${RAG_USER}"
fi

for directory in \
    "${RUNTIME_ROOT}" \
    "${RUNTIME_ROOT}/cache/huggingface" \
    "${RUNTIME_ROOT}/cache/torch" \
    "${RUNTIME_ROOT}/cache/xdg" \
    "${RUNTIME_ROOT}/cache/pip" \
    "${RUNTIME_ROOT}/qdrant-server" \
    "${RUNTIME_ROOT}/tmp" \
    "${RUNTIME_ROOT}/frames" \
    "${RUNTIME_ROOT}/logs"; do
    install -d -m 0755 -o "${RAG_USER}" -g "${RAG_USER}" "${directory}"
done

for index in "${!SHARE_DEVICES[@]}"; do
    SHARE_DEVICE="${SHARE_DEVICES[${index}]}"
    SHARE_MOUNT="${SHARE_MOUNTS[${index}]}"
    mkdir -p "${SHARE_MOUNT}"
    # 定数: WSL起動時に適用する共有マウント設定。
    FSTAB_ENTRY="${SHARE_DEVICE} ${SHARE_MOUNT} drvfs defaults 0 0"
    if mountpoint -q "${SHARE_MOUNT}" && [[ "$(findmnt -n -o SOURCE --target "${SHARE_MOUNT}")" != "${SHARE_DEVICE}" ]]; then
        echo "入力共有のマウント元が一致しません: ${SHARE_MOUNT}" >&2
        exit 2
    fi
    if ! grep -Fxq "${FSTAB_ENTRY}" /etc/fstab; then
        if awk -v target="${SHARE_MOUNT}" '$1 !~ /^#/ && $2 == target { found=1 } END { exit !found }' /etc/fstab; then
            echo "入力共有の起動時マウント設定が一致しません: ${SHARE_MOUNT}" >&2
            exit 2
        fi
        printf '%s\n' "${FSTAB_ENTRY}" >> /etc/fstab
    fi
    if ! mountpoint -q "${SHARE_MOUNT}"; then
        mount "${SHARE_MOUNT}"
    fi
done

# 検索・ファイルマネージャーの対象フォルダーがマウント後に見えることを確かめる。
for TARGET_ROOT in "${SEARCH_TARGETS[@]}" "${FILE_MANAGER_ROOTS[@]}"; do
    if [[ -n "${TARGET_ROOT}" && ! -d "${TARGET_ROOT}" ]]; then
        echo "入力共有の対象フォルダーが見つかりません: ${TARGET_ROOT}" >&2
        exit 2
    fi
done

if [[ ! -x "${VENV_ROOT}/bin/python" ]]; then
    runuser -u "${RAG_USER}" -- /usr/bin/python3.12 -m venv "${VENV_ROOT}"
fi

PIP_CACHE_DIR="${RUNTIME_ROOT}/cache/pip"
TMPDIR="${RUNTIME_ROOT}/tmp"
PYTHON="${VENV_ROOT}/bin/python"

runuser -u "${RAG_USER}" -- env \
    PIP_CACHE_DIR="${PIP_CACHE_DIR}" \
    TMPDIR="${TMPDIR}" \
    "${PYTHON}" -m pip install --quiet --disable-pip-version-check --upgrade pip==26.2.1

runuser -u "${RAG_USER}" -- env \
    PIP_CACHE_DIR="${PIP_CACHE_DIR}" \
    TMPDIR="${TMPDIR}" \
    "${PYTHON}" -m pip install --quiet \
        --index-url https://download.pytorch.org/whl/cu128 \
        torch==2.11.0+cu128 torchvision==0.26.0+cu128

runuser -u "${RAG_USER}" -- env \
    PIP_CACHE_DIR="${PIP_CACHE_DIR}" \
    TMPDIR="${TMPDIR}" \
    "${PYTHON}" -m pip install --quiet --disable-pip-version-check --requirement "${LOCK_FILE}"

echo "固定リビジョンのJinaモデルと補助コードを取得しています。"
runuser -u "${RAG_USER}" -- env \
    RAG_RUNTIME_DIR="${RUNTIME_ROOT}" \
    HF_HOME="${RUNTIME_ROOT}/cache/huggingface" \
    TORCH_HOME="${RUNTIME_ROOT}/cache/torch" \
    XDG_CACHE_HOME="${RUNTIME_ROOT}/cache/xdg" \
    PIP_CACHE_DIR="${PIP_CACHE_DIR}" \
    TMPDIR="${TMPDIR}" \
    "${PYTHON}" "${PROJECT_ROOT}/scripts/prepare-model-cache.py"

echo "Qdrant Serverを準備し、既存Local DBがあればfloat16へ移行します。"
runuser -u "${RAG_USER}" -- "${PYTHON}" "${PROJECT_ROOT}/scripts/prepare-qdrant-server.py"

echo "ファイルマネージャーのLanceDBとEmbeddingGemma 2を準備します。"
runuser -u "${RAG_USER}" -- bash "${PROJECT_ROOT}/scripts/prepare-file-manager-rag.sh"

echo "WSL内のRAG環境構築が完了しました。"

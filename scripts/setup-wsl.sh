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
# 定数: 共有のマウントと対象フォルダーを書いた環境ごとの設定（Gitに含めない。例は .env.example）。
ENV_FILE="${NOOK_ENV_FILE:-${PROJECT_ROOT}/.env}"

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "環境ごとの設定がありません: ${ENV_FILE}（.env.example をコピーして書き換えてください）" >&2
    exit 2
fi

# 関数: .env から KEY=値 の値を読む（#の行は無視、値を囲む引用符は外す。同じKEYは後の行を使う）。
read_env() {
    local key="$1" line value=""
    while IFS= read -r line || [[ -n "${line}" ]]; do
        line="${line%$'\r'}"
        [[ "${line}" =~ ^[[:space:]]*# || "${line}" != *=* ]] && continue
        [[ "${line%%=*}" == "${key}" ]] && value="${line#*=}"
    done < "${ENV_FILE}"
    value="${value#\"}"
    value="${value%\"}"
    printf '%s' "${value}"
}

# 定数: 入力用Windows共有とWSL内のマウント先（| 区切り、同じ順に対応）と、確認する対象フォルダー。
IFS='|' read -r -a SHARE_DEVICES <<< "$(read_env SHARE_DEVICES)"
IFS='|' read -r -a SHARE_MOUNTS <<< "$(read_env SHARE_MOUNTS)"
IFS='|' read -r -a SEARCH_ROOTS <<< "$(read_env SEARCH_ROOTS)"
IFS='|' read -r -a EXPLORER_ROOTS <<< "$(read_env EXPLORER_ROOTS)"

if [[ "${#SHARE_DEVICES[@]}" -eq 0 || "${#SHARE_DEVICES[@]}" -ne "${#SHARE_MOUNTS[@]}" ]]; then
    echo ".env の SHARE_DEVICES と SHARE_MOUNTS は同じ数だけ書いてください: ${ENV_FILE}" >&2
    exit 2
fi
if [[ "${#SEARCH_ROOTS[@]}" -eq 0 ]]; then
    echo ".env の SEARCH_ROOTS を書いてください: ${ENV_FILE}" >&2
    exit 2
fi

if [[ ! -f "${LOCK_FILE}" ]]; then
    echo "依存関係lockがありません: ${LOCK_FILE}" >&2
    exit 2
fi

export DEBIAN_FRONTEND=noninteractive
apt-get -qq update
apt-get -qq install -y python3.12-venv ffmpeg libarchive-tools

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
for TARGET_ROOT in "${SEARCH_ROOTS[@]}" "${EXPLORER_ROOTS[@]}"; do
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

echo "WSL内のRAG環境構築が完了しました。"

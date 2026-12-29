#!/usr/bin/env bash
# ファイルマネージャーのRAG依存関係を、旧RAGとは別の仮想環境に入れる。
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
RUNTIME_ROOT="/home/nook/runtime"
BASE_PYTHON="${RUNTIME_ROOT}/.venv/bin/python"
RAG_ENV="${RUNTIME_ROOT}/.venv-file-manager-rag"
REQUIREMENTS="${PROJECT_ROOT}/requirements-file-manager-rag.txt"

exec 9>"${RUNTIME_ROOT}/file-manager-rag-setup.lock"
flock 9
signature="$(sha256sum "${REQUIREMENTS}" "${PROJECT_ROOT}/model-cache.json" | sha256sum)"
if [[ -x "${RAG_ENV}/bin/python" && -f "${RAG_ENV}/.setup-complete" ]] &&
    [[ "$(cat "${RAG_ENV}/.setup-complete")" == "${signature}" ]]; then
    exit 0
fi

if [[ ! -x "${RAG_ENV}/bin/python" ]]; then
    "${BASE_PYTHON}" -m venv --without-pip "${RAG_ENV}"
fi
base_site="$("${BASE_PYTHON}" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
rag_site="$("${RAG_ENV}/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
printf '%s\n' "${base_site}" >"${rag_site}/nook-runtime.pth"
"${BASE_PYTHON}" -m pip --python "${RAG_ENV}/bin/python" install --disable-pip-version-check -r "${REQUIREMENTS}"
"${RAG_ENV}/bin/python" "${PROJECT_ROOT}/scripts/prepare-model-cache.py" --file-manager
printf '%s\n' "${signature}" >"${RAG_ENV}/.setup-complete"

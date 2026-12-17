#!/bin/bash
set -euo pipefail

MODELS_DIR="${MODELS_DIR:-/models}"
TALKER_DIR="${MODELS_DIR}/talker"
CODEC_FILE="${MODELS_DIR}/qwen-tokenizer-12hz-q8_0.gguf"
REPO_ID="jmtl/hk-cantonese-cc0-qwen3-tts-GGUF"
TALKER_FILE="${TALKER_DIR}/qwen-talker-hk-cantonese-cc0-v0.0.5-q8_0.gguf"

mkdir -p "${TALKER_DIR}"

need_download=0
if [ ! -f "${TALKER_FILE}" ]; then
  need_download=1
fi
if [ ! -f "${CODEC_FILE}" ]; then
  need_download=1
fi

curl_hf() {
  if [ -n "${HF_TOKEN:-}" ]; then
    curl "$@" -H "Authorization: Bearer ${HF_TOKEN}"
  elif [ -n "${HUGGING_FACE_HUB_TOKEN:-}" ]; then
    curl "$@" -H "Authorization: Bearer ${HUGGING_FACE_HUB_TOKEN}"
  else
    curl "$@"
  fi
}

verify_file() {
  local path="$1"
  local expected_size="$2"
  local expected_sha256="$3"
  [ -f "${path}" ] || return 1
  local actual_size actual_sha256
  actual_size="$(stat -c%s "${path}" 2>/dev/null || wc -c < "${path}")"
  actual_size="${actual_size//[[:space:]]/}"
  [ "${actual_size}" = "${expected_size}" ] || return 1
  if command -v sha256sum >/dev/null 2>&1; then
    actual_sha256="$(sha256sum "${path}" | awk '{print $1}')"
  else
    actual_sha256="$(python - "${path}" <<'PY'
import hashlib
import sys

h = hashlib.sha256()
with open(sys.argv[1], "rb") as f:
    for block in iter(lambda: f.read(1024 * 1024), b""):
        h.update(block)
print(h.hexdigest())
PY
)"
  fi
  [ "${actual_sha256}" = "${expected_sha256}" ]
}

download_file() {
  local filename="$1"
  local dest="$2"

  local meta_file
  meta_file="$(mktemp)"
  if ! curl_hf -fsSL \
    "https://huggingface.co/api/models/${REPO_ID}?blobs=true" \
    -o "${meta_file}"; then
    echo "ERROR: failed to fetch Hugging Face metadata for ${filename}" >&2
    rm -f "${meta_file}"
    return 1
  fi

  local expected
  if ! expected="$(python - "${meta_file}" "${filename}" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    info = json.load(f)
for sibling in info.get("siblings", []):
    if sibling.get("rfilename") == sys.argv[2]:
        lfs = sibling.get("lfs") or {}
        size = lfs.get("size", sibling.get("size"))
        sha256 = lfs.get("sha256")
        if size is None or not sha256:
            sys.exit(f"missing size/sha256 metadata for {sys.argv[2]}")
        print(f"{size} {sha256}")
        sys.exit(0)
sys.exit(f"{sys.argv[2]} not found in model metadata")
PY
)"; then
    echo "ERROR: invalid Hugging Face metadata for ${filename}" >&2
    rm -f "${meta_file}"
    return 1
  fi
  rm -f "${meta_file}"

  local expected_size="${expected%% *}"
  local expected_sha256="${expected##* }"
  local url="https://huggingface.co/${REPO_ID}/resolve/main/${filename}"

  if verify_file "${dest}" "${expected_size}" "${expected_sha256}"; then
    echo ">>> ${filename} already present and verified"
    return 0
  fi

  local part="${dest}.part"
  if [ -f "${part}" ]; then
    local part_size
    part_size="$(stat -c%s "${part}" 2>/dev/null || wc -c < "${part}")"
    part_size="${part_size//[[:space:]]/}"
    if [ "${part_size}" -ge "${expected_size}" ]; then
      rm -f "${part}"
    fi
  fi

  local attempt rc
  for attempt in 1 2 3; do
    echo ">>> Downloading ${filename} (attempt ${attempt}, ${expected_size} bytes) ..."
    if curl_hf -L --fail -C - --retry 3 --retry-delay 5 \
      -o "${part}" "${url}"; then
      rc=0
    else
      rc=$?
    fi
    if [ "${rc}" -ne 0 ]; then
      if [ "${rc}" -eq 33 ] || [ "${rc}" -eq 36 ]; then
        rm -f "${part}"
      fi
      echo "WARNING: curl failed for ${filename} (exit ${rc}); retrying" >&2
      continue
    fi
    if verify_file "${part}" "${expected_size}" "${expected_sha256}"; then
      mv -f "${part}" "${dest}"
      echo ">>> Verified ${filename} -> ${dest}"
      return 0
    fi
    echo "WARNING: integrity check failed for ${filename}; removing partial file and re-downloading" >&2
    rm -f "${part}"
  done
  echo "ERROR: failed to download and verify ${filename}" >&2
  return 1
}

if [ "${need_download}" = "1" ]; then
  echo ">>> Models not found. Downloading from Hugging Face: ${REPO_ID}"
  echo ">>> This is ~2.3 GB and may take several minutes on first start."
  if [ -n "${HF_TOKEN:-}" ] || [ -n "${HUGGING_FACE_HUB_TOKEN:-}" ]; then
    echo ">>> Using authenticated Hugging Face token (higher rate limits)."
  else
    echo ">>> Tip: set HF_TOKEN to avoid rate limits and speed up downloads."
  fi
  download_file "qwen-talker-hk-cantonese-cc0-v0.0.5-q8_0.gguf" "${TALKER_FILE}"
  download_file "qwen-tokenizer-12hz-q8_0.gguf" "${CODEC_FILE}"
  echo ">>> Download complete."
else
  echo ">>> Models already present under ${MODELS_DIR}"
fi

echo ">>> Starting server on ${HOST:-0.0.0.0}:${PORT:-3430}"
exec "$@"

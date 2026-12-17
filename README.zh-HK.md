# Qwen3-TTS Cantonese Server

香港粵語文字轉語音（TTS）伺服器，完全喺 CPU 上運行，講 OpenAI 語音 API。由 [Danmoreng/qwen3-tts.cpp](https://github.com/Danmoreng/qwen3-tts.cpp) 驅動，配上 [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF) 模型（v0.0.5），所以任何本來接 OpenAI 嘅客戶端，改個位就接得。

[![CI](https://github.com/Wereling1992/qwen3-tts-cantonese-server/actions/workflows/ci.yml/badge.svg)](https://github.com/Wereling1992/qwen3-tts-cantonese-server/actions/workflows/ci.yml)
[![Docker Pulls](https://img.shields.io/docker/pulls/wereling1992/qwen3-tts-cantonese-server)](https://hub.docker.com/r/wereling1992/qwen3-tts-cantonese-server)
[![License](https://img.shields.io/github/license/Wereling1992/qwen3-tts-cantonese-server.svg)](LICENSE)

- **資料來源：** 模型權重嚟自 Hugging Face 上嘅 [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF)，首次啟動時下載（約 2.3 GB）到 `/models` volume
- **運行方式：** 獨立 Docker container，只用 CPU，喺 port `3430` 提供 OpenAI 相容 API

English documentation: [README.md](README.md).

## 功能

- **OpenAI 相容 API：** `POST /v1/audio/speech`，另有 `GET /v1/models` 同 `GET /v1/voices`。API key 認證支援 `x-api-key` 或 `Authorization: Bearer`。
- **純 CPU：** 唔使 GPU；image 同時發佈 `linux/amd64` 同 `linux/arm64`。
- **香港粵語：** 內置女聲 `hk_voice_343`（CC0）。用口語粵語效果最好。
- **長文自動處理：** 文字會按中英文標點切成每段最多 45 個字，段與段之間加短暫停頓。可以用 `MAX_CHARS_PER_CHUNK` 改上限。
- **兩種輸出格式：** 單聲道 16-bit `wav` 或原始 `pcm`（`s16le`）。其他格式會回 HTTP 400。
- **記憶體回應快取：** 相同請求會直接由快取回應，並帶 `X-Cache: HIT`。快取係 LRU，最多 128 項或 256 MiB。
- **啟動時檢查設定：** 數值上限有問題、開咗認證但冇 API key、或者 port 超出 1–65535，container 會以清晰錯誤訊息停止。
- **內置健康檢查：** `GET /health` 要 CLI、talker 模型同 codec 齊全先會報 ready（否則 HTTP 503）。Docker 每 30 秒探測一次。
- **細 image：** 壓縮後約 77 MB（linux/amd64）／76 MB（linux/arm64）。

## 安裝

### Docker（推薦）

1. 確保已經裝好 Docker 並正在運行。
2. 啟動 container：

   ```bash
   docker run -d \
     --name qwen3-tts-cantonese \
     -p 3430:3430 \
     -e API_KEY=MySuperSafeKey \
     -v qwen3-tts-models:/models \
     --restart unless-stopped \
     wereling1992/qwen3-tts-cantonese-server:1.1.1
   ```

3. 首次啟動會下載模型（約 2.3 GB，有 checksum 驗證）到 `/models` volume；之後啟動會重用。用 `docker logs -f qwen3-tts-cantonese` 睇進度。
4. 確認服務正常：`curl http://localhost:3430/health`。回 HTTP 200 而且 `"ok": true` 就代表 ready。
5. 用下面嘅範例合成語音。
6. 停止或移除：`docker stop qwen3-tts-cantonese && docker rm qwen3-tts-cantonese`。

模型係下載到 volume，唔係打包入 image。要保留 `qwen3-tts-models:/models` 掛載，否則重新建立 container 會再下載一次。

Image 有 `linux/amd64` 同 `linux/arm64`；tag `latest` 同 `1.1.1` 指住同一個 image。container 內置 `HEALTHCHECK` 每 30 秒呼叫 `/health`，timeout 15 秒、重試 5 次，啟動寬限期 300 秒。

### Docker Compose

repo 入面嘅 `docker-compose.yml` 會本機 build image 再運行：

```yaml
services:
  qwen3-tts-cantonese:
    build: .
    image: wereling1992/qwen3-tts-cantonese-server:1.1.1
    container_name: qwen3-tts-cantonese
    restart: unless-stopped
    ports:
      - "3430:3430"
    volumes:
      # Persist models so they are only downloaded once
      - qwen3-tts-models:/models
    environment:
      - API_KEY=${API_KEY:?API_KEY must be set and must not be "changeme"}
      - REQUIRE_API_KEY=1
      - SPEAKER=hk_voice_343
      - DEFAULT_SEED=20260905
      - N_THREADS=0
      - MAX_CHARS_PER_CHUNK=45
      - HOST=0.0.0.0
      - PORT=3430
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3430/health"]
      interval: 30s
      timeout: 15s
      retries: 5
      start_period: 300s

volumes:
  qwen3-tts-models:
```

設定環境變數入面嘅 API key 再運行：

```bash
export API_KEY=MySuperSafeKey
docker compose up -d --build
```

`docker compose` 喺 `API_KEY` 未設定或者空白時會拒絕啟動。`--build` 會由原始碼重新 build 本機 image。

## 設定

所有設定都係環境變數，唔使設定檔。

| 變數 | 預設 | 說明 |
|---|---|---|
| `API_KEY` | `changeme` | 共用密鑰。開住認證而呢個仲係 `changeme` 或者空白，啟動會失敗。 |
| `REQUIRE_API_KEY` | `1` | 設做 `0`（`false`、`no`、`off`）就可以停用 API key 檢查。 |
| `SPEAKER` | `hk_voice_343` | 傳畀 TTS CLI 嘅內置 speaker |
| `DEFAULT_SEED` | `20260905` | 請求冇提供 `seed` 時用嘅種子 |
| `N_THREADS` | `0` | CLI 用嘅 CPU thread 數；`0` 代表自動 |
| `MAX_CHARS_PER_CHUNK` | `45` | 每段合成文字嘅最大字數 |
| `HOST` | `0.0.0.0` | 監聽地址 |
| `PORT` | `3430` | 監聽 port |
| `MODELS_DIR` | `/models` | 放 talker 模型同 codec 檔嘅資料夾（image 會設定） |
| `QWEN3_TTS_CLI` | `/usr/local/bin/qwen3-tts-cli` | TTS CLI binary 嘅路徑 |
| `HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` | （空白） | 可選嘅 Hugging Face token。只有 container entrypoint 會讀，用嚟提高首次下載嘅限額。 |

啟動時伺服器會拒絕 `MAX_CHARS_PER_CHUNK < 1`、`N_THREADS < 0`、`DEFAULT_SEED < 0`、超出 1–65535 嘅 `PORT`，以及開住 `REQUIRE_API_KEY` 但 `API_KEY` 缺失或者仍然係預設值。

## API

### `POST /v1/audio/speech`

| 欄位 | 預設 | 說明 |
|---|---|---|
| `model` | `hk-cantonese-cc0` | 任何字串都接受，只為相容性 |
| `input` | （必填） | 要合成嘅文字，1–4096 個字；口語粵語效果最好 |
| `voice` | `hk_voice_343` | 為相容性而接受；實際永遠用內置 `SPEAKER` |
| `response_format` | `wav` | `wav` 或 `pcm`；其他格式回 HTTP 400 |
| `speed` | `1.0` | 只接受 `1.0`；其他值回 HTTP 400 |
| `seed` | `20260905` | 整數，0 或以上；相同請求會出相同音訊 |
| `temperature` | `0.9` | 0–2；保持預設，太低會令聲音 loop |

回應會帶 `X-Elapsed-Seconds`、`X-Chunks` 同 `X-Cache`（`HIT` 或 `MISS`）。文字、seed、temperature、speaker、speed 同格式都相同嘅請求會由記憶體快取回應，最多保留 128 項或 256 MiB。

認證（`REQUIRE_API_KEY=1` 時）：用 `x-api-key: <key>` 或 `Authorization: Bearer <key>`。缺少或者錯誤嘅 key 會回 HTTP 401。

### 聲音

只提供內置 speaker `hk_voice_343`，顯示名 `HK Cantonese Female (CC0)`，語言 `yue`。唔支援聲音克隆：其他 `voice` 值會接受但忽略。合成一次只處理一個工作，因為 CLI 唔設計嚟同時執行；`/health` 會獨立回應。

### 其他端點

| 端點 | 說明 |
|---|---|
| `GET /health` | 唔使認證。回報 `status`、`ok`、model、speaker、`cli_exists`、`talker_ready`、`codec_ready`、`rss_mb` 同 `max_chars_per_chunk`；未 ready 時回 503 |
| `GET /v1/models` | 列出唯一模型（`hk-cantonese-cc0`） |
| `GET /v1/voices` | 列出內置聲音（`hk_voice_343`） |

### 請求範例

```bash
curl -X POST http://localhost:3430/v1/audio/speech \
  -H "Content-Type: application/json" \
  -H "x-api-key: MySuperSafeKey" \
  -d '{
    "model": "hk-cantonese-cc0",
    "input": "今日天氣好好，我哋出去行下街啦。",
    "voice": "hk_voice_343",
    "response_format": "wav"
  }' \
  --output out.wav
```

OpenAI Python SDK：

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:3430/v1",
    api_key="MySuperSafeKey",
)

with client.audio.speech.with_streaming_response.create(
    model="hk-cantonese-cc0",
    voice="hk_voice_343",
    input="今日天氣好好，我哋出去行下街啦。",
    response_format="wav",
) as response:
    response.stream_to_file("out.wav")
```

## 故障排除

- **`/health` 冇回應：** 檢查 port 對應（`-p 3430:3430`），同埋用 `docker logs qwen3-tts-cantonese` 睇 container log。
- **`/health` 回 503 而且 `"ok": false`：** CLI、talker GGUF 或者 codec 檔缺失。首次啟動要等約 2.3 GB 下載完成；檢查回應入面嘅 `cli_exists`、`talker_ready` 同 `codec_ready`。
- **`401 Invalid or missing API key`：** 開咗認證；用 `x-api-key: <key>` 或 `Authorization: Bearer <key>` 傳 key。
- **Container 啟動時以 `Invalid configuration` 退出：** 改正錯誤訊息指名嘅設定（`API_KEY` 缺失或者仍然係 `changeme`、`PORT` 超出 1–65535，或者負數上限）。
- **`400 input must not be empty`：** `input` 只有空白字元。
- **`400 ... only 'wav' and 'pcm' are supported`：** 移除 `mp3` 或其他格式；image 冇 ffmpeg。
- **`400 speed adjustments are not supported`：** 傳 `speed: 1.0` 或者唔好傳呢個欄位。
- **`500 CLI failed` 或 `500 No audio generated`：** TTS CLI 失敗；`CLI failed` 訊息會包含 stderr。檢查模型檔齊唔齊，再睇 `docker logs`。
- **`504 Synthesis timed out`：** 合成超過 600 秒；試短啲文字或者檢查 CPU 負載。
- **每次重建 container 都重新下載模型：** 好似上面 Docker 指令咁掛載 `/models` volume。
- **下載慢或者撞到 Hugging Face 限流：** 傳 `-e HF_TOKEN=<token>` 畀 container。

## 由原始碼建置

Image 係 multi-stage。第一階段由 Dockerfile 鎖定嘅 commit build `qwen3-tts.cpp`（只用 CPU）；第二階段複製 CLI，喺 `python:3.12-slim-bookworm` 上面行 Python server。

```bash
docker build -t wereling1992/qwen3-tts-cantonese-server:1.1.1 .
```

雙架構 build：

```bash
docker buildx build --platform linux/amd64,linux/arm64 \
  -t wereling1992/qwen3-tts-cantonese-server:1.1.1 --push .
```

上游 repo 同 commit 由 `QWEN3_TTS_CPP_REPO` 同 `QWEN3_TTS_CPP_REF` build arg 設定。

唔用 Docker 運行就需要上面 build 出嚟嘅 `qwen3-tts-cli` binary，同埋放喺 `MODELS_DIR` 嘅模型檔。伺服器用同一套環境變數：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python server.py --host 0.0.0.0 --port 3430
```

將 `QWEN3_TTS_CLI` 指去 CLI binary，並將 talker 模型同 codec 檔放入 `MODELS_DIR`。

## 開發

CI 喺每次 push 同 pull request 都會跑同一套檢查（`.github/workflows/ci.yml`，Python 3.12）：

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
pytest -q
```

repo 有 49 個測試；全部唔使模型都跑得：

```bash
pytest -q
```

## 授權

- 伺服器程式碼：Apache-2.0。見 [LICENSE](LICENSE)。
- 模型：Apache-2.0，聲音採用 CC-0。請跟從模型卡嘅負責任使用指引。

## 鳴謝

- 模型：[jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF)
- Runtime：[Danmoreng/qwen3-tts.cpp](https://github.com/Danmoreng/qwen3-tts.cpp)

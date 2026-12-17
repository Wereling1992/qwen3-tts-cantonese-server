# Qwen3-TTS Cantonese Server

Hong Kong Cantonese text-to-speech server that runs entirely on CPU and speaks the OpenAI speech API. It is powered by [Danmoreng/qwen3-tts.cpp](https://github.com/Danmoreng/qwen3-tts.cpp) with the [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF) model (v0.0.5), so any client that already talks to OpenAI can point here instead.

- **Data source:** model weights from [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF) on Hugging Face, downloaded on first start (~2.3 GB) into the `/models` volume
- **Runs as:** a standalone Docker container on CPU only, serving the OpenAI-compatible API on port `3430`

Source, issues, and documentation: [github.com/Wereling1992/qwen3-tts-cantonese-server](https://github.com/Wereling1992/qwen3-tts-cantonese-server)

## Features

- **OpenAI-compatible API:** `POST /v1/audio/speech`, plus `GET /v1/models` and `GET /v1/voices`. API key auth works with `x-api-key` or `Authorization: Bearer`.
- **CPU only:** no GPU required; images are published for `linux/amd64` and `linux/arm64`.
- **Hong Kong Cantonese:** built-in female voice `hk_voice_343` (CC0). Colloquial Cantonese gives the best results.
- **Long text handled for you:** text is split into chunks of at most 45 characters at Chinese and English punctuation, with a short pause between chunks. Change the limit with `MAX_CHARS_PER_CHUNK`.
- **Two output formats:** mono 16-bit `wav` or raw `pcm` (`s16le`). Any other format returns HTTP 400.
- **In-memory response cache:** identical requests are answered from cache with `X-Cache: HIT`. The cache is LRU, up to 128 entries or 256 MiB.
- **Safe startup checks:** bad limits, a missing API key while auth is on, or a port outside 1–65535 stop the container with a clear error.
- **Built-in health check:** `GET /health` reports ready only when the CLI, talker model and codec are present (HTTP 503 otherwise). Docker probes it every 30 seconds.
- **Small image:** about 77 MB compressed (linux/amd64) / 76 MB (linux/arm64).

## Installation

1. Make sure Docker is installed and running.
2. Start the container:

   ```bash
   docker run -d \
     --name qwen3-tts-cantonese \
     -p 3430:3430 \
     -e API_KEY=MySuperSafeKey \
     -v qwen3-tts-models:/models \
     --restart unless-stopped \
     wereling1992/qwen3-tts-cantonese-server:1.1.1
   ```

3. First start downloads the model (~2.3 GB, checksum-verified) into the `/models` volume; later starts reuse it. Watch progress with `docker logs -f qwen3-tts-cantonese`.
4. Confirm it is alive: `curl http://localhost:3430/health`. It is ready when it returns HTTP 200 with `"ok": true`.
5. Synthesize speech with the examples below.
6. To stop or remove it: `docker stop qwen3-tts-cantonese && docker rm qwen3-tts-cantonese`.

The model is downloaded into the volume, not baked into the image. Keep `qwen3-tts-models:/models` mounted, otherwise a recreated container downloads everything again.

Images are published for `linux/amd64` and `linux/arm64`; tags `latest` and `1.1.1` point at the same image. The container's built-in `HEALTHCHECK` calls `/health` every 30 s with a 15 s timeout and 5 retries, after a 300 s start period.

### Docker Compose

`docker-compose.yml` in the repository builds the image locally and runs it:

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

Run it with an API key set in the environment:

```bash
export API_KEY=MySuperSafeKey
docker compose up -d --build
```

`docker compose` refuses to start when `API_KEY` is unset or empty. `--build` rebuilds the local image from source.

### Tags

Images are published on Docker Hub:

| Tag | Notes |
|---|---|
| `latest` | Current release; today points at `1.1.1` |
| `1.1.1` | Current release |

Both tags point at the same image (amd64 76.8 MB / arm64 76.1 MB compressed) for `linux/amd64` and `linux/arm64`.

## Configuration

All settings are environment variables, so no configuration file is needed.

| Variable | Default | Description |
|---|---|---|
| `API_KEY` | `changeme` | Shared secret. Startup fails while auth is on and this is still `changeme` or empty. |
| `REQUIRE_API_KEY` | `1` | Set to `0` (`false`, `no`, `off`) to disable API key checks. |
| `SPEAKER` | `hk_voice_343` | Built-in speaker passed to the TTS CLI |
| `DEFAULT_SEED` | `20260905` | Seed used when a request omits `seed` |
| `N_THREADS` | `0` | CPU threads for the CLI; `0` means automatic |
| `MAX_CHARS_PER_CHUNK` | `45` | Maximum characters per synthesized chunk |
| `HOST` | `0.0.0.0` | Listen address |
| `PORT` | `3430` | Listen port |
| `MODELS_DIR` | `/models` | Folder holding the talker model and codec files (the image sets this) |
| `QWEN3_TTS_CLI` | `/usr/local/bin/qwen3-tts-cli` | Path to the TTS CLI binary |
| `HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` | (empty) | Optional Hugging Face token. Only the container entrypoint reads it, to raise download limits on first start. |

At startup the server rejects `MAX_CHARS_PER_CHUNK < 1`, `N_THREADS < 0`, `DEFAULT_SEED < 0`, a `PORT` outside 1–65535, and a missing or default `API_KEY` while `REQUIRE_API_KEY` is on.

## API

### `POST /v1/audio/speech`

| Field | Default | Description |
|---|---|---|
| `model` | `hk-cantonese-cc0` | Any string is accepted, for compatibility |
| `input` | (required) | Text to synthesize, 1–4096 characters; colloquial Cantonese works best |
| `voice` | `hk_voice_343` | Accepted for compatibility; the built-in `SPEAKER` is always used |
| `response_format` | `wav` | `wav` or `pcm`; anything else returns HTTP 400 |
| `speed` | `1.0` | Only `1.0` is accepted; anything else returns HTTP 400 |
| `seed` | `20260905` | Integer, 0 or higher; the same request produces the same audio |
| `temperature` | `0.9` | 0–2; keep the default, very low values can make the voice loop |

Responses include `X-Elapsed-Seconds`, `X-Chunks` and `X-Cache` (`HIT` or `MISS`). Requests with the same text, seed, temperature, speaker, speed and format are served from the in-memory cache, which keeps up to 128 items or 256 MiB.

Auth (when `REQUIRE_API_KEY=1`): send `x-api-key: <key>` or `Authorization: Bearer <key>`. A missing or wrong key returns HTTP 401.

### Voice

Only the baked speaker `hk_voice_343` is available, listed as `HK Cantonese Female (CC0)` with language `yue`. Voice cloning is not supported: another `voice` value is accepted but ignored. Synthesis runs one job at a time because the CLI is not designed for concurrent use; `/health` answers independently.

### Other Endpoints

| Endpoint | Description |
|---|---|
| `GET /health` | No auth. Reports `status`, `ok`, model, speaker, `cli_exists`, `talker_ready`, `codec_ready`, `rss_mb` and `max_chars_per_chunk`; returns 503 when not ready |
| `GET /v1/models` | Lists the single model (`hk-cantonese-cc0`) |
| `GET /v1/voices` | Lists the baked voice (`hk_voice_343`) |

### Example Request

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

OpenAI Python SDK:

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

## Troubleshooting

- **Nothing on `/health`:** check the port mapping (`-p 3430:3430`) and the container logs with `docker logs qwen3-tts-cantonese`.
- **`/health` returns 503 with `"ok": false`:** the CLI, talker GGUF or codec file is missing. On first start wait for the ~2.3 GB download to finish; check `cli_exists`, `talker_ready` and `codec_ready` in the response.
- **`401 Invalid or missing API key`:** auth is on; send the key as `x-api-key: <key>` or `Authorization: Bearer <key>`.
- **Container exits at startup with `Invalid configuration`:** fix the setting named in the error (`API_KEY` missing or still `changeme`, `PORT` outside 1–65535, or a negative limit).
- **`400 input must not be empty`:** `input` contained only whitespace.
- **`400 ... only 'wav' and 'pcm' are supported`:** remove `mp3` or other formats; the image ships without ffmpeg.
- **`400 speed adjustments are not supported`:** send `speed: 1.0` or omit the field.
- **`500 CLI failed` or `500 No audio generated`:** the TTS CLI failed; the `CLI failed` message includes its stderr. Check the model files are complete and look at `docker logs`.
- **`504 Synthesis timed out`:** synthesis exceeded 600 seconds; try shorter text or check CPU availability.
- **Model downloads again on every container recreate:** mount a volume at `/models`, as in the Docker command above.
- **Download is slow or hits Hugging Face rate limits:** pass `-e HF_TOKEN=<token>` to the container.

## Building from Source

The image is multi-stage. The first stage builds `qwen3-tts.cpp` from the commit pinned in the Dockerfile (CPU only); the second copies the CLI and runs the Python server on `python:3.12-slim-bookworm`.

```bash
docker build -t wereling1992/qwen3-tts-cantonese-server:1.1.1 .
```

Multi-architecture build:

```bash
docker buildx build --platform linux/amd64,linux/arm64 \
  -t wereling1992/qwen3-tts-cantonese-server:1.1.1 --push .
```

The upstream repository and commit are set by the `QWEN3_TTS_CPP_REPO` and `QWEN3_TTS_CPP_REF` build args.

Running without Docker needs the `qwen3-tts-cli` binary from that build and the model files in `MODELS_DIR`. The server uses the same environment variables:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python server.py --host 0.0.0.0 --port 3430
```

Point `QWEN3_TTS_CLI` at the CLI binary and place the talker model and codec file under `MODELS_DIR`.

## Development

The same checks run in CI on every push and pull request (`.github/workflows/ci.yml`, Python 3.12):

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
pytest -q
```

The repository has 49 tests; all run without the model:

```bash
pytest -q
```

## License

- Server code: Apache-2.0. See [LICENSE](https://github.com/Wereling1992/qwen3-tts-cantonese-server/blob/main/LICENSE).
- Model: Apache-2.0 + voice under CC-0. Follow the model card’s responsible-use guidance.

## Credits

- Model: [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF)
- Runtime: [Danmoreng/qwen3-tts.cpp](https://github.com/Danmoreng/qwen3-tts.cpp)

This page mirrors the GitHub README: [Wereling1992/qwen3-tts-cantonese-server](https://github.com/Wereling1992/qwen3-tts-cantonese-server#readme).


# Qwen3-TTS Cantonese Server

[![GitHub](https://img.shields.io/badge/GitHub-Wereling1992%2Fqwen3--tts--cantonese--server-blue?logo=github)](https://github.com/Wereling1992/qwen3-tts-cantonese-server)
[![Docker Pulls](https://img.shields.io/docker/pulls/wereling1992/qwen3-tts-cantonese-server)](https://hub.docker.com/r/wereling1992/qwen3-tts-cantonese-server)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

Hong Kong **Cantonese** Text-to-Speech server (**CPU-only**) with an **OpenAI-compatible** API.

- **Model**: [jmtl/hk-cantonese-cc0-qwen3-tts-GGUF](https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts-GGUF) (v0.0.5)
- **Runtime**: [Danmoreng/qwen3-tts.cpp](https://github.com/Danmoreng/qwen3-tts.cpp)
- **Endpoint**: POST /v1/audio/speech
- **Port**: 3430
- **Auth**: API Key
- **Long text**: auto-chunked (≤ 45 chars)

**Docker Hub:** [wereling1992/qwen3-tts-cantonese-server](https://hub.docker.com/r/wereling1992/qwen3-tts-cantonese-server)

## Features

- OpenAI-compatible API (`POST /v1/audio/speech`)
- **CPU-only** — no GPU required
- API Key authentication
- Auto-chunking for long text (≤ 45 chars)
- Built-in Hong Kong Cantonese speaker
- Healthcheck included
- In-memory response cache (repeat request returns `X-Cache: HIT`)

## Quick Start

### Docker (recommended)

```bash
docker run -d \
  --name qwen3-tts-cantonese \
  -p 3430:3430 \
  -e API_KEY=MySuperSafeKey \
  -v qwen3-tts-models:/models \
  --restart unless-stopped \
  wereling1992/qwen3-tts-cantonese-server:1.1.1
```

First start downloads the model (~2.3 GB, checksum-verified) into the volume. Later starts reuse it.

Images are published for linux/amd64 and linux/arm64 (about 77 MB / 76 MB compressed); `latest` points at 1.1.1.

#### Health check

```bash
curl http://localhost:3430/health
```

#### Synthesize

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

#### OpenAI Python SDK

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

### Docker Compose (local build)

```bash
git clone https://github.com/Wereling1992/qwen3-tts-cantonese-server.git
cd qwen3-tts-cantonese-server
export API_KEY=MySuperSafeKey
docker compose up -d --build
```

## Environment Variables

| Variable            | Default      | Description                  |
|---------------------|--------------|------------------------------|
| API_KEY             | changeme     | API key (**change this**)    |
| REQUIRE_API_KEY     | 1            | Set to 0 to disable auth     |
| SPEAKER             | hk_voice_343 | Built-in speaker name        |
| DEFAULT_SEED        | 20260905     | Default random seed          |
| N_THREADS           | 0            | CPU threads (0 = auto)       |
| MAX_CHARS_PER_CHUNK | 45           | Auto-chunk size              |
| PORT                | 3430         | Listen port                  |

## API

### `POST /v1/audio/speech`

| Field           | Type   | Default        | Description                                      |
|-----------------|--------|----------------|--------------------------------------------------|
| model           | string | hk-cantonese-cc0 | Any string (for compatibility)                 |
| input           | string | **required**   | Text to synthesize (colloquial Cantonese best)  |
| voice           | string | hk_voice_343   | Only this baked speaker is supported             |
| response_format | string | wav            | wav / pcm only; anything else returns 400        |
| speed           | float  | 1.0            | 1.0 only; other values return 400                |
| seed            | int    | 20260905       | Reproducible output                              |
| temperature     | float  | 0.9            | Keep the default; too low can loop               |

**Auth** (either works):

- `x-api-key: <key>`
- `Authorization: Bearer <key>`

### Other endpoints

| Endpoint     | Description              |
|--------------|--------------------------|
| GET /health  | Health check (no auth)  |
| GET /v1/models | List models            |
| GET /v1/voices | List voices            |

## Notes

- Best results with **colloquial Cantonese**. Written Chinese may mispronounce more.
- This build uses a **baked speaker** — voice cloning from reference audio is **not** supported.
- Keep default sampling (temperature ≈ 0.9). Greedy / very low temperature can loop.
- Current version: **1.1.1**.
- The Docker image ships without ffmpeg; audio is converted in-process to WAV/PCM only.

## License

- Server code: Apache-2.0
- Model: Apache-2.0 + voice under CC-0
- Follow the model card’s responsible-use guidance.

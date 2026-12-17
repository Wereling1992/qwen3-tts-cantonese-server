import os

# server.py validates its configuration at import time; give tests a valid key.
os.environ.setdefault("API_KEY", "test-secret-key")
if os.environ["API_KEY"].strip().lower() in {"", "changeme"}:
    os.environ["API_KEY"] = "test-secret-key"

import subprocess

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from pydantic import ValidationError

import server

AUTH_HEADERS = {"x-api-key": server.API_KEY}


@pytest.fixture(autouse=True)
def _clear_cache():
    server.RESULT_CACHE.clear()
    yield
    server.RESULT_CACHE.clear()


@pytest.fixture
def client():
    return TestClient(server.app)


def _valid_config_kwargs(**overrides):
    kwargs = {
        "api_key": "a-strong-secret",
        "require_api_key": True,
        "max_chars_per_chunk": 45,
        "n_threads": 0,
        "default_seed": 20260905,
        "port": 3430,
    }
    kwargs.update(overrides)
    return kwargs


# ---------------------------------------------------------------------------
# chunk_text
# ---------------------------------------------------------------------------

def test_chunk_text_empty_and_short():
    assert server.chunk_text("") == []
    assert server.chunk_text("   ") == []
    assert server.chunk_text("你好", max_chars=10) == ["你好"]


def test_chunk_text_splits_on_punctuation():
    text = "今日天氣好好，我哋出去行下街啦。"
    chunks = server.chunk_text(text, max_chars=10)
    assert len(chunks) > 1
    assert all(len(c) <= 10 for c in chunks)
    assert "".join(chunks) == text


def test_chunk_text_hard_splits_without_punctuation():
    chunks = server.chunk_text("字" * 25, max_chars=10)
    assert [len(c) for c in chunks] == [10, 10, 5]
    assert "".join(chunks) == "字" * 25


@pytest.mark.parametrize("bad", [0, -1, -100])
def test_chunk_text_rejects_non_positive_max_chars(bad):
    with pytest.raises(ValueError):
        server.chunk_text("abc", max_chars=bad)


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------

def test_validate_config_accepts_valid():
    server.validate_config(**_valid_config_kwargs())


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_chars_per_chunk": 0},
        {"max_chars_per_chunk": -5},
        {"n_threads": -1},
        {"default_seed": -1},
        {"port": 0},
        {"port": 70000},
    ],
)
def test_validate_config_rejects_bad_boundaries(overrides):
    with pytest.raises(RuntimeError):
        server.validate_config(**_valid_config_kwargs(**overrides))


@pytest.mark.parametrize("bad_key", ["", "   ", "changeme", "CHANGEME"])
def test_validate_config_rejects_default_api_key_when_auth_enabled(bad_key):
    with pytest.raises(RuntimeError, match="API_KEY"):
        server.validate_config(**_valid_config_kwargs(api_key=bad_key))


def test_validate_config_allows_default_api_key_when_auth_disabled():
    server.validate_config(
        **_valid_config_kwargs(api_key="changeme", require_api_key=False)
    )


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def test_verify_api_key_accepts_x_api_key_and_bearer():
    assert server.verify_api_key(authorization=None, x_api_key=server.API_KEY) is None
    assert (
        server.verify_api_key(authorization=f"Bearer {server.API_KEY}", x_api_key=None)
        is None
    )


@pytest.mark.parametrize(
    "authorization,x_api_key",
    [
        (None, None),
        (None, "wrong-key"),
        ("Bearer wrong-key", None),
        ("Basic abc", None),
    ],
)
def test_verify_api_key_rejects_missing_or_wrong(authorization, x_api_key):
    with pytest.raises(server.HTTPException) as excinfo:
        server.verify_api_key(authorization=authorization, x_api_key=x_api_key)
    assert excinfo.value.status_code == 401


def test_auth_endpoint_accepts_and_rejects(client):
    assert client.get("/v1/models").status_code == 401
    assert (
        client.get("/v1/models", headers={"x-api-key": "wrong"}).status_code == 401
    )
    assert client.get("/v1/models", headers=AUTH_HEADERS).status_code == 200


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------

def test_health_not_ready_returns_503(client, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TALKER_DIR", tmp_path / "missing_talker")
    monkeypatch.setattr(server, "CODEC_PATH", tmp_path / "missing_codec.gguf")
    monkeypatch.setattr(server, "CLI_BIN", tmp_path / "missing_cli")

    resp = client.get("/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["ok"] is False
    assert body["status"] == "not_ready"


def test_health_ready_returns_200(client, tmp_path, monkeypatch):
    talker_dir = tmp_path / "talker"
    talker_dir.mkdir()
    (talker_dir / "qwen-talker-test.gguf").write_bytes(b"model")
    codec = tmp_path / "codec.gguf"
    codec.write_bytes(b"codec")
    cli = tmp_path / "qwen3-tts-cli"
    cli.write_bytes(b"cli")

    monkeypatch.setattr(server, "TALKER_DIR", talker_dir)
    monkeypatch.setattr(server, "CODEC_PATH", codec)
    monkeypatch.setattr(server, "CLI_BIN", cli)

    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["status"] == "ok"


# ---------------------------------------------------------------------------
# Request validation: response_format / speed / seed
# ---------------------------------------------------------------------------

def test_speech_request_rejects_unknown_format():
    with pytest.raises(ValidationError):
        server.SpeechRequest(input="你好", response_format="ogg")


@pytest.mark.parametrize("bad_speed", [0.0, 0.25, 0.49, 2.01, 4.0])
def test_speech_request_rejects_speed_out_of_range(bad_speed):
    with pytest.raises(ValidationError):
        server.SpeechRequest(input="你好", speed=bad_speed)


@pytest.mark.parametrize("good_speed", [0.5, 1.0, 2.0])
def test_speech_request_accepts_speed_boundaries(good_speed):
    req = server.SpeechRequest(input="你好", speed=good_speed)
    assert req.speed == good_speed


def test_speech_request_rejects_negative_seed():
    with pytest.raises(ValidationError):
        server.SpeechRequest(input="你好", seed=-1)


def test_speech_endpoint_returns_422_for_invalid_format_and_speed(client):
    bad_format = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "response_format": "ogg"},
    )
    assert bad_format.status_code == 422

    bad_speed = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "speed": 4.0},
    )
    assert bad_speed.status_code == 422

    bad_seed = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "seed": -1},
    )
    assert bad_seed.status_code == 422


# ---------------------------------------------------------------------------
# Speed / mp3 handling
# ---------------------------------------------------------------------------

def test_apply_atempo_mp3_passes_explicit_format(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        out_path = cmd[-1]
        with open(out_path, "wb") as f:
            f.write(b"mp3-data")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(server.subprocess, "run", fake_run)

    data = server.apply_atempo(b"input-bytes", "audio/mpeg", 1.5)
    assert data == b"mp3-data"
    cmd = captured["cmd"]
    assert "-f" in cmd
    f_idx = cmd.index("-f")
    assert cmd[f_idx + 1] == "mp3"
    assert cmd[-1].endswith("out.bin")


def test_apply_atempo_raises_on_ffmpeg_failure(monkeypatch):
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, b"", b"boom")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="ffmpeg atempo failed"):
        server.apply_atempo(b"input-bytes", "audio/mpeg", 1.5)


def test_create_speech_logs_and_falls_back_when_speed_fails(
    client, monkeypatch, caplog
):
    wav_buf = server.io.BytesIO()
    samples = np.zeros(2400, dtype=np.float32)
    sf.write(wav_buf, samples, 24000, format="WAV", subtype="PCM_16")
    wav_bytes = wav_buf.getvalue()

    def fake_synth(text, seed, temperature):
        return wav_bytes

    def failing_atempo(data, media_type, speed):
        raise RuntimeError("ffmpeg exploded")

    monkeypatch.setattr(server, "synthesize_to_wav_bytes", fake_synth)
    monkeypatch.setattr(server, "apply_atempo", failing_atempo)

    with caplog.at_level("WARNING", logger="qwen3_tts_server"):
        resp = client.post(
            "/v1/audio/speech",
            headers=AUTH_HEADERS,
            json={"input": "你好", "response_format": "wav", "speed": 1.5},
        )

    assert resp.status_code == 200
    assert resp.content == wav_bytes
    assert resp.headers["X-Speed-Fallback"] == "1"
    assert any("Speed adjustment failed" in rec.message for rec in caplog.records)


# ---------------------------------------------------------------------------
# Result cache
# ---------------------------------------------------------------------------

def test_result_cache_bounds_by_items_and_bytes():
    cache = server.ResultCache(max_items=2, max_bytes=1024)
    cache.put(("a",), b"1", "audio/wav", 1)
    cache.put(("b",), b"2", "audio/wav", 1)
    cache.put(("c",), b"3", "audio/wav", 1)
    assert len(cache) == 2
    assert cache.get(("a",)) is None
    assert cache.get(("b",)) is not None
    # LRU refresh: b is now newest, so adding d evicts c
    cache.put(("d",), b"4", "audio/wav", 1)
    assert cache.get(("c",)) is None
    assert cache.get(("b",)) is not None

    byte_cache = server.ResultCache(max_items=10, max_bytes=10)
    byte_cache.put(("x",), b"123456", "audio/wav", 1)
    byte_cache.put(("y",), b"123456", "audio/wav", 1)
    assert byte_cache.get(("x",)) is None
    assert byte_cache.get(("y",)) is not None
    byte_cache.put(("big",), b"x" * 11, "audio/wav", 1)
    assert byte_cache.get(("big",)) is None


@pytest.fixture
def mock_run_cli(monkeypatch):
    calls = []

    def fake_run_cli(text, output_path, seed=server.DEFAULT_SEED, temperature=0.9, **kwargs):
        calls.append({"text": text, "seed": seed, "temperature": temperature})
        samples = np.zeros(2400, dtype=np.float32)
        sf.write(output_path, samples, 24000, format="WAV", subtype="PCM_16")

    monkeypatch.setattr(server, "run_cli", fake_run_cli)
    return calls


def test_speech_cache_hit_and_key_includes_format_and_speed(
    client, mock_run_cli, monkeypatch
):
    payload = {"input": "你好", "response_format": "wav"}

    first = client.post("/v1/audio/speech", headers=AUTH_HEADERS, json=payload)
    assert first.status_code == 200
    assert first.headers["X-Cache"] == "MISS"
    assert len(mock_run_cli) == 1

    second = client.post("/v1/audio/speech", headers=AUTH_HEADERS, json=payload)
    assert second.status_code == 200
    assert second.headers["X-Cache"] == "HIT"
    assert second.content == first.content
    assert len(mock_run_cli) == 1

    pcm = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "response_format": "pcm"},
    )
    assert pcm.status_code == 200
    assert pcm.headers["X-Cache"] == "MISS"
    assert len(mock_run_cli) == 2

    monkeypatch.setattr(server, "apply_atempo", lambda data, media_type, speed: data)
    faster = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "response_format": "wav", "speed": 1.5},
    )
    assert faster.status_code == 200
    assert faster.headers["X-Cache"] == "MISS"
    assert len(mock_run_cli) == 3

    faster_again = client.post(
        "/v1/audio/speech",
        headers=AUTH_HEADERS,
        json={"input": "你好", "response_format": "wav", "speed": 1.5},
    )
    assert faster_again.status_code == 200
    assert faster_again.headers["X-Cache"] == "HIT"
    assert len(mock_run_cli) == 3

# REVIEW — qwen3-tts-cantonese-server

- **日期**：2026-12-17
- **階段**：第 1 輪（repo 首份 REVIEW）— **1.1.0 瘦身**（免 PLAN 小修單：甩 ffmpeg／甩依賴，規格＝`qwen3-slim-workorder-20261217.md`）
- **結論**：**PASS**（本輪四項改動全過驗收 A–F；0 嚴重由本輪引入）
- **但有一個「原有問題」會阻塞 arm64 Docker 出街**（基線實證非本輪引入，見 §1）
- **Repo 狀態**：`HEAD ba4a733 == origin/main`（零新 commit）；工作樹 5 檔未 commit（Dockerfile／requirements.txt／scripts/entrypoint.sh／server.py／tests/test_server.py）同小修單一致 ✓；README 本輪零改（禁區）✓
- **審查人**：Reviewer 審查員（只寫 REVIEW.md；零改 code／Dockerfile／README、零 commit／push、零 Docker push；baseline build 用隔離 temp clone，冇掂工作樹）

---

## 1. 【重點】docker build 失敗定性：**原有問題，非本輪引入**

**方法**：`git clone` 本地 repo 到 `/tmp/qwen3-baseline`（得 ba4a733，唔含工作樹改動）、另將工作樹複製到 `/tmp/qwen3-worktree`，兩邊各自 `docker build`（全記錄落 log）。

| build | 結果 |
|---|---|
| **baseline**（ba4a733，舊 Dockerfile） | **失敗**，exit 1：cmake build step exit 2 |
| **工作樹**（5 檔改動，新 Dockerfile） | **失敗，同一 step 同一錯誤**（log 內 41 處同樣 error）；新加嘅 shallow clone step **成功過到**（build 有推進到 cmake 先死） |

**錯誤字面**（兩邊一致，我親取）：

```
/usr/lib/gcc/aarch64-linux-gnu/12/include/arm_neon.h:29182:1: error: inlining failed in
call to 'always_inline' 'float16x8_t vfmaq_f16(...)': target specific option mismatch
（另有 vaddq_f16 同款；include 鏈：ggml-cpu/arch/arm/repack.cpp:6、vec.cpp:1、ops.cpp:4）
```

**定性**：Dockerfile 對 arm64 用 `-march=armv8.2-a+fp16`，但 `+fp16` 只係 FP16 **轉換**擴充，唔包含 FP16 **向量算術**（嗰啲要 armv8.4-a／`+fp16fml`），所以 ggml repack.cpp 嘅 `vfmaq_f16`／`vaddq_f16` intrinsic 編譯唔過——**呢條 flag 同 pinned qwen3-tts.cpp 嘅組合喺未修改嘅 ba4a733 一樣失敗**。CCode「與改動無關係原有問題」嘅講法**成立**。

**旁證**：Docker Hub **冇** `wereling1992/qwen3-tts-cantonese-server`（object not found）、CI `.github/workflows/ci.yml` 只跑 ruff＋pytest **冇 docker build** → 呢個 image 從未 build 成功過、從未出過街。

**建議（交 Manager／用戶，我唔改碼）**：
- 呢個係**出街阻塞項**：Docker 發佈員行雙架構 build，arm64 leg 必死。要另單修 flag（方向：arm64 改用 `-march=armv8.4-a+fp16`／`+fp16fml` 或乾脆用 `-O3` 同 amd64 分支，修完要真 build 驗）
- amd64 leg 我**未驗**（分支只用 `-O3`，理論上唔會撞呢個位，但未實測）

## 2. 四項改動逐項結果

| # | 項 | 結果 | 親測證據 |
|---|---|---|---|
| 1 | 甩 ffmpeg：wav/pcm only、speed≠1 → 400 | ✅ | `canonical_format()` 只放行 wav/pcm（`server.py:390-397`）→ ValueError → 400（`:498-500`）；`speed != 1.0` → 400（`:526-528`）；grep 全 repo **零** ffmpeg/atempo/libmp3 殘留；pytest 內 mp3/opus/aac/flac→400、speed 0.5/1.5/2.0/4.0→400 全過，且斷言 `mock_run_cli == []`（**冇副作用**，有鑑別力） |
| 2 | requirements 9→4 | ✅ | `fastapi/uvicorn/pydantic/numpy` 四條 ✓；grep 證實 server/scripts/tests/Dockerfile 零 soundfile/psutil/httpx/multipart/huggingface_hub ✓；uvicorn 去 `[standard]` ✓ |
| 3 | Dockerfile：shallow clone、HEALTHCHECK python urllib、冇 ffmpeg/libsndfile、curl 保留 | ✅ | `git clone --depth 1`＋`fetch --depth 1 <REF>`＋`submodule --depth 1`——**我嘅工作樹 build 實證 shallow clone 行得通**（過到去 cmake 先死喺原有位）；`curl` 仍在（`:67`，entrypoint 要用）；HEALTHCHECK `urllib.request.urlopen` — 503/4xx 會 raise → exit 1 ✓；compose healthcheck 用 curl 仍有效（image 有 curl） |
| 4 | 版本 1.0.1→1.1.0 | ✅ | 全 repo 唯一版本位 `server.py:108 = "1.1.0"`（grep `1.0.1` 零殘留）；Wyoming… 本 repo 無 Info，FastAPI `version=` 就係展示面 ✓ |

**驗收 A–F**：A `pytest -q` **49 passed**（我親跑，0.30s）✓；B `ruff check .` 綠 ✓；C requirements 四條 ✓；D grep 全中 ✓；E mp3→400、speed=1.5→400、wav→200 有測試覆蓋且我重跑 ✓；F `git diff --stat` 5 檔同清單一致 ✓。

## 3. entrypoint.sh curl＋sha256 邏輯（重點 2）

**結論：可靠**，逐點：

- **完整性來源**：HF API `?blobs=true` 取 `lfs.sha256`＋size——我**實測 live API**：兩個 gguf 檔都有 `lfs.sha256`（q8_0 talker 2,042,834,144 B＋codec 291,150,624 B＝2.33 GB，同「~2.3 GB」口徑一致）✓
- **續傳**：`curl -C -` 落 `.part`；`part ≥ expected_size` 即斷尾重來（防壞檔續傳死循環）；curl rc 33（range 錯）／36（續傳錯）→ 刪 part 重下 ✓
- **重試**：外層 3 attempt × 內層 `--retry 3 --retry-delay 5`；integrity fail → 刪 part 重下；3 次失敗 → `return 1`
- **失敗行為**：`set -euo pipefail` 下 `download_file` 係裸調用（`:151-152`）→ **fail-hard，唔會帶住壞檔開 server** ✓（啱）
- **離線**：模型齊 → `need_download=0`，**零網絡**直接開 server ✓；模型唔齊＋離線 → metadata fetch 失敗即退（fail-fast），`.part` 留低下次續傳 ✓
- **防 tamper**：sha256 由 HF API（TLS）取，下載後逐位比對先 `mv` 落位；壞檔永不入正式路徑 ✓；token 走 header 唔落 URL、`${HF_TOKEN:-}` 有 `set -u` 防護 ✓
- **Nit**：metadata 每個檔案 fetch 一次（冇 cache），純效率小問題

## 4. wave＋numpy 取代 soundfile（重點 3）

- **上游假設證實**：我 shallow checkout pinned commit `16bb5af` 讀 `src/common/audio_io.cpp` — `save_audio_file()` **硬編碼** `num_channels=1`、`bits_per_sample=16`、`audio_format=1 (PCM)`；`src/main.cpp:1072` CLI 輸出正係 call 佢 ✓
- **雙重防護**：server 唔係盲信——`_decode_wav_pcm16` 先驗 `getsampwidth()==2` 先信（`server.py:244-246`），多聲道照 downmix，唔啱就 raise ✓
- 寫出路徑 `_encode_wav_pcm16`：clip → ×32767 → `<i2` → wave mono ✓；`wav_to_format("pcm")` 直接出 s16le，多聲道先 mean 再 `astype("<i2")`（mean 唔會超出 int16 範圍，安全）✓

## 5. /proc/self/statm（重點 4）

- **單位做對**：讀 field[1]（resident **pages**）× `os.sysconf("SC_PAGE_SIZE")` 先轉 byte（`server.py:421-431`）——冇漏乘 page size ✓
- **非 Linux fallback**：`except (OSError, ValueError, IndexError, AttributeError) → 0.0`，唔 import psutil ✓（macOS dev 機 /health 會出 `rss_mb: 0.0`，屬可接受取態）

## 6. 測試與文件面（重點 5）

- **49 passed**（我親跑）＋ ruff 綠；400 測試**有鑑別力**（`mock_run_cli == []` 斷言連 CLI 都冇起過，唔係得個 status code）
- **缺口（建議優化，唔係 FAIL）**：`_read_wav_pcm16` 負例（sampwidth≠2 要 raise）、多聲道 downmix、`_rss_mb` **冇直接單測**——soundfile 換 wave 呢個核心改動只有 happy path 間接覆蓋
- **README 已過時（後續更新清單，本輪禁區冇得掂）**：
  - `README.md:113` `response_format` 寫「wav / mp3 / pcm」→ mp3 已係 400
  - `README.md:114` `speed` 寫「0.5–2.0 (best-effort)」→ 已係只容 1.0，否則 400
  - 首次下載方式（huggingface_hub → entrypoint curl＋驗證）、HEALTHCHECK 改動可一併更新

## 7. 版本／安全（重點 6）

- 版本：`server.py:108 = 1.1.0` 唯一位，零 `1.0.1` 殘留 ✓
- **secret 掃描零命中**（code／scripts／Dockerfile／compose；命中全係 `max_tokens`／`hmac.compare_digest` 等假陽性）✓；無 `.env`
- curl 下載驗證防 tamper 見 §3 ✓；API key 驗證（`hmac.compare_digest`）冇被本輪動過 ✓

## 8. 問題清單

### 嚴重

**本輪引入：無。**

**原有問題（非本輪，但阻塞 arm64 Docker 出街）**：`Dockerfile:26-31` arm64 `EXTRA_FLAGS="-march=armv8.2-a+fp16"` 同 pinned qwen3-tts.cpp ggml 編譯衝突（§1，baseline 實證）→ **要另單先醫得，Docker 發佈前必須解決**；修法方向 §1 建議，需真 build 驗證。

### 建議優化

1. **測試缺口**：`_read_wav_pcm16` 負例／多聲道 downmix／`_rss_mb` 補單測（`tests/test_server.py`）
2. **README 113/114 行過時**（§6 清單，交 GitHub 寫手）
3. **entrypoint metadata 冇 cache**：兩個檔案重複 fetch 同一份 repo metadata，可 hoist 一次（`scripts/entrypoint.sh:63`）
4. **兩套 healthcheck 併存**：Dockerfile 用 python urllib、compose 用 curl——都有效，建議統一（其一即可）

## 9. 我親跑嘅指令（摘要）

```
git clone /tmp/qwen3-baseline（ba4a733 隔離）＋ tar 複製工作樹 → /tmp/qwen3-worktree
docker build ×2（baseline／worktree，全 log）→ 兩邊同喺 cmake step 失敗，41 處同款 vfmaq_f16 error
grep error log → arm_neon.h target specific option mismatch（repack.cpp/vec.cpp/ops.cpp include 鏈）
pytest -q → 49 passed；ruff check . → 綠
grep 殘留（ffmpeg/atempo/soundfile/psutil/httpx/multipart/hf_hub）→ 零
版本 grep → 只 server.py:108；secret 掃描 → 零
curl HF API ?blobs=true → lfs.sha256 存在、2.33 GB 口徑一致
git clone Danmoreng/qwen3-tts.cpp @ 16bb5af → save_audio_file 確認 mono/16bit/PCM1、main.cpp:1072 使用
curl Docker Hub API → repo not found（從未出過 image）；CI 無 docker build 步驟
讀 server.py（_rss_mb/canonical_format/_decode_wav_pcm16）＋entrypoint.sh 全文逐行
```

**清理**：冇產生任何 image（兩次 build 都失敗，冇 tag）；產物只有 `/tmp/qwen3-baseline`、`/tmp/qwen3-worktree`、`/tmp/qwen3-tts-cpp` 同兩份 build log（全部 /tmp 隔離，工作樹零改動——`git status` 仍係原 5 檔）。

## 10. 未驗項

1. **amd64 docker build leg**：未實測（理論上 `-O3` 分支唔撞 fp16 位）
2. **真實 HF 下載全過程**：我只實測 metadata API＋逐行審邏輯，冇真落 2.3GB 驗 sha256 對碰
3. **`.part` 續傳／離線 fail-fast 實測**：代碼審查級，未模擬斷線重跑
4. **CI on GitHub**：未 push 未跑
5. **真實語音輸出質素**：49 tests 全 mock，冇真模型合成（本 repo 一貫做法，build 都未通）

---
---

# 第 2 輪 — 1.1.1（CI 修復＋Docker build 修復，2026-12-17）

- **結論**：**PASS**（0 嚴重、3 建議優化；上輪「arm64 build 係原有問題」嘅阻塞項**本輪已醫好**）
- **範圍**：`HEAD 45dbf0a == origin/main`（1.1.0 已出街）；工作樹 3 檔未 commit：`Dockerfile`（+8/-4，Release→RelWithDebInfo flag 修復）、`requirements-dev.txt`（+1，`httpx2>=2.0.0`）、`server.py`（1 行，1.1.0→1.1.1）——同小修單一致 ✓；`requirements.txt` diff **空**（四條唔郁）✓；README／entrypoint 本輪零改 ✓
- **審查人**：Reviewer（只寫 REVIEW.md；零改 code、零 commit/push、零 docker push、冇 rmi 他人 image）

## 1. Task A — CI 修復：**治本成立**

- **根因實證**：`gh run list` — v1.1.0 兩個 run（main＋tag）**failure、16s**（即係 collection error 快死）；v1.0.1 全 success → 紅係 1.1.0 刪 httpx 引入 ✓
- **我自己起乾淨 venv**（`/tmp/q3rev-venv`，全新 `pip install -r requirements.txt -r requirements-dev.txt`，唔用 Coder 個 `/tmp/q3venv`）：**49 passed**＋`ruff check` **All checks passed**；裝到 `httpx2 2.18.1`、`starlette 1.10.0` → dev 檔補 `httpx2>=2.0.0` 係對症（starlette 1.10 TestClient 要 httpx2）✓
- **注意口徑**：我嘅乾淨 venv 係系統 Python 3.15.2（本機冇 python3.12/3.13），CI 用 3.12——失敗係缺依賴（同 Python 版本無關），但嚴格講「**push 後 CI 綠**」先係終驗，列入未驗項

## 2. Task B — Docker flag 修復：**root cause 坐實＋修法有效**

**Root cause 我獨立實證**（shallow checkout pinned `16bb5af` 讀上游源碼）：
```
CMakeLists.txt:12:  set(CMAKE_CXX_FLAGS_RELEASE "${CMAKE_CXX_FLAGS_RELEASE} -O3 -march=native")
```
plain `set()`（非 cache）**蓋走**我哋 `-DCMAKE_CXX_FLAGS_RELEASE=...` 嘅值 → Release 下最終旗標尾係 `-march=native`；Docker Desktop Linux VM 入面 native 讀到 generic arm64（冇 fp16 算術）→ `vfmaq_f16` 炸——上輪 baseline 失敗嘅完整機制，同 CCode「verbose log 尾係 -march=native」講法一致。

**修法核查**：
- `Release → RelWithDebInfo`：上游 L12 只寫 RELEASE，**唔掂 RELWITHDEBINFO** → 我哋 `-DCMAKE_CXX_FLAGS_RELWITHDEBINFO="-O3 ${EXTRA}"` 生效 ✓；上游／ggml **零**其他 build-type 條件邏輯（grep `STREQUAL "Release"`／`CONFIG:Release` 全空）→ 冇副作用 ✓
- `-g`：RelWithDebInfo 預設嘅 `-O2 -g -DNDEBUG` 成個被我哋嘅 `-O3 ...` 蓋走 → **冇 -g、有 -O3**，優化冇降 ✓；`-DNDEBUG` 新舊都冇（舊嘅 Release 預設亦被 -D 蓋走）→ assert 行為不變 ✓
- **verbose 實證（我親 build，`--progress=plain`）**：全日誌 `-march=` 只有 `armv8.2-a+fp16`、**`march=native` 出現 0 次**、編譯行有 `-O3`；build **exit 0**（上輪同位失敗）✓
- x86_64：`EXTRA_FLAGS` 得 `-Wno-pedantic`，-O3 由 RELWITHDEBINFO 帶入 → **冇 march 漏網**（靜態推導＋Arm 分支實證；x86 自己 build 未跑，見未驗項）

## 3. Image 抽驗（雙架構，我自己跑）

| 驗證 | 結果 |
|---|---|
| arm64 import（**我 build 嘅** `qwen3-111-arm64-review`） | `server.app.version = 1.1.1` ✓ |
| amd64 import（Coder 留低 `1.1.1-amd64`，模擬） | `1.1.1` ✓ |
| arm64 `/health`（無模型，bypass entrypoint） | **503**，`cli_exists: true`、talker/codec false ✓ 同 CCode 報一致；`rss_mb: 57.1`（statm 喺容器讀到） |
| amd64 `/health`（同上） | **503**，`cli_exists: true` ✓；`rss_mb: 79.6` |
| 我嘅 build 同 Coder 個 | 同為 345MB（`docker images`），內容口徑一致 |

**額外發現**：我第一個測試容器（有 entrypoint、無 volume）**靜靜雞落齊 2.3GB 模型→server 起→healthcheck 連續 200**——即係 entrypoint curl 下載＋sha256 驗證路徑**實際行通過一次**（日誌隨容器刪咗未截到，屬半證據；上輪「真落 2.3GB」未驗項算係間接補到一半）。

## 4. 大細口徑查清（76.8 vs 322 之謎）

| 口徑 | arm64 | amd64 |
|---|---|---|
| `docker images`（解壓） | **345 MB** | **322 MB** |
| `docker save \| gzip -6` | **75,463,584 B = 75.5 MB** | **76,212,782 B = 76.2 MB** |

**兩個數都啱**：345/322 係解壓口徑、76.8 係 gzip 口徑（我量 76.2，差 0.6MB 係 gzip 層級／來源差異）。上輪口頭「amd64 76.8MB」同今輪「322MB」唔係矛盾，係冇標口徑——以後報數要寫明。

## 5. 版本／requirements／secret

- 版本：全 repo 唯一版本位 `server.py:108 = "1.1.1"`，零 `1.1.0` 殘留（code／compose／CI／tests 全 grep）✓
- `requirements.txt` 四條零改動（`git diff` 空）✓
- secret 掃描零命中（命中全係 config 傳參／test fixture 假陽性）✓；無 `.env`
- `git status` 恰好 3 檔、`requirements.txt` 冇掂、README 冇掂 ✓

## 6. 問題

### 嚴重

**無。**（上輪嘅 arm64 build 阻塞項已修，我親 build exit 0 實證）

### 建議優化

1. **x86_64 build leg 我未親跑**：修法對 x86 嘅「冇 march 漏網」係靜態推導（上游 RELWITHDEBINFO 唔掂、`EXTRA_FLAGS` 冇 march）——出街前 Docker 發佈員 buildx amd64 會做終驗，屬流程內
2. **「push 後 CI 綠」未驗**：修復我喺乾淨 venv 證實，但 GitHub 上 3.12 環境要等 push 先知（`gh run list` 確認現有最後兩個 run 係 v1.1.0 failure）
3. **健康檢查口徑**：B3 嘅「無模型 503」要 bypass entrypoint 先做得到（entrypoint 有模型缺失就自動下載，落齊就係 200）——建議小修單／測試文件寫明呢點，避免下輪 reviewer 同 CCode 對唔上（CCode 報嘅 503 同我一致，但大家都係 bypass 過程；純記錄）

## 7. 我親跑嘅指令（摘要）

```
git diff（3 檔）＋requirements.txt diff 空核實
乾淨 venv /tmp/q3rev-venv：pip install -r requirements.txt -r requirements-dev.txt
  → 49 passed（0.49s）＋ ruff All checks passed；httpx2 2.18.1／starlette 1.10.0
gh run list → v1.1.0 failure×2（16s）、v1.0.1 success×2
上游 CMakeLists.txt:12 root cause 讀源碼；grep ggml/upstream 零 build-type 條件
docker build --progress=plain（我嘅，temp copy）→ exit 0；grep 全 log：march= 只有 armv8.2-a+fp16、native 0 次、-O3 在
雙架構 import → 1.1.1×2；雙架構 /health（無模型）→ 503＋cli_exists true×2
docker images＋save|gzip ×2 → 345/322MB 解壓、75.5/76.2MB gzip
版本 grep／requirements 四條／secret 掃描
```

**清理**：我嘅 `qwen3-111-arm64-review` image 已刪、測試容器（q3-review/q3-h/q3-h64）全刪；**Coder 留低嘅 `1.1.1-arm64`／`1.1.1-amd64` 保留冇掂**（Docker 發佈員要用）；產物只喺 `/tmp`（q3-worktree、q3rev-venv、兩份 build log）。工作樹零改動（`git status` 仍原 3 檔）。

## 8. 未驗項（第 2 輪）

1. **push 後 GitHub CI（Python 3.12）綠**：終驗要等 push；本地乾淨 venv（3.15）已綠
2. **x86_64 自己 build**：未跑（靜態推導＋發佈員流程會驗）
3. 真實 HF 2.3GB 下載**日誌級**證據：有間接實證（§3 額外發現）但冇截到 `>>> Verified` 字面
4. 真實語音輸出質素：依然全 mock

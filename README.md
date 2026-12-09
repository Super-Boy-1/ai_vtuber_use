# ai_vtuber_use

這個專案將 `ai_vtuber` 套件包裝成三個**獨立行程**的 FastAPI 後端服務，位於 `service/` 目錄：

| 服務 | 檔案 | 主要功能 | 預設埠 |
|------|------|----------|--------|
| Chat | [service/chat_service.py](./service/chat_service.py) | LLM 聊天 Agent + 多使用者長期記憶 + 網路搜尋工具 | 8000 |
| ASR | [service/asr_service.py](./service/asr_service.py) | 語音轉文字 | 8001 |
| TTS | [service/tts_service.py](./service/tts_service.py) | 文字轉語音 | 8002 |

每個服務都是獨立 Python 行程，互不阻塞（例如 TTS 生成語音時不會卡住 Chat 對話）。

## 目標

讓你能夠快速部署一個可對外呼叫的 AI VTuber 後端 API，並在本地或雲端環境中使用。

## 架構總覽

```
客戶端（前端 / 其他程式）
    │
    ├── POST /users/{user_id}/login   ──┐
    ├── POST /chat                     │  Chat 服務（埠 8000）
    ├── POST /users/{user_id}/logout  ──┘  ├─ agent_pools（記憶體中的 agent 連接池）
    ├── GET  /users/{user_id}/memory       ├─ SqlMemory（memory/{user_id}/memory.sqlite）
    ├── GET  /users                        └─ backup（backup/{user_id}/*.sqlite）
    ├── POST /backup/all 或 /backup/{user_id}
    └── GET  /health
    │
    ├── POST /asr  ──  ASR 服務（埠 8001）── 語音 → 文字
    └── POST /tts  ──  TTS 服務（埠 8002）── 文字 → 語音（回傳 WAV）
```

典型對話流程：**login → chat（多次）→ logout**，語音輸入/輸出再接上 ASR / TTS 即成一條完整的語音對話鏈。

## 先決條件

- Python 3.11+（或專案所需版本）
- 已建立虛擬環境
- 安裝依賴（依賴已模組化，依需求選擇）：

```bash
# 完整系統（三個服務全部依賴）
pip install -r requirements/main.txt

# 或只安裝單一服務
pip install -r requirements/asr.txt
pip install -r requirements/tts.txt
pip install -r requirements/chat.txt
```

## 環境設定

各服務啟動時會從**專案根目錄**的 `.env` 明確載入設定（`load_dotenv(ROOT_PATH / ".env")`），與啟動時的工作目錄無關。

### Chat 服務（chat_service.py）

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `AGENT_MODEL_TYPE` | `ollama` | LLM 後端類型：`ollama` 或 OpenAI 相容 API |
| `AGENT_MODEL` | ollama 時為 `qwen2.5:7b`；否則 `http://localhost:8000/v1` | LLM 模型名稱或 API base URL |
| `PROMPT` | 無 | 系統提示詞（不設定則使用套件預設） |
| `MAX_MEMORY_ROUNDS` | `20` | 短期記憶保留輪數 |
| `MEMORY_ROOT_PATH` | `./memory` | 長期記憶資料庫根目錄 |
| `BACKUP_ROOT_PATH` | `./backup` | 備份輸出根目錄 |
| `MEMORY_MODEL_TYPE` | `ollama` | 記憶整理模型類型 |
| `MEMORY_MODEL` | ollama 時為 `qwen3:4b-instruct-2507-q4_K_M` | 記憶整理模型 |
| `OPEN_SERP_API_URL` | 無 | OpenSERP 網路搜尋伺服器 URL（搜尋工具需要） |

### ASR 服務（asr_service.py）

| 變數 | 說明 |
|------|------|
| `ASR_MODEL` | 語音辨識模型名稱 |

### TTS 服務（tts_service.py）

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `REFERENCE_WAV_PATH` | 無 | 參考音訊路徑（相對於專案根目錄），用於音色複製 |
| `TTS_MODEL_NAME` | `KittenML/kitten-tts-2` | TTS 模型名稱 |

如果沒有 `.env`，程式會使用上表預設值。

## 部署方式

### 1. 本地測試

每個服務都是獨立的 FastAPI app，需**分別啟動**（每個服務一個行程、一個埠）：

```bash
# 從專案根目錄執行
uvicorn service.chat_service:app --host 0.0.0.0 --port 8000
uvicorn service.asr_service:app --host 0.0.0.0 --port 8001
uvicorn service.tts_service:app --host 0.0.0.0 --port 8002
```

如果你想讓其他裝置可連線，請使用 `--host 0.0.0.0`。啟動後可直接開啟 [http://localhost:8000/docs](http://localhost:8000/docs)（或對應埠）使用 FastAPI 內建的互動式文件（Swagger UI）測試所有 API。

Chat 服務正常停止時（例如在終端機按 `Ctrl+C`），會呼叫 [chat_service.py](./service/chat_service.py) 中的 `on_shutdown()`。將自訂清理或保存狀態的程式寫在該函式內。強制終止程序時，伺服器無法保證執行此掛鉤。

> 注意：`service/__init__.py` 需存在，`service` 才會被視為 Python 套件，`uvicorn service.chat_service:app` 的啟動方式才能正常解析。

### 2. Docker

（待補：可為三個服務各建一個容器，或同一容器內啟動三個行程）

### 3. 正式部署建議

- 使用反向代理（如 Nginx）做 HTTPS 與路由轉發，將 `/chat`、`/asr`、`/tts` 轉發到對應埠
- 加上身份驗證保護 API
- 避免直接暴露服務埠給公開網路
- 若 `agent_pools` 可能過多，考慮加入使用者 session 清理機制

## API 使用說明

Chat 服務的使用流程為**三段式 session 生命週期**：

```
POST /users/{user_id}/login   →  建立 agent 資源（載入記憶）
POST /chat                    →  可重複呼叫的純聊天
POST /users/{user_id}/logout  →  釋放 agent 資源
```

以下示範均使用 Python `requests`。

### 1. 登入：`POST /users/{user_id}/login`（埠 8000）

建立使用者的 agent 資源：初始化 `SqlMemory`（SQLite 長期記憶）、建立 LLM agent，並把資料庫中上次保存的短期記憶載入回來。**重複登入是 idempotent 的**（沿用既有 session，不會重建），所以前端可以放心在每次連線時先呼叫。

```python
import requests

resp = requests.post("http://localhost:8000/users/student01/login")
print(resp.json())
```

範例回傳：

```json
{"status": "ok", "message": "使用者 student01 已登入", "already_logged_in": false}
```

> **重要（v2 變更）**：`/chat` 不再自動建立 session。未登入的使用者呼叫 `/chat` 會收到 **404**，detail 訊息會提示先呼叫 login。這是為了讓 agent 資源的建立時機明確、可預測（避免第一次聊天請求順便做資料庫 IO 造成延遲突刺）。

### 2. 聊天：`POST /chat`（埠 8000）

純聊天接口，必須先登入。請求模型：`{"user_id": str, "text": str}`。

```python
import requests

payload = {"user_id": "student01", "text": "你好，幫我介紹一下台北"}
resp = requests.post("http://localhost:8000/chat", json=payload)
print(resp.json())
```

範例回傳：

```json
{"response": "..."}
```

錯誤處理：

| 狀態碼 | 情境 |
|--------|------|
| 404 | 使用者未登入（尚未呼叫 login），需先登入 |
| 500 | 推理或記憶寫入過程發生錯誤 |

Chat 服務內建的 agent 工具來自 `ai_vtuber` 套件的 `TOOLS_PACKAGE`，另外加入 [web_search.py](./service/web_search.py) 的 `OpenSerpSearchTool`（OpenSERP 網路搜尋，支援 google/bing/yandex/duckduckgo/baidu/ecosia 多引擎，首選引擎失敗時會自動切換）。搜尋功能需在 `.env` 設定 `OPEN_SERP_API_URL`。

### 3. 登出：`POST /users/{user_id}/logout`（埠 8000）

關閉 agent、從記憶體池中移除使用者。登出後再呼叫 `/chat` 會回 404，需重新登入。

```python
import requests

resp = requests.post("http://localhost:8000/users/student01/logout")
print(resp.json())
```

未登入的使用者呼叫 logout 不會報錯（回 `使用者未登入`），可安全地重複呼叫。

### 4. 使用者管理與健康檢查

```python
# 列出所有活躍（已登入）的使用者
requests.get("http://localhost:8000/users")
# → {"active_users": ["student01", ...], "count": 1}

# 查詢特定使用者狀態（未登入回 404）
requests.get("http://localhost:8000/users/student01/memory")

# 各服務健康檢查（ASR / TTS / Chat 都有）
requests.get("http://localhost:8001/health")
requests.get("http://localhost:8002/health")
requests.get("http://localhost:8000/health")
```

### 5. `/tts`（埠 8002）

文字轉語音，回傳 **WAV 音訊位元組流**（`audio/wav`，PCM 16-bit）。

```python
# 需要確保已安裝 requests 跟 soundfile，沒有安裝可以考慮參考以下指令
# pip install requests soundfile
import io
import requests
import soundfile as sf

url = "http://localhost:8002/tts"
payload = {"text": "這是一段測試文字"}

res = requests.post(url, json=payload)
res.raise_for_status()                      # 非 2xx 直接拋異常

arr, sr = sf.read(io.BytesIO(res.content), dtype="float32")
# arr: NumPy ndarray, float32, 音訊的資料本體
# sr:  取樣率，如 24000
```

播放音訊：

```python
# 需要確保已安裝 sounddevice，沒有安裝可以考慮參考以下指令
# pip install sounddevice
import sounddevice as sd
sd.play(arr, sr)
sd.wait()
```

### 6. `/asr`（埠 8001）

語音轉文字。請求模型：`{"audio": List[float], "samplerate": int}`（音訊以 JSON float list 傳送）。

```python
import requests
import soundfile as sf

# 以 soundfile 讀取 WAV 檔作為範例
arr, sr = sf.read("example.wav", dtype="float32")

url = "http://localhost:8001/asr"
payload = {"audio": arr.tolist(), "samplerate": sr}

resp = requests.post(url, json=payload)
print(resp.json())
```

回傳格式：

```json
{"text": "辨識結果文字"}
```

### 7. 完整語音對話鏈（ASR → Chat → TTS）

三個服務可以串成完整的雙向語音對話：

```python
import requests

CHAT = "http://localhost:8000"
ASR_URL = "http://localhost:8001/asr"
TTS_URL = "http://localhost:8002/tts"
USER_ID = "student01"

# 0. 登入 chat session
requests.post(f"{CHAT}/users/{USER_ID}/login")

# 1. 假設已錄製/取得一段語音 (float list, samplerate)
import soundfile as sf
audio, sr = sf.read("user_voice.wav", dtype="float32")

# 2. ASR：語音 → 文字
text = requests.post(ASR_URL, json={"audio": audio.tolist(), "samplerate": sr}).json()["text"]
print("你說：", text)

# 3. Chat：取得 LLM 回覆
reply = requests.post(f"{CHAT}/chat", json={"user_id": USER_ID, "text": text}).json()["response"]
print("AI：", reply)

# 4. TTS：回覆 → 語音，存成 WAV
res = requests.post(TTS_URL, json={"text": reply})
with open("ai_reply.wav", "wb") as f:
    f.write(res.content)
```

## 記憶備份

每位使用者的長期記憶存在 `memory/{user_id}/memory.sqlite`（SQLite）。備份功能（[backup_service.py](./service/backup_service.py)）會將資料庫複製到 `backup/{user_id}/YYYYMMDD_HHMMSS.sqlite`，每位使用者只保留最近 **5 份**（即最近 5 個月的月度快照）。備份使用 SQLite backup API，可安全備份**正在運行中**的資料庫，離線使用者的資料庫也可直接備份。

### 手動備份（API）

```python
import requests

# 備份單一使用者（不存在回 404）
requests.post("http://localhost:8000/backup/student01")

# 備份所有使用者（掃描 memory/ 目錄，含離線使用者）
requests.post("http://localhost:8000/backup/all")
# → {"total": N, "success": N, "failed": 0}
```

### 自動備份（cron，Ubuntu）

排程目標：**月底最後 7 天內的週末，凌晨 4 點，每月一次**。

使用 `cron` 每週六、日凌晨 4 點呼叫 [backup_script.py](./backup_script.py)，腳本內含守衛判斷（是否落在當月最後 7 天、本月是否已備份），因此實際每月只備份一次：

```bash
crontab -e
```

加入這一行（路徑依實際部署位置調整，`python` 建議用虛擬環境內的絕對路徑）：

```
0 4 * * 6,0 /path/to/venv/bin/python /path/to/ai_vtuber_use/backup_script.py >> /path/to/ai_vtuber_use/nore/backup.log 2>&1
```

備份完成後會在 `backup/.monthly/YYYY-MM.done` 留下 marker，確保當月不重複備份；若有使用者備份失敗，marker 不會寫入，下個符合條件的週末會自動重試。

### 還原

備份檔就是完整的 SQLite 資料庫，還原方式：停止服務後，將 `backup/{user_id}/YYYYMMDD_HHMMSS.sqlite` 覆蓋回 `memory/{user_id}/memory.sqlite`，重新啟動服務即可。

可用 `BACKUP_ROOT_PATH` 環境變數自訂備份輸出根目錄。

## 注意事項

- API 目前接收 `audio` 為 JSON float list。若要改成檔案上傳，需調整 [asr_service.py](./service/asr_service.py) 的 `ASRRequest` 與路由實作。
- `agent_pools` 以 `user_id` 為 key 保存活躍 agent，**只有 login 會加入、logout 會移除**。請確保 client 有正確呼叫 logout（或確保 `user_id` 不會無限制增加），避免記憶體耗盡。
- 若使用 GPU，請確認 `TTSInterface` 與 ASR 模型可以正確載入。
- 三個服務為獨立行程，各自載入模型，請確認記憶體/VRAM 足夠同時運行三個服務。
- 依賴已模組化至 `requirements/` 目錄（base/asr/tts/chat/all/main），根目錄的 `requirements.txt` 是指向 `requirements/main.txt` 的入口。
- 三個服務都設定了 CORS `allow_origins=["*"]`，方便開發；正式部署建議收斂為實際網域。

## 參考

- 原始專案： https://github.com/Super-Boy-1/ai_vtuber.git
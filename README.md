# ai_vtuber_use

這個專案將 `ai_vtuber` 套件包裝成三個**獨立行程**的 FastAPI 後端服務，位於 `service/` 目錄：

- [service/chat_service.py](./service/chat_service.py)：LLM 聊天 Agent（`/chat`，預設埠 8000）
- [service/tts_service.py](./service/tts_service.py)：文字轉語音（`/tts`，預設埠 8002）
- [service/asr_service.py](./service/asr_service.py)：語音轉文字（`/asr`，預設埠 8001）

每個服務都是獨立 Python 行程，互不阻塞（例如 TTS 生成語音時不會卡住 Chat 對話）。

## 目標

讓你能夠快速部署一個可對外呼叫的 AI VTuber 後端 API，並在本地或雲端環境中使用。

## 先決條件

- Python 3.11+（或專案所需版本）
- 已建立虛擬環境
- 安裝依賴（依赖已模組化，依需求選擇）：

```bash
# 完整系統（三個服務全部依賴）
pip install -r requirements/main.txt

# 或只安裝單一服務
pip install -r requirements/asr.txt
pip install -r requirements/tts.txt
pip install -r requirements/chat.txt
```

## 環境設定

各服務啟動時會從**專案根目錄**的 `.env` 明確載入設定（`load_dotenv(ROOT_PATH / ".env")`），與啟動時的工作目錄無關。常見變數：

```env
MODEL                            # Chat：LLM 模型（預設 qwen2.5:7b）
ASR_MODEL                        # ASR：語音辨識模型
PROMPT                            # Chat：系統提示词
REFERENCE_WAV_PATH                 # TTS：參考音訊路徑（相對於根目錄）
MAX_MEMORY_ROUNDS                  # Chat：記憶輪數（預設 20）
MEMORY_ROOT_PATH                   # Chat：長期記憶資料庫根目錄
INFORMATION_INTEGRATION_MODEL      # Chat：資訊整合模型
```

如果沒有 `.env`，程式會使用預設值。

## 部署方式

### 1. 本地測試

每個服務都是獨立的 FastAPI app，需**分別啟動**（每個服務一個行程、一個埠）：

```bash
# 從專案根目錄執行
uvicorn service.chat_service:app --host 0.0.0.0 --port 8000
uvicorn service.asr_service:app --host 0.0.0.0 --port 8001
uvicorn service.tts_service:app --host 0.0.0.0 --port 8002
```

如果你想讓其他裝置可連線，請使用 `--host 0.0.0.0`。

Chat 服務正常停止時（例如在終端機按 `Ctrl+C`），會呼叫 [chat_service.py](./service/chat_service.py) 中的 `on_shutdown()`。將自訂清理或保存狀態的程式寫在該函式內。強制終止程序時，伺服器無法保證執行此掛鉤。

> 注意：`service/__init__.py` 需存在，`service` 才會被視為 Python 套件，`uvicorn service.chat_service:app` 的啟動方式才能正常解析。

### 2. Docker

（待補：可為三個服務各建一個容器，或同一容器內啟動三個行程）

### 3. 正式部署建議

- 使用反向代理（如 Nginx）做 HTTPS 與路由轉發，將 `/chat`、`/asr`、`/tts` 轉發到對應埠
- 加上身份驗證保護 API
- 避免直接暴露 `chat` 路徑給公開網路
- 若 `agent_pools` 可能過多，考慮加入使用者 session 清理機制

## API 使用說明

以下為可用的三個 POST API，示範使用 Python `requests` 呼叫。

### 1. `/chat`（埠 8000）

```python
import requests

url = "http://localhost:8000/chat"
payload = {"user_id": "user1", "text": "你好"}

resp = requests.post(url, json=payload)
print(resp.json())
```

範例回傳：

```json
{"response": "..."}
```

### 2. `/tts`（埠 8002）

以下方式即可得到音訊結果，可用於之後的其他應用(比如撥放音訊、其他)

```python
# 需要確保已安裝 requests 跟 soundfile，沒有安裝可以考慮參考以下指令
# pip install requests soundfile
import io
import requests
import soundfile as sf

url = "http://localhost:8002/tts"
payload = {"text": "這是一段測試文字"}

res = requests.post(url, json=payload)
res.raise_for_status()                      # 非 2xx 直接抛异常

arr, sr = sf.read(io.BytesIO(res.content), dtype="float32")
# arr: NumPy ndarray, float32, 音訊的資料本體
# sr:  采样率，如 24000
```

播放音訊：

```python
# 需要確保已安裝 sounddevice，沒有安裝可以考慮參考以下指令
# pip install sounddevice
import sounddevice as sd
sd.play(arr, sr)
sd.wait() 
```

### 3. `/asr`（埠 8001）

```python
import requests

url = "http://localhost:8001/asr"
payload = {
    "audio": [0.0, 0.1, ...],
    "samplerate": 16000
}

resp = requests.post(url, json=payload)
print(resp.json())
```

回傳格式：

```json
{"text": "辨識結果文字"}
```

## 注意事項

- API 目前接收 `audio` 為 JSON float list。若要改成檔案上傳，需調整 `ASRRequest` 與路由實作。
- `agent_pools` 會依 `user_id` 建立 agent。請確保 `user_id` 不會無限制增加，避免記憶體耗盡。
- 若使用 GPU，請確認 `TTSInterface` 與 ASR 模型可以正確載入。
- 三個服務為獨立行程，各自載入模型，請確認記憶體/VRAM 足夠同時運行三個服務。
- 依賴已模組化至 `requirements/` 目錄（base/asr/tts/chat/all/main），根目錄的 `requirements.txt` 是指向 `requirements/main.txt` 的入口。

## 參考

- 原始專案： https://github.com/Super-Boy-1/ai_vtuber.git

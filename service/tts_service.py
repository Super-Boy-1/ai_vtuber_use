import logging
import os
from pathlib import Path
from importlib.metadata import version
from typing import Dict

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import io
import soundfile as sf

# 導入 TTS 模組
from ai_vtuber.tts_module import KittenTTS_Interface

# ---------------------------------------------------------------------------
# 1. 載入環境變數（從專案根目錄的 .env 明確載入）
# ---------------------------------------------------------------------------
# 此腳本位於 service/ 子資料夾，根目錄為上一層
ROOT_PATH = Path(__file__).parent.parent

load_dotenv(ROOT_PATH / ".env")  # 明確指向專案根目錄的 .env

# TTS 相關設定
if os.getenv("REFERENCE_WAV_PATH"):
    WAV_PATH = str(ROOT_PATH / os.getenv("REFERENCE_WAV_PATH", ""))
else:
    WAV_PATH = None

TTS_MODEL_NAME = os.getenv("TTS_MODEL_NAME","KittenML/kitten-tts-2")
# ---------------------------------------------------------------------------
# 2. 初始化 TTS 資源
# ---------------------------------------------------------------------------
tts = KittenTTS_Interface(model_name=TTS_MODEL_NAME, device="cpu")  # enable GPU if available

# ---------------------------------------------------------------------------
# 3. FastAPI 應用程式設定
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AI VTuber TTS 服務",
    version=version('ai_vtuber'),
    description="文字轉語音 (TTS) API 服務，提供文字轉語音功能",
)

# Configure CORS to allow any origin (adjust as needed for production)
app.add_middleware(
    CORSMiddleware,
    # 配置 CORS，允許所有來源（可根據生產環境需求調整）
    allow_origins=["*"],  # 允許所有來源
    allow_credentials=True,  # 是否允許跨域攜帶憑證（如 Cookie）
    allow_methods=["*"],  # 允許的所有 HTTP 方法（如 GET, POST, OPTIONS 等）
    allow_headers=["*"],  # 允許的 HTTP 標頭
)

# ---------------------------------------------------------------------------
# 4. 請求模型定義
# ---------------------------------------------------------------------------
class TTSRequest(BaseModel):
    text: str

# ---------------------------------------------------------------------------
# 5. API 路由定義
# ---------------------------------------------------------------------------
@app.post("/tts")
async def tts_api(req: TTSRequest):
    """文字轉語音接口"""
    try:
        # 呼叫 ai_vtuber 0.3.0 的 synthesize 介面，回傳 (audio, sample_rate)
        result = tts.synthesize(req.text, reference=WAV_PATH)

        if result is None:
            logging.error("TTS 生成失敗")
            raise HTTPException(status_code=500, detail="TTS 生成失敗")

        audio, samplerate = result

        # 轉換 ndarray 為 WAV 格式流
        audio_buffer = io.BytesIO()
        sf.write(audio_buffer, audio, samplerate=samplerate,
                 format="WAV", subtype="PCM_16")

        audio_buffer.seek(0)
        return Response(content=audio_buffer.read(), media_type="audio/wav")
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"TTS 處理失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"TTS 處理失敗：{str(e)}")

# ---------------------------------------------------------------------------
# 6. 健康檢查接口
# ---------------------------------------------------------------------------
@app.get("/health")
async def health_check():
    """服務健康檢查"""
    return {"status": "ok", "service": "TTS"}


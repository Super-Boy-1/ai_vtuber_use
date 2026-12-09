import logging
import os
from pathlib import Path
from importlib.metadata import version
from typing import List, Dict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import numpy as np
import io
import soundfile as sf

# 導入 ASR 模組
from ai_vtuber.asr_module import ASR

# ---------------------------------------------------------------------------
# 1. 載入環境變數（從專案根目錄的 .env 明確載入）
# ---------------------------------------------------------------------------
# 此腳本位於 service/ 子資料夾，根目錄為上一層
ROOT_PATH = Path(__file__).parent.parent

load_dotenv(ROOT_PATH / ".env")  # 明確指向專案根目錄的 .env

# ASR 相關設定
ASR_MODEL = os.getenv("ASR_MODEL", "")

# ---------------------------------------------------------------------------
# 2. 初始化 ASR 資源
# ---------------------------------------------------------------------------
asr = ASR(model_name=ASR_MODEL)

# ---------------------------------------------------------------------------
# 3. FastAPI 應用程式設定
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AI VTuber ASR 服務",
    version=version('ai_vtuber'),
    description="語音辨識 (ASR) API 服務，提供語音轉文字功能",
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
class ASRRequest(BaseModel):
    audio: List[float]  # 用於接收從 JSON 傳入的音訊數值
    samplerate: int

# ---------------------------------------------------------------------------
# 5. API 路由定義
# ---------------------------------------------------------------------------
@app.post("/asr")
async def asr_api(req: ASRRequest):
    """語音轉文字接口"""
    try:
        # 將輸入的 list 轉換為 numpy array 以符合 ASR 模組要求
        audio_np = np.array(req.audio)
        result = asr.speach_to_text(audio=audio_np, samplerate=req.samplerate)
        return {"text": result}
    except Exception as e:
        logging.error(f"ASR 處理失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"ASR 處理失敗：{str(e)}")

# ---------------------------------------------------------------------------
# 6. 健康檢查接口
# ---------------------------------------------------------------------------
@app.get("/health")
async def health_check():
    """服務健康檢查"""
    return {"status": "ok", "service": "ASR"}


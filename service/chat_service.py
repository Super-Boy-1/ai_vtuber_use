import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from importlib.metadata import version
from typing import AsyncIterator, Dict,List
import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from dotenv import load_dotenv

# 導入核心模組
from ai_vtuber import TOOLS_PACKAGE, agent, SqlMemory,MemoryEntry
from .web_search import OpenSerpSearchTool
from .backup_service import backup_user, backup_all

# ---------------------------------------------------------------------------
# 1. 載入環境變數（從專案根目錄的 .env 明確載入）
# ---------------------------------------------------------------------------
# 此腳本位於 service/ 子資料夾，根目錄為上一層
ROOT_PATH = Path(__file__).parent.parent

load_dotenv(ROOT_PATH / ".env")  # 明確指向專案根目錄的 .env

# LLM Agent 相關設定
AGENT_MODEL_TYPE = os.getenv("AGENT_MODEL_TYPE", "ollama")
AGENT_MODEL = os.getenv("AGENT_MODEL", "qwen2.5:7b" if AGENT_MODEL_TYPE == "ollama" else "http://localhost:8000/v1") 
PROMPT = os.getenv("PROMPT", None)
MAX_MEMORY_ROUNDS = int(os.getenv("MAX_MEMORY_ROUNDS", 20))
MEMORY_ROOT_PATH: Path = Path(os.getenv("MEMORY_ROOT_PATH", (ROOT_PATH / "memory")))
BACKUP_ROOT_PATH: Path = Path(os.getenv("BACKUP_ROOT_PATH", (ROOT_PATH / "backup")))
MEMORY_MODEL_TYPE = os.getenv("MEMORY_MODEL_TYPE", "ollama")
MEMORY_MODEL = os.getenv("MEMORY_MODEL", "qwen3:4b-instruct-2507-q4_K_M" if AGENT_MODEL_TYPE == "ollama" else "http://localhost:8000/v1")  
OPEN_SERP_API_URL = os.getenv("OPEN_SERP_API_URL")

# 準備 agent 參數
agent_kwargs = {}
if PROMPT:
    agent_kwargs["prompt"] = PROMPT
if AGENT_MODEL_TYPE == "ollama":
    agent_kwargs["model_name"] = AGENT_MODEL
else:
    agent_kwargs["model_url"] = AGENT_MODEL

# 準備 memory 參數
memory_kwargs = {}
if MEMORY_MODEL_TYPE == "ollama":
    memory_kwargs["model_name"] = MEMORY_MODEL
else:
    memory_kwargs["model_url"] = MEMORY_MODEL

# ---------------------------------------------------------------------------
# 2. 初始化核心資源
# ---------------------------------------------------------------------------
search_tool = OpenSerpSearchTool(base_url=OPEN_SERP_API_URL)  # 初始化網路搜尋工具

# 建立工具列表：從套件獲取的基礎工具 + 自定義搜尋工具
tools = list(TOOLS_PACKAGE.get("agent", [])) + [search_tool]


class UserAI(BaseModel):
    """使用者 AI 物件模型"""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    id: str
    agent: agent
    memory: SqlMemory

LAST_TERM_MEMORY_KEY="短期記憶"

# 使用者 Agent 連接池
agent_pools: Dict[str, UserAI] = {}


async def on_shutdown() -> None:
    """服務關閉時的清理邏輯"""
    logging.getLogger(__name__).info("FastAPI server is shutting down")
    pass
    # for user_id, user_ai in agent_pools.items():
    #     print(f"正在將使用者 {user_id} 的 Agent 關閉，並將最後記憶轉入長期記憶...")
    #     user_ai.agent.close()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """FastAPI 生命週期管理"""
    try:
        yield
    finally:
        await on_shutdown()


# ---------------------------------------------------------------------------
# 3. FastAPI 應用程式設定
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AI VTuber LLM Chat 服務",
    version=version('ai_vtuber'),
    description=(
        "提供 LLM Agent 與長期記憶功能的 API，\n"
        "支援多使用者對話、記憶管理與工具呼叫。"
    ),
    lifespan=lifespan,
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
class ChatRequest(BaseModel):
    """聊天請求模型（必須先登入，使用者不存在時回 404）"""
    user_id: str
    text: str


# ---------------------------------------------------------------------------
# 5. API 路由定義
# ---------------------------------------------------------------------------

async def load_short_term_memory(memory:str)->List[Dict[str, str]]:
    """把 memory 從字串解壓縮，變回 List[Dict[str,str]]"""
    return json.loads(memory)


async def save_short_term_memory(memory: List[Dict[str, str]]) -> str:
    """把 memory 從 List[Dict[str,str]]的結構化資料壓縮成字串"""
    return json.dumps(memory, ensure_ascii=False)


async def create_user_ai(user_id: str) -> UserAI:
    """建立使用者的 Agent 資源：SqlMemory、agent，並載入資料庫中的短期記憶"""
    user_dir_path: Path = MEMORY_ROOT_PATH / user_id
    user_dir_path.mkdir(parents=True, exist_ok=True)
    db_path: Path = user_dir_path / "memory.sqlite"

    memory = SqlMemory(
        **memory_kwargs,
        db_path=db_path,
        engine_type=MEMORY_MODEL_TYPE, #type: ignore
    )    

    ai = agent(
        **agent_kwargs,
        engine_type=AGENT_MODEL_TYPE, #type: ignore
        tools=tools,
        max_memory_rounds=MAX_MEMORY_ROUNDS,
        long_term_memory=memory
    )

    last_term_memory = memory.query_memory(LAST_TERM_MEMORY_KEY)
    if last_term_memory:
        ai.memory = await load_short_term_memory(last_term_memory[0].get("content",""))

    return UserAI(
        id=user_id,
        agent=ai,
        memory=memory
    )


@app.post("/users/{user_id}/login")
async def login_user(user_id: str):
    """登入使用者（建立 Agent 資源；重複登入為 idempotent，直接沿用既有 session）"""
    if user_id in agent_pools:
        return {"status": "ok", "message": f"使用者 {user_id} 已登入", "already_logged_in": True}
    try:
        agent_pools[user_id] = await create_user_ai(user_id)
        return {"status": "ok", "message": f"使用者 {user_id} 已登入", "already_logged_in": False}
    except Exception as e:
        logging.error(f"登入使用者失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"登入失敗：{str(e)}")


@app.post("/chat")
async def chat_api(req: ChatRequest):
    """AI Agent 聊天接口（必須先透過 /users/{user_id}/login 登入）"""
    # 未登入直接使用 /chat 視為客戶端流程錯誤
    if req.user_id not in agent_pools:
        raise HTTPException(status_code=404, detail=f"使用者 {req.user_id} 尚未登入，請先呼叫 /users/{req.user_id}/login")

    try:
        # 推理並回傳
        response = agent_pools[req.user_id].agent.invoke(req.text)
        #更新短期記憶(資料庫中的)
        last_term_memory=agent_pools[req.user_id].agent.memory
        agent_pools[req.user_id].memory.insert_memory(
            MemoryEntry(
                category=LAST_TERM_MEMORY_KEY,
                topic=LAST_TERM_MEMORY_KEY,
                content=await save_short_term_memory(last_term_memory),
                tags=[LAST_TERM_MEMORY_KEY]
            )
        )
        return {"response": response}
    except Exception as e:
        logging.error(f"聊天處理失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"聊天處理失敗：{str(e)}")


# ---------------------------------------------------------------------------
# 6. 健康檢查接口
# ---------------------------------------------------------------------------
@app.get("/health")
async def health_check():
    """服務健康檢查"""
    return {"status": "ok", "service": "LLM Chat"}


# ---------------------------------------------------------------------------
# 7. 使用者管理接口（可選）
# ---------------------------------------------------------------------------
@app.get("/users/{user_id}/memory")
async def get_user_memory(user_id: str):
    """獲取特定使用者的記憶資訊"""
    if user_id not in agent_pools:
        raise HTTPException(status_code=404, detail="使用者不存在")
    
    try:
        memory = agent_pools[user_id].memory
        # 這裡可以根據實際需求調整回傳格式
        return {"user_id": user_id, "status": "active"}
    except Exception as e:
        logging.error(f"獲取使用者記憶失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"獲取記憶失敗：{str(e)}")


@app.post("/users/{user_id}/logout")
async def logout_user(user_id: str):
    """登出使用者（清理 Agent 資源）"""
    if user_id not in agent_pools:
        return {"status": "ok", "message": "使用者未登入"}
    
    try:
        print(f"正在將使用者 {user_id} 的 Agent 關閉，並將最後記憶轉入長期記憶...")
        agent_pools[user_id].agent.close()
        del agent_pools[user_id]
        return {"status": "ok", "message": f"使用者 {user_id} 已登出"}
    except Exception as e:
        logging.error(f"登出使用者失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"登出失敗：{str(e)}")


@app.get("/users")
async def list_active_users():
    """列出所有活躍的使用者"""
    return {
        "active_users": list(agent_pools.keys()),
        "count": len(agent_pools)
    }


# ---------------------------------------------------------------------------
# 8. 記憶備份接口
# ---------------------------------------------------------------------------

@app.post("/backup/all")
async def backup_all_users():
    """備份所有使用者（掃描 memory/ 目錄，含離線使用者）"""
    try:
        result = backup_all(MEMORY_ROOT_PATH, BACKUP_ROOT_PATH)
        return result
    except Exception as e:
        logging.error(f"備份所有使用者失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"備份失敗：{str(e)}")


@app.post("/backup/{user_id}")
async def backup_one_user(user_id: str):
    """備份單一使用者的記憶資料庫"""
    try:
        dst_path = backup_user(MEMORY_ROOT_PATH, BACKUP_ROOT_PATH, user_id)
        if dst_path is None:
            raise HTTPException(status_code=404, detail=f"使用者 {user_id} 不存在或沒有記憶資料庫")
        return {"status": "ok", "user_id": user_id, "backup_path": str(dst_path)}
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"備份使用者 {user_id} 失敗：{str(e)}")
        raise HTTPException(status_code=500, detail=f"備份失敗：{str(e)}")


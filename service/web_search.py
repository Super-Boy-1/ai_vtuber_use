import asyncio
import os
from typing import Any, Literal, Optional, cast

from openserp import AsyncOpenSERP, OpenSERP

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field, ConfigDict

# 定義支援的搜尋引擎類型
EngineType = Literal[
    "google", "bing", "yandex", "baidu", "duckduckgo", "duck", "ecosia"
]

# 預設引擎優先順序 (根據穩定性排序)
DEFAULT_ENGINE_ORDER: list[EngineType] = [
    "bing",      # 最穩定，作為首選
    "google",    # Google
    "yandex",    # Yandex
    "duckduckgo",  # DuckDuckGo
    "baidu",     # Baidu
    "ecosia",    # Ecosia
]

class SearchToolInput(BaseModel):
    query: str = Field(..., description="搜尋關鍵字")

class OpenSerpSearchTool(BaseTool):
    """自定義搜尋工具類別，封裝 OpenSERP 的功能。
    
    支援同步與非異步搜尋，可配置多個搜尋引擎、區域限制、結果數量等參數。
    """
    model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)
    
    name: str = "openserp_search"
    description: str = "使用 OpenSERP 執行網頁搜尋，支援多引擎、區域限制與結果數量設定。"
    args_schema: type[BaseModel] = SearchToolInput

    # Pydantic v2 相容的欄位定義
    api_key: Optional[str] = Field(default=None, exclude=True)
    base_url: Optional[str] = Field(default="http://localhost:7000", exclude=True)
    default_engine: EngineType = Field(default="google", exclude=True)
    default_limit: int = Field(default=10, exclude=True)
    default_region: str = Field(default="US", exclude=True)
    
    # OpenSERP 客戶端 (排除在序列化之外)
    client: Any = Field(default=None, exclude=True)

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_engine: EngineType = "google",
        default_limit: int = 10,
        default_region: str = "US",
    ) -> None:
        """初始化 OpenSERP 搜尋工具。
        
        Args:
            api_key: OpenSERP API key，用於雲端服務。若不提供則使用本機伺服器。
            base_url: OpenSERP 伺服器的 URL。預設為 http://localhost:7000
            default_engine: 預設搜尋引擎 (google, bing, yandex, baidu, duckduckgo, ecosia)
            default_limit: 預設返回結果數量上限
            default_region: 預設區域代碼 (兩字母國家代碼，如 US, CN, TW 等)
        """
        # 先呼叫 super().__init__() 並傳遞所有 pydantic field
        super().__init__(
            api_key=api_key or os.getenv("OPENSERP_API_KEY"),
            base_url=base_url or "http://localhost:7000",
            default_engine=default_engine,
            default_limit=default_limit,
            default_region=default_region,
        )

        # 初始化 OpenSERP 客戶端
        if self.api_key:
            self.client = OpenSERP(api_key=self.api_key)
        else:
            self.client = OpenSERP(base_url=self.base_url)

    def search(
        self,
        query: str,
        engine: Optional[EngineType] = None,
        limit: Optional[int] = None,
        region: Optional[str] = None,
        extract: Optional[int] = None,
        extract_mode: str = "auto",
    ) -> Any:  # type: ignore[misc]
        """執行同步搜尋。
        
        Args:
            query: 搜尋關鍵字
            engine: 搜尋引擎，未提供則使用 default_engine
            limit: 結果數量上限，未提供則使用 default_limit
            region: 區域代碼，未提供則使用 default_region
            extract: 是否提取網頁內容 (提取前 N 個結果)
            extract_mode: 提取模式 ("auto", "clean" 等)
            
        Returns:
            OpenSERP 搜尋結果物件
            
        Example:
            tool = OpenSerpSearchTool()
            result = tool.search("Python 入門教程", engine="google", limit=5)
            print(result.results[0].title, result.results[0].url)
        """
        return self.client.search(
            engine=cast(EngineType, engine or self.default_engine),
            text=query,
            limit=limit or self.default_limit,
            region=region or self.default_region,
            extract=extract,
            extract_mode=extract_mode,
        )

    def mega_search(
        self,
        query: str,
        engines: Optional[list[EngineType]] = None,
        mode: str = "balanced",
        limit: Optional[int] = None,
    ) -> Any:
        """執行多引擎聚合搜尋。
        
        Args:
            query: 搜尋關鍵字
            engines: 要使用的搜尋引擎列表
            mode: 聚合模式 ("balanced", "any", "fast")
                - balanced: 合併並去重 (預設)
                - any: 第一個成功的引擎獲勝
                - fast: 按健康狀態重新排序引擎
            limit: 結果數量上限
            
        Returns:
            OpenSERP 聚合搜尋結果物件
        """
        return self.client.mega_search(
            text=query,
            engines=cast(list[EngineType], engines or [self.default_engine]),
            mode=mode,
            limit=limit or self.default_limit,
        )

    def image_search(
        self,
        query: str,
        engine: Optional[EngineType] = None,
        limit: Optional[int] = None,
    ) -> Any:
        """執行圖片搜尋。
        
        Args:
            query: 搜尋關鍵字
            engine: 搜尋引擎，未提供則使用 default_engine
            limit: 結果數量上限
            
        Returns:
            OpenSERP 圖片搜尋結果物件
        """
        return self.client.image(
            engine=cast(EngineType, engine or self.default_engine),
            text=query,
            limit=limit or self.default_limit,
        )

    def _run(self, query: str) -> dict[str, Any]:
        """執行同步搜尋 (LangChain tool 格式)，包含自動引擎切換機制。
        
        當首選引擎失敗時，會自動嘗試其他引擎直到成功或所有引擎都用完。
        
        Args:
            query: 搜尋關鍵字
            
        Returns:
            格式化的搜尋結果字典或錯誤訊息
            
        Example:
            result = search_tool._run("Python 學習資源")
            print(result["results"][0]["title"])
        """
        engines_to_try: list[EngineType] = []
        
        # 根據預設引擎建立嘗試順序
        if self.default_engine in DEFAULT_ENGINE_ORDER:
            # 將 default_engine 放在第一位，其他依序排在後面
            engines_to_try.append(self.default_engine)
            for engine in DEFAULT_ENGINE_ORDER:
                if engine != self.default_engine and engine not in engines_to_try:
                    engines_to_try.append(engine)
        else:
            engines_to_try = list(DEFAULT_ENGINE_ORDER)
        
        last_error: dict[str, Any] | None = None
        
        # 依序嘗試每個引擎
        for attempt_idx, engine in enumerate(engines_to_try):
            try:
                response = self.search(query, engine=engine)
                
                # type: ignore[attr-defined] - OpenSERP SDK 的類型定義不完整
                results_list = []
                for idx, result in enumerate(response.results):  # type: ignore[attr-defined]
                    results_list.append({
                        "title": result.title,  # type: ignore[attr-defined]
                        "url": result.url,  # type: ignore[attr-defined]
                        "snippet": result.snippet,  # type: ignore[attr-defined]
                        "position": idx + 1,
                    })
                
                return {
                    "status": "success",
                    "query": query,
                    "engine_used": engine,
                    "attempted_engines": engines_to_try[:attempt_idx+1],
                    "results_count": len(response.results),  # type: ignore[attr-defined]
                    "results": results_list,
                }
                
            except Exception as e:
                last_error = {
                    "error_type": type(e).__name__,
                    "error_message": str(e),
                }
                # 記錄嘗試的引擎，繼續嘗試下一個
        
        # 所有引擎都失敗了
        return {
            "status": "no_results",
            "query": query,
            "attempted_engines": engines_to_try,
            "last_error_type": last_error["error_type"] if last_error else "Unknown",
            "last_error_message": last_error.get("error_message", "所有引擎均無回應") if last_error else "未知錯誤",
            "results_count": 0,
            "results": [],
        }

    async def _arun(self, query: str) -> dict[str, Any]:
        """非同步執行搜尋 (LangChain tool 格式)，包含自動引擎切換機制。
        
        當首選引擎失敗時，會自動嘗試其他引擎直到成功或所有引擎都用完。
        
        Args:
            query: 搜尋關鍵字
            
        Returns:
            格式化的搜尋結果字典或錯誤訊息
            
        Note:
            這個函式使用 AsyncOpenSERP 客戶端進行真正的非阻塞搜尋。
            需要確保在異步事件循環中調用。
            
        Example:
            result = await search_tool._arun("Python 學習資源")
            print(result["results"][0]["title"])
        """
        engines_to_try: list[EngineType] = []
        
        # 根據預設引擎建立嘗試順序
        if self.default_engine in DEFAULT_ENGINE_ORDER:
            # 將 default_engine 放在第一位，其他依序排在後面
            engines_to_try.append(self.default_engine)
            for engine in DEFAULT_ENGINE_ORDER:
                if engine != self.default_engine and engine not in engines_to_try:
                    engines_to_try.append(engine)
        else:
            engines_to_try = list(DEFAULT_ENGINE_ORDER)
        
        last_error: dict[str, Any] | None = None
        
        # 依序嘗試每個引擎
        for attempt_idx, engine in enumerate(engines_to_try):
            try:
                async with AsyncOpenSERP(
                    api_key=self.api_key, base_url=self.base_url
                ) as client:
                    response = await client.search(
                        engine=cast(EngineType, engine),  # 使用當前嘗試的引擎
                        text=query,
                        limit=self.default_limit,
                        region=self.default_region,
                    )

                # type: ignore[attr-defined] - OpenSERP SDK 的類型定義不完整
                results_list = []
                for idx, result in enumerate(response.results):  # type: ignore[attr-defined]
                    results_list.append({
                        "title": result.title,  # type: ignore[attr-defined]
                        "url": result.url,  # type: ignore[attr-defined]
                        "snippet": result.snippet,  # type: ignore[attr-defined]
                        "position": idx + 1,
                    })

                return {
                    "status": "success",
                    "query": query,
                    "engine_used": engine,
                    "attempted_engines": engines_to_try[:attempt_idx+1],
                    "results_count": len(response.results),  # type: ignore[attr-defined]
                    "results": results_list,
                }
                
            except Exception as e:
                last_error = {
                    "error_type": type(e).__name__,
                    "error_message": str(e),
                }
                # 記錄嘗試的引擎，繼續嘗試下一個
        
        # 所有引擎都失敗了
        return {
            "status": "no_results",
            "query": query,
            "attempted_engines": engines_to_try,
            "last_error_type": last_error["error_type"] if last_error else "Unknown",
            "last_error_message": last_error.get("error_message", "所有引擎均無回應") if last_error else "未知錯誤",
            "results_count": 0,
            "results": [],
        }
"""記憶備份模組

提供使用者長期記憶資料庫（memory/{user_id}/memory.sqlite）的備份功能：

- :func:`backup_user`：備份單一使用者，產出 ``backup/{user_id}/YYYYMMDD_HHMMSS.sqlite``
- :func:`backup_all`：掃描 ``memory/`` 目錄，批次備份所有使用者（含離線使用者）
- :func:`backup_all_with_monthly_guard`：給 cron 排程用的入口，內含
  「當月最後 7 天」與「每月只備份一次」雙重守衛

離線使用者的備份直接以 sqlite3 開啟資料庫檔，不依賴服務是否運行中，
SQLite 自身的鎖機制可保證備份到一致的狀態。
"""

import logging
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

# 每位使用者保留的備份份數（= 最近 N 個月的月度快照）
KEEP_BACKUPS_PER_USER = 5


def list_user_ids(memory_root: Path) -> List[str]:
    """掃描記憶根目錄，列出所有有資料夾的使用者 id（含離線使用者）"""
    if not memory_root.exists():
        return []
    return sorted(
        p.name for p in memory_root.iterdir()
        if p.is_dir() and (p / "memory.sqlite").exists()
    )


def _rotate_backups(user_backup_dir: Path, keep: int = KEEP_BACKUPS_PER_USER) -> None:
    """只保留最近 keep 份備份檔，刪除較舊的

    備份檔以 YYYYMMDD_HHMMSS 命名，依檔名排序即為時間順序。
    """
    backups = sorted(user_backup_dir.glob("*.sqlite"))
    for old in backups[:-keep] if keep > 0 else []:
        try:
            old.unlink()
            logger.info("已刪除過期備份：%s", old.name)
        except OSError as e:
            logger.warning("刪除過期備份失敗：%s（%s）", old.name, e)


def backup_user(memory_root: Path, backup_root: Path, user_id: str) -> Path | None:
    """備份單一使用者的記憶資料庫

    來源：``memory_root/{user_id}/memory.sqlite``
    目的地：``backup_root/{user_id}/YYYYMMDD_HHMMSS.sqlite``

    成功時回傳備份檔路徑；使用者不存在或沒有資料庫檔時回傳 ``None``。
    """
    src_path: Path = memory_root / user_id / "memory.sqlite"
    if not src_path.exists():
        logger.warning("使用者 %s 沒有記憶資料庫（%s），跳過", user_id, src_path)
        return None

    dst_path: Path = backup_root / user_id / (datetime.now().strftime("%Y%m%d_%H%M%S") + ".sqlite")
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    # 以 SQLite backup API 備份，可安全讀取正在被服務寫入的資料庫
    src_conn = sqlite3.connect(str(src_path))
    try:
        dst_conn = sqlite3.connect(str(dst_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    _rotate_backups(backup_root / user_id)
    logger.info("使用者 %s 備份完成：%s", user_id, dst_path)
    return dst_path


def backup_all(memory_root: Path, backup_root: Path) -> dict:
    """批次備份 memory_root 下所有使用者

    回傳統計結果：``{"total": 使用者數, "success": 成功數, "failed": 失敗數}``
    """
    user_ids = list_user_ids(memory_root)
    success, failed = 0, 0
    for user_id in user_ids:
        try:
            if backup_user(memory_root, backup_root, user_id) is not None:
                success += 1
            else:
                failed += 1
        except Exception as e:  # 單一使用者失敗不影響其他使用者
            logger.error("使用者 %s 備份失敗：%s", user_id, e)
            failed += 1
    return {"total": len(user_ids), "success": success, "failed": failed}


# ---------------------------------------------------------------------------
# 月度排程守衛（給 cron 用的 backup_script.py 呼叫）
# ---------------------------------------------------------------------------

def is_in_month_end_window(today: date, days: int = 7) -> bool:
    """判斷今天是否落在「當月最後 days 天」的視窗內（月底守衛）

    自動處理大小月與閏年：以「下個月的 1 號」往前推 days 天即為視窗起點。
    """
    if today.month == 12:
        first_of_next_month = date(today.year + 1, 1, 1)
    else:
        first_of_next_month = date(today.year, today.month + 1, 1)
    window_start = first_of_next_month - timedelta(days=days)
    return today >= window_start


def monthly_backup_done(backup_root: Path, today: date) -> bool:
    """檢查本月是否已完成備份（以 marker 檔判斷）"""
    marker = backup_root / ".monthly" / f"{today.strftime('%Y-%m')}.done"
    return marker.exists()


def mark_monthly_backup_done(backup_root: Path, today: date) -> None:
    """標記本月已完成備份"""
    marker = backup_root / ".monthly" / f"{today.strftime('%Y-%m')}.done"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def backup_all_with_monthly_guard(memory_root: Path, backup_root: Path,
                                   today: date | None = None) -> dict:
    """給 cron 排程呼叫的入口：通過守衛才真正備份

    守衛一：今天必須在「當月最後 7 天」內
    守衛二：本月尚未備份過（marker 檔不存在）

    回傳統計結果；未通過守衛時回傳 ``{"skipped": True, "reason": ...}``。
    """
    today = today or date.today()

    if not is_in_month_end_window(today):
        reason = f"{today} 不在當月最後 7 天的備份視窗內"
        logger.info("跳過備份：%s", reason)
        return {"skipped": True, "reason": reason}

    if monthly_backup_done(backup_root, today):
        reason = f"{today.strftime('%Y-%m')} 已完成備份"
        logger.info("跳過備份：%s", reason)
        return {"skipped": True, "reason": reason}

    result = backup_all(memory_root, backup_root)
    if result["total"] == 0 or result["failed"] == 0:
        # 完全成功（或沒有任何使用者）才標記本月完成，避免部分失敗被吞掉
        mark_monthly_backup_done(backup_root, today)
    else:
        logger.warning("有 %s 位使用者備份失敗，不標記本月完成，下次執行會重試",
                       result["failed"])
    return result
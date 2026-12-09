#!/usr/bin/env python3
"""記憶備份排程入口腳本（給 cron 呼叫）

排程設定（Ubuntu crontab -e）：

    0 4 * * 6,0 /path/to/venv/bin/python /path/to/ai_vtuber_use/backup_script.py >> /path/to/ai_vtuber_use/nore/backup.log 2>&1

含雙重守衛：
1. 只有「當月最後 7 天」內的執行才會真正備份
2. 每月只備份一次（以 backup/.monthly/YYYY-MM.done marker 判斷）

因此每週周末都會被喚醒，但實際備份每月只發生一次。
"""

import logging
import sys
from pathlib import Path

# 讓腳本可以直接執行（不依賴安裝位置）
ROOT_PATH = Path(__file__).resolve().parent
if str(ROOT_PATH) not in sys.path:
    sys.path.insert(0, str(ROOT_PATH))

from service.backup_service import backup_all_with_monthly_guard

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)


def main() -> int:
    memory_root = ROOT_PATH / "memory"
    backup_root = ROOT_PATH / "backup"
    result = backup_all_with_monthly_guard(memory_root, backup_root)
    if result.get("skipped"):
        print(f"跳過備份：{result['reason']}")
        return 0
    print(f"備份完成：總計 {result['total']} 位使用者，"
          f"成功 {result['success']}，失敗 {result['failed']}")
    return 1 if result["failed"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
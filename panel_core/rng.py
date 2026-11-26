"""決定論隨機源。

修復致命錯誤 1：seed 必須吃「完整文字內容」的雜湊，
絕不可吃 title.length / prices.join("").length 之類的長度值——
長度不變，內容全換，100 人答案就完全不變。
"""

import hashlib
import random

SEPARATOR = "\x1f"


def content_seed(*parts: str) -> int:
    """由完整內容產生決定論 seed。

    同內容 → 同 seed（可重現）；換任何一個字 → seed 全變。
    """
    blob = SEPARATOR.join(p.strip() for p in parts if p is not None)
    digest = hashlib.sha256(blob.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def rng_for(*parts: str) -> random.Random:
    """取得綁定內容的獨立 random 實例。"""
    return random.Random(content_seed(*parts))

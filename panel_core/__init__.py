"""panel_core — 合成面板核心邏輯。

鐵律：本套件不碰網路、不載入模型。LLM 呼叫與 embedding 一律由 adapter 注入 callable。
adapters 不得出現任何計分公式。
"""

from .panel import create, build_prompts, ingest, score  # 不導出 report/compare 函式，避免遮蔽同名子模組

__all__ = ["create", "build_prompts", "ingest", "score"]

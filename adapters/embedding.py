"""Embedding 注入 — 唯一允許載模型的地方。

指定模型：paraphrase-multilingual-MiniLM-L12-v2（腦庫定案）。
bge-m3 2.2GB 在本機 4GB 會 OOM；all-MiniLM-L6-v2 純英文，繁中會塌——都不准用。
Lazy singleton：第一次呼叫才載入。
"""

_model = None

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"


def get_embed_fn():
    """回傳 embed_fn(str) -> list[float]。沒網路/沒模型時拋錯，由呼叫端決定降級。"""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(MODEL_NAME)
    def embed(text: str):
        return _model.encode(text, normalize_embeddings=True).tolist()
    return embed

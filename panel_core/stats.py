"""排名統計。

修復致命錯誤 3：排名只准由 PMF 算出來的 Top2Box 決定。
不准有任何「第一條天生 46% 票」「硬規則跳 B/C」之類的設計。
"""

from .ssr import summarize


def rank(variant_summaries: dict):
    """variant_summaries: {variant_id: summarize()} → 排名列表。

    平手時按 variant_id 字典序，純粹為了輸出穩定，不是偏好。
    """
    ordered = sorted(
        variant_summaries.items(),
        key=lambda kv: (-kv[1]["top2box"], kv[0]),
    )
    return [
        {"rank": i + 1, "variant_id": vid, **s}
        for i, (vid, s) in enumerate(ordered)
    ]


def margin(top, second):
    """第一名與第二名的 Top2Box 差距。給教練的收尾判斷用。"""
    return round(top - second, 4)


def bootstrap_top2box_ci(pmfs, draws: int = 500, seed: int = 7):
    """Top2Box 的自助法區間——讓『差距夠不夠大』有依據，純運算不碰網路。"""
    import random as _r

    if len(pmfs) < 5:
        return None
    rng = _r.Random(seed)
    n = len(pmfs)
    vals = []
    for _ in range(draws):
        sample = [pmfs[rng.randrange(n)] for _ in range(n)]
        m = [sum(p[i] for p in sample) / n for i in range(5)]
        vals.append(m[3] + m[4])
    vals.sort()
    return {"low": round(vals[int(0.025 * draws)], 4),
            "high": round(vals[int(0.975 * draws)], 4)}


def paired_top2box_diff_ci(pmfs_a, pmfs_b, draws: int = 500, seed: int = 7):
    """成對自助法：檢定同一批受訪者對 A 與 B 的 Top2Box 差值是否顯著異於 0。"""
    import random as _r

    n = min(len(pmfs_a), len(pmfs_b))
    if n < 5:
        return None
    diffs = [(pmfs_a[i][3] + pmfs_a[i][4]) - (pmfs_b[i][3] + pmfs_b[i][4]) for i in range(n)]
    rng = _r.Random(seed)
    vals = []
    for _ in range(draws):
        vals.append(sum(diffs[rng.randrange(n)] for _ in range(n)) / n)
    vals.sort()
    low = round(vals[int(0.025 * draws)], 4)
    high = round(vals[int(0.975 * draws)], 4)
    mean_diff = round(sum(diffs) / n, 4)
    return {
        "diff": mean_diff,
        "low": low,
        "high": high,
        "significant": (low > 0) or (high < 0),
    }

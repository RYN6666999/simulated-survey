"""SSR 聚合：PMF 列表 → 分布指標。絕不整數化、絕不硬编码排名。"""

def mean_pmf(pmfs):
    """多個 5 維 PMF 的平均。"""
    n = len(pmfs)
    if n == 0:
        raise ValueError("no pmfs")
    return [sum(p[i] for p in pmfs) / n for i in range(5)]


def top2box(pmf):
    """Top2Box = P(4) + P(5)。健康指標：長期 < 0.5 → 先查錨定句。"""
    return pmf[3] + pmf[4]


def bottom2box(pmf):
    return pmf[0] + pmf[1]


def summarize(pmfs):
    m = mean_pmf(pmfs)
    return {
        "mean_pmf": [round(x, 4) for x in m],
        "top2box": round(top2box(m), 4),
        "bottom2box": round(bottom2box(m), 4),
        "n": len(pmfs),
    }

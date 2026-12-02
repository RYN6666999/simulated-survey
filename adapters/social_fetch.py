"""social_fetch.py — 輕量真實社群留言擷取器（Threads / YouTube）。

鐵律：
1. 本檔只做 IO，零計分公式。
2. 維持正常人類單次瀏覽量（一次 1 篇／1 部影片，預設上限 20–25 則），不做批量掃描。
"""

import json
import re
import shutil
import subprocess
import tempfile
import os


def fetch_threads(url: str, max_items: int = 20) -> list[dict]:
    """用 curl_cffi 模擬瀏覽器 TLS 指紋，抓取單篇公開 Threads 貼文與底下回覆。"""
    from curl_cffi import requests

    norm_url = url.replace("threads.net", "threads.com")
    resp = requests.get(norm_url, impersonate="chrome", timeout=15)
    if resp.status_code != 200:
        raise RuntimeError(f"Threads 請求失敗: HTTP {resp.status_code}")

    scripts = re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', resp.text, re.S)
    items: list[dict] = []
    seen: set = set()

    def walk(obj):
        if len(items) >= max_items:
            return
        if isinstance(obj, dict):
            if "caption" in obj and "user" in obj and isinstance(obj.get("caption"), dict):
                txt = (obj["caption"].get("text") or "").strip()
                user = (obj.get("user") or {}).get("username") or "unknown"
                likes = obj.get("like_count") or 0
                pk = obj.get("pk") or obj.get("id") or txt[:40]
                if txt and pk not in seen:
                    seen.add(pk)
                    items.append({
                        "source": "threads",
                        "author": f"@{user}",
                        "likes": int(likes),
                        "text": txt,
                    })
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    for s in scripts:
        if "caption" in s:
            try:
                walk(json.loads(s))
            except Exception:
                continue

    return items[:max_items]


def fetch_youtube(url: str, max_comments: int = 25) -> list[dict]:
    """用本機 yt-dlp 抓取單部 YouTube 影片底下真實觀眾留言（依讚數排序）。"""
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        raise RuntimeError("找不到 yt-dlp，請先執行: brew install yt-dlp")

    with tempfile.TemporaryDirectory() as tmpdir:
        out_tmpl = os.path.join(tmpdir, "%(id)s")
        cmd = [
            ytdlp,
            "--write-comments",
            "--skip-download",
            "--no-warnings",
            "--extractor-args",
            f"youtube:max_comments={max_comments},all,{max_comments},0",
            "-o",
            out_tmpl,
            url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f"yt-dlp 失敗: {proc.stderr.strip()[:200]}")

        info_files = [f for f in os.listdir(tmpdir) if f.endswith(".info.json")]
        if not info_files:
            return []
        with open(os.path.join(tmpdir, info_files[0]), encoding="utf-8") as f:
            data = json.load(f)

    comments = sorted(data.get("comments", []), key=lambda c: -(c.get("like_count") or 0))
    return [
        {
            "source": "youtube",
            "author": c.get("author") or "unknown",
            "likes": int(c.get("like_count") or 0),
            "text": (c.get("text") or "").strip(),
        }
        for c in comments[:max_comments]
        if (c.get("text") or "").strip()
    ]


def fetch_url(url: str, limit: int = 20) -> list[dict]:
    """依網址自動分派 Threads 或 YouTube 擷取。"""
    low = url.lower()
    if "threads.com" in low or "threads.net" in low:
        return fetch_threads(url, max_items=limit)
    if "youtube.com" in low or "youtu.be" in low:
        return fetch_youtube(url, max_comments=limit)
    raise ValueError("目前僅支援公開的 Threads（threads.com/.net）或 YouTube 網址")

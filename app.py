import requests
import time
import threading
from flask import Flask, jsonify, render_template
from datetime import datetime, timedelta

app = Flask(__name__)

BILIBILI_API = "https://api.bilibili.com/x/web-interface/popular"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Referer": "https://www.bilibili.com/",
}
FETCH_INTERVAL = 300  # 5 minutes
cache = {"data": None, "last_fetch": 0}


def fetch_popular_videos():
    """Fetch popular videos from Bilibili API and enrich with scoring."""
    all_videos = []
    for page in range(1, 4):
        try:
            resp = requests.get(
                BILIBILI_API, params={"ps": 50, "pn": page},
                headers=HEADERS, timeout=10
            )
            data = resp.json()
            if data["code"] != 0:
                continue
            all_videos.extend(data["data"]["list"])
        except Exception:
            continue

    now = datetime.now()
    scored = []
    for v in all_videos:
        if v.get("videos", 0) > 1:  # skip multi-part compilations
            continue
        stat = v.get("stat", {})
        views = stat.get("view", 0)
        danmaku = stat.get("danmaku", 0)
        like = stat.get("like", 0)
        coin = stat.get("coin", 0)
        favorite = stat.get("favorite", 0)
        share = stat.get("share", 0)
        reply = stat.get("reply", 0)

        # Publish time freshness bonus
        pub_ts = v.get("pubdate", 0)
        hours_ago = max((now - datetime.fromtimestamp(pub_ts)).total_seconds() / 3600, 0.1)

        # Composite score: engagement density per hour since publish
        engagement = (views * 1.0 + danmaku * 3.0 + like * 4.0 + coin * 8.0
                      + favorite * 6.0 + share * 6.0 + reply * 2.0)
        score = engagement / (hours_ago ** 0.7)

        scored.append({
            "bvid": v.get("bvid", ""),
            "aid": v.get("aid", 0),
            "title": v.get("title", ""),
            "pic": v.get("pic", ""),
            "owner": v["owner"]["name"] if v.get("owner") else "",
            "owner_face": v["owner"]["face"] if v.get("owner") else "",
            "duration": v.get("duration", ""),
            "pubdate": v.get("pubdate", 0),
            "tname": v.get("tname", ""),
            "desc": (v.get("desc", "") or "")[:80],
            "stat": {
                "view": views,
                "danmaku": danmaku,
                "like": like,
                "coin": coin,
                "favorite": favorite,
                "share": share,
                "reply": reply,
            },
            "score": round(score, 1),
            "hot_minutes": round(hours_ago * 60),
        })

    # Deduplicate & sort
    seen = set()
    unique = []
    for v in sorted(scored, key=lambda x: x["score"], reverse=True):
        if v["bvid"] not in seen:
            seen.add(v["bvid"])
            unique.append(v)

    return unique[:10]


def auto_refresh():
    """Background thread: refresh the cache periodically."""
    while True:
        try:
            cache["data"] = fetch_popular_videos()
            cache["last_fetch"] = time.time()
        except Exception:
            pass
        time.sleep(FETCH_INTERVAL)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/videos")
def get_videos():
    next_refresh = FETCH_INTERVAL - int(time.time() - cache["last_fetch"])
    if next_refresh < 0:
        next_refresh = 0
    return jsonify({
        "videos": cache["data"] or [],
        "next_refresh": next_refresh,
    })


if __name__ == "__main__":
    cache["data"] = fetch_popular_videos()
    cache["last_fetch"] = time.time()
    t = threading.Thread(target=auto_refresh, daemon=True)
    t.start()
    print("Server running at http://127.0.0.1:5000")
    app.run(host="0.0.0.0", port=5000, debug=False)

#!/usr/bin/env python3
"""guoapp 模块自动发现：GitHub 搜索 -> 读 manifest 过滤成人 -> 订阅 JSON。

只生成目录，不安装、不内置成人源。输出 fnStream 通用清单格式：
{name, modules:[{id,name,version,description,repo,adult,manifest}]}

过滤口径（2026-12-22 真实搜索验证）：
- 只保留含 manifest.json 的模块仓（fork/应用仓无 manifest，自动剔除）
- manifest adult=true 直接剔除（野果/笔盒/帝果/黑桃等名字看不出成人，
  只靠关键词会漏，必须读 manifest）
- id/name/description/repo 命中成人关键词表剔除
- index/template/.github 等非模块仓剔除
- 结果为空时报错退出、不覆盖旧 subscription.json（防搜索故障清空订阅）
"""
import json, os, sys, urllib.request, urllib.error

ADULT_WORDS = ["adult", "18+", "nsfw", "porn", "xxx", "missav", "jav", "hentai",
               "成人", "色情", "福利", "夜色", "蜜桃", "麻豆", "天美", "皇冠"]
QUERIES = ["org:guoapp-modules", "topic:guoapp"]
SKIP_REPOS = {"index", "template", ".github"}
TOKEN = ""


def _get_json(url: str):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "guoapp-subscription-discover"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def is_adult(entry: dict) -> bool:
    if entry.get("adult") is True:
        return True
    text = " ".join(str(entry.get(k) or "") for k in
                    ("id", "name", "description", "repo")).lower()
    return any(w in text for w in ADULT_WORDS)


def search_github(query: str) -> list[dict]:
    url = ("https://api.github.com/search/repositories?q="
           + urllib.request.quote(query) + "&per_page=100")
    return _get_json(url).get("items", [])


def fetch_manifest(full: str, branch: str) -> dict | None:
    """读模块仓 manifest.json；不存在/解析失败返回 None（非模块仓）。"""
    url = f"https://raw.githubusercontent.com/{full}/{branch}/manifest.json"
    headers = {"User-Agent": "guoapp-subscription-discover"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError):
        return None


def repo_to_module(repo: dict, manifest: dict) -> dict:
    full = repo.get("full_name") or ""
    branch = repo.get("default_branch") or "main"
    return {"id": str(manifest.get("id") or full.split("/")[-1]),
            "name": str(manifest.get("name") or repo.get("name") or full),
            "version": str(manifest.get("version") or ""),
            "description": str(manifest.get("description")
                               or repo.get("description") or ""),
            "repo": full, "adult": False,
            "manifest": f"https://raw.githubusercontent.com/{full}/{branch}/manifest.json"}


def build_subscription(repos: list[dict], manifest_fn=fetch_manifest) -> dict:
    mods, seen = [], set()
    for repo in repos:
        full = repo.get("full_name") or ""
        name = full.split("/")[-1] if full else ""
        if not full or repo.get("archived") or name in SKIP_REPOS:
            continue
        if name in seen:
            continue
        manifest = manifest_fn(full, repo.get("default_branch") or "main")
        if not isinstance(manifest, dict):
            continue  # 无 manifest：fork/应用仓，非模块
        if manifest.get("adult") is True:
            print(f"skip adult (manifest): {full}")
            continue
        m = repo_to_module(repo, manifest)
        if is_adult(m):
            print(f"skip adult (keyword): {full}")
            continue
        seen.add(name)
        mods.append(m)
    mods.sort(key=lambda m: m["id"])
    return {"name": "guoapp 自动发现（已过滤成人）", "modules": mods}

# ---- 测活：每日对保留条目的 manifest URL 做存活探测 ----
# 口径：HEAD 探测（405/501 回退 GET Range），超时 10s，失败重试一次；
# 当日仍失败 fail_streak+1，连续 DEAD_STREAK 天失败才剔除（防误杀），
# 剔除条目进 subscription.json 顶层 removed（带 streak 持久化，防次日
# 重新发现又复活；探测恢复则自动回到清单）。若 >=80% 条目同时失败
# 判定为网络/上游整体故障，当日不计数、标 unknown。
import concurrent.futures as _cf
import datetime as _dt
import time as _time

PROBE_TIMEOUT = 10
DEAD_STREAK = 3


def probe_url(url: str, timeout: int = PROBE_TIMEOUT) -> dict:
    """探测单个 URL 可达性，返回 {ok, http_status, latency_ms, error}。"""
    if not str(url).startswith(("http://", "https://")):
        return {"ok": False, "http_status": None, "latency_ms": None,
                "error": "bad url"}
    last = None
    for method in ("HEAD", "GET"):
        headers = {"User-Agent": "subscription-health-probe"}
        if method == "GET":
            headers["Range"] = "bytes=0-0"
        req = urllib.request.Request(url, method=method, headers=headers)
        t0 = _time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if method == "GET":
                    r.read(1)
                return {"ok": 200 <= r.status < 400,
                        "http_status": r.status,
                        "latency_ms": int((_time.monotonic() - t0) * 1000),
                        "error": None}
        except urllib.error.HTTPError as e:
            last = {"ok": False, "http_status": e.code,
                    "latency_ms": int((_time.monotonic() - t0) * 1000),
                    "error": f"HTTP {e.code}"}
            if e.code in (405, 501) and method == "HEAD":
                continue  # 不支持 HEAD，回退 GET
            return last
        except Exception as e:  # 超时/DNS/连接重置等
            return {"ok": False, "http_status": None,
                    "latency_ms": int((_time.monotonic() - t0) * 1000),
                    "error": type(e).__name__}
    return last


def _probe_entry(entry: dict, probe_fn) -> dict:
    r = probe_fn(entry.get("manifest") or "")
    if not r["ok"]:
        r = probe_fn(entry.get("manifest") or "")  # 当日重试一次防抖动
    return r


def apply_health(entries: list, old: dict, list_key: str,
                 probe_fn=probe_url, today: str | None = None):
    """给条目加 health 字段，连续失败达阈值的移入 removed。

    返回 (kept, removed)。old 为上一版 subscription.json（读 fail_streak）。
    """
    today = today or _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    old_streak = {}
    for e in (old.get(list_key) or []) + (old.get("removed") or []):
        if isinstance(e, dict) and e.get("id"):
            old_streak[e["id"]] = int((e.get("health") or {})
                                      .get("fail_streak") or 0)
    with _cf.ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda e: _probe_entry(e, probe_fn), entries))
    fails = sum(1 for r in results if not r["ok"])
    outage = len(entries) >= 3 and fails >= 0.8 * len(entries)
    if outage:
        print(f"health: {fails}/{len(entries)} failed, "
              "suspected outage, streak not counted")
    kept, removed = [], []
    for entry, r in zip(entries, results):
        streak = old_streak.get(entry["id"], 0)
        if r["ok"]:
            status, streak = "alive", 0
        elif outage:
            status = "unknown"
        else:
            streak += 1
            status = "dead" if streak >= DEAD_STREAK else "degraded"
        entry["health"] = {"status": status,
                           "http_status": r["http_status"],
                           "latency_ms": r["latency_ms"],
                           "checked_at": today,
                           "fail_streak": streak,
                           "error": r["error"]}
        print(f"health {entry['id']}: {status} "
              f"http={r['http_status']} {r['latency_ms']}ms streak={streak}")
        (removed if status == "dead" else kept).append(entry)
    return kept, removed


def load_old_subscription(path: str = "subscription.json") -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _selftest():
    repos = [
        {"full_name": "guoapp-modules/duanju-one", "name": "duanju-one",
         "description": "短剧", "default_branch": "main"},
        {"full_name": "guoapp-modules/yeguo", "name": "yeguo",
         "description": "", "default_branch": "main"},
        {"full_name": "guoapp-modules/missav", "name": "missav",
         "description": "", "default_branch": "main"},
        {"full_name": "guoapp-modules/index", "name": "index",
         "description": "", "default_branch": "main"},
        {"full_name": "someone/guoapp", "name": "guoapp",
         "description": "fork", "default_branch": "main"},
    ]
    manifests = {
        "guoapp-modules/duanju-one": {"id": "duanju-one", "name": "短剧一",
                                      "adult": False},
        # 名字看不出成人，manifest 标记 adult=true，必须剔除
        "guoapp-modules/yeguo": {"id": "yeguo", "name": "野果", "adult": True},
        "guoapp-modules/missav": {"id": "missav", "name": "MissAV",
                                  "adult": False},
        "someone/guoapp": None,  # fork 无 manifest
    }
    sub = build_subscription(repos, lambda full, br: manifests.get(full))
    assert [m["id"] for m in sub["modules"]] == ["duanju-one"], sub
    assert sub["modules"][0]["name"] == "短剧一"
    assert is_adult({"id": "a", "adult": True})
    # 测活：连续失败达阈值剔除、恢复复活、全网故障不计数
    def _ok(url):
        return {"ok": True, "http_status": 200, "latency_ms": 5,
                 "error": None}
    def _bad(url):
        return {"ok": False, "http_status": 404, "latency_ms": 5,
                 "error": "HTTP 404"}
    e = [{"id": "a", "manifest": "https://x/a"},
         {"id": "b", "manifest": "https://x/b"},
         {"id": "c", "manifest": "https://x/c"},
         {"id": "d", "manifest": "https://x/d"}]
    old = {"modules": [{"id": "a", "health": {"fail_streak": 2}}],
           "removed": [{"id": "b", "health": {"fail_streak": 5}}]}
    kept, removed = apply_health(
        [dict(x) for x in e], old, "modules",
        probe_fn=lambda u: _ok(u) if u.endswith(("/b", "/c", "/d"))
        else _bad(u), today="2026-12-23")
    assert [x["id"] for x in removed] == ["a"], removed  # 2+1 达阈值
    assert kept[0]["health"]["status"] == "alive"  # b 恢复复活 streak 清零
    assert kept[0]["health"]["fail_streak"] == 0
    kept, removed = apply_health([dict(x) for x in e], {}, "modules",
                                 probe_fn=_bad, today="2026-12-23")
    assert not removed and all(
        x["health"]["status"] == "unknown" for x in kept)  # 全挂不误杀
    print("selftest OK", json.dumps(sub, ensure_ascii=False))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
        raise SystemExit
    TOKEN = os.environ.get("GITHUB_TOKEN", "") or (
        sys.argv[1] if len(sys.argv) > 1 else "")
    repos = []
    for q in QUERIES:
        repos += search_github(q)
    sub = build_subscription(repos)
    old = load_old_subscription()
    kept, removed = apply_health(sub["modules"], old, "modules")
    sub["modules"] = kept
    sub["removed"] = removed
    if not sub["modules"]:
        print("ERROR: 0 modules found, keep old subscription.json",
              file=sys.stderr)
        raise SystemExit(1)
    with open("subscription.json", "w", encoding="utf-8") as f:
        f.write(json.dumps(sub, ensure_ascii=False, indent=1) + "\n")
    print(f"modules: {len(sub['modules'])} -> subscription.json")

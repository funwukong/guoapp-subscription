#!/usr/bin/env python3
"""guoapp 模块自动发现原型：GitHub 搜索 -> 成人过滤 -> 订阅 JSON。

只生成目录，不安装、不内置成人源。输出 fnStream 通用清单格式：
{name, modules:[{id,name,version,manifest}]}
"""
import json, re, sys, urllib.request

ADULT_WORDS = ["adult","18+","nsfw","porn","xxx","missav","jav","hentai",
               "成人","黄","色情","福利","夜色","蜜桃","麻豆","天美","皇冠"]
QUERIES = ["org:guoapp-modules", "topic:guoapp", "guoapp in:name"]

def is_adult(entry: dict) -> bool:
    if entry.get("adult") is True:
        return True
    text = " ".join(str(entry.get(k) or "") for k in
                    ("id","name","description","repo")).lower()
    return any(w in text for w in ADULT_WORDS)

def search_github(query: str, token: str = "") -> list[dict]:
    url = ("https://api.github.com/search/repositories?q="
           + urllib.request.quote(query) + "&per_page=100")
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("items", [])

def repo_to_module(repo: dict) -> dict | None:
    full = repo.get("full_name") or ""
    if not full or repo.get("archived"):
        return None
    branch = repo.get("default_branch") or "main"
    return {"id": full.split("/")[-1], "name": repo.get("name") or full,
            "version": "", "description": repo.get("description") or "",
            "repo": full, "adult": False,
            "manifest": f"https://raw.githubusercontent.com/{full}/{branch}/manifest.json"}

def build_subscription(repos: list[dict]) -> dict:
    mods, seen = [], set()
    for repo in repos:
        m = repo_to_module(repo)
        if not m or m["id"] in seen or is_adult(m):
            continue
        seen.add(m["id"]); mods.append(m)
    return {"name": "guoapp 自动发现（已过滤成人）", "modules": mods}

def _selftest():
    repos = [
        {"full_name":"guoapp-modules/duanju-one","name":"duanju-one",
         "description":"短剧","default_branch":"main"},
        {"full_name":"guoapp-modules/missav","name":"missav",
         "description":"","default_branch":"main"},
        {"full_name":"x/adult-video","name":"adult-video",
         "description":"18+","default_branch":"main"},
    ]
    sub = build_subscription(repos)
    assert [m["id"] for m in sub["modules"]] == ["duanju-one"], sub
    assert is_adult({"id":"a","adult":True})
    print("selftest OK", json.dumps(sub, ensure_ascii=False))

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest(); raise SystemExit
    token = sys.argv[1] if len(sys.argv) > 1 else ""
    repos = []
    for q in QUERIES:
        repos += search_github(q, token)
    sub = build_subscription(repos)
    open("subscription.json","w",encoding="utf-8").write(
        json.dumps(sub, ensure_ascii=False, indent=1))
    print(f"modules: {len(sub['modules'])} -> subscription.json")

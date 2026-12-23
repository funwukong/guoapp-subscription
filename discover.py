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
    if not sub["modules"]:
        print("ERROR: 0 modules found, keep old subscription.json",
              file=sys.stderr)
        raise SystemExit(1)
    with open("subscription.json", "w", encoding="utf-8") as f:
        f.write(json.dumps(sub, ensure_ascii=False, indent=1) + "\n")
    print(f"modules: {len(sub['modules'])} -> subscription.json")

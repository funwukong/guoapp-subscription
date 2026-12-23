# guoapp 订阅自动发现（新项目）

## 需求
GitHub 自动搜索 guoapp 模块 → 过滤成人 → 形成订阅 → 导入 fnStream。

## 现状调研
- fnStream 已有 guoapp 订阅安装（proxy/guoapp.py，PRIVATE:IDJ）：订阅只拉目录、勾选安装、24h 更新检测、sha256 校验、zhibo 直播特殊接入。
- 订阅格式两种：① guoapp 索引 {modules:[{id,name,version,repo,tag,path,sha256}]}（默认 zhao-zg/index）；② 通用清单 {name,modules:[{id,name,version,manifest}]}。
- 条目已有 adult 字段，manifest adult 显式标记为准。
- 上游生态：Xanerix/guoapp（Flutter 影视 app，GPL-3.0）、guoapp-modules 组织（index + 各模块仓，含成人模块需过滤）。

## 设计
1. 发现：GitHub Search API（需 token 提额，无 token 60次/h）
   - org:guoapp-modules、topic:guoapp、"guoapp" in:name,description
   - 仓库含 manifest.json+main.js 才算模块仓
2. 过滤成人（三层）：
   - manifest/index adult=true 直接剔除
   - id/name/description/repo 命中成人关键词表剔除
   - 未知标记默认保留但标「未审查」，管理台勾选时提示
3. 生成订阅：输出 fnStream 格式②通用清单 JSON（modules[].manifest 指向 raw manifest.json），托管为本地文件/自有仓库，fnStream 订阅 URL 指向它。
4. 调度：手动按钮 + 每日定时（复用 guoapp 24h 更新检测节奏）；结果 diff 报告新增/下架。
5. 安全：只生成目录不自动安装（沿用现有勾选安装+权限确认）；sha256 有则保留校验。

## 原型
discover.py：搜索→读 manifest 过滤成人→生成 subscription.json。离线自测含成人过滤用例（`python3 discover.py --selftest`）。

## 每日自动更新
GitHub Actions `.github/workflows/daily.yml` 每日 03:17 UTC（北京时间 11:17）自动运行 discover.py，有变化时提交 subscription.json；也可在 Actions 页手动触发（workflow_dispatch）。搜索结果为空时脚本报错退出，不覆盖旧清单。

订阅 URL：https://raw.githubusercontent.com/funwukong/guoapp-subscription/main/subscription.json

## 测活
每日 discover.py 对每个保留条目的 manifest URL 做存活探测（HEAD，405/501 回退 GET Range，超时 10s，失败重试一次，8 并发），结果写条目 `health` 字段：`status`（alive/degraded/dead/unknown）、`http_status`、`latency_ms`、`checked_at`、`fail_streak`、`error`。连续 3 天失败才剔除（防误杀），剔除条目进顶层 `removed`（带 fail_streak 持久化，防次日重新发现复活；探测恢复自动回到清单）。单日 >=80% 条目同时失败判定网络/上游整体故障，当日不计数标 `unknown`。

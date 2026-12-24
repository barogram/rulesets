# rulefiles

个人维护的代理静态资源仓库：Surge 与 Mihomo 的规则集、模块、覆写、脚本与图标。

Mihomo 规则集由 GitHub Action 每天自动合并多个上游项目并去重，
再叠加本地补充规则生成；Surge 规则集手动维护，提交后由 SublinkPro 自动校验发布。

## 目录结构

```
.
├── surge/
│   ├── rules/        # Surge 规则集（.list，手动维护）
│   ├── modules/      # Surge 模块
│   ├── scripts/      # Surge 脚本
│   └── templates/    # Surge 配置模板
├── mihomo/
│   ├── rules/        # Mihomo 规则集（classical .list，自动生成 + 手动）
│   ├── rules-extra/  # 本地补充规则（上游没有的域名/IP，合并时保留）
│   ├── overrides/    # Mihomo 覆写
│   └── templates/    # Mihomo 配置模板
├── icons/
│   ├── flags/        # 地区图标
│   └── groups/       # 策略组图标
├── scripts/
│   ├── upstream.yaml       # 上游合并配置（每个规则集的上游地址与模式）
│   └── merge_upstream.py   # 合并脚本（拉取、解析、去重、生成）
└── .github/workflows/
    └── update-rulesets.yml # 每日自动更新（北京时间 05:20）
```

## Mihomo 规则集

`mihomo/rules/` 下每个 `.list` 是一份 classical 格式规则集
（每行一条 `DOMAIN` / `DOMAIN-SUFFIX` / `IP-CIDR` 等规则，不带目标策略组），
供 Mihomo / FlClash 以 rule-provider 方式引用：

```yaml
rule-providers:
  openai_list:
    type: http
    behavior: classical
    format: text
    url: https://raw.githubusercontent.com/barogram/rulesets/main/mihomo/rules/openai.list
    interval: 86400
    path: ./ruleset/openai_list.list
    proxy: 日常代理
rules:
  - RULE-SET,openai_list,OpenAI
```

当前主要由 SublinkPro 的 `Bevelic-Clash-AI` 模板引用全部 17 份规则集。
规则的**引用顺序在模板里决定**（Mihomo 首条命中），本仓库只负责规则内容本身。

### 规则集一览

自动合并（`mode: merge`，每天跟随上游更新）：

| 文件 | 目标策略组 | 上游来源 |
|---|---|---|
| `openai.list` | OpenAI | MetaCubeX geosite `openai`、blackmatrix7 OpenAI |
| `claude.list` | Claude | MetaCubeX geosite `anthropic`、blackmatrix7 Claude、kenzok8 Claude |
| `gemini.list` | Gemini | MetaCubeX geosite `google-gemini`、blackmatrix7 Gemini |
| `muse.list` | Muse | kenzok8 Muse、MetaCubeX `category-ai-!cn` 的 Meta 子集 |
| `ai_assistant.list` | 智能助理 | kenzok8 AI（其他 AI 服务） |
| `cloudflare.list` | Cloudflare | MetaCubeX geosite `cloudflare`、blackmatrix7 Cloudflare |
| `dev_tools.list` | 开发工具 | MetaCubeX geosite `github`/`docker`、blackmatrix7 GitHub |
| `games.list` | 游戏平台 | MetaCubeX geosite `steam`、blackmatrix7 Steam |
| `crypto.list` | 交易所-自动 | MetaCubeX geosite `binance`、blackmatrix7 Binance |

手动维护（`mode: manual`，个人偏好或私有性质，无合适上游，脚本不碰）：

| 文件 | 目标策略组 | 内容 |
|---|---|---|
| `direct.list` | DIRECT | 个人域名、国内游戏 CDN 等直连 |
| `daily.list` | 日常代理 | 日常代理补充 |
| `us_priority.list` | 美国优先 | Google 例外域名、美国生活类、PayPal 等 |
| `reject.list` | REJECT | QUIC 拒绝（强制 TCP）等 |
| `finance_us.list` | 美区金融-自动 | 美区银行/支付/券商 |
| `finance_hk.list` | 香港节点 | 港区银行/券商 |
| `jp_extra.list` | 自建-日本 | 日本站与 Reddit |
| `sg_extra.list` | 自建-新加坡 | 新加坡出口金融 |

上游选型原则：积极维护、未归档、格式稳定。MetaCubeX/meta-rules-dat 每日更新，
是 geosite 数据的事实标准；blackmatrix7/ios_rule_script 按服务分类细致；
kenzok8/ruleset 对 AI 服务（尤其 Muse、Claude 第三方依赖）覆盖独到。
每个规则集用 2~3 个上游交叉合并，单一上游停更不会断供。

### 自动合并机制

- **调度**：GitHub Action 每天北京时间 **05:20**（UTC 21:20）执行，
  避开白天使用高峰；也可在 Actions 页面手动触发。
- **流程**：`scripts/merge_upstream.py` 读取 `scripts/upstream.yaml`，
  拉取每个上游 → 解析（geosite / classical 两种格式）→ 排除宽泛共享域名 →
  与 `mihomo/rules-extra/<name>.list` 的本地补充合并 → 去重（含后缀包含去重）→
  排序后生成 `mihomo/rules/<name>.list`。内容无变化时不提交。
- **安全护栏**：
  - 任一上游拉取失败，该规则集保留旧文件，不生成残缺版本；
  - 规则数异常波动（低于旧版 50% 或暴涨）时保留旧文件并在日志报错；
  - `DOMAIN-KEYWORD` 等宽匹配规则一律丢弃；
  - 全局排除宽泛共享后缀（`auth0.com`、`stripe.com`、`sentry.io`、
    `intercom.io`、`datadoghq.com`、`google.com`、`microsoft.com` 等），
    防止把其他应用的流量误拽进 AI 组；精确子域名可放进 extras 保留，
    如 `anthropic.auth0.com`、`o1158394.ingest.us.sentry.io`。
- **本地补充**：上游没有但实际存在的域名/IP 写进
  `mihomo/rules-extra/<name>.list`（classical 格式，一行一条），
  每次合并都会保留。不要直接编辑自动生成的 `mihomo/rules/*.list`，
  下次合并会被覆盖。

### 新增一个规则集

1. 在 `scripts/upstream.yaml` 的 `rulesets` 下加一条：
   `output`（生成路径）、`target`（目标策略组，仅作注释）、
   `mode: merge`、`sources`（2~3 个上游，填 `name` / `url` / `format`，
   可选 `include_suffixes` 只取子集、`exclude` 额外排除）。
2. 自己补充的规则放进 `mihomo/rules-extra/<name>.list`（没有可不建）。
3. 本地跑 `python3 scripts/merge_upstream.py --only <name>` 验证生成结果，
   提交推送后即融入每日自动更新；模板侧加一条 rule-provider 引用即可上线。

上游地址变化时只改 `upstream.yaml` 里对应 `url`，不用动脚本。

### 本地运行

```bash
pip install pyyaml
python3 scripts/merge_upstream.py --dry-run   # 只看变化不写文件
python3 scripts/merge_upstream.py             # 实际生成
python3 scripts/merge_upstream.py --only claude gemini
```

## Surge 规则集

`surge/rules/` 下是 Surge 用的规则集，手动维护：
`ai_assistant`、`ai_us`、`crypto_extra`、`dev_tools`、`direct`、
`finance_hk`、`finance_sg`、`finance_us`、`jp_extra`、`us_lifestyle`。

其中 `direct.list` 是 Bevelic Surge 的额外直连域名源：每行一个域名，
`host.example.com` 只匹配这一台主机，`.example.com` 匹配根域及全部子域。
提交到 `main` 后，SublinkPro 会自动校验并发布；
Surge 在下次刷新远程规则时使用新版。

## 注意事项

- 本仓库公开，**不要添加凭据、订阅链接或仅限内网使用的私有主机名/IP**。
  私有规则（回家路由、个人服务器 IP 等）只放在模板内联，不进仓库。
- 自动生成文件头部会注明上游来源与规则数，排查问题先看文件头和 Action 日志。
- 规则内容变化会在 24 小时内随客户端 rule-provider 刷新生效（`interval: 86400`）。

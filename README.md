# rulesets

个人维护的代理静态资源仓库：Surge 与 Mihomo 的规则集、模块、覆写、脚本与图标。

Mihomo 规则集由 GitHub Action 每天自动合并多个上游项目并去重，
再叠加本地补充规则生成；Surge 规则集手动维护，提交后由 SublinkPro 自动校验发布。

[按 Wi-Fi 直连或暂停 Surge](surge/modules/README.md) · 可选模块，网络名称在客户端填写。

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
│   ├── bundles/      # 按出口合并的可选规则集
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
  openai:
    type: http
    behavior: classical
    format: text
    url: https://raw.githubusercontent.com/barogram/rulesets/main/mihomo/rules/openai.list
    interval: 86400
    path: ./ruleset/openai.list
    proxy: 日常代理
rules:
  - RULE-SET,openai,OpenAI
```

Mihomo 调试订阅使用全部 21 份规则集。provider 名和文件主名一致，例如
`openai` 对应 `openai.list`。引用时同步更新 `RULE-SET`、DNS 的 `rule-set:`
和缓存路径。

Mihomo 按首条命中处理，客户端应让 DNS 和流量遵循同一优先级。

- Google 会话、Gemini、网盘和 YouTube 先于 Google 通用规则。后者先于
  `us_priority`，让 Play、Voice 和 Google 开发服务跟随谷歌服务。
- `gemini_session` 包含共享登录、存储和区域接口。启用它会影响同一域名下的非 AI 请求。
  [Google Cloud 网络说明](https://docs.cloud.google.com/docs/security/compliance/deploy-antigravity-us-public-sector)
  列出了 Antigravity 更新端点。
- `dev_tools` 先于 `shared_cdn` 和 `ai_assistant`，保证 Docker 镜像和模型下载走开发工具。
  共享托管域名先于 `cloudflare`。npm 和 Copilot 先于 GitHub，分别归开发工具和智能助理。
- `github` 包含 GHCR、用户内容和四个历史下载域名，可替代原有 GitHub MRS。
  使用 GitHub MRS 的旧客户端若需要这些历史域名，应改用此表。
- 交易所专属主机先于 GitHub Pages 和 Cloudflare。中国区 Steam 下载直连例外先于游戏规则。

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
| `github.list` | GitHub | MetaCubeX geosite `github` 和历史下载地址，剔除 npm、Copilot 专属条目 |
| `dev_tools.list` | 开发工具 | MetaCubeX geosite `docker`，叠加包管理、IDE 等本地补充 |
| `games.list` | 游戏平台 | MetaCubeX geosite `steam`、blackmatrix7 Steam |
| `crypto.list` | 交易所 | MetaCubeX geosite `binance`、blackmatrix7 Binance |

手动维护（`mode: manual`，个人偏好或私有性质，无合适上游，脚本不碰）：

| 文件 | 目标策略组 | 内容 |
|---|---|---|
| `direct.list` | DIRECT | 个人域名、国内游戏 CDN 等直连 |
| `gemini_session.list` | Gemini | 共享身份、资源和各区域 Vertex AI 接口 |
| `google_drive.list` | 谷歌网盘 | Drive、Docs、Sheets 和 Slides |
| `shared_cdn.list` | 日常代理 | R2、Pages、Workers 和 Stream 等共享域名 |
| `apple-direct.list` | DIRECT | Apple 账户、设备激活与证书验证 |
| `apple-push-ip.list` | Apple APNs | [Apple 公布的网段](https://support.apple.com/en-us/102266)，仅 TCP 5223、443、2197。Surge 引用 surge/bundles 同名文件，放在账户直连和推送域名之后 |
| `apple-push.list` | Apple APNs | Apple 推送 APNs |
| `apple-intelligence.list` | Apple 智能 | Apple 智能与私有云计算中继 |
| `proxy-services.list` | 日常代理 | 代理服务与站点例外 |
| `daily.list` | 旧版兼容 | 自动生成，新配置请分开引用以上列表 |
| `us_priority.list` | 美国优先 | Google 例外域名、美国生活类、PayPal 等 |
| `reject.list` | REJECT | QUIC 拒绝（强制 TCP）等 |
| `finance_us.list` | 美国优先 | 美区银行/支付/券商 |
| `finance_hk.list` | 机场-香港优选 | 港区银行/券商 |
| `jp_extra.list` | 自建-日本专线 | 日本站与 Reddit |
| `sg_extra.list` | 自建新加坡 | 新加坡出口金融 |

上游选型原则：积极维护、未归档、格式稳定。MetaCubeX/meta-rules-dat 每日更新，
是 geosite 数据的事实标准；blackmatrix7/ios_rule_script 按服务分类细致；
kenzok8/ruleset 对 AI 服务（尤其 Muse、Claude 第三方依赖）覆盖独到。
开发工具只采集 Docker 上游和本地补充。GitHub 单独采集一次。

### 自动合并机制

- **调度**：GitHub Action 每天北京时间 **05:20**（UTC 21:20）执行，
  避开白天使用高峰；也可在 Actions 页面手动触发。
- **流程**：`scripts/merge_upstream.py` 读取 `scripts/upstream.yaml`，
  拉取每个上游 → 解析（geosite / classical 两种格式）→ 排除宽泛共享域名 →
  与 `mihomo/rules-extra/<name>.list` 的本地补充合并 → 去重（含后缀包含去重）→
  排序后原子替换 `mihomo/rules/<name>.list`。生成内容无变化时不写入。
- **安全护栏**：
  - 任一上游拉取失败、返回错误页面、包含非法域名/IP、为空，或指定子集为空，该规则集保留旧文件，任务返回失败，不提交本轮产物；
  - 规则数异常波动（低于旧版 50% 或暴涨）时保留旧文件并在日志报错；
  - `DOMAIN-KEYWORD`、`DOMAIN-REGEX` 和复合规则不从上游引入；手动维护的本地列表不受影响；
  - 全局排除宽泛共享后缀（`auth0.com`、`stripe.com`、`sentry.io`、
    `intercom.io`、`datadoghq.com`、`google.com`、`microsoft.com` 等），
    防止把其他应用的流量误拽进 AI 组；精确子域名可放进 extras 保留，
    如 `anthropic.auth0.com`、`o1158394.ingest.us.sentry.io`。
  - `allow_suffixes` 只放行逐项核准的子域后缀，禁止放行共享根域，仍受本表排除项约束。
  - 本地补充也经过排除过滤。`exclude_rules` 排除明确共享的精确主机，
    `exclude_types` 排除不适合该服务的地址类规则。Cloudflare 不收整个 CDN 网段，
    OpenAI 不收整个云商 ASN；保留独立 TURN IPv4 和专属 `chatgpt.livekit.cloud`。
  - AI 通用列表排除已有厂商专项覆盖的 Anthropic CDN 和 Sora，保留 Copilot 专项。
  - PR 与 main 推送仅运行只读回归测试。定时和手动构建先通过相同测试，
    只有生成任务拥有仓库写权限。生成任务串行，推送并发冲突会失败，不强制覆盖。
- **本地补充**：上游没有但实际存在的域名/IP 写进
  `mihomo/rules-extra/<name>.list`（classical 格式，一行一条），
  每次合并会保留符合排除规则的补充。不要直接编辑自动生成的 `mihomo/rules/*.list`，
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
python3 -m pip install -r scripts/requirements.txt
python3 scripts/merge_upstream.py --dry-run   # 只看变化不写文件
python3 scripts/merge_upstream.py             # 实际生成
python3 scripts/merge_upstream.py --only claude gemini
python3 -B -m unittest discover -s scripts -p 'test_*.py' -v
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


## Mihomo 聚合规则

`mihomo/bundles/` 是可选的 classical 文本规则。每份只引用一次，避免同时加载对应单表。原有 `mihomo/rules/` 的名称和地址继续可用。

| 文件 | 内容 |
| --- | --- |
| gemini.list | Gemini 服务、共享登录和区域 Vertex AI，放在 Google 前 |
| daily.list | 旧版兼容。新配置将账户直连、推送和 Apple 智能放在通用 Apple 和 Cloudflare 之前，proxy-services 和 shared_cdn 沿用原顺序 |
| japan.list | 日本站和 Reddit |
| us_priority.list | 美国服务、金融、PayPal、LinkedIn、TikTok。Google 域名由 Google 表接管 |
| crypto.list | 交易所、Bybit 和 OKX，放在 GitHub 和 Cloudflare 前 |
| social.list | Telegram、X、Discord，放在 AI 服务后、Google 前。Telegram IP 另行引用 |
| [forums.list](mihomo/rules/forums.list) | 技术论坛及海外社区，接在社交规则之后，使用社交网络。按 [MetaCubeX gfw](https://github.com/MetaCubeX/meta-rules-dat/blob/meta/geo/geosite/gfw.list) 逐站筛选，不整表导入 |
| surge/bundles/{nodeseek,linuxdo,v2ex,geolocation-not-cn}.list | 从 MetaCubeX 同名 geosite 文本生成 Surge DOMAIN-SET，末项对应 `geolocation-!cn`。前三项使用社交网络，末项放在国内域名后、国内 IP 前，使用日常代理 |
| media.list | Netflix 和 Prime Video。Netflix IP 另行引用 |

[聚合脚本](scripts/build_bundles.py)复用仓库现有表和 MetaCubeX geosite 文本源。按域名边界去重，保留精确匹配、正则与 no-resolve。更新任务在上游合并后生成，空数据、格式错误或数量异常会阻止发布。手动调整源表后运行 `python3 -B scripts/build_bundles.py`，再运行 `python3 -B -m unittest discover -s scripts`。

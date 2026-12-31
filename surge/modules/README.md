# 按 Wi-Fi 切换

按需选择一个模块。复制下表的下载地址，在 Surge 模块页面安装并编辑参数。将 `wifi1`、`wifi2` 改成可信网络的名称，只用一个时保留另一项的占位符。名称区分大小写，避免使用含通配符、逗号或空白的名称。SSID 可能重名，请勿用于公共热点。

| 下载 | 连上匹配的 Wi-Fi 后 |
|---|---|
| [指定 Wi-Fi 直连](https://raw.githubusercontent.com/barogram/rulesets/main/surge/modules/wifi-direct.sgmodule) | 在规则模式下优先使用 DIRECT，覆盖主配置中的代理、拦截、回家及推送分流。Surge 和 DNS 功能仍运行。 |
| [指定 Wi-Fi 暂停 Surge](https://raw.githubusercontent.com/barogram/rulesets/main/surge/modules/wifi-suspend.sgmodule) | 暂停 Surge 处理流量。**启用前先关闭包含所有网络和包含 APNs**，否则 iOS 可能断网。 |

离开匹配网络后，新连接恢复主配置。验证时分别在目标 Wi-Fi 和蜂窝网络建立新连接。若没有命中，请核对系统读取 Wi-Fi 名称的权限。禁用模块即可撤销。

Stash 可在「按需连接」中设置「排除的 SSID」，操作前关闭「保持运行」。这是设备设置，无法用策略组的 ssid-policy 等价替代。Clash、Mihomo 和 OpenClash 的设备级网络切换由具体客户端或路由器处理。

参考 [Surge 子网设置](https://manual.nssurge.com/features/subnet-settings.html)、[模块参数](https://manual.nssurge.com/profile/module.html)、[Stash 按需连接](https://stash.wiki/features/on-demand)。

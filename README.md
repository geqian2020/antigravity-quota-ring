# AGY 额度圆环

给 Windows 上的 Google Antigravity 加一枚跟着窗口走的额度圆环。它贴在窗口右上角、和原有的工具栏按钮并排，点一下就能看到各模型组的 **每周** 与 **5 小时** 剩余额度，以及 **还有多久重置**。

> **English summary.** A floating quota ring for Google Antigravity on Windows. The ring always shows the tightest remaining limit; click it and a panel opens with each model group's weekly and 5-hour percentages plus the official reset countdown. Numbers come from the CLI's read-only `agy --print "/usage" --output-format json` call. If you have used *ccusage* for Claude Code, this is the same idea, live in the corner of the window.

<p align="center">
  <img src="docs/overlay.png" width="780" alt="额度圆环出现在 Antigravity 窗口右上角">
</p>

圆环本身就是读数：它显示当前所有额度档里**剩余最少**的那一档，灰色越多，离上限越近。这样不用点开任何面板，扫一眼就知道该不该省着用。

<p align="center">
  <img src="docs/panel.png" width="460" alt="点击圆环后展开的额度面板">
</p>

上图这一次查询里，Gemini 的每周额度只剩 21.2%，2 天 22 小时后重置；5 小时额度还有 81.1%，2 小时 15 分后重置。Claude / GPT 两组都是 100%，Google 没有下发重置时刻，于是显示「暂无重置时间」。**当前套餐上不存在的额度档不会凭空多出一行**，看到几行就说明账号真有这几个额度。

## 安装

需要 Windows 10 或 11、带 Tk 的 Python 3.10+，以及能正常登录的官方 Antigravity CLI **1.1.11+**。窗口识别按官方桌面版默认的每用户安装路径，装在自定义位置的话读不到。

1. 下载并解压本仓库，或克隆到本地。
2. 在源码目录打开 PowerShell，运行：

   ```powershell
   .\install.ps1
   ```

3. 打开 Antigravity 并切到前台，圆环就会出现在右上角。

安装脚本做两件事：把三份 Python 源文件复制到 `%LOCALAPPDATA%\AGYQuotaIndicator\app`，再建一个当前用户的登录启动快捷方式。只想试一次、不想要开机自启，加 `-NoStartup`：

```powershell
.\install.ps1 -NoStartup
```

更新时不用卸载，在新版源码目录里重新跑一遍安装脚本即可覆盖。

如果 Antigravity 靠本地代理连 Google，需要把端口告诉本工具。这个代理只交给本工具调用的官方 CLI 使用，不改系统代理：

```powershell
.\install.ps1 -Proxy 'socks5://127.0.0.1:10808'
```

端口换成你本机实际在用的。省略该参数时，官方 CLI 继承环境里已有的代理变量。参数只接受 `localhost` / `127.0.0.1` 这类回环地址，且必须带端口、不能带账号密码。

## 使用

- **点击圆环** 刷新一次。查询期间保留上一次的读数，右上角显示「更新中」，拿到结果后再更新百分比和倒计时，不会先清空成 0。
- **自动刷新**：Antigravity 在前台时每 5 分钟查一次；如果已知重置时刻快到了，会提前插一次查询。
- **切走即隐身**：Antigravity 切到后台或最小化后，圆环和面板一起隐藏，不挡别的窗口。
- **收起面板**：点面板和圆环之外的任何地方，或按 `Esc`。右击圆环是退出。
- 主题跟随系统深浅色设置，不用手动配。同一时间只跑一个实例。

## 和同类工具的区别

Antigravity 的额度监控已经有不少项目，形态各不相同，按自己的习惯挑一个就行：

| 形态 | 典型做法 | 什么时候更合适 |
| --- | --- | --- |
| VS Code 扩展 | 侧边栏或 Webview 面板 | 大部分时间待在编辑器里 |
| 独立桌面 App | 多账号管理、本地 API 网关 | 要在多个账号之间切换 |
| CLI 工具 | 在终端敲命令查询 | 喜欢脚本化、接进自己的流程 |

本工具走的是另一条路：**不做面板、不做扩展、不改动 App**，只在 Antigravity 窗口右上角贴一枚浮层。理由是查额度只需要一秒，不该为这一秒切窗口、开侧栏或者离开编辑器。它按窗口矩形跟随，App 一切走就自己隐藏，所以它不是「又一个要常驻的窗口」。

如果你要趋势图、context window 分析、TPS 统计或者多账号切换，上面那些会更合适；如果你只想要「抬头看一眼就知道还剩多少」，这个就够了。

## 它是怎么做到的

整个工具就三个文件，没有后台服务也没有框架：

| 文件 | 职责 |
| --- | --- |
| `windows.py` | 找到 Antigravity 主窗口，持续读它的窗口矩形 |
| `quota.py` | 调用官方 CLI 查额度，把返回的 JSON 解析成「每周 / 5 小时」两组 |
| `indicator.pyw` | 一个无边框、透明背景的置顶浮层，按窗口位置把自己贴到右上角 |

额度来源是已登录的官方 CLI，一条只读命令：

```powershell
agy --print "/usage" --output-format json
```

官方把 `/usage` 定义为只读查询，不执行模型推理。解析时还会核对返回里的 `num_turns` 必须为 0 —— 也就是这次调用确实没跑一轮推理，拿到的只是额度读数。查询超时 10 秒，超时就保留旧数据等你再点一次。

额度由 Google 按当前账号回传，和桌面 App 界面里显示的可能因为刷新时机不同差一点，属于正常现象。 [Google CLI 额度说明](https://antigravity.google/docs/cli/commands/usage/) · [支持 JSON 输出的版本记录](https://antigravity.google/docs/changelog/#v1111)

## 数据来源与权限

圆环是一个独立浮层，靠窗口位置跟随 Antigravity，对 App 本身零侵入：

- 不注入进程，不开调试端口，不安装 MCP
- 不读取 OAuth 凭证、聊天日志或 Token 账本
- 额度结果只存在进程内存里，退出即消失
- 没有服务端，没有遥测

遇到登录提示时，用官方 `agy` 完成登录，再点圆环。可以先在 PowerShell 里跑上面那条命令，确认当前账号能返回 JSON。

## 常见问题

**圆环没出现？** 确认 Antigravity 在前台、CLI 版本 ≥ 1.1.11，并且先手动跑一次 `agy --print "/usage" --output-format json` 能出结果。装在非默认路径的 Antigravity 认不出来。

**一直显示「更新中」？** 是 CLI 调用超时了，点一下圆环重试；反复超时的话先用命令行确认 `agy` 本身能不能连通。

**某个模型组不显示？** 套餐里没有这一档，或者 Google 没返回有效的剩余比例（`disabled` 的档会被跳过）。

**百分比和 App 里看到的不一样？** 两次读数的时间点不同，以 CLI 返回的为准。

## 卸载

右击圆环选「退出额度图标」，然后删掉 Windows 启动文件夹里的 `AGY Quota Indicator.lnk`，再删除 `%LOCALAPPDATA%\AGYQuotaIndicator`。三步之后系统里不留东西。

## 许可

[MIT](LICENSE)。独立开源项目，与 Google 无隶属关系。

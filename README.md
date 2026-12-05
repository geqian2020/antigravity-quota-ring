# AGY 额度圆环

给 Windows 上的 Google Antigravity 桌面版加一个跟随窗口的灰色额度圆环。点右上角的圆环会打开或刷新小弹窗，显示各模型组的 **每周和 5 小时剩余百分比**，以及**距离重置的时间**。

## 安装

需要 Windows 10 或 11、带 Tk 的 Python 3.10+，以及能正常登录的官方 Antigravity CLI **1.1.11+**。本工具按官方桌面版默认的每用户安装路径识别 AGY 窗口。

1. 下载并解压本仓库，或用 Git 克隆。
2. 在源码目录打开 PowerShell，运行 `.\install.ps1`。
3. 打开 AGY 并切到前台。圆环会出现在右上角，靠近原有的更多操作按钮。

安装脚本将三份 Python 源文件复制到 `%LOCALAPPDATA%\AGYQuotaIndicator\app`，并建立当前用户的登录启动快捷方式。只想运行一次，可用 `.\install.ps1 -NoStartup`。更新时在新版源码目录重新运行安装脚本即可。

如果 AGY 靠本地代理连接 Google，可以显式指定代理端口。只给本工具调用的官方 CLI 使用，不改系统代理。

```powershell
.\install.ps1 -Proxy 'socks5://127.0.0.1:10808'
```

示例中的端口需要换成你本机实际使用的端口。省略该参数时，官方 CLI 继承已有的代理环境变量。

## 如何看额度

- 圆环表示当前返回的所有 5 小时和每周配额中，剩余比例最低的一档。
- 点击圆环会刷新。查询时保留上次读数并显示「更新中」，成功后更新百分比和倒计时。
- AGY 在前台时会定期查询，默认间隔 5 分钟。接近已知的重置时间会提前安排一次查询。切走或最小化 AGY 后，圆环和弹窗会隐藏。
- 点弹窗与圆环之外，或按 `Esc`，可以收起弹窗。右击圆环可以退出助手。
- 免费或其他套餐上缺少的额度档不会凭空显示。Google 未返回有效重置时刻时，显示「暂无重置时间」。

## 数据来源与权限

额度来自已登录的官方 CLI，命令是 `agy --print "/usage" --output-format json`。官方把它定义为只读查询，该命令不执行模型推理。额度由 Google 按当前账号回传，可能与桌面 App 界面因刷新时机不同而略有时间差。 [Google CLI 额度说明](https://antigravity.google/docs/cli/commands/usage/) · [支持 JSON 输出的版本记录](https://antigravity.google/docs/changelog/#v1111)

圆环是独立的 Windows 浮层，通过窗口位置跟随 AGY。它不注入 AGY，不开启调试端口，不安装 MCP，不读取 OAuth 凭证、聊天日志或 Token 账本。额度结果仅保存在进程内存；本工具本身没有服务端或遥测。

如果出现登录提示，请用官方 `agy` 完成登录，再点击圆环。可以先在 PowerShell 中运行下面的命令确认当前账号能查到额度。

```powershell
agy --print "/usage" --output-format json
```

## 卸载

右击圆环选择「退出额度图标」，然后在 Windows Startup 文件夹移除 `AGY Quota Indicator.lnk`。需要清理程序文件时，删除 `%LOCALAPPDATA%\AGYQuotaIndicator` 即可。

## 许可

[MIT](LICENSE)。独立开源项目，与 Google 无隶属关系。

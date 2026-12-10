# AGENTS.md — Kiln

你（AI 助手）可以用 **kiln** 把当前项目打成可分发的安装包。不用读源码，照下面的命令做。

## 用户没装 Python 怎么办

Windows 用户可以直接拿 `bootstrap/kiln.exe` 或 `bootstrap/kiln.bat`（release 里也有）：双击会自己下嵌入版 Python、解开内嵌的 Kiln、弹出菜单。命令行用法不变，`kiln.exe build -t apk` 一个意思。别让用户自己装 Python 再配 PATH，那是把人劝退的第一步。

## 一次性检查

```bash
kiln doctor --json   # 看本机支持哪些目标
kiln targets         # deb / portable / single / win / apk
```

## 三步流程

1. 没有项目就建一个：`kiln new my-app -t html`（或 `python`）
2. 改 `kiln.toml`（字段见 `kiln agents` 生成的 `kiln.schema.json`）
3. `kiln build --json -t deb,portable`

## 关键约定

- `kiln --json` 时 **stdout 只有一份 JSON**，日志全在 stderr。解析 stdout 即可，别去 grep 人类输出。
- 构建结果结构：`{"artifacts": [{"target", "path", "size", "sha256"}]}`，`path` 是绝对路径。
- 失败会以非 0 退出码 + `{"error": "..."}` 返回。
- 目标可用性：`deb`/`single` 需要 Linux，`win` 需要 Windows，`apk` 的 `native` 引擎需要 Android SDK（auto 没 SDK 时退回 kivy 工程）。
- 用户在国内做 APK，提醒他先开魔法再下 SDK，不然会干等半小时然后以为工具坏了。

## 支持的输入

| kind | 入口字段 | 说明 |
|---|---|---|
| `html` | `entry` | 单页/多页静态站 |
| `web` | `source` + `entry` | 前端压缩包（.zip/.7z）或目录，自动解压压平 |
| `php` | `main` | PHP 站，运行时用 `php -S` 起服务 |
| `python` | `main` | 桌面脚本（tkinter 等） |
| `c` / `cpp` | `main` | 直接编译成二进制，源码不进包 |
| `go` | `main` | 交叉编译，直接出 Windows exe |
| `java` | `main` | 打成 jar + 启动脚本 |
| `node` | `main` | 依赖 nodejs（deb 里会自动写上） |

## 什么时候用哪个目标

| 用户想要 | 用 |
|---|---|
| Ubuntu/Debian 上 `.deb` 安装 | `-t deb` |
| 拷给别人解压就能用 | `-t portable` |
| 一个文件双击运行（Linux） | `-t single` |
| Windows `.exe` | `-t win`（仅 Windows） |
| 安卓 APK | `-t apk`，`--apk-engine native` 走官方 aapt2 流水线 |

## 权限要克制

APK 默认只给 INTERNET。多一项权限就多一份被系统和用户怀疑的理由。

```bash
kiln perms                      # 看现在开了哪些
kiln perms --add camera --add nfc
kiln perms --rm camera
kiln perms --only INTERNET,NFC  # 重置成这几项
kiln perms -i                   # 一个个问你要不要
```

## 缺工具链时

```bash
kiln toolchain doctor                 # 看缺什么
kiln toolchain install android-sdk    # 下 Google 官方 cmdline-tools
kiln toolchain install jdk17          # 下 Temurin JDK 17
kiln toolchain install buildozer      # pip 装 buildozer
kiln toolchain env                    # 打印 export 语句
```

下不动基本就是没开魔法。让终端也走魔法再试：`export https_proxy=http://127.0.0.1:7890`。
还不行就 `--url` 换镜像，或者浏览器手动下完用 `--url file:///绝对路径` 装。
别连着重试十次，先检查魔法是不是只代理了浏览器。

MCP 客户端可以直接挂载：`kiln mcp`（stdio）。

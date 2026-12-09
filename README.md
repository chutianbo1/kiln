# Kiln

把一个文件夹的 HTML、一个 `dist.zip`、一个 `main.py`，压成能在别人机器上双击安装的包。

**安卓 APK 1.5 MB，里面没有 Python，也没有 Gradle。**

![license](https://img.shields.io/badge/license-MIT-blue)
![python](https://img.shields.io/badge/python-3.11%2B-3776ab)
![apk](https://img.shields.io/badge/APK-1.5_MB-0ea5e9)

```bash
pip install -e .
kiln new my-app && cd my-app
kiln build -t apk      # 1.5 MB，装上就是普通 App
kiln build -t win      # 1 MB 出头的 exe，目标机器不用装 Python
kiln build -t deb,single,portable
```

核心全在 Python 标准库里：没有 Electron，没有 GUI，不需要 root，不拉 Docker 镜像。

## 和别人比

做同一件事的工具不少，做法不一样：

| | ApkStart 那一类 | buildozer | Capacitor / Cordova | Kiln |
|---|---|---|---|---|
| 怎么让页面跑起来 | 电脑里开一个安卓虚拟镜像 | APK 里塞 Python 解释器 | 生成 Gradle 工程再编 | 直接调 Google 的 aapt2 / javac / d8 |
| APK 大小 | 镜像本身就几个 GB | 20 MB 起 | 5~10 MB | 1~2 MB |
| 装完要什么 | 镜像、模拟器、虚拟化 | SDK + NDK + 交错的依赖 | Android Studio + JDK | 一个 Python 3 |
| 产物是什么 | 虚拟安卓里的 App | 带解释器的 App | 真原生 App | 真原生 App（纯 Java + 系统 WebView） |

那条流水线不是自己发明的，就是 Android 文档里“手工构建”那一套，只是每一步的路径、参数、签名都帮你接好了：

```
aapt2 compile → aapt2 link（把页面打进 assets）→ javac → d8 → 塞 classes.dex → zipalign → apksigner
```

不想真跑只想看它会敲什么，加 `--apk-dry`，完整命令行一步步打出来，一个字节不落盘。

## English

Kiln turns a folder of HTML (or a Python script) into a real installable package. One command, no IDE, no wrapper framework.

```bash
kiln new my-app && cd my-app
kiln build -t apk    # ~1.5 MB APK, plain Java + system WebView
kiln build -t win    # ~1 MB exe (MinGW + WebView2), no Python on the target
kiln build -t deb    # its own ar + tar.gz writer, dpkg-deb optional
```

For the APK target it drives Google's build-tools in order (`aapt2 compile`, `aapt2 link`, `javac`, `d8`, `zipalign`, `apksigner`) instead of generating a Gradle project — that's why the output stays around 1.5 MB and the build doesn't pull a JVM-based build system.

Sources: `html` / `web` (zip, 7z or a dir) / `php` / `python` / `c` / `cpp` / `go` / `java` / `node`. Targets: `deb` / `single` (self-extracting `.run`) / `portable` / `win` / `apk`. Dev toolchains (SDK, NDK, JDK, WebView2, MinGW) are optional extras fetched by `kiln toolchain install`, nothing is bundled.

`kiln build --json` prints one JSON document on stdout and pushes all logs to stderr. `kiln mcp` speaks MCP over stdio if you want an agent to call it directly. Docs below are in Chinese; the CLI itself is plain English (`kiln --help`).

*Extra note for the 60% of users who will hit this: `dl.google.com` is unreliable from mainland China without a proxy. Kiln doesn't pretend otherwise — when a download dies it tells you which of three things to try, instead of printing a traceback.*

---

## 不想碰命令行？双击 `kiln.exe`

命令行对一半人是门槛，对另一半人是障碍。所以有个 160 KB 的 `kiln.exe`（在 `bootstrap/` 里，release 也带着）。

双击它，会发生这些事：

1. 看本机有没有能用的 Python（有就借用，省 11 MB 流量）
2. 没有就下一个**免安装的嵌入版**，华为云 → npmmirror → python.org 三个源轮着试
3. 把内嵌的 Kiln 解到 `%LOCALAPPDATA%\Kiln\`，不写注册表、不加开机启动、不进“添加删除程序”
4. 弹一个菜单

```
  1  把当前这个文件夹打包（最常用）
  2  新建一个项目
  3  检查环境（缺什么告诉你）
  4  列出全部命令
  5  装可选项：pip + PyInstaller（出 Windows exe 时要用）
  6  装安卓那套官方构建工具（约 320 MB，要先开魔法）
  7  换个目录
  0  退出
```

想用命令行也行，同一个文件：

```bat
kiln.exe build -t apk
kiln.exe doctor
```

几个实话：

- **会弹“Windows 已保护你的电脑”**。因为这个 exe 没买代码签名证书（一年几千块），SmartScreen 就看谁都是嫌疑人。点“更多信息”→“仍要运行”。想去掉这提示只有两条路：买证书，或者让几千个人先下载过给它攒信誉。
- **它是控制台菜单，不是 Electron 界面**。Kiln 本身是命令行工具，套个 Electron 壳只会让启动慢三秒、体积涨 80 MB，然后还是把命令行输出抄一遍。不值。
- **下 Python 卡住，多半是魔法没开对**。只代理浏览器不算，PowerShell 走的不是浏览器那套代理设置。要么开全局/TUN，要么手动下好 `python-3.12.8-embed-amd64.zip` 丢到 `%TEMP%` 里再双击。
- **杀毒软件可能叫两声**。一个会联网下载东西、还会解压文件、还会起子进程的小 exe，行为上确实和某些东西像。源码全在这个目录里，`launcher.c` 五百行，看得完。

### 连 exe 都不想点？用 `kiln.bat`

同目录还有个 `bootstrap\kiln.bat`，8 KB，纯文本，记事本能打开看完。干的事一模一样：找 Python、没有就下、解开 Kiln、弹同样的菜单。

| | `kiln.exe` | `kiln.bat` |
|---|---|---|
| 大小 | 160 KB | 8 KB |
| 长得像 | 程序 | 文本，谁都能审 |
| 会不会被拦 | SmartScreen 可能拦，要点“仍要运行” | 一般不管，但浏览器下载时可能问一句 |
| 靠什么下载 | PowerShell | 同样 PowerShell |
| 装到哪 | `%LOCALAPPDATA%\Kiln` | 同一个地方 |

两个共用同一个 `%LOCALAPPDATA%\Kiln`，装过一次另一个就直接用，不会重复下 11 MB。

`kiln.bat` 找 Kiln 本体的顺序：旁边的 `kiln_app.zip` → 源码目录（bat 在 `bootstrap\` 里、上一级有 `kiln\cli.py` 就是开发模式）。想单拎出去发人，把 `kiln.bat` 和 `kiln_app.zip` 放一个文件夹就行。

还有个偷懒用法：**把文件夹直接拖到 bat 上**，二话不说按 apk 打包。

自己编一个（不用 Windows 机器）：

```bash
pip install ziglang
python bootstrap/build.py      # 出 bootstrap/kiln.exe
```

`build.py` 干三件事：把 `kiln/` 压成 zip、把 zip 变成 C 数组、调编译器。顺手还会把 `kiln_app.zip` 放一份到 `bootstrap/` 旁边，给 `kiln.bat` 用。要改 exe 里带的版本，改 `launcher.c` 顶上那两行 `KILN_VERSION`，跟 `kiln/__init__.py` 对齐——测试会盯着这个，不一致就红。

---

## 先说清楚它能吃进去什么

| kind | 你手上是什么 | 它怎么跑起来 |
|---|---|---|
| `html` | 一个 `index.html` 和一堆静态文件 | 浏览器开应用窗口，加载本地页面 |
| `web` | `dist.zip`、`.7z`，或者一个目录 | 自动解压、压平，再打包 |
| `php` | `index.php` | 起一个 `php -S` 本地服务，再开窗口 |
| `python` | `main.py` | 系统 python3 直接跑 |

`web` 这个类型是做前端的会常用的：`npm run build` 出来一个 zip，原封不动丢给 Kiln 就行，不用解压、不用建目录、也不用操心 `index.html` 被压在 `dist/site/build/` 第几层——它会自己压平。

## 支持哪些语言

| 类型 | kind | 包里放什么 | 目标机器要什么 |
|---|---|---|---|
| 网页 | `html` / `web` | 页面 + 一个壳 | 浏览器 |
| Python | `python` | 脚本 | python3 |
| PHP | `php` | 脚本 | php-cli |
| C | `c` | 编译好的二进制 | 什么都不用 |
| C++ | `cpp` | 编译好的二进制 | 什么都不用 |
| Go | `go` | 静态二进制（1~2 MB） | 什么都不用 |
| Java | `java` | `app.jar` | JRE |
| Node | `node` | 脚本 | nodejs |

C / C++ / Go 编完会把源码从包里摘掉，只留产物 —— 发出去的包不该带 `main.c`。Go 还能直接交叉编出 Windows 的 exe（`GOOS=windows`），不用开 Windows 机器：

```bash
kiln build -t win        # Go 项目在 Linux 上直接出 PE32+ 的 exe
```

Java 和 Node 不编译成机器码，因为那本来就要运行时，硬塞进去等于自己写一个 VM。deb 的 `Depends` 会自动写成 `default-jre-headless` 或 `nodejs`。

看一眼本机能不能编：

```bash
kiln langs
```

## exe 也能反推回源码

`exe → apk` 那条路以前是拒绝的，因为把 x86 翻成 ARM 不叫打包。换个思路就通了：**把源码还给你，编译交给编译器。**

```bash
kiln exe2src MyApp.exe
```

它先认这是什么：

| 认出的 | 掏出来的 | 之后能干什么 |
|---|---|---|
| Electron（`app.asar`） | 网页源码几乎原样 | 直接 `kiln build -t apk` |
| PyInstaller | `.py` / `.pyc` + 打包进去的资源 | `kind=python`，能出 APK（kivy） |
| 尾部挂着 zip / 自解压 | 内嵌的所有文件 | 看着办，多半是网页或资源 |
| 其它原生 exe | 拿不回源码 | 给一份 C 骨架 + 说明，逻辑自己补 |

第一种最值钱。Electron 应用的界面在 `app.asar` 里躺着，没压缩没加密，掏出来就是干净的 HTML/CSS/JS，主进程那部分（窗口、菜单、托盘、自动更新）不在里面，得照着行为重写 —— 但界面能省掉大半功夫。

生成的目录里有个 `REPORT.md`，写清楚它凭什么这么判断、拿到了什么、还缺什么。不吹“完美还原”。

```bash
cd MyApp-src
kiln build -t apk --perm CAMERA
```

## 能吐出来什么

| 目标 | 产物 | 需要什么 |
|---|---|---|
| `-t deb` | `xxx_0.5.0_amd64.deb` | 什么都不用（装了 dpkg 就走官方工具） |
| `-t single` | `xxx-0.5.0-x86_64.run` | 什么都不用 |
| `-t portable` | `xxx-0.5.0-portable.zip` | 什么都不用 |
| `-t win` | `xxx.exe` + `WebView2Loader.dll`，1 MB 出头 | MinGW + WebView2 |
| `-t apk` | `xxx-0.5.0.apk`，原生引擎，1~2 MB | Android SDK build-tools |

后两个是“扩展”：工具链不装就不出这两个包，装了才是原生。不装也不影响你出 Linux 的包。

`single` 那个 `.run` 跟 AppImage 是同一个套路：把压缩好的目录追加在 shell 脚本屁股后面，跑的时候自解压到 `~/.cache`。区别是不用 squashfs，也不需要那个 runtime 二进制，所以在任何机器上都能生成，包括你手上这台。

## APK 权限：该要的都能要

权限写在 `kiln.toml` 里，或者命令行临时加：

```toml
[apk]
permissions = ["CAMERA", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE"]
```

```bash
kiln build -t apk --perm CAMERA --perm READ_EXTERNAL_STORAGE
```

短名就行，Kiln 自动补 `android.permission.` 前缀。

命令行也能开开关关，不用去改文件：

```bash
kiln perms                          # 看现在开了哪些，危险的是哪几个
kiln perms -i                       # 挨个开关：输编号切换，+CAMERA 加，w 写回配置
kiln perms --add CAMERA --rm SEND_SMS -w    # 一条命令改完并写回
kiln perms --only INTERNET -w       # 一刀切，只留联网

kiln build -t apk --perm CAMERA                 # 这次构建临时加
kiln build -t apk --no-perm READ_SMS            # 这次构建临时去掉
kiln build -t apk --perm-only INTERNET,CAMERA   # 这次只留这两个
kiln build -t apk -i                            # 先开关一遍再构建
```

`kiln perms` 会顺手告诉你哪些是高敏感、哪些“装的时候系统大概率拦一下”：

```
  当前 3 个权限：
    1.  INTERNET                     必需   联网
    2.! CAMERA                       危险   拍照、录像、扫码
    3.! SEND_SMS                     敏感   发短信（可能被扣费，最容易被当病毒）

  注意：SEND_SMS 这几个装的时候大概率会被系统单独拦一次，商店也可能人工审
```

**别顺手全勾上。** 清单里趴着一条用不着的 `READ_SMS`，装机时系统会多弹一次窗，应用商店的人工审核也会多问一句“你读短信干什么”，国产 ROM 有时干脆直接拦。默认只给 `INTERNET`，要什么加什么；`--perm-only` 就是给“怕被当病毒”准备的。清单里认得的有三十来个：相机、录音、读写存储、媒体读取、精确定位、联系人、日历、短信、电话、通知、蓝牙、NFC、震动、悬浮窗、装 APK 的权限……认不出来的按你说的原样写进去，只提醒一句拼写。

危险权限光写清单没用，Android 6 以后还得运行时弹窗。所以生成的 `MainActivity` 里带了一段自检：启动时挨个查，没给的打包成一次 `requestPermissions`，全拒了会提示“有 N 个权限被拒绝，相关功能会不好用”。

顺带把网页最常缺的三件事也接上了，不然权限给全了照样用不了：

- **文件选择**：页面里 `<input type="file">` 以前点了没反应，现在接管 `onShowFileChooser`，走系统选择器，支持多选。
- **下载**：`<a download>` 或附件链接丢给系统 `DownloadManager`，文件进“下载”目录，带完成通知。
- **摄像头/麦克风**：`getUserMedia` 需要 `onPermissionRequest`，不然 WebView 直接拒。现在照页面要的资源放行。

## 扩展：要不要原生，你自己定

Kiln 本体只有 Python 标准库，装完就能出 deb / .run / 便携 zip。剩下几条都要外部工具，全是可选的，缺了会在报错里把命令直接给你。

```bash
kiln toolchain list     # 有哪些扩展、多大、装完能干什么
kiln toolchain doctor   # 这台机器现在能用哪几条构建路线
```

| 扩展 | 干什么用 | 怎么装 |
|---|---|---|
| `android-sdk` | 原生 APK 的 aapt2 / d8 / zipalign | `kiln toolchain install android-sdk` |
| `jdk17` | javac、keytool、签名 | `kiln toolchain install jdk17` |
| `ndk` | 往 APK 里塞 .so，纯网页壳用不上 | `kiln toolchain install ndk` |
| `webview2` | 原生 exe 内嵌 Edge 内核 | `kiln toolchain install webview2` |
| `mingw` | 把 C++ 编成 Windows exe（Linux 上也能交叉编） | 系统包，见下 |
| `dpkg` | 用官方 dpkg-deb 打 deb | 系统包，见下 |
| `buildozer` | Python 项目的 APK | `kiln toolchain install buildozer` |

`mingw` 和 `dpkg` 是系统包，Kiln 不往自己目录里塞，只负责把命令甩给你：

```bash
sudo apt install -y mingw-w64    # 装完能在 Linux 上直接出 exe
sudo apt install -y dpkg-dev     # 官方 dpkg-deb
```

## APK 有两条路，默认走原生那条

产物 1~2 MB，一个 `MainActivity` 加系统 WebView，纯 Java，不带任何运行时，手机上装上去跟普通 App 没区别。

| 引擎 | 用于 | 体积 | 说明 |
|---|---|---|---|
| `--apk-engine native` | html / web | 1~2 MB | 默认，走 aapt2 + javac + d8 |
| `--apk-engine kivy` | python | 20 MB 起 | buildozer 生成工程，APK 里带 Python |

`auto` 会自己选：web/html 有 SDK 就原生，没有就退回 kivy 并告诉你为什么。Python 项目只能 kivy，因为那是 Java 的活，我硬凑也凑不出来。

签名用的是第一次构建时自动生成的自签证书（`~/.kiln/debug.keystore`，密码 `android`）。装机、自用、群里发着玩都够，上应用商店得换成你自己的正式证书。

## Windows exe 也有两条路

`-t win --win-engine native`：MinGW 编一个 C++ 宿主，页面塞进 exe 的资源段，界面交给系统里的 Edge WebView2。产物 1 MB 出头，一个 exe 加一个 `WebView2Loader.dll`，解压双击就跑，机器上不用装 Python。

`-t win --win-engine pyinstaller`：老路子，体积二三十兆，只能在 Windows 本机跑。功能更保险，毕竟它被验证过太多次。

`auto` 的判断很简单：装了 MinGW 和 WebView2 就用原生，否则走 PyInstaller。想看它会敲什么命令，加 `--win-dry`。

原生这条路有两个坑，提前说：

- 机器的 Edge 太老可能没 WebView2 Runtime。Win10 1903 以后基本自带，真没有的时候 exe 会弹窗告诉你装，微软官方免费。
- `WebView2Loader.dll` 必须和 exe 待在同一目录。Kiln 打出来的 zip 是一起的，别只拷 exe。

## 装安卓那套东西，确实烦

SDK、JDK、NDK、许可证，四样凑齐了才能出 APK，而且每一步都能卡你半天。所以单独做了个工具链模块：

```bash
kiln toolchain doctor              # 看看缺什么、多大、装哪儿
kiln toolchain install android-sdk # Google 官方 cmdline-tools
kiln toolchain install jdk17       # Temurin 的 JDK 17
kiln toolchain install buildozer   # 只有 Python 项目走 kivy 时才需要
kiln toolchain env                 # 打出 export，直接 source 用
```

后端干的事：断点续传（断了重跑接着下，不从零开始）、解压后自动把目录重排成 `<sdk>/cmdline-tools/latest/bin` 这种 sdkmanager 认的布局、装完写个 `install.json` 记账、zip 走 `testzip()` 查完整性。装过一次就不会再烦你，想重装加 `-y`。

### 魔法

这词得直说：下 `dl.google.com` 和 `github.com` 的东西，国内不开魔法基本是干等。Kiln 不会假装网络很通畅，也不会给你念一段“由于网络环境原因”的废话，下不动的时候它直接给你三条路：

```
1) 先确认魔法是好的，然后让终端也走：
     export https_proxy=http://127.0.0.1:7890   # 端口看你自己的
     kiln toolchain install android-sdk

2) 魔法不稳，或者公司网有代理，换镜像：
     kiln toolchain install android-sdk --url <镜像地址>

3) 实在不行，浏览器手动下，再本地装：
     kiln toolchain install android-sdk --url file:///绝对路径.zip
```

另外提一句，下载慢不一定是魔法坏了，`dl.google.com` 自己抽风也挺常见，重试两次经常就好了。

装完之后还有 `sdkmanager --licenses` 和拉 `platform-tools`、`platforms;android-34`、`build-tools;34.0.0` 这几步。Kiln 会把命令原样打给你，但许可证它不替你点“同意”——那玩意儿是法律文本，得你自己看。

## x86 也得管

```toml
[app]
archs = ["arm64-v8a", "x86_64"]   # 默认是 arm64-v8a + armeabi-v7a
```

- `arm64-v8a`：现在的手机基本都是它
- `armeabi-v7a`：老机器，兼容用
- `x86_64`：模拟器、一部分平板和 Chromebook
- `x86`：特别老的模拟器，一般别选

deb 那边是自动判断的：x86_64 映射成 amd64，aarch64 是 arm64，armv7l 是 armhf。想强制指定就写 `[deb] arch = "arm64"`。exe 会按 Python 位数在结果里标 x64 还是 x86。

## 装上试试

```bash
git clone https://github.com/chutianbo1/kiln.git && cd kiln
pip install -e .
kiln --version
```

```bash
kiln new my-app -t html|php|python|web
kiln build
kiln build -t deb,portable,single
kiln build -t apk                       # 原生，1~2 MB
kiln build -t apk --apk-engine kivy     # Python 项目
kiln build -t apk --apk-dry             # 只打印命令
kiln build -t win --win-engine native   # 原生 exe（1 MB 级）
kiln build -t deb --deb-engine native   # 走官方 dpkg-deb
kiln toolchain list                     # 扩展一览
kiln langs                              # 哪些语言能编
kiln perms -i                           # 挨个开关 APK 权限
kiln exe2src MyApp.exe                  # exe 反推源码工程
kiln info / targets / doctor
kiln release --bump minor
```

`release` 那条会用来自动升版本、全量构建、写 `SHA256SUMS` 和发布说明，省得发版前手忙脚乱。

## 给 AI 用

```bash
kiln mcp --config
```

```json
{"mcpServers": {"kiln": {"command": "kiln", "args": ["mcp"]}}}
```

五个工具：`kiln_build`、`kiln_new`、`kiln_info`、`kiln_targets`、`kiln_doctor`。AI 说一句“打成 deb 给我路径”，拿到的就是绝对路径加 sha256，不用它自己拼命令猜输出。

不想挂 MCP 也行，命令后面加 `--json` 就行，**stdout 只有一份 JSON**，日志全推到 stderr 去了。

```json
{"project":"Web Bundle","version":"0.3.1","artifacts":[{"target":"deb","path":"/abs/x.deb","size":4356,"sha256":"..."}]}
```

`kiln agents` 会在当前目录生成 `AGENTS.md`、`llms.txt`、`SKILL.md`、`kiln.schema.json`。提交进仓库以后，Codex、Cursor、Cline 这些工具自己会读。

## 配置文件

```toml
[app]
name = "My App"
id = "io.example.myapp"
version = "0.3.1"
kind = "web"                # html | web | php | python
source = "dist.zip"         # kind=web 的资源包，zip/7z/目录都行
entry = "index.html"        # html 和 web 的入口页
main = "index.php"          # php 和 python 的入口脚本
description = "一行简介\n第二行进 deb 长描述"
author = "你的名字 <you@example.com>"
homepage = ""
license = "MIT"
icon = "icon.png"           # 不填就自动生成一张渐变圆角图标
width = 1100
height = 720
archs = ["arm64-v8a", "x86_64"]

[deb]
depends = ["libgtk-3-0"]
section = "utils"

[win]
onefile = true
console = false

[apk]
requirements = ["requests"]
orientation = "portrait"
api = 34
```

依赖是自动推断的：`html` 和 `web` 要 `xdg-utils`，`php` 要 `php-cli` 加 `xdg-utils`，`python` 要 `python3 (>= 3.9)`。不够就往 `[deb] depends` 里加。

## deb 里面长什么样

```
app_0.3.1_amd64.deb
└── ar 归档
    ├── debian-binary      "2.0\n"
    ├── control.tar.gz     ./control
    └── data.tar.gz        ./opt/<slug>/...  ./usr/bin/<slug>  .desktop  .png
```

ar 和 tar.gz 是手写的，没调 dpkg-deb、没调 debhelper、也没用 mksquashfs。好处很实在：你的机器上没有 dpkg 也能打 deb；同样的输入永远出同样的 sha256；换个发行版也不会因为工具链版本不对而挂。

## 做不到的事，直说

- **PyInstaller 那条 exe 路只能在 Windows 上跑**。要交叉就换引擎：C/C++ 走 mingw，Go 走 `GOOS=windows`，这两条在 Linux 上就能出真 exe。
- **PHP 打不出单文件 exe**。得把 php.exe 和一堆扩展嵌进去，那是另一个工程量。Kiln 给的是 deb 和 portable，`run.cmd` 里调 `php -S`。
- **桌面端没有“权限申请”这回事**。deb 装完就是个普通程序，读文件靠的是用户自己的账号权限，不需要在包里声明什么。要限制的话用系统的手段（SELinux、AppArmor、systemd 的沙箱选项），跟在 `main.c` 里写一行代码没关系。
- **PHP 也没法直接上安卓**。原生引擎是 WebView 壳，装不了 PHP 运行时；Kivy 那边同样没有。老老实实后端留服务器，前端用 `kind=web` 打 APK。
- **exe 直接转 apk 不做**，但 `kiln exe2src` 给另一条路：把源码掏出来重新编。原生 exe（C/C++ 那类）源码确实回不来，只能给骨架 —— 反编译出来的东西既不是原程序，也过不了自己这关。
- **C/C++/Go 只是打个包，不是个构建系统**。Kiln 只跑一条最朴素的编译命令（`cc -O2 -s`、`go build`）。项目要 CMake、要一堆链接库、要 build tags，请自己先编好，这类工具不该假装自己是 make。
- **APK 只支持 html/web 和 python**。C 进 APK 要 NDK + JNI 手写桥接，Java 要一整套 Gradle 工程，Go 要走 gomobile —— 那三样都不是“打包”，勉强塞进来只会得到一个能装上但跑不动的包。真要做，用各自官方的工程，Kiln 只负责把页面塞进去。
- **7z 得先装 p7zip**。`apt install p7zip-full`，或者 `brew install p7zip`。

## 开发

```bash
python -m unittest discover -s tests -v
```

测试会真的调 `dpkg-deb` 去校验产物、真的把 `.run` 解出来看能不能跑、真的把 JSON-RPC 报文发给 MCP 服务器。用假 SDK 目录验证原生 APK 的每一步命令顺序，所以没装 SDK 也能跑。

```
kiln/
├── kiln/
│   ├── cli.py        # 命令、模板、release、toolchain
│   ├── project.py    # kiln.toml 解析校验
│   ├── payload.py    # 目录 / zip / 7z，解压压平
│   ├── deb.py        # ar + tar.gz
│   ├── single.py     # 自解压 .run
│   ├── portable.py   # zip / tar.gz
│   ├── launcher.py   # 四种启动器
│   ├── win.py        # 挑引擎，PyInstaller 那条
│   ├── win_native.py # 原生 exe：MinGW + WebView2 + 资源段
│   ├── apk.py        # 挑引擎，kivy 工程 + 直编
│   ├── android_native.py # 原生 APK：aapt2/link/javac/d8/zipalign/apksigner
│   ├── toolchain.py  # SDK/JDK 下载、校验、环境拼装
│   ├── exe2src.py    # exe 反推源码：Electron / PyInstaller / zip / 骨架
│   ├── pe.py         # 最小 PE 解析
│   ├── asar.py       # Electron 的 asar 解包
│   ├── pyinstaller.py# PyInstaller 档案解包
│   ├── mcp.py        # MCP 服务器
│   ├── agents.py     # AGENTS.md / llms.txt / SKILL.md / Schema
│   └── utils.py      # 日志、JSON 模式、文件树、PNG 图标
├── examples/         # hello-html / hello-py / web-bundle / php-site
├── tests/
└── .github/workflows/release.yml
```

## 写这东西的原因

以前给别人做个小工具，想让人双击就能用，绕不开两件事：装个几百兆的模拟器，或者教对方怎么开命令行。两头都挺别扭的。

Kiln 就是把这几步压成一条命令。没想做成大而全的框架，能少一步是一步。

要是这东西帮你省了一个下午，点个 star 就够了——我一个人维护，靠的就是知道还有人在用。

## License

MIT

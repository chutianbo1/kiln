---
name: kiln-packaging
description: 把 HTML / Python / PHP / 前端 zip / C / Go / Java 项目打包成 deb / 单文件 .run / 便携 zip / Windows exe / Android APK。当用户要求「打包成安装包」「生成 exe」「做个 deb」「出个 apk」「发布应用」时使用。
---

# 打包（kiln）

## 先判断目标

- 用户在 Linux 上要安装包 → `deb`
- 用户要「发给别人直接能跑」 → `portable`（跨平台 zip）
- 用户要「单个文件、双击就跑」 → `single`
- 用户要 Windows exe → `win`（只能在 Windows 构建，go/c 可交叉）
- 用户要安卓 → `apk`（`--apk-engine native` 走官方 aapt2 流水线，没 SDK 就退回 kivy 工程）

## 执行

```bash
kiln new {名字} -t html       # 没有项目时
kiln build -t {目标} --json   # 拿产物路径
```

## 读结果

只解析 stdout 的 JSON：

```json
{"artifacts": [{"target": "deb", "path": "/abs/x.deb", "size": 4096, "sha256": "..."}]}
```

`path` 直接交给用户，不要自己拼路径。

## APK 权限

默认只有 `INTERNET`。用户的 APK 被系统或商店判成可疑，十次有八次是权限要多了。

```bash
kiln perms -i                 # 逐项问，不想开的按回车跳过
kiln perms --only INTERNET    # 只留联网
```

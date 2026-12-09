"""Android 目标：生成可编译的 buildozer 工程；装了工具链就能直接出 APK。

真正决定成败的不是这份 spec，而是 SDK/NDK/JDK 能不能下下来。
所以这里会和 toolchain 模块联动：本机没装就给出准确的安装命令。
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from . import android_native, payload, toolchain, utils
from .project import Project

WEBVIEW_MAIN = '''# 由 Kiln 生成：在 Android 上用系统 WebView 跑打包进来的前端资源
import os

from kivy.app import App
from kivy.clock import Clock
from kivy.uix.widget import Widget

HERE = os.path.dirname(os.path.abspath(__file__))
ENTRY = os.path.join(HERE, "site", {entry!r})


class KilnAndroidApp(App):
    def build(self):
        Clock.schedule_once(self._open_webview, 0.3)
        return Widget()

    def _open_webview(self, _dt):
        from android.runnable import run_on_ui_thread
        from jnius import autoclass

        @run_on_ui_thread
        def show():
            WebView = autoclass("android.webkit.WebView")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            view = WebView(activity)
            settings = view.getSettings()
            settings.setJavaScriptEnabled(True)
            settings.setAllowFileAccess(True)
            settings.setAllowFileAccessFromFileURLs(True)
            settings.setAllowUniversalAccessFromFileURLs(True)
            settings.setDomStorageEnabled(True)
            view.loadUrl("file://" + ENTRY)
            activity.setContentView(view)

        show()


if __name__ == "__main__":
    KilnAndroidApp().run()
'''

BUILDOZER_SPEC = '''[app]
title = {name}
package.name = {slug}
package.domain = {domain}
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,html,css,js,json,svg,woff,woff2,ttf,ico,wasm,map,txt
version = {version}
requirements = python3,kivy,pyjnius{extra}
orientation = {orientation}
fullscreen = 0
android.api = {api}
android.minapi = 24
android.archs = {archs}
android.permissions = {permissions}

[buildozer]
log_level = 2
warn_on_root = 1
'''

DEFAULT_ARCHS = ("arm64-v8a", "armeabi-v7a")


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text)


def build_apk(project: Project, out_dir: Path, run_build: bool = False,
              engine: str = "auto", dry_run: bool = False) -> dict:
    """engine: auto 自动挑 | native 原生（aapt2+javac+d8） | kivy 生成 buildozer 工程"""
    if project.kind == "php":
        utils.die(
            "PHP 上安卓需要 PHP for Android 运行时，Kivy 生态里没有可靠方案。\n"
            "      建议：把 PHP 后端放服务器，前端用 kind=web 打成 APK。"
        )

    # 挑引擎：web/html 用原生，python 只能 kivy
    if project.kind == "python":
        if engine == "native":
            utils.warn("Python 项目走不了原生引擎（那是 Java 的活），自动改用 kivy。")
        engine = "kivy"
    elif engine == "auto":
        engine = "native" if android_native.discover(int(project.apk.get("api", 34))) else "kivy"

    if engine == "native":
        utils.step("引擎：native（aapt2 + javac + d8 + apksigner，产物里没有 Python）")
        return android_native.build_native(project, out_dir, dry_run=dry_run)

    if project.kind in ("html", "web"):
        utils.warn(
            "没找到 Android SDK，退回到 kivy/buildozer 方案（APK 里会带一个 Python 解释器，体积大很多）。\n"
            "      想要又小又快的原生包：开好魔法 → kiln toolchain install android-sdk → 再跑一次。"
        )

    android_dir = project.root / "android"
    android_dir.mkdir(parents=True, exist_ok=True)

    if project.kind in ("html", "web"):
        utils.step("把前端资源铺进 android/site")
        payload.prepare(project, android_dir / "site")
    else:
        utils.warn("Python 项目要打成 APK，入口必须是 Kivy 写的（安卓上唯一成熟方案）。")

    archs = project.archs or DEFAULT_ARCHS
    for arch in archs:
        if arch not in ("arm64-v8a", "armeabi-v7a", "x86_64", "x86"):
            utils.warn(f"不常见的 ABI：{arch}（常见的有 arm64-v8a / armeabi-v7a / x86_64）")

    utils.step("写入 buildozer.spec")
    extra = ""
    reqs = [str(r) for r in project.apk.get("requirements", [])]
    if project.kind == "python" and reqs:
        extra = "," + ",".join(reqs)
    domain = project.app_id.split(".")[0] if "." in project.app_id else "io.kiln"

    spec = BUILDOZER_SPEC.format(
        name=project.name,
        slug=_safe_name(project.slug),
        domain=_safe_name(domain),
        version=project.version,
        extra=extra,
        orientation=project.apk.get("orientation", "portrait"),
        api=project.apk.get("api", 34),
        archs=", ".join(archs),
        permissions=", ".join(
            p.rsplit(".", 1)[-1]
            for p in android_native.resolve_permissions(project.apk.get("permissions", []))
        ),
    )
    (android_dir / "buildozer.spec").write_text(spec, encoding="utf-8")

    main_py = android_dir / "main.py"
    if project.kind in ("html", "web"):
        main_py.write_text(WEBVIEW_MAIN.format(entry=project.entry), encoding="utf-8")
    elif not main_py.exists():
        main_py.write_text(
            "# 把项目里 Kivy 的 App 接过来\n"
            "import runpy\n\n"
            f"runpy.run_path({str(project.main_path)!r}, run_name='__main__')\n",
            encoding="utf-8",
        )

    result = {
        "target": "apk",
        "path": android_dir,
        "archs": list(archs),
        "note": "工程已就绪，在装有 buildozer 的 Linux 上执行：",
        "next": f"cd {android_dir} && buildozer -v android debug",
    }

    if not run_build:
        missing = [t for t in ("buildozer", "java") if not utils.which(t)]
        if missing:
            utils.warn(
                "本机缺 " + "、".join(missing) + "。先装工具链，下 SDK 之前把魔法开好：\n"
                "      kiln toolchain install buildozer\n"
                "      kiln toolchain install jdk17\n"
                "      kiln toolchain install android-sdk"
            )
        return result

    if utils.which("buildozer") is None:
        utils.die("没有 buildozer，先运行 `kiln toolchain install buildozer`。")

    utils.step("调用 buildozer（首次会下载 SDK/NDK，可能要十几分钟）")
    env = dict(os.environ)
    for key, value in toolchain.env_for().items():
        env[key] = value
    proc = utils.run(["buildozer", "-v", "android", "debug"], cwd=android_dir)
    if proc.returncode != 0:
        utils.die("buildozer 构建失败，常见原因：SDK 许可未接受、NDK 版本不匹配、网络中断。")

    apks = sorted((android_dir / "bin").glob("*.apk"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not apks:
        utils.warn("buildozer 跑完了但没找到 APK，检查 android/bin 目录。")
        return result
    apk = apks[0]
    return {
        "target": "apk",
        "path": apk,
        "archs": list(archs),
        "size": apk.stat().st_size,
        "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
    }

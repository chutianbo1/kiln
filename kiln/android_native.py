"""原生 APK 引擎：用 Google 官方的 build-tools 直接拼一个 APK，不经过 Gradle，也不带 Python 运行时。

流程就是 Android 官方的"手工构建"那一套：
    aapt2 compile → aapt2 link（打进 assets）→ javac → d8 → 塞 dex → zipalign → apksigner

产出的 APK 只有 1~2 MB，系统 WebView 承载页面，属于真正的原生应用，
和 buildozer 那种"APK 里套一个 Python 解释器"完全不是一回事。
"""

from __future__ import annotations

import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import payload, utils
from .project import Project

# 常用权限：短名 → 全名。写短名就行，Kiln 负责补全 android.permission. 前缀。
PERMISSIONS = {
    "INTERNET": "android.permission.INTERNET",
    "CAMERA": "android.permission.CAMERA",
    "RECORD_AUDIO": "android.permission.RECORD_AUDIO",
    "READ_EXTERNAL_STORAGE": "android.permission.READ_EXTERNAL_STORAGE",
    "WRITE_EXTERNAL_STORAGE": "android.permission.WRITE_EXTERNAL_STORAGE",
    "MANAGE_EXTERNAL_STORAGE": "android.permission.MANAGE_EXTERNAL_STORAGE",
    "READ_MEDIA_IMAGES": "android.permission.READ_MEDIA_IMAGES",
    "READ_MEDIA_VIDEO": "android.permission.READ_MEDIA_VIDEO",
    "READ_MEDIA_AUDIO": "android.permission.READ_MEDIA_AUDIO",
    "ACCESS_FINE_LOCATION": "android.permission.ACCESS_FINE_LOCATION",
    "ACCESS_COARSE_LOCATION": "android.permission.ACCESS_COARSE_LOCATION",
    "ACCESS_BACKGROUND_LOCATION": "android.permission.ACCESS_BACKGROUND_LOCATION",
    "READ_CONTACTS": "android.permission.READ_CONTACTS",
    "WRITE_CONTACTS": "android.permission.WRITE_CONTACTS",
    "READ_CALENDAR": "android.permission.READ_CALENDAR",
    "WRITE_CALENDAR": "android.permission.WRITE_CALENDAR",
    "READ_PHONE_STATE": "android.permission.READ_PHONE_STATE",
    "CALL_PHONE": "android.permission.CALL_PHONE",
    "SEND_SMS": "android.permission.SEND_SMS",
    "RECEIVE_SMS": "android.permission.RECEIVE_SMS",
    "READ_SMS": "android.permission.READ_SMS",
    "POST_NOTIFICATIONS": "android.permission.POST_NOTIFICATIONS",
    "VIBRATE": "android.permission.VIBRATE",
    "WAKE_LOCK": "android.permission.WAKE_LOCK",
    "FOREGROUND_SERVICE": "android.permission.FOREGROUND_SERVICE",
    "BLUETOOTH": "android.permission.BLUETOOTH",
    "BLUETOOTH_CONNECT": "android.permission.BLUETOOTH_CONNECT",
    "BLUETOOTH_SCAN": "android.permission.BLUETOOTH_SCAN",
    "NFC": "android.permission.NFC",
    "BODY_SENSORS": "android.permission.BODY_SENSORS",
    "ACTIVITY_RECOGNITION": "android.permission.ACTIVITY_RECOGNITION",
    "READ_MEDIA_VISUAL_USER_SELECTED": "android.permission.READ_MEDIA_VISUAL_USER_SELECTED",
    "SET_WALLPAPER": "android.permission.SET_WALLPAPER",
    "SYSTEM_ALERT_WINDOW": "android.permission.SYSTEM_ALERT_WINDOW",
    "REQUEST_INSTALL_PACKAGES": "android.permission.REQUEST_INSTALL_PACKAGES",
}

# 这些是"危险权限"，光在清单里声明没用，运行时还得弹窗要一次
DANGEROUS = {
    "CAMERA", "RECORD_AUDIO", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE",
    "READ_MEDIA_IMAGES", "READ_MEDIA_VIDEO", "READ_MEDIA_AUDIO",
    "ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION", "ACCESS_BACKGROUND_LOCATION",
    "READ_CONTACTS", "WRITE_CONTACTS", "READ_CALENDAR", "WRITE_CALENDAR",
    "READ_PHONE_STATE", "CALL_PHONE", "SEND_SMS", "RECEIVE_SMS", "READ_SMS",
    "POST_NOTIFICATIONS", "BODY_SENSORS", "ACTIVITY_RECOGNITION",
}


def resolve_permissions(names) -> list[str]:
    """把 ["CAMERA", "READ_EXTERNAL_STORAGE"] 变成全名列表，去重保序。"""
    out = []
    for raw in names or []:
        name = str(raw).strip()
        if not name:
            continue
        if name.startswith("android.permission."):
            full = name
        elif name in PERMISSIONS:
            full = PERMISSIONS[name]
        else:
            full = "android.permission." + name.upper()
            utils.warn(f"不认识的权限 {name}，按 android.permission.{name.upper()} 硬写进去了，自己确认下拼写。")
        if full not in out:
            out.append(full)
    if "android.permission.INTERNET" not in out:
        out.insert(0, "android.permission.INTERNET")
    return out


def permission_lines(names) -> str:
    return "\n".join(f'    <uses-permission android:name="{p}" />' for p in names)


MANIFEST = '''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="{package}"
    android:versionCode="{version_code}"
    android:versionName="{version_name}">

    <uses-sdk android:minSdkVersion="{min_sdk}" android:targetSdkVersion="{target_sdk}" />
{permissions}

    <queries>
        <intent>
            <action android:name="android.intent.action.VIEW" />
            <data android:scheme="https" />
        </intent>
    </queries>

    <application
        android:label="{label}"
        android:icon="@mipmap/ic_launcher"
        android:usesCleartextTraffic="true"
        android:hardwareAccelerated="true"
        android:allowBackup="true"
        android:theme="@android:style/Theme.NoTitleBar">

        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:configChanges="orientation|screenSize|keyboardHidden">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
'''

ACTIVITY = '''package __PACKAGE__;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.KeyEvent;
import android.view.Window;
import android.webkit.DownloadListener;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.List;

public class MainActivity extends Activity {

    private static final int REQ_FILE = 1001;
    private static final int REQ_PERM = 1002;
    // 需要在运行时弹窗申请的权限，由 Kiln 按 kiln.toml 的 [apk] permissions 生成
    private static final String[] DANGEROUS = new String[] { __DANGEROUS__ };

    private WebView web;
    private ValueCallback<Uri[]> filePathCallback;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        requestWindowFeature(Window.FEATURE_NO_TITLE);

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b1020"));

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setAllowFileAccessFromFileURLs(true);
        s.setAllowUniversalAccessFromFileURLs(true);
        s.setSupportZoom(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (url.startsWith("file://")) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) { }
                return true;
            }
        });

        // 页面里的 <input type="file"> 要用系统选择器，不接管的话点了没反应
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                try {
                    startActivityForResult(params.createIntent(), REQ_FILE);
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
                return true;
            }

            // 网页要摄像头/麦克风（getUserMedia）时，系统弹窗接管
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        request.grant(request.getResources());
                    }
                });
            }
        });

        // 点下载链接就走系统 DownloadManager，文件落进“下载”目录
        web.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String disposition,
                                        String mime, long size) {
                try {
                    String name = URLUtil.guessFileName(url, disposition, mime);
                    DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                    req.setNotificationVisibility(
                        DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                    req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
                    DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                    if (dm != null) dm.enqueue(req);
                    Toast.makeText(MainActivity.this, "开始下载：" + name, Toast.LENGTH_SHORT).show();
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "下载失败：" + e.getMessage(),
                                   Toast.LENGTH_SHORT).show();
                }
            }
        });

        askRuntimePermissions();
        web.loadUrl("file:///android_asset/www/__ENTRY__");
        setContentView(web);
    }

    private void askRuntimePermissions() {
        if (Build.VERSION.SDK_INT < 23 || DANGEROUS.length == 0) return;
        List<String> pending = new ArrayList<>();
        for (String p : DANGEROUS) {
            if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) {
                pending.add(p);
            }
        }
        if (!pending.isEmpty()) {
            requestPermissions(pending.toArray(new String[0]), REQ_PERM);
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == REQ_PERM) {
            int denied = 0;
            for (int r : results) if (r != PackageManager.PERMISSION_GRANTED) denied++;
            if (denied > 0) {
                Toast.makeText(this, "有 " + denied + " 个权限被拒绝，相关功能会不好用",
                               Toast.LENGTH_LONG).show();
            }
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        if (code == REQ_FILE) {
            if (filePathCallback == null) return;
            Uri[] uris = null;
            if (result == RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    int n = data.getClipData().getItemCount();
                    uris = new Uri[n];
                    for (int i = 0; i < n; i++) {
                        uris[i] = data.getClipData().getItemAt(i).getUri();
                    }
                } else if (data.getData() != null) {
                    uris = new Uri[] { data.getData() };
                }
            }
            filePathCallback.onReceiveValue(uris);
            filePathCallback = null;
            return;
        }
        super.onActivityResult(code, result, data);
    }

    @Override
    public boolean onKeyDown(int code, KeyEvent event) {
        if (code == KeyEvent.KEYCODE_BACK && web != null && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(code, event);
    }
}
'''


@dataclass
class Sdk:
    root: Path
    build_tools: Path
    android_jar: Path

    def tool(self, name: str) -> Path:
        exe = self.build_tools / name
        if exe.exists():
            return exe
        exe_bat = self.build_tools / f"{name}.bat"
        if exe_bat.exists():
            return exe_bat
        found = shutil.which(name)
        if found:
            return Path(found)
        utils.die(
            f"找不到 {name}。它属于 Android build-tools。\n"
            "      先 kiln toolchain install android-sdk，然后\n"
            "      sdkmanager 'build-tools;34.0.0' 'platforms;android-34'"
        )
        raise SystemExit(1)


def _candidate_roots() -> list[Path]:
    roots = []
    for var in ("KILN_ANDROID_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(var):
            roots.append(Path(os.environ[var]))
    roots.append(Path.home() / ".kiln" / "toolchains" / "android-sdk" / "cmdline-tools" / "latest")
    roots.append(Path.home() / "Android" / "Sdk")
    return roots


def discover(api: int = 34) -> Sdk | None:
    for root in _candidate_roots():
        if not root.exists():
            continue
        platform = root / "platforms" / f"android-{api}" / "android.jar"
        if not platform.exists():
            platforms = sorted((root / "platforms").glob("android-*")) if (root / "platforms").exists() else []
            platform = platforms[-1] / "android.jar" if platforms else platform
        if not platform.exists():
            continue
        bt_root = root / "build-tools"
        if not bt_root.exists():
            continue

        def sort_key(p: Path):
            return [int(x) for x in re.findall(r"\d+", p.name)] or [0]

        tools = sorted((p for p in bt_root.iterdir() if p.is_dir()), key=sort_key)
        if not tools:
            continue
        return Sdk(root=root, build_tools=tools[-1], android_jar=platform)
    return None


def _version_code(version: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", version)[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 10000 + parts[1] * 100 + parts[2]


def _sanitize_package(raw: str) -> str:
    """Java 包名只允许字母数字下划点和点分段，别的地方来的 id 得洗一下。"""
    parts = [re.sub(r"[^a-z0-9_]", "", seg.lower()) or "app" for seg in raw.split(".")]
    if parts[0][0].isdigit():
        parts[0] = "app" + parts[0]
    return ".".join(parts)


def _write_sources(project: Project, work: Path) -> Path:
    package = _sanitize_package(project.deb_name or "io.kiln.app")
    java_dir = work / "java" / Path(*package.split("."))
    java_dir.mkdir(parents=True, exist_ok=True)
    declared = resolve_permissions(project.apk.get("permissions", []))
    dangerous = [p for p in declared if p.rsplit(".", 1)[-1] in DANGEROUS]
    java = (ACTIVITY
            .replace("__PACKAGE__", package)
            .replace("__ENTRY__", project.entry)
            .replace("__DANGEROUS__", ", ".join(f'"{p}"' for p in dangerous)))
    (java_dir / "MainActivity.java").write_text(java, encoding="utf-8")

    res = work / "res" / "mipmap-xxxhdpi"
    res.mkdir(parents=True, exist_ok=True)
    icon = project.icon_path
    if icon and icon.suffix.lower() == ".png":
        shutil.copy2(icon, res / "ic_launcher.png")
    else:
        utils.write_icon_png(res / "ic_launcher.png", size=192)

    declared = resolve_permissions(project.apk.get("permissions", []))
    (work / "AndroidManifest.xml").write_text(
        MANIFEST.format(
            permissions=permission_lines(declared),
            package=package,
            version_code=_version_code(project.version),
            version_name=project.version,
            min_sdk=int(project.apk.get("min_api", 24)),
            target_sdk=int(project.apk.get("api", 34)),
            label=project.name.replace('"', "").replace("&", "and"),
        ),
        encoding="utf-8",
    )
    return package


def _run(step: str, cmd: list, cwd: Path, dry: bool = False) -> None:
    utils.step(step)
    utils.debug(" ".join(str(c) for c in cmd))
    if dry:
        print("    " + " ".join(str(c) for c in cmd))
        return
    proc = utils.run([str(c) for c in cmd], cwd=cwd)
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout or "").strip().splitlines()[-12:])
        utils.die(f"{step} 失败：\n{tail}")


def build_native(project: Project, out_dir: Path, dry_run: bool = False) -> dict:
    sdk = discover(int(project.apk.get("api", 34)))
    if sdk is None:
        utils.die(
            "没找到 Android SDK。原生打包要用 Google 的 build-tools，不是 pip 能装的。\n"
            "      1) 先把魔法开好\n"
            "      2) kiln toolchain install android-sdk\n"
            "      3) kiln toolchain env  → source 一下，然后\n"
            "         sdkmanager --licenses\n"
            "         sdkmanager 'build-tools;34.0.0' 'platforms;android-34'"
        )

    work = out_dir / ".build" / f"{project.slug}-apk"
    if work.exists() and not dry_run:
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    utils.step("铺 assets/www")
    payload.prepare(project, work / "assets" / "www")

    package = _write_sources(project, work)
    bt = sdk.build_tools

    compiled = work / "res.zip"
    unsigned = work / "unsigned.apk"
    gen = work / "gen"
    classes = work / "classes"
    dex_dir = work / "dex"
    aligned = work / "aligned.apk"
    final = out_dir / f"{project.slug}-{project.version}.apk"

    api = int(project.apk.get("api", 34))
    min_api = int(project.apk.get("min_api", 24))

    _run("aapt2 compile（资源编译）",
         [sdk.tool("aapt2"), "compile", "--dir", "res", "-o", str(compiled)], work, dry_run)

    _run("aapt2 link（资源链接 + 打进 assets）",
         [sdk.tool("aapt2"), "link", "-o", str(unsigned),
          "-I", str(sdk.android_jar),
          "--manifest", "AndroidManifest.xml",
          "-R", str(compiled),
          "-A", "assets",
          "--java", str(gen),
          "--min-sdk-version", str(min_api),
          "--target-sdk-version", str(api),
          "--auto-add-overlay"], work, dry_run)

    sources = sorted(str(p) for p in (work / "java").rglob("*.java"))
    sources += sorted(str(p) for p in gen.rglob("*.java")) if gen.exists() else []
    classes.mkdir(exist_ok=True)
    _run("javac（编译 Java）",
         [sdk.tool("javac") if (bt / "javac").exists() else "javac",
          "-encoding", "UTF-8", "-source", "1.8", "-target", "1.8",
          "-bootclasspath", str(sdk.android_jar),
          "-classpath", str(sdk.android_jar),
          "-d", str(classes)] + sources, work, dry_run)

    class_files = sorted(str(p) for p in classes.rglob("*.class"))
    dex_dir.mkdir(exist_ok=True)
    _run("d8（class → dex）",
         [sdk.tool("d8"), "--release", "--lib", str(sdk.android_jar),
          "--min-api", str(min_api), "--output", str(dex_dir)] + class_files, work, dry_run)

    if not dry_run:
        utils.step("把 classes.dex 塞进 APK")
        with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as zf:
            zf.write(dex_dir / "classes.dex", "classes.dex")

    _run("zipalign（4 字节对齐）",
         [sdk.tool("zipalign"), "-f", "-p", "4", str(unsigned), str(aligned)], work, dry_run)

    keystore = Path.home() / ".kiln" / "debug.keystore"
    if not keystore.exists() and not dry_run:
        utils.step("生成调试签名证书（只生成这一次）")
        keystore.parent.mkdir(parents=True, exist_ok=True)
        proc = utils.run([
            "keytool", "-genkeypair", "-v", "-keystore", str(keystore),
            "-storepass", "android", "-keypass", "android", "-alias", "kiln",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-dname", f"CN=Kiln, OU={package}, O=Kiln, C=CN",
        ])
        if proc.returncode != 0:
            utils.die("生成签名证书失败，检查是不是装了 JDK（keytool 在 JDK 里）")

    _run("apksigner（签名）",
         [sdk.tool("apksigner"), "sign",
          "--ks", str(keystore), "--ks-pass", "pass:android", "--key-pass", "pass:android",
          "--ks-key-alias", "kiln", "--out", str(final), str(aligned)], work, dry_run)

    declared = resolve_permissions(project.apk.get("permissions", []))
    if dry_run:
        return {"target": "apk", "engine": "native", "path": final, "dry_run": True,
                "permissions": [p.rsplit(".", 1)[-1] for p in declared],
                "next": "去掉 --apk-dry 真跑一遍"}

    _run("apksigner verify（验签）",
         [sdk.tool("apksigner"), "verify", "--print-certs", str(final)], work, dry_run)

    if not final.exists():
        utils.die("签名完成但没找到 APK，检查 apksigner 输出")

    import hashlib

    return {
        "target": "apk",
        "engine": "native",
        "path": final,
        "next": f"adb install -r {final.name}   # 或者把 APK 扔手机里点安装",
        "size": final.stat().st_size,
        "sha256": hashlib.sha256(final.read_bytes()).hexdigest(),
        "package": package,
        "arch": "universal（纯 Java + WebView，不挑 ABI）",
        "permissions": [p.rsplit(".", 1)[-1]
                        for p in resolve_permissions(project.apk.get("permissions", []))],
    }

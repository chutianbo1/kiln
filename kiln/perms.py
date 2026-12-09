"""APK 权限的查看、增减、交互式开关。

原则很简单：默认只给用得上的，多一个都不留。
清单里趴着一条用不着的 READ_SMS，装机的时候系统会多弹一次窗，
应用商店的人工审核也会多问一句"你为什么要读短信"。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import utils

# 短名 -> (中文说明, 级别)。级别：必需 / 普通 / 危险 / 敏感
INFO = {
    "INTERNET": ("联网", "必需"),
    "CAMERA": ("拍照、录像、扫码", "危险"),
    "RECORD_AUDIO": ("录音、语音输入", "危险"),
    "READ_EXTERNAL_STORAGE": ("读手机里的文件（照片、文档）", "危险"),
    "WRITE_EXTERNAL_STORAGE": ("往手机存储里写文件", "危险"),
    "MANAGE_EXTERNAL_STORAGE": ("管理全部文件（审核最严，能不用就别用）", "敏感"),
    "READ_MEDIA_IMAGES": ("读相册里的图（Android 13+）", "危险"),
    "READ_MEDIA_VIDEO": ("读相册里的视频（Android 13+）", "危险"),
    "READ_MEDIA_AUDIO": ("读音乐和音频文件（Android 13+）", "危险"),
    "ACCESS_FINE_LOCATION": ("精确定位", "敏感"),
    "ACCESS_COARSE_LOCATION": ("大概位置", "危险"),
    "ACCESS_BACKGROUND_LOCATION": ("后台定位（商店基本会人工审）", "敏感"),
    "READ_CONTACTS": ("读通讯录", "敏感"),
    "WRITE_CONTACTS": ("改通讯录", "敏感"),
    "READ_CALENDAR": ("读日历", "危险"),
    "WRITE_CALENDAR": ("写日历", "危险"),
    "READ_PHONE_STATE": ("读设备号和通话状态", "敏感"),
    "CALL_PHONE": ("直接拨号", "敏感"),
    "SEND_SMS": ("发短信（可能被扣费，最容易被当病毒）", "敏感"),
    "RECEIVE_SMS": ("收短信（验证码类应用才需要）", "敏感"),
    "READ_SMS": ("读短信（最容易被当病毒）", "敏感"),
    "POST_NOTIFICATIONS": ("发通知（Android 13+ 要单独问）", "危险"),
    "VIBRATE": ("震动", "普通"),
    "WAKE_LOCK": ("防止息屏", "普通"),
    "FOREGROUND_SERVICE": ("常驻前台服务", "普通"),
    "BLUETOOTH": ("蓝牙", "普通"),
    "BLUETOOTH_CONNECT": ("连接蓝牙设备（Android 12+）", "危险"),
    "BLUETOOTH_SCAN": ("扫描附近蓝牙", "危险"),
    "NFC": ("NFC 读写", "普通"),
    "BODY_SENSORS": ("心率等身体传感器", "危险"),
    "ACTIVITY_RECOGNITION": ("识别走路、跑步", "危险"),
    "SET_WALLPAPER": ("换壁纸", "普通"),
    "SYSTEM_ALERT_WINDOW": ("悬浮窗（容易被当外挂）", "敏感"),
    "REQUEST_INSTALL_PACKAGES": ("装别的 APK（极敏感）", "敏感"),
}

# 装机时系统/商店最容易卡住的那几个
MOST_FLAGGED = {"SEND_SMS", "RECEIVE_SMS", "READ_SMS", "MANAGE_EXTERNAL_STORAGE",
                "REQUEST_INSTALL_PACKAGES", "SYSTEM_ALERT_WINDOW",
                "ACCESS_BACKGROUND_LOCATION", "READ_CONTACTS"}


def short_name(raw: str) -> str:
    return str(raw).rsplit(".", 1)[-1].upper()


def describe(name: str) -> tuple[str, str]:
    return INFO.get(short_name(name), ("（Kiln 没见过这个权限）", "未知"))


def current(project) -> list[str]:
    """项目现在声明的权限（短名，保序去重，永远有 INTERNET）。"""
    out = []
    for raw in project.apk.get("permissions", []) or []:
        name = short_name(raw)
        if name not in out:
            out.append(name)
    if "INTERNET" not in out:
        out.insert(0, "INTERNET")
    return out


def risk(names: list[str]) -> tuple[int, list[str]]:
    """返回 (危险权限个数, 提醒的话)。数越多，装机时被系统拦的可能越大。"""
    heavy = [n for n in names if describe(n)[1] in ("危险", "敏感")]
    notes = []
    severe = [n for n in heavy if n in MOST_FLAGGED]
    if severe:
        notes.append("；".join(severe) + " 这几个装的时候大概率会被系统单独拦一次，商店也可能人工审")
    if len(heavy) >= 5:
        notes.append(f"一共 {len(heavy)} 个涉及隐私的权限，够多了，能删的都删掉")
    return len(heavy), notes


def apply_cli(project, add=None, remove=None, only=None) -> list[str]:
    """--perm / --no-perm / --perm-only 的合并逻辑，命令行优先级最高。"""
    if only:
        names = [short_name(x) for x in only]
    else:
        names = current(project)
    for raw in add or []:
        name = short_name(raw)
        if name not in names:
            names.append(name)
    for raw in remove or []:
        name = short_name(raw)
        if name == "INTERNET":
            utils.warn("INTERNET 删不掉 —— 没有它页面连自己都加载不了。")
            continue
        if name in names:
            names.remove(name)
        else:
            utils.warn(f"{name} 本来就没开，不用删。")
    return names


def _bar(name: str) -> str:
    desc, level = describe(name)
    return f"{name:<28} {level:<4} {desc}"


def show(names: list[str]) -> None:
    print(f"  当前 {len(names)} 个权限：")
    for index, name in enumerate(names, start=1):
        mark = "!" if describe(name)[1] in ("危险", "敏感") else " "
        print(f"   {index:>2}.{mark} {_bar(name)}")
    count, notes = risk(names)
    if notes:
        print()
        for note in notes:
            print(f"  注意：{note}")
    unused = [n for n, (_d, lvl) in INFO.items() if n not in names and lvl == "敏感"]
    if unused:
        print()
        print("  没开的高敏感权限（别顺手加）：" + "、".join(unused))


def interactive(project, save: bool = False) -> list[str]:
    """命令行里一个个开关。回车退出，w 写回 kiln.toml。"""
    names = current(project)
    print()
    show(names)
    first = True
    while True:
        if not first:
            heavy = sum(1 for n in names if describe(n)[1] in ("危险", "敏感"))
            print(f"  现在 {len(names)} 个权限（涉及隐私的 {heavy} 个）")
        first = False
        print()
        try:
            line = input("  编号=开关   +名字=加   w=写回配置   回车=就这样: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return names

        if not line:
            return names
        if line.lower() in ("w", "save"):
            write_config(project, names)
            utils.ok(f"已写回 {project.root / 'kiln.toml'}")
            return names
        if line.startswith("+"):
            name = short_name(line[1:])
            if not name:
                continue
            if name in names:
                print(f"  {name} 已经开了")
                continue
            if name not in INFO:
                print(f"  {name} 不在已知清单里，照样加上，自己确认拼写")
            names.append(name)
            continue
        if line.startswith("-"):
            name = short_name(line[1:])
            if name == "INTERNET":
                print("  INTERNET 删不掉，页面要靠它加载。")
                continue
            names = [n for n in names if n != name]
            continue
        if line.isdigit():
            index = int(line) - 1
            if 0 <= index < len(names):
                name = names[index]
                if name == "INTERNET":
                    print("  INTERNET 删不掉。")
                    continue
                names.pop(index)
                print(f"  关了 {name}")
            continue
        name = short_name(line)
        if name in INFO:
            if name in names:
                names.remove(name)
            else:
                names.append(name)
        else:
            print("  看不懂。用编号开关，或者 +CAMERA 这样加。")


def write_config(project, names: list[str]) -> None:
    """把权限写回 kiln.toml / kiln.json 的 [apk] 段。"""
    toml = project.root / "kiln.toml"
    cfg = project.root / "kiln.json"
    value = "[" + ", ".join(f'"{n}"' for n in names) + "]"

    if toml.exists():
        text = toml.read_text(encoding="utf-8")
        line = f"permissions = {value}"
        if re.search(r"(?m)^\s*permissions\s*=.*$", text):
            text = re.sub(r"(?m)^\s*permissions\s*=.*$", line, text, count=1)
        elif re.search(r"(?m)^\[apk\]\s*$", text):
            text = re.sub(r"(?m)^(\[apk\]\s*)$", "\\1\n" + line, text, count=1)
        else:
            text = text.rstrip() + "\n\n[apk]\n" + line + "\n"
        toml.write_text(text, encoding="utf-8")
        return

    if cfg.exists():
        data = json.loads(cfg.read_text(encoding="utf-8"))
        data.setdefault("apk", {})["permissions"] = names
        cfg.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return

    utils.die("这个目录里没有 kiln.toml / kiln.json，没地方写。")

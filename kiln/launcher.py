"""各目标共用的启动器脚本生成。"""

from __future__ import annotations

from .project import Project

CHROMIUM_CANDIDATES = (
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "microsoft-edge",
    "microsoft-edge-stable",
    "brave-browser",
    "vivaldi-stable",
)

_BROWSER_LOOP = """for B in {browsers}; do
  if command -v "$B" >/dev/null 2>&1; then
    exec "$B" --app="$URL" --window-size={width},{height} \\
         --user-data-dir="$PROFILE" >/dev/null 2>&1
  fi
done
exec xdg-open "$URL"
"""


def shell_launcher(project: Project, app_dir_expr: str) -> str:
    """app_dir_expr 是一段 shell 表达式，例如 '"/opt/foo"' 或 '"$HERE/app"'。"""
    browsers = " ".join(CHROMIUM_CANDIDATES)
    profile = f'"${{XDG_CONFIG_HOME:-$HOME/.config}}/{project.slug}/browser"'

    if project.kind in ("html", "web"):
        return f"""#!/bin/sh
# 由 Kiln 生成：优先用 Chromium 系浏览器的“应用窗口”模式打开本地页面。
APP_DIR={app_dir_expr}
URL="file://$APP_DIR/{project.entry}"
PROFILE={profile}
""" + _BROWSER_LOOP.format(browsers=browsers, width=project.width, height=project.height)

    if project.kind in ("c", "cpp", "go"):
        return f"""#!/bin/sh
# 由 Kiln 生成：直接执行编译进去的程序，没有解释器这一层。
APP_DIR={app_dir_expr}
exec "$APP_DIR/{project.slug}" "$@"
"""

    if project.kind == "java":
        return f"""#!/bin/sh
# 由 Kiln 生成：用系统 JRE 跑 jar。
APP_DIR={app_dir_expr}
if ! command -v java >/dev/null 2>&1; then
  echo "这个应用需要 Java 运行时，请先安装：sudo apt install default-jre" >&2
  exit 1
fi
exec java -jar "$APP_DIR/app.jar" "$@"
"""

    if project.kind == "node":
        return f"""#!/bin/sh
# 由 Kiln 生成：用系统 Node 跑脚本。
APP_DIR={app_dir_expr}
if ! command -v node >/dev/null 2>&1; then
  echo "这个应用需要 Node.js，请先安装：sudo apt install nodejs" >&2
  exit 1
fi
exec node "$APP_DIR/{project.main}" "$@"
"""

    if project.kind == "php":
        # PHP 需要 HTTP 环境，起一个内置服务器再开窗口；脚本退出时顺手把服务杀掉。
        return f"""#!/bin/sh
# 由 Kiln 生成：php -S 起本地服务，浏览器以应用窗口打开。
APP_DIR={app_dir_expr}
PROFILE={profile}
PORT=$(( 20000 + ($$ % 20000) ))
if ! command -v php >/dev/null 2>&1; then
  echo "这个应用需要 PHP 运行时，请先安装：sudo apt install php-cli" >&2
  exit 1
fi
php -S "127.0.0.1:$PORT" -t "$APP_DIR" >/dev/null 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null' EXIT INT TERM
sleep 1
URL="http://127.0.0.1:$PORT/{project.entry if project.entry and project.entry != 'index.html' else ''}"
for B in {browsers}; do
  if command -v "$B" >/dev/null 2>&1; then
    "$B" --app="$URL" --window-size={project.width},{project.height} \\
         --user-data-dir="$PROFILE" >/dev/null 2>&1
    break
  fi
  B=""
done
if [ -z "$B" ]; then
  xdg-open "$URL" >/dev/null 2>&1
fi
wait $SERVER_PID
"""

    return f"""#!/bin/sh
# 由 Kiln 生成：用系统 Python 运行打包进去的脚本。
APP_DIR={app_dir_expr}
export PYTHONPATH="$APP_DIR${{PYTHONPATH:+:$PYTHONPATH}}"
cd "$APP_DIR" || exit 1
exec python3 "$APP_DIR/{project.main}" "$@"
"""


def windows_batch(project: Project) -> str:
    """便携包里的 Windows 启动器：不用编译，装上运行时就能跑。"""
    if project.kind in ("html", "web"):
        return (
            "@echo off\r\n"
            "rem 由 Kiln 生成：用 Edge 的应用窗口模式打开本地页面\r\n"
            'set "APP_DIR=%~dp0app"\r\n'
            f'start "" msedge --app="file:///%APP_DIR%\\{project.entry}" '
            f"--window-size={project.width},{project.height}\r\n"
        )
    if project.kind == "php":
        return (
            "@echo off\r\n"
            "rem 由 Kiln 生成：需要本机有 php.exe（PHP Windows 版）\r\n"
            'set "APP_DIR=%~dp0app"\r\n'
            'cd /d "%APP_DIR%"\r\n'
            "start \"\" http://127.0.0.1:8080/\r\n"
            "php -S 127.0.0.1:8080 -t \"%APP_DIR%\"\r\n"
        )
    if project.kind in ("c", "cpp", "go"):
        return (
            "@echo off\r\n"
            "rem 由 Kiln 生成：直接跑编译好的 exe\r\n"
            'set "APP_DIR=%~dp0app"\r\n'
            f'"%APP_DIR%\\{project.slug}.exe" %*\r\n'
        )
    if project.kind == "java":
        return (
            "@echo off\r\n"
            "rem 由 Kiln 生成：需要本机有 Java 运行时\r\n"
            'set "APP_DIR=%~dp0app"\r\n'
            'java -jar "%APP_DIR%\\app.jar" %*\r\n'
        )
    if project.kind == "node":
        return (
            "@echo off\r\n"
            "rem 由 Kiln 生成：需要本机有 Node.js\r\n"
            'set "APP_DIR=%~dp0app"\r\n'
            f'node "%APP_DIR%\\{project.main}" %*\r\n'
        )
    return (
        "@echo off\r\n"
        "rem 由 Kiln 生成：用系统 Python 运行脚本\r\n"
        'set "APP_DIR=%~dp0app"\r\n'
        f'python "%APP_DIR%\\{project.main}" %*\r\n'
    )

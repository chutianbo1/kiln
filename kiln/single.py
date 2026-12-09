"""Linux 单文件可执行包（.run）：一个文件，双击/一条命令就能跑。

做法和 AppImage 同源——把压缩的 AppDir 追加在 shell 头后面，运行时自解压到缓存目录。
区别是不需要 squashfs 和 AppImage runtime 二进制，因此任何 Linux 上都能生成。
"""

from __future__ import annotations

import gzip
import hashlib
import io
import shutil
import tarfile
from pathlib import Path

from . import payload, utils
from .launcher import shell_launcher
from . import langs
from .project import Project

MARKER = "__KILN_PAYLOAD_BELOW__"

STUB = """#!/bin/sh
# 由 Kiln 生成的自解压启动器
set -e
SELF="$0"
case "$SELF" in
  /*) ;;
  *) SELF="./$SELF" ;;
esac
LINE=$(awk '/^__KILN_PAYLOAD_BELOW__$/{{print NR + 1; exit}}' "$SELF")
if [ -z "$LINE" ]; then
  echo "这个包已经损坏（找不到载荷）。" >&2
  exit 1
fi
DEST="${{XDG_CACHE_HOME:-$HOME/.cache}}/kiln/{slug}-{version}"
if [ ! -x "$DEST/AppRun" ]; then
  mkdir -p "$DEST"
  tail -n +"$LINE" "$SELF" | tar xz -C "$DEST"
fi
exec "$DEST/AppRun" "$@"
__KILN_PAYLOAD_BELOW__
"""


def build_single(project: Project, out_dir: Path) -> dict:
    stage = out_dir / ".build" / f"{project.slug}-single"
    if stage.exists():
        shutil.rmtree(stage)
    app_dir = stage / "app"
    app_dir.mkdir(parents=True)

    utils.step("收集程序文件")
    payload.prepare(project, app_dir)
    if project.kind in langs.COMPILED or project.kind in langs.RUNTIME_KINDS:
        langs.stage(project, app_dir)

    app_run = stage / "AppRun"
    app_run.write_text(shell_launcher(project, '"$HERE/app"').replace(
        "APP_DIR=", 'HERE="$(cd "$(dirname "$0")" && pwd)"\nAPP_DIR=', 1
    ), encoding="utf-8")
    app_run.chmod(0o755)

    utils.step("压缩载荷")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for path in sorted(stage.rglob("*")):
            info = tar.gettarinfo(str(path), arcname=str(path.relative_to(stage)))
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = 0
            if info.isreg():
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
            else:
                tar.addfile(info)
    blob = gzip.compress(buf.getvalue(), 9, mtime=0)

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{project.slug}-{project.version}-x86_64.run"
    stub = STUB.format(slug=project.slug, version=project.version).encode("utf-8")
    with target.open("wb") as fh:
        fh.write(stub)
        fh.write(blob)
    target.chmod(0o755)

    # 只对 shell 头做语法检查（后面跟的是 gzip 二进制）
    if utils.which("sh"):
        tmp = out_dir / ".build" / "stub-check.sh"
        tmp.write_bytes(stub)
        check = utils.run(["sh", "-n", str(tmp)])
        if check.returncode != 0:
            utils.warn("自解压脚本语法检查没通过，产物可能不可用。")

    return {
        "target": "single",
        "path": target,
        "size": target.stat().st_size,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "note": "chmod +x 之后直接执行",
    }

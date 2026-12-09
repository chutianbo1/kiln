"""便携包：解压即用的目录（zip / tar.gz），不需要安装、不需要 root。"""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
import zipfile
from pathlib import Path

from . import payload, utils
from .launcher import shell_launcher, windows_batch
from . import langs
from .project import Project

FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def _stage(project: Project, stage: Path) -> Path:
    app_dir = stage / "app"
    app_dir.mkdir(parents=True, exist_ok=True)
    payload.prepare(project, app_dir)
    if project.kind in langs.COMPILED or project.kind in langs.RUNTIME_KINDS:
        langs.stage(project, app_dir)

    run_sh = stage / "run.sh"
    run_sh.write_text(shell_launcher(project, '"$HERE/app"').replace(
        "APP_DIR=", 'HERE="$(cd "$(dirname "$0")" && pwd)"\nAPP_DIR=', 1
    ), encoding="utf-8")
    run_sh.chmod(0o755)

    (stage / "run.cmd").write_text(windows_batch(project), encoding="utf-8", newline="")

    readme = stage / "README.txt"
    readme.write_text(
        f"{project.name} v{project.version}\n"
        f"{'=' * 34}\n\n"
        "Linux / macOS：\n    ./run.sh\n\n"
        "Windows：\n    双击 run.cmd（HTML 项目用系统 Edge，Python 项目需要已安装 Python 3）\n\n"
        f"由 Kiln 打包 · {project.homepage or 'kiln'}\n",
        encoding="utf-8",
    )
    return stage


def _zip(stage: Path, target: Path, root_name: str) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(stage.rglob("*")):
            if path.is_dir():
                continue
            arc = Path(root_name) / path.relative_to(stage)
            info = zipfile.ZipInfo(str(arc).replace(os.sep, "/"), FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if os.access(path, os.X_OK) else 0o644) << 16
            zf.writestr(info, path.read_bytes())


def _targz(stage: Path, target: Path, root_name: str) -> None:
    import gzip

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for path in sorted(stage.rglob("*")):
            info = tar.gettarinfo(str(path), arcname=f"{root_name}/{path.relative_to(stage)}")
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = 0
            if info.isreg():
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
            else:
                tar.addfile(info)
    target.write_bytes(gzip.compress(buf.getvalue(), 9, mtime=0))


def build_portable(project: Project, out_dir: Path, fmt: str = "zip") -> dict:
    stage = out_dir / ".build" / f"{project.slug}-portable"
    if stage.exists():
        import shutil

        shutil.rmtree(stage)
    _stage(project, stage)

    root_name = f"{project.slug}-{project.version}"
    utils.step(f"打包便携目录（{fmt}）")
    if fmt == "tar.gz":
        target = out_dir / f"{root_name}-portable.tar.gz"
        _targz(stage, target, root_name)
    else:
        fmt = "zip"
        target = out_dir / f"{root_name}-portable.zip"
        _zip(stage, target, root_name)

    return {
        "target": "portable",
        "format": fmt,
        "path": target,
        "size": target.stat().st_size,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }

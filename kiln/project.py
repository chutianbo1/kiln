"""项目描述文件（kiln.toml / kiln.json）的读取与校验。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import utils

CONFIG_NAMES = ("kiln.toml", "kiln.json")
KINDS = ("html", "python", "php", "web", "c", "cpp", "go", "java", "node")


@dataclass
class Project:
    root: Path
    name: str
    app_id: str
    version: str = "0.1.0"
    kind: str = "html"
    entry: str = "index.html"
    main: str = "main.py"
    source: str = ""
    archs: tuple = ()
    description: str = ""
    author: str = "Unknown <unknown@example.com>"
    homepage: str = ""
    license: str = "MIT"
    icon: str = ""
    width: int = 1100
    height: int = 720
    deb: dict = field(default_factory=dict)
    win: dict = field(default_factory=dict)
    apk: dict = field(default_factory=dict)
    lang: dict = field(default_factory=dict)

    # ------------------------------------------------------------ 派生属性
    @property
    def slug(self) -> str:
        return utils.slugify(self.name)

    @property
    def deb_name(self) -> str:
        return utils.deb_package_name(self.app_id, self.slug)

    @property
    def entry_path(self) -> Path:
        return self.root / self.entry

    @property
    def main_class(self) -> str:
        return str(self.lang.get("main_class") or "Main")

    @property
    def main_path(self) -> Path:
        return self.root / self.main

    @property
    def source_path(self) -> Path | None:
        if not self.source:
            return None
        return self.root / self.source

    @property
    def compiled(self) -> bool:
        return self.kind == "web" and bool(self.source)

    @property
    def icon_path(self) -> Path | None:
        if self.icon:
            p = self.root / self.icon
            if p.exists():
                return p
        for candidate in ("icon.png", "assets/icon.png", "static/icon.png"):
            p = self.root / candidate
            if p.exists():
                return p
        return None

    @property
    def summary(self) -> str:
        return self.description.strip().splitlines()[0] if self.description.strip() else self.name


def find_config(start: Path) -> Path | None:
    cur = start.resolve()
    for candidate in (cur, *cur.parents):
        for name in CONFIG_NAMES:
            cfg = candidate / name
            if cfg.exists():
                return cfg
    return None


def _read_raw(cfg: Path) -> dict:
    if cfg.suffix == ".json":
        return json.loads(cfg.read_text(encoding="utf-8"))
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:  # pragma: no cover
        utils.die("需要 Python 3.11+ 才能读取 kiln.toml；或者改用 kiln.json 配置文件。")
    with cfg.open("rb") as fh:
        return tomllib.load(fh)


def _default_main(kind: str) -> str:
    return {
        "php": "index.php",
        "c": "main.c",
        "cpp": "main.cpp",
        "go": "main.go",
        "java": "Main.java",
        "node": "main.js",
    }.get(kind, "main.py")


def load(start: Path | None = None) -> Project:
    cfg = find_config(start or Path.cwd())
    if cfg is None:
        utils.die("这里没有 kiln.toml / kiln.json。先运行 `kiln new 名字` 建一个项目吧。")

    raw = _read_raw(cfg)
    root = cfg.parent
    app = raw.get("app", {})
    if not isinstance(app, dict):
        utils.die("kiln.toml 的 [app] 段格式不对。")

    name = str(app.get("name") or root.name)
    kind = str(app.get("kind", "html")).lower()
    if kind not in KINDS:
        utils.die(f"kind 只能是 {' / '.join(KINDS)}，现在写的是 {kind!r}。")

    project = Project(
        root=root,
        name=name,
        app_id=str(app.get("id") or f"io.kiln.{utils.slugify(name)}"),
        version=str(app.get("version", "0.1.0")),
        kind=kind,
        entry=str(app.get("entry", "index.html")),
        main=str(app.get("main", _default_main(kind))),
        source=str(app.get("source", "")),
        archs=tuple(app.get("archs", []) or []),
        description=str(app.get("description", "")),
        author=str(app.get("author", "Unknown <unknown@example.com>")),
        homepage=str(app.get("homepage", "")),
        license=str(app.get("license", "MIT")),
        icon=str(app.get("icon", "")),
        width=int(app.get("width", 1100)),
        height=int(app.get("height", 720)),
        deb=dict(raw.get("deb", {})),
        win=dict(raw.get("win", {})),
        apk=dict(raw.get("apk", {})),
        lang=dict(raw.get("lang", {})),
    )
    validate(project)
    return project


def validate(p: Project) -> None:
    if p.kind in ("html", "php") and not p.entry_path.exists() and not p.main_path.exists():
        target = p.entry if p.kind == "html" else p.main
        utils.die(f"找不到入口文件 {target}（在 {p.root} 下）。")
    if p.kind in ("c", "cpp", "go", "java", "node") and not p.main_path.exists():
        utils.die(f"找不到源码 {p.main}（在 {p.root} 下）。")
    if p.kind == "python" and not p.main_path.exists():
        utils.die(f"找不到入口脚本 {p.main}（在 {p.root} 下）。")
    if p.kind == "web" and not p.compiled and not p.entry_path.exists():
        utils.die("web 项目要么设置 source（zip/7z/目录），要么项目里直接有入口页面。")
    if p.compiled and not p.source_path.exists():
        utils.die(f"找不到资源包 {p.source}（在 {p.root} 下）。")
    if "<" not in p.author or ">" not in p.author:
        utils.warn("author 建议写成 `名字 <邮箱>` 的形式，deb 的 Maintainer 字段需要它。")

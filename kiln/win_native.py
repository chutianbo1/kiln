"""Windows 原生 exe：用 MinGW 编一个 C++ 宿主，页面塞进 exe 资源段，界面靠系统里的 WebView2。

和 PyInstaller 那条路的区别：产物里没有 Python，没有几十兆的解释器，
一个 1 MB 出头的 exe 加一个 WebView2Loader.dll 就能跑。
Linux 上装了 mingw-w64 也能直接交叉编出来，不用开 Windows 机器。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import zipfile
from pathlib import Path

from . import payload, toolchain, utils
from .project import Project

HOST_CPP = r'''// Kiln 生成的原生 Windows 宿主：Win32 窗口 + Edge WebView2 + 内嵌资源
#include <windows.h>
#include <objbase.h>
#include <shlobj.h>
#include <string>
#include <functional>
#include <WebView2.h>

#include "assets.h"

static ICoreWebView2Controller* g_ctrl = nullptr;
static ICoreWebView2* g_web = nullptr;
static HWND g_hwnd = nullptr;

template <typename IFace>
struct Handler : IFace {
    LONG ref = 1;
    std::function<HRESULT(HRESULT, void*, void*)> fn;
    explicit Handler(std::function<HRESULT(HRESULT, void*, void*)> f) : fn(std::move(f)) {}

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = this;
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return (ULONG)InterlockedIncrement(&ref); }
    ULONG STDMETHODCALLTYPE Release() override {
        LONG n = InterlockedDecrement(&ref);
        if (n == 0) delete this;
        return (ULONG)n;
    }
};

struct EnvHandler : Handler<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler> {
    using Handler::Handler;
    HRESULT STDMETHODCALLTYPE Invoke(HRESULT hr, ICoreWebView2Environment* env) override {
        HRESULT r = fn(hr, env, nullptr);
        Release();
        return r;
    }
};

struct CtrlHandler : Handler<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler> {
    using Handler::Handler;
    HRESULT STDMETHODCALLTYPE Invoke(HRESULT hr, ICoreWebView2Controller* ctrl) override {
        HRESULT r = fn(hr, nullptr, ctrl);
        Release();
        return r;
    }
};

static std::wstring ExeDir() {
    wchar_t buf[MAX_PATH] = {0};
    GetModuleFileNameW(nullptr, buf, MAX_PATH);
    std::wstring p(buf);
    size_t pos = p.find_last_of(L"\\/");
    return pos == std::wstring::npos ? L"." : p.substr(0, pos);
}

static std::wstring DataDir() {
    wchar_t* base = nullptr;
    std::wstring dir;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr, &base))) {
        dir = std::wstring(base) + L"\\" APP_DIR_W L"\\site";
        CoTaskMemFree(base);
    } else {
        dir = ExeDir() + L"\\site";
    }
    return dir;
}

static void MakeDirs(const std::wstring& path) {
    std::wstring cur;
    for (size_t i = 0; i < path.size(); ++i) {
        cur += path[i];
        if (path[i] == L'\\' || path[i] == L'/') CreateDirectoryW(cur.c_str(), nullptr);
    }
    CreateDirectoryW(path.c_str(), nullptr);
}

static void WriteAsset(HMODULE mod, int id, const std::wstring& full) {
    HRSRC res = FindResourceW(mod, MAKEINTRESOURCEW(id), RT_RCDATA);
    if (!res) return;
    HGLOBAL h = LoadResource(mod, res);
    if (!h) return;
    void* data = LockResource(h);
    DWORD size = SizeofResource(mod, res);
    MakeDirs(full);
    HANDLE f = CreateFileW(full.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f == INVALID_HANDLE_VALUE) return;
    DWORD written = 0;
    WriteFile(f, data, size, &written, nullptr);
    CloseHandle(f);
}

static bool Unpack() {
    HMODULE mod = GetModuleHandleW(nullptr);
    std::wstring root = DataDir();
    for (int i = 0; i < ASSET_COUNT; ++i) {
        WriteAsset(mod, ASSETS[i].id, root + L"\\" + ASSETS[i].path);
    }
    return true;
}

static void ShowFallback(HWND owner) {
    MessageBoxW(owner,
        L"这台机器上没有 Edge WebView2 Runtime，界面起不来。\n"
        L"装一个就行，微软官方免费：\n"
        L"https://developer.microsoft.com/microsoft-edge/webview2/\n"
        L"Win10 1903 以后一般自带了，没有才需要装。",
        L"缺 WebView2 Runtime", MB_ICONWARNING);
}

static LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_SIZE:
        if (g_ctrl) {
            RECT rc;
            GetClientRect(hwnd, &rc);
            g_ctrl->put_Bounds(rc);
        }
        return 0;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    case WM_KEYDOWN:
        if (wp == VK_ESCAPE) DestroyWindow(hwnd);
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE, LPWSTR, int) {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    Unpack();

    WNDCLASSEXW wc = {sizeof(wc)};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = inst;
    wc.lpszClassName = L"KilnHost";
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    RegisterClassExW(&wc);

    RECT rc = {0, 0, APP_WIDTH, APP_HEIGHT};
    AdjustWindowRect(&rc, WS_OVERLAPPEDWINDOW, FALSE);
    g_hwnd = CreateWindowExW(0, L"KilnHost", APP_TITLE, WS_OVERLAPPEDWINDOW,
                             CW_USEDEFAULT, CW_USEDEFAULT,
                             rc.right - rc.left, rc.bottom - rc.top,
                             nullptr, nullptr, inst, nullptr);
    if (!g_hwnd) return 1;
    ShowWindow(g_hwnd, SW_SHOW);

    std::wstring loader_path = ExeDir() + L"\\WebView2Loader.dll";
    HMODULE loader = LoadLibraryW(loader_path.c_str());
    if (!loader) {
        ShowFallback(g_hwnd);
        return 2;
    }
    typedef HRESULT (STDAPICALLTYPE *CreateEnvFn)(
        PCWSTR, PCWSTR, ICoreWebView2EnvironmentOptions*,
        ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler*);
    auto create_env = (CreateEnvFn)GetProcAddress(loader, "CreateCoreWebView2EnvironmentWithOptions");
    if (!create_env) {
        ShowFallback(g_hwnd);
        return 3;
    }

    std::wstring user_data = DataDir() + L"\\wv2";
    MakeDirs(user_data);

    auto on_env = [](HRESULT hr, void* p, void*) -> HRESULT {
        if (FAILED(hr) || !p) {
            ShowFallback(g_hwnd);
            return hr;
        }
        auto env = static_cast<ICoreWebView2Environment*>(p);
        auto* handler = new CtrlHandler([](HRESULT hr2, void*, void* c) -> HRESULT {
            if (FAILED(hr2) || !c) {
                ShowFallback(g_hwnd);
                return hr2;
            }
            g_ctrl = static_cast<ICoreWebView2Controller*>(c);
            g_ctrl->AddRef();
            g_ctrl->get_CoreWebView2(&g_web);
            RECT rc2;
            GetClientRect(g_hwnd, &rc2);
            g_ctrl->put_Bounds(rc2);
            if (g_web) {
                std::wstring url = L"file:///" + DataDir() + L"/" APP_ENTRY_W;
                for (auto& ch : url) if (ch == L'\\') ch = L'/';
                g_web->Navigate(url.c_str());
            }
            return S_OK;
        });
        handler->AddRef();
        HRESULT r = env->CreateCoreWebView2Controller(g_hwnd, handler);
        handler->Release();
        return r;
    };

    auto* env_handler = new EnvHandler(on_env);
    env_handler->AddRef();
    HRESULT hr = create_env(nullptr, user_data.c_str(), nullptr, env_handler);
    env_handler->Release();
    if (FAILED(hr)) {
        ShowFallback(g_hwnd);
        return 4;
    }

    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0)) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    if (g_web) g_web->Release();
    if (g_ctrl) g_ctrl->Release();
    return 0;
}
'''

MANIFEST = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="{slug}" version="{version}.0.0" processorArchitecture="amd64"/>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
    </windowsSettings>
  </application>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}}"/>
    </application>
  </compatibility>
</assembly>
'''


def _tool(name: str) -> str:
    for prefix in ("x86_64-w64-mingw32-", ""):
        found = utils.which(prefix + name)
        if found:
            return found
    utils.die(
        f"找不到 {name}。原生 Windows 构建要 MinGW-w64：\n"
        "      Linux:  sudo apt install -y mingw-w64\n"
        "      macOS:  brew install mingw-w64\n"
        "      Windows: winget install -e --id MartinStorsjo.LLVM-MinGW\n"
        "      或者 kiln toolchain doctor 看看缺哪样"
    )
    return name


def _webview2_dirs() -> tuple[Path, Path]:
    env = os.environ
    inc = env.get("WEBVIEW2_INCLUDE")
    dll = env.get("WEBVIEW2_DLL_DIR")
    root = Path(env.get("KILN_HOME", Path.home() / ".kiln")) / "toolchains" / "webview2"
    inc_path = Path(inc) if inc else root / "build" / "native" / "include"
    dll_path = Path(dll) if dll else root / "build" / "native" / "x64"
    if not (inc_path / "WebView2.h").exists():
        utils.die(
            "没找到 WebView2 的头文件。原生 Windows 宿主得靠它调 Edge 内核：\n"
            "      kiln toolchain install webview2      # 30 MB 左右，微软官方包"
        )
    return inc_path, dll_path


def build_native_win(project: Project, out_dir: Path, dry_run: bool = False) -> dict:
    cxx = _tool("g++")
    windres = _tool("windres")
    include_dir, loader_dir = _webview2_dirs()

    work = out_dir / ".build" / f"{project.slug}-win-native"
    if work.exists() and not dry_run:
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    utils.step("铺页面到资源目录")
    payload_dir = work / "site"
    payload.prepare(project, payload_dir)

    utils.step("生成宿主代码与资源清单")
    (work / "host.cpp").write_text(HOST_CPP, encoding="utf-8")

    files = sorted(p for p in payload_dir.rglob("*") if p.is_file())
    rc = []
    header_lines = [
        "// 由 Kiln 生成：资源编号 → 包内路径",
        "#pragma once",
        "struct AssetEntry { int id; const wchar_t* path; };",
    ]
    entries = []
    for index, path in enumerate(files, start=101):
        rc.append(f'{index} RCDATA "{path.as_posix()}"')
        entries.append(f'    {{{index}, L"{path.relative_to(payload_dir).as_posix()}"}},')
    if not files:
        utils.die("页面是空的，没什么可打包的")
    rc.append('1 24 "app.manifest"')
    header_lines += ["", "static const AssetEntry ASSETS[] = {", *entries, "};",
                     f"static const int ASSET_COUNT = {len(files)};"]
    (work / "assets.h").write_text("\n".join(header_lines) + "\n", encoding="utf-8")
    (work / "resources.rc").write_text("\n".join(rc) + "\n", encoding="utf-8")
    (work / "app.manifest").write_text(
        MANIFEST.format(slug=project.slug, version=project.version), encoding="utf-8"
    )

    defines = [
        f'-DAPP_TITLE=L"{project.name.replace(chr(34), "")}"',
        f'-DAPP_WIDTH={project.width}',
        f'-DAPP_HEIGHT={project.height}',
        f'-DAPP_ENTRY_W=L"{project.entry}"',
        f'-DAPP_DIR_W=L"{project.slug}"',
    ]

    dist = out_dir / "win"
    dist.mkdir(parents=True, exist_ok=True)
    exe = dist / f"{project.slug}.exe"

    utils.step("windres（资源编译）")
    utils.debug(" ".join([windres, "-I", str(work)]))
    if not dry_run:
        proc = utils.run([windres, "-I", str(work), str(work / "resources.rc"),
                          "-O", "coff", "-o", str(work / "res.o")], cwd=work)
        if proc.returncode != 0:
            utils.die("资源编译失败：\n" + (proc.stdout or "")[-800:])

    utils.step("g++（编译并链接 exe）")
    cmd = [cxx, "-std=c++17", "-O2", "-s", "-municode", "-mwindows",
           "-DUNICODE", "-D_UNICODE", *defines,
           "-I", str(include_dir), str(work / "host.cpp"), str(work / "res.o"),
           "-o", str(exe),
           "-lole32", "-loleaut32", "-lshlwapi", "-luuid", "-lcomctl32",
           "-static-libgcc", "-static-libstdc++"]
    utils.debug(" ".join(cmd))
    if dry_run:
        print("    " + " ".join(cmd))
        return {"target": "win", "engine": "native", "path": exe, "dry_run": True,
                "next": "去掉 --win-dry 真跑"}

    proc = utils.run(cmd, cwd=work)
    if proc.returncode != 0:
        utils.die("编译失败：\n" + (proc.stdout or "")[-1200:])

    loader = loader_dir / "WebView2Loader.dll"
    if loader.exists():
        shutil.copy2(loader, dist / "WebView2Loader.dll")
    else:
        utils.warn(
            "没找到 WebView2Loader.dll，exe 旁边缺这个文件跑不起来。\n"
            "      补一下：kiln toolchain install webview2"
        )

    utils.step("打成 zip（exe + Loader）")
    bundle = dist / f"{project.slug}-{project.version}-win-x64.zip"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in dist.iterdir():
            if item.is_file() and item != bundle:
                zf.write(item, item.name)

    return {
        "target": "win",
        "engine": "native",
        "path": bundle,
        "size": bundle.stat().st_size,
        "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "arch": "x64",
        "next": f"把 {bundle.name} 解压，双击 {project.slug}.exe",
    }

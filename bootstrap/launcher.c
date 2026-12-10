/*
 * kiln.exe —— 给完全不懂的人的启动器
 *
 * 双击它，它会自己把 Python 拉到本机，把 Kiln 解开，然后弹一个菜单。
 * 不需要装 Python，不需要配环境变量，不需要命令行基础。
 *
 * 想直接给参数也行：
 *     kiln.exe build -t apk
 *     kiln.exe doctor
 *
 * 编译：见同目录 build.py，或者自己用 MinGW：
 *     gcc -O2 -o kiln.exe launcher.c -lole32
 *
 * 这个文件只有一个原则：出错就说人话，告诉人下一步点哪儿。
 */

#define _CRT_SECURE_NO_WARNINGS
/* 关掉 mingw 的 ISO printf 兼容层：让 wprintf 的 %s 按 Windows 习惯吃宽字符串 */
#define __USE_MINGW_ANSI_STDIO 0
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#include <fcntl.h>
#include <io.h>

#include "kiln_zip.h"   /* KILN_ZIP[] / KILN_ZIP_LEN，构建时由 build.py 生成 */

#define KILN_VERSION   L"0.9.0"
#define KILN_VERSION_A "0.9.0"   /* 写进文件用，UTF-8 */
#define PY_VER         L"3.12.8"
#define PY_TAG         L"312"          /* python312._pth / python312.zip */

static wchar_t g_home[MAX_PATH];    /* %LOCALAPPDATA%\Kiln */
static wchar_t g_pydir[MAX_PATH];   /* ...\python */
static wchar_t g_pyexe[MAX_PATH];   /* ...\python\python.exe */
static wchar_t g_appdir[MAX_PATH];  /* ...\app  —— kiln 源码在这儿 */
static wchar_t g_tmp[MAX_PATH];     /* %TEMP% */
static wchar_t g_ps1[MAX_PATH];     /* 临时 ps1 脚本 */

/* ---------- 说人话的输出 ---------- */

static void say(const wchar_t *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vfwprintf(stdout, fmt, ap);
    va_end(ap);
    fflush(stdout);
}

static void pause_exit(int code)
{
    /* 双击进来的窗口，跑完就关会看不见结果 */
    say(L"\n按回车关掉这个窗口…");
    wchar_t buf[8];
    DWORD n = 0;
    ReadConsoleW(GetStdHandle(STD_INPUT_HANDLE), buf, 4, &n, NULL);
    exit(code);
}

/* ---------- 路径小工具 ---------- */

static void joinw(wchar_t *dst, const wchar_t *a, const wchar_t *b)
{
    if (a[0] && a[wcslen(a) - 1] == L'\\')
        _snwprintf(dst, MAX_PATH, L"%s%s", a, b);
    else
        _snwprintf(dst, MAX_PATH, L"%s\\%s", a, b);
}

static BOOL exists(const wchar_t *p)
{
    DWORD a = GetFileAttributesW(p);
    return a != INVALID_FILE_ATTRIBUTES;
}

static void ensure_dir(const wchar_t *p)
{
    CreateDirectoryW(p, NULL);
}

/* 读整个小文件，返回字节数；失败返回 -1 */
static long read_file(const wchar_t *path, char *buf, long cap)
{
    FILE *f = _wfopen(path, L"rb");
    if (!f) return -1;
    long n = (long)fread(buf, 1, (size_t)(cap - 1), f);
    fclose(f);
    buf[n] = 0;
    return n;
}

static BOOL write_file(const wchar_t *path, const void *data, unsigned long len)
{
    FILE *f = _wfopen(path, L"wb");
    if (!f) return FALSE;
    size_t w = fwrite(data, 1, len, f);
    fclose(f);
    return w == len;
}

/* ---------- 跑一个程序，返回退出码 ---------- */

static int run_wait(const wchar_t *exe, wchar_t *cmdline, const wchar_t *cwd)
{
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessW(exe, cmdline, NULL, NULL, TRUE, 0, NULL, cwd, &si, &pi)) {
        say(L"[x] 起不动：%s（错误码 %lu）\n", exe, GetLastError());
        return -1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return (int)code;
}

/* 跑一个程序并把它的输出抓回来（用来判断系统里有没有能用的 Python） */
static int run_capture(const wchar_t *exe, wchar_t *cmdline, char *out, long cap)
{
    wchar_t tmpf[MAX_PATH];
    GetTempPathW(MAX_PATH, tmpf);
    wcscat(tmpf, L"kiln_probe.txt");

    SECURITY_ATTRIBUTES sa;
    sa.nLength = sizeof(sa);
    sa.lpSecurityDescriptor = NULL;
    sa.bInheritHandle = TRUE;

    HANDLE hf = CreateFileW(tmpf, GENERIC_WRITE, FILE_SHARE_READ, &sa,
                            CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (hf == INVALID_HANDLE_VALUE) return -1;

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdOutput = hf;
    si.hStdError = hf;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    ZeroMemory(&pi, sizeof(pi));

    BOOL ok = CreateProcessW(exe, cmdline, NULL, NULL, TRUE,
                             CREATE_NO_WINDOW, NULL, NULL, &si, &pi);
    int rc = -1;
    if (ok) {
        WaitForSingleObject(pi.hProcess, 15000);
        DWORD code = 1;
        GetExitCodeProcess(pi.hProcess, &code);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
        rc = (int)code;
    }
    CloseHandle(hf);
    if (!ok) return -1;
    if (read_file(tmpf, out, cap) < 0) return -1;
    DeleteFileW(tmpf);
    return rc;
}

/* ---------- PowerShell 脚本（下载 / 解压） ----------
 * 为什么绕一层 PowerShell：
 *   1) 系统自带，不用额外依赖；
 *   2) 它认 UTF-16/Unicode 路径，用户名是中文也不会翻车；
 *   3) C 里自己写 HTTP + zip 解包要多三四百行，还容易踩代理的坑。
 */

static const char *PS1 =
"param([string]$Action,[string]$Url,[string]$Src,[string]$Dest,[string]$Kind)\r\n"
"$ErrorActionPreference='Stop'\r\n"
"try{[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12}catch{}\r\n"
"try{[Net.ServicePointManager]::Expect100Continue=$false}catch{}\r\n"
"function Fail($m){[Console]::Error.WriteLine($m);exit 3}\r\n"
"if($Action -eq 'download'){\r\n"
"  $urls=$Url -split '\\|';\r\n"
"  $ok=$false;\r\n"
"  foreach($u in $urls){\r\n"
"    if(-not $u){continue}\r\n"
"    try{\r\n"
"      Write-Host ('    ' + $u)\r\n"
"      $wc=New-Object Net.WebClient;\r\n"
"      $wc.Headers.Add('User-Agent','Kiln/' + $env:KILN_VER);\r\n"
"      $wc.Proxy=[Net.WebRequest]::GetSystemWebProxy();\r\n"
"      $wc.Proxy.Credentials=[Net.CredentialCache]::DefaultCredentials;\r\n"
"      $wc.DownloadFile($u,$Src);\r\n"
"      if($Kind -eq 'zip'){\r\n"
"        $fs=[IO.File]::OpenRead($Src);$b=New-Object byte[] 4;$null=$fs.Read($b,0,4);$fs.Close();\r\n"
"        if(-not($b[0] -eq 0x50 -and $b[1] -eq 0x4B)){Remove-Item $Src -Force -ErrorAction SilentlyContinue;continue}\r\n"
"      }\r\n"
"      $ok=$true;break\r\n"
"    }catch{}\r\n"
"  }\r\n"
"  if(-not $ok){Fail 'all urls failed'}\r\n"
"  exit 0\r\n"
"}\r\n"
"if($Action -eq 'unzip'){\r\n"
"  if(Test-Path $Dest){Remove-Item $Dest -Recurse -Force -ErrorAction SilentlyContinue}\r\n"
"  New-Item -ItemType Directory -Path $Dest -Force | Out-Null\r\n"
"  Expand-Archive -LiteralPath $Src -DestinationPath $Dest -Force\r\n"
"  exit 0\r\n"
"}\r\n"
"exit 9\r\n";

static void prepare_ps1(void)
{
    if (g_ps1[0]) return;
    joinw(g_ps1, g_tmp, L"kiln_helper.ps1");
    write_file(g_ps1, PS1, (unsigned long)strlen(PS1));
}

/* 调用 PS1：action + 三个参数 */
static int ps(const wchar_t *action, const wchar_t *url,
              const wchar_t *src, const wchar_t *dest, const wchar_t *kind)
{
    prepare_ps1();

    wchar_t cmd[4096];
    _snwprintf(cmd, 4096,
        L"powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%s\" "
        L"-Action %s -Url \"%s\" -Src \"%s\" -Dest \"%s\" -Kind %s",
        g_ps1, action, url ? url : L"", src ? src : L"", dest ? dest : L"",
        kind ? kind : L"any");

    wchar_t exe[MAX_PATH];
    GetSystemDirectoryW(exe, MAX_PATH);
    wcscat(exe, L"\\WindowsPowerShell\\v1.0\\powershell.exe");
    return run_wait(exe, cmd, NULL);
}

/* ---------- 找本机已经有的 Python ---------- */

/* 返回 1 表示能用（3.11 及以上），并把可执行文件路径写进 out */
static int detect_system_python(wchar_t *out)
{
    const wchar_t *cands[2][2] = {
        { L"py.exe",   L"-3" },
        { L"python.exe", L"" },
    };
    for (int i = 0; i < 2; i++) {
        wchar_t exe[MAX_PATH];
        DWORD n = SearchPathW(NULL, cands[i][0], NULL, MAX_PATH, exe, NULL);
        if (!n) continue;
        if (wcsstr(exe, L"WindowsApps")) continue;   /* 商店占位符，别点，点了跳商店 */

        wchar_t cmd[1024];
        _snwprintf(cmd, 1024,
            L"\"%s\" %s -c \"import sys;sys.stdout.write('%%d.%%d'%%sys.version_info[:2])\"",
            exe, cands[i][1]);

        char buf[64] = {0};
        if (run_capture(exe, cmd, buf, sizeof(buf)) != 0) continue;

        int maj = 0, min = 0;
        if (sscanf(buf, "%d.%d", &maj, &min) != 2) continue;
        if (maj > 3 || (maj == 3 && min >= 11)) {
            wcscpy(out, exe);
            return 1;
        }
    }
    return 0;
}

/* ---------- 装 Python（嵌入版，11MB，免安装不出现在"添加删除程序"里） ---------- */

static int download_python(void)
{
    wchar_t zip[MAX_PATH];
    joinw(zip, g_tmp, L"python_embed.zip");

    BOOL arm = FALSE;
    wchar_t arch[64];
    if (GetEnvironmentVariableW(L"PROCESSOR_ARCHITECTURE", arch, 64))
        if (wcsstr(arch, L"ARM64")) arm = TRUE;

    wchar_t urls[2048];
    _snwprintf(urls, 2048,
        L"https://mirrors.huaweicloud.com/python/%s/python-%s-embed-%s.zip|"
        L"https://cdn.npmmirror.com/binaries/python/%s/python-%s-embed-%s.zip|"
        L"https://www.python.org/ftp/python/%s/python-%s-embed-%s.zip",
        PY_VER, PY_VER, arm ? L"arm64" : L"amd64",
        PY_VER, PY_VER, arm ? L"arm64" : L"amd64",
        PY_VER, PY_VER, arm ? L"arm64" : L"amd64");

    say(L"\n[1/2] 本机没有能用的 Python，要下一个（约 11 MB，%s 版）\n",
        arm ? L"ARM64" : L"64 位");
    say(L"      国内源优先，下不动会自动换下一个。\n");
    say(L"      卡住超过一分钟，八成是没开魔法，或者开了但 PowerShell 没走它。\n\n");

    if (ps(L"download", urls, zip, NULL, L"zip") != 0) {
        say(L"\n[x] 三个源都没下下来。可以自己下好这个文件：\n");
        say(L"    %s\n", urls);
        say(L"    存成 %s ，再双击 kiln.exe 一次就好。\n", zip);
        return 0;
    }
    say(L"\n[2/2] 解开…\n");
    if (ps(L"unzip", NULL, zip, g_pydir, NULL) != 0) {
        say(L"[x] 解压失败。杀毒软件可能拦了，加个白名单再试。\n");
        return 0;
    }
    DeleteFileW(zip);
    return 1;
}

/* 把 ..\app 塞进 python312._pth —— 不塞的话 python -m kiln 找不到模块 */
static void fix_pth(void)
{
    wchar_t pth[MAX_PATH];
    _snwprintf(pth, MAX_PATH, L"%s\\python%s._pth", g_pydir, PY_TAG);

    char buf[4096];
    long n = read_file(pth, buf, sizeof(buf));
    if (n < 0) return;

    if (strstr(buf, "..\\app")) return;   /* 已经加过了 */

    if (n == 0) { buf[n++] = 0; }
    if (n > 0 && buf[n - 1] != '\n') {
        buf[n++] = '\r';
        buf[n++] = '\n';
    }
    const char *extra = "..\\app\r\nLib\\site-packages\r\nimport site\r\n";
    long el = (long)strlen(extra);
    if (n + el < (long)sizeof(buf)) {
        memcpy(buf + n, extra, (size_t)el);
        n += el;
        write_file(pth, buf, (unsigned long)n);
    }
}

static int ensure_python(int quiet)
{
    if (exists(g_pyexe)) return 1;

    if (!quiet) say(L"第一次运行，得先准备一下运行环境。\n");

    wchar_t sys_py[MAX_PATH] = {0};
    if (detect_system_python(sys_py)) {
        if (!quiet) say(L"[好] 你机器上已经有能用的 Python：%s\n     那就直接用它，省 11 MB 流量。\n", sys_py);
        wcscpy(g_pyexe, sys_py);
        return 1;
    }

    if (!download_python()) return 0;
    fix_pth();
    if (!exists(g_pyexe)) {
        say(L"[x] 解压完了但没找到 python.exe，目录可能是空的：%s\n", g_pydir);
        return 0;
    }
    return 1;
}

/* ---------- 拆内嵌的 kiln 源码 ---------- */

static int ensure_app(void)
{
    wchar_t mark[MAX_PATH];
    joinw(mark, g_appdir, L".kiln_version");

    char cur[64] = {0};
    if (read_file(mark, cur, sizeof(cur)) > 0 && strcmp(cur, KILN_VERSION_A) == 0)
        return 1;

    say(L"解开 Kiln 本体（%lu KB）…\n", (unsigned long)(KILN_ZIP_LEN / 1024));

    wchar_t zip[MAX_PATH];
    joinw(zip, g_tmp, L"kiln_app.zip");
    if (!write_file(zip, KILN_ZIP, KILN_ZIP_LEN)) {
        say(L"[x] 写不进临时目录：%s\n", zip);
        return 0;
    }

    if (ps(L"unzip", NULL, zip, g_appdir, NULL) != 0) {
        say(L"[x] 解压失败。可能是杀毒软件把 kiln 的脚本当可疑文件了。\n");
        return 0;
    }
    DeleteFileW(zip);

    write_file(mark, KILN_VERSION_A, (unsigned long)strlen(KILN_VERSION_A));
    return 1;
}

/* ---------- 调 kiln ---------- */

static int call_kiln(const wchar_t *args, const wchar_t *cwd)
{
    /* 系统 python 走 -m kiln 需要 PYTHONPATH；嵌入版的 _pth 已经写死，无所谓 */
    wchar_t oldpath[4096] = {0};
    DWORD n = GetEnvironmentVariableW(L"PYTHONPATH", oldpath, 4096);

    wchar_t newpath[4096];
    if (n && n < 4096)
        _snwprintf(newpath, 4096, L"%s;%s", g_appdir, oldpath);
    else
        wcscpy(newpath, g_appdir);
    SetEnvironmentVariableW(L"PYTHONPATH", newpath);

    wchar_t cmd[8192];
    _snwprintf(cmd, 8192, L"\"%s\" -m kiln %s", g_pyexe, args ? args : L"");

    int rc = run_wait(g_pyexe, cmd, cwd);

    if (n) SetEnvironmentVariableW(L"PYTHONPATH", oldpath);
    else SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    return rc;
}

static void ask(const wchar_t *prompt, wchar_t *buf, int cap)
{
    say(L"%s", prompt);
    DWORD n = 0;
    if (!ReadConsoleW(GetStdHandle(STD_INPUT_HANDLE), buf, (DWORD)cap - 1, &n, NULL))
        buf[0] = 0;
    else {
        buf[n] = 0;
        while (n > 0 && (buf[n - 1] == L'\r' || buf[n - 1] == L'\n' || buf[n - 1] == L' '))
            buf[--n] = 0;
    }
}

static void menu(void)
{
    for (;;) {
        say(L"\n");
        say(L"  ╔══════════════════════════════════════════════════╗\n");
        say(L"  ║  Kiln %-8s 网页/脚本 → APK · exe · deb        ║\n", KILN_VERSION);
        say(L"  ╚══════════════════════════════════════════════════╝\n");
        wchar_t cwd[MAX_PATH];
        GetCurrentDirectoryW(MAX_PATH, cwd);
        say(L"  当前目录：%s\n", cwd);
        say(L"\n");
        say(L"   1  把当前这个文件夹打包（最常用）\n");
        say(L"   2  新建一个项目\n");
        say(L"   3  检查环境（缺什么告诉你）\n");
        say(L"   4  列出全部命令\n");
        say(L"   5  装可选项：pip + PyInstaller（出 Windows exe 时要用）\n");
        say(L"   6  装安卓那套官方构建工具（约 320 MB，要先开魔法）\n");
        say(L"   7  换个目录\n");
        say(L"   0  退出\n");
        say(L"\n");

        wchar_t in[16];
        ask(L"  选一个数字，回车：", in, 16);

        if (in[0] == L'0') return;

        if (in[0] == L'1') {
            wchar_t t[64];
            ask(L"  要打成什么？（apk / exe / deb / all，直接回车 = apk）：", t, 64);
            wchar_t target[32];
            if (!t[0]) wcscpy(target, L"apk");
            else wcscpy(target, t);
            wchar_t args[256];
            _snwprintf(args, 256, L"build -t %s", target);
            GetCurrentDirectoryW(MAX_PATH, cwd);
            call_kiln(args, cwd);
            say(L"\n  [完成] 产物在 %s\\dist 下面。\n", cwd);
            continue;
        }
        if (in[0] == L'2') {
            call_kiln(L"new", NULL);   /* new 自己会问名字和类型 */
            continue;
        }
        if (in[0] == L'3') {
            call_kiln(L"doctor", NULL);
            say(L"\n  上面写着 [x] 的，就是还缺的。缺安卓那套就打：kiln toolchain install android-sdk\n");
            say(L"  （装那个要开魔法，不然下到一半会断）\n");
            continue;
        }
        if (in[0] == L'4') {
            call_kiln(L"--help", NULL);
            say(L"\n  常用几条：\n");
            say(L"    kiln new 我的应用          新建\n");
            say(L"    kiln build -t apk          打成安卓安装包\n");
            say(L"    kiln build -t exe          打成 Windows 程序\n");
            say(L"    kiln build -t all          全打一遍\n");
            say(L"    kiln perms -i              一个个问你要不要某项权限\n");
            say(L"    kiln toolchain list        看能下哪些官方构建工具\n");
            continue;
        }
        if (in[0] == L'5') {
            wchar_t zip[MAX_PATH];
            joinw(zip, g_tmp, L"get-pip.py");
            say(L"\n  下 get-pip.py…\n");
            if (ps(L"download",
                   L"https://bootstrap.pypa.io/get-pip.py|"
                   L"https://mirrors.aliyun.com/pypi/get-pip.py",
                   zip, NULL, L"any") == 0) {
                wchar_t cmd[1024];
                _snwprintf(cmd, 1024, L"\"%s\" \"%s\" --no-warn-script-location", g_pyexe, zip);
                run_wait(g_pyexe, cmd, NULL);
                say(L"\n  装 PyInstaller…（走清华源，国内快）\n");
                _snwprintf(cmd, 1024,
                    L"\"%s\" -m pip install -U pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple",
                    g_pyexe);
                run_wait(g_pyexe, cmd, NULL);
                say(L"\n  [完成] 现在 build -t exe 能真出 Windows 程序了。\n");
            } else {
                say(L"  [x] 没下下来。手动下：https://bootstrap.pypa.io/get-pip.py\n");
            }
            continue;
        }
        if (in[0] == L'6') {
            say(L"\n  这个是 Google 官方的 SDK，GitHub 上那些打包工具都得靠它。\n");
            say(L"  下之前先确认：魔法开了，而且是全局 / TUN 模式。\n");
            say(L"  只代理浏览器的话，kiln 走的是命令行，照样下不动。\n\n");
            wchar_t y[8];
            ask(L"  继续？（y 继续，其它键返回）：", y, 8);
            if (y[0] == L'y' || y[0] == L'Y') {
                call_kiln(L"toolchain install android-sdk", NULL);
                call_kiln(L"toolchain install jdk17", NULL);
                say(L"\n  装完跑一次 3（检查环境），看看齐了没。\n");
            }
            continue;
        }
        if (in[0] == L'7') {
            wchar_t d[MAX_PATH];
            ask(L"  输入目录（例如 D:\\code\\我的项目）：", d, MAX_PATH);
            if (d[0]) {
                if (!SetCurrentDirectoryW(d))
                    say(L"  进不去这个目录，检查一下路径。\n");
            }
            continue;
        }
        say(L"  没这个选项，再选一次。\n");
    }
}

int main(void)
{
    /* 宽字符直接走控制台 API，中文和表情符号都不会乱码 */
    _setmode(_fileno(stdout), _O_U16TEXT);
    SetConsoleTitleW(L"Kiln · 打包工具");

    /* 目录 */
    if (!GetEnvironmentVariableW(L"LOCALAPPDATA", g_home, MAX_PATH)) {
        wcscpy(g_home, L"C:\\Kiln");
    }
    wcscat(g_home, L"\\Kiln");
    ensure_dir(g_home);
    joinw(g_pydir, g_home, L"python");
    joinw(g_pyexe, g_pydir, L"python.exe");
    joinw(g_appdir, g_home, L"app");
    GetTempPathW(MAX_PATH, g_tmp);

    SetEnvironmentVariableW(L"KILN_VER", KILN_VERSION);

    /* 参数直接透传：kiln.exe build -t apk */
    int argc = 0;
    LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);

    if (argc > 1) {
        wchar_t args[4096] = {0};
        for (int i = 1; i < argc; i++) {
            if (i > 1) wcscat(args, L" ");
            if (wcschr(argv[i], L' ')) wcscat(args, L"\"");
            wcscat(args, argv[i]);
            if (wcschr(argv[i], L' ')) wcscat(args, L"\"");
        }
        if (!ensure_python(1) || !ensure_app()) pause_exit(1);
        int rc = call_kiln(args, NULL);
        LocalFree(argv);
        return rc;
    }
    LocalFree(argv);

    say(L"\n  Kiln —— 把网页、脚本、Python 项目打成能直接装的东西。\n");
    say(L"  第一次跑会自己准备好环境，之后秒开。\n");

    if (!ensure_python(0)) pause_exit(1);
    if (!ensure_app()) pause_exit(1);

    menu();
    return 0;
}

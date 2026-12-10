@echo off
chcp 65001 >nul 2>&1
setlocal EnableExtensions EnableDelayedExpansion
title Kiln
set "VER=0.9.0"
set "PVER=3.12.8"
set "TAG=312"
set "HOME=%LOCALAPPDATA%\Kiln"
if not defined HOME set "HOME=%USERPROFILE%\Kiln"
set "PYDIR=%HOME%\python"
set "APP=%HOME%\app"

echo.
echo   ============================================================
echo    Kiln %VER%    网页 / 脚本 / 程序  →  APK  exe  deb
echo   ============================================================
echo.

rem ------------------------------------------------------------------
rem  1. 找 Kiln 本体：优先用旁边的源码，其次用旁边的 zip
rem ------------------------------------------------------------------
if exist "%~dp0..\kiln\cli.py" (
    set "APP=%~dp0.."
    goto app_ok
)

set "ZIPSRC="
if exist "%~dp0kiln_app.zip" set "ZIPSRC=%~dp0kiln_app.zip"
if not defined ZIPSRC if exist "%~dp0..\kiln_app.zip" set "ZIPSRC=%~dp0..\kiln_app.zip"

if exist "%APP%\kiln\cli.py" goto app_ok
if not defined ZIPSRC goto no_app

echo   解开 Kiln 本体...
if not exist "%HOME%" mkdir "%HOME%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "if(Test-Path '%APP%'){Remove-Item '%APP%' -Recurse -Force -ErrorAction SilentlyContinue};New-Item -ItemType Directory '%APP%' -Force | Out-Null;Expand-Archive -LiteralPath '%ZIPSRC%' -DestinationPath '%APP%' -Force" >nul 2>&1
if not exist "%APP%\kiln\cli.py" goto no_app

:app_ok

rem ------------------------------------------------------------------
rem  2. 找 Python：本地已装的下次直接用，没有就借系统的，再没有就下一个
rem ------------------------------------------------------------------
set "PY="
if exist "%PYDIR%\python.exe" set PY="%PYDIR%\python.exe"
if defined PY goto py_ok

py -3 -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    echo   [好] 用你机器上的 Python（要 3.11 以上）
    goto py_ok
)

python -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
    echo   [好] 用你机器上的 Python（要 3.11 以上）
    goto py_ok
)

echo   本机没有能用的 Python，下一个免安装的（约 11 MB）。
echo   国内源优先，下不动会自动换。卡住超过一分钟，八成是魔法没开对——
echo   只代理浏览器不算，命令行不走浏览器那套设置。
echo.
set "Z=%TEMP%\kiln_py.zip"
if exist "%Z%" del /q "%Z%" >nul 2>&1

call :dl "https://mirrors.huaweicloud.com/python/%PVER%/python-%PVER%-embed-amd64.zip" "%Z%"
if errorlevel 1 call :dl "https://cdn.npmmirror.com/binaries/python/%PVER%/python-%PVER%-embed-amd64.zip" "%Z%"
if errorlevel 1 call :dl "https://www.python.org/ftp/python/%PVER%/python-%PVER%-embed-amd64.zip" "%Z%"
if errorlevel 1 goto no_py

echo   解开...
powershell -NoProfile -ExecutionPolicy Bypass -Command "if(Test-Path '%PYDIR%'){Remove-Item '%PYDIR%' -Recurse -Force -ErrorAction SilentlyContinue};New-Item -ItemType Directory '%PYDIR%' -Force | Out-Null;Expand-Archive -LiteralPath '%Z%' -DestinationPath '%PYDIR%' -Force" >nul 2>&1
del /q "%Z%" >nul 2>&1
if not exist "%PYDIR%\python.exe" goto no_py

rem 嵌入版是隔离模式，PYTHONPATH 不起作用，只能往 ._pth 里补路径
findstr /c:"..\app" "%PYDIR%\python%TAG%._pth" >nul 2>&1
if errorlevel 1 echo ..\app>>"%PYDIR%\python%TAG%._pth"
findstr /c:"Lib\site-packages" "%PYDIR%\python%TAG%._pth" >nul 2>&1
if errorlevel 1 echo Lib\site-packages>>"%PYDIR%\python%TAG%._pth"
findstr /c:"import site" "%PYDIR%\python%TAG%._pth" >nul 2>&1
if errorlevel 1 echo import site>>"%PYDIR%\python%TAG%._pth"

set PY="%PYDIR%\python.exe"

:py_ok
set "PYTHONPATH=%APP%"

rem 拖一个文件夹到 bat 上，直接打包它
if not "%~1"=="" if exist "%~1\." (
    cd /d "%~1"
    echo   目标目录：%CD%
    echo.
    %PY% -m kiln build -t apk
    echo.
    pause
    exit /b 0
)

rem ------------------------------------------------------------------
rem  3. 菜单
rem ------------------------------------------------------------------
:menu
echo.
echo   ------------------------------------------------------------
echo    当前目录：%CD%
echo   ------------------------------------------------------------
echo     1  把当前这个文件夹打包（最常用）
echo     2  新建一个项目
echo     3  检查环境（缺什么告诉你）
echo     4  列出全部命令
echo     5  装可选项：pip + PyInstaller（出 Windows exe 要用）
echo     6  装安卓那套官方构建工具（约 320 MB，要先开魔法）
echo     7  换个目录
echo     0  退出
echo.
set "C="
set /p "C=  选一个数字，回车："
if "%C%"=="0" goto end
if "%C%"=="1" goto do_pack
if "%C%"=="2" goto do_new
if "%C%"=="3" goto do_doctor
if "%C%"=="4" goto do_help
if "%C%"=="5" goto do_pip
if "%C%"=="6" goto do_sdk
if "%C%"=="7" goto do_cd
echo   没这个选项，再选一次。
goto menu

:do_pack
set "T="
set /p "T=  要打成什么？（apk / exe / deb / all，回车 = apk）："
if "%T%"=="" set "T=apk"
%PY% -m kiln build -t %T%
echo.
echo   [完成] 产物在 %CD%\dist 下面
pause
goto menu

:do_new
%PY% -m kiln new
pause
goto menu

:do_doctor
%PY% -m kiln doctor
echo.
echo   上面写着 [x] 的，就是还缺的。缺安卓那套就选 6。
goto menu

:do_help
%PY% -m kiln --help
echo.
echo   常用几条：
echo     kiln new 我的应用          新建
echo     kiln build -t apk          打成安卓安装包
echo     kiln build -t exe          打成 Windows 程序
echo     kiln build -t all          全打一遍
echo     kiln perms -i              一个个问你要不要某项权限
echo     kiln toolchain list        看能下哪些官方构建工具
pause
goto menu

:do_pip
echo.
echo   下 get-pip.py...
set "G=%TEMP%\get-pip.py"
if exist "%G%" del /q "%G%" >nul 2>&1
call :dl "https://bootstrap.pypa.io/get-pip.py" "%G%"
if errorlevel 1 goto pip_fail
%PY% "%G%" --no-warn-script-location
echo.
echo   装 PyInstaller（走清华源，国内快）...
%PY% -m pip install -U pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple
echo.
echo   [完成] 现在 build -t exe 能真出 Windows 程序了。
pause
goto menu

:pip_fail
echo   [x] get-pip.py 没下下来。手动下：https://bootstrap.pypa.io/get-pip.py
pause
goto menu

:do_sdk
echo.
echo   这个是 Google 官方的 SDK，GitHub 上那些打包工具都得靠它。
echo   下之前先确认：魔法开了，而且是全局 / TUN 模式。
echo   只代理浏览器的话，kiln 走的是命令行，照样下不动。
echo.
set "Y="
set /p "Y=  继续？（y 继续，其它键返回）："
if /i not "%Y%"=="y" goto menu
%PY% -m kiln toolchain install android-sdk
%PY% -m kiln toolchain install jdk17
echo.
echo   装完选 3（检查环境），看看齐了没。
pause
goto menu

:do_cd
set "D="
set /p "D=  输入目录（例如 D:\code\我的项目）："
if "%D%"=="" goto menu
cd /d "%D%" 2>nul
if errorlevel 1 echo   进不去这个目录，检查一下路径。
goto menu

rem ------------------------------------------------------------------
rem  子程序：下载一个文件（失败返回 1）
rem ------------------------------------------------------------------
:dl
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue';try{[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12}catch{};try{$w=New-Object Net.WebClient;$w.Headers.Add('User-Agent','Kiln/%VER%');$w.Proxy=[Net.WebRequest]::GetSystemWebProxy();$w.Proxy.Credentials=[Net.CredentialCache]::DefaultCredentials;$w.DownloadFile('%~1','%~2')}catch{exit 1}" >nul 2>&1
if errorlevel 1 exit /b 1
if not exist "%~2" exit /b 1
for %%A in ("%~2") do if %%~zA LSS 4096 exit /b 1
exit /b 0

:no_app
echo.
echo   [x] 找不到 Kiln 本体。
echo       把这个 bat 和 kiln_app.zip 放在同一个文件夹里就行。
echo       或者把 bat 放进源码目录（和 kiln 子文件夹在一起）直接双击。
echo.
pause
exit /b 1

:no_py
echo.
echo   [x] 三个源都没下下来。手动下这个文件，存到 %TEMP%\kiln_py.zip ，再双击一次：
echo       https://mirrors.huaweicloud.com/python/%PVER%/python-%PVER%-embed-amd64.zip
echo.
pause
exit /b 1

:end
endlocal
exit /b 0

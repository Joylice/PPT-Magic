@echo off
chcp 65001 >nul 2>&1
echo ============================================
echo   PPT数字人汇报系统 - 打包脚本
echo ============================================
echo.

REM Check Python
where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [错误] 未找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)

REM Install dependencies
echo [1/4] 安装依赖包...
pip install -r requirements.txt -q
if %ERRORLEVEL% neq 0 (
    echo [警告] 部分依赖安装失败，继续打包...
)

REM Install PyInstaller
echo [2/4] 安装打包工具 PyInstaller...
pip install pyinstaller -q
if %ERRORLEVEL% neq 0 (
    echo [错误] PyInstaller 安装失败
    pause
    exit /b 1
)

REM Clean old build
echo [3/4] 清理旧文件...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

REM Build
echo [4/4] 正在打包...
pyinstaller ppt_digital_human.spec --noconfirm
if %ERRORLEVEL% neq 0 (
    echo [错误] 打包失败
    pause
    exit /b 1
)

echo.
echo ============================================
echo   打包完成!
echo   输出目录: dist\PPT数字人汇报系统\
echo   可执行文件: dist\PPT数字人汇报系统\PPT数字人汇报系统.exe
echo ============================================
echo.

REM Check if Inno Setup is available for installer
where iscc >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo [提示] 检测到 Inno Setup，是否生成安装包? (Y/N)
    set /p choice=
    if /i "%choice%"=="Y" (
        iscc installer.iss
        echo 安装包已生成: dist\PPT数字人汇报系统_Setup.exe
    )
) else (
    echo [提示] 未安装 Inno Setup，跳过安装包生成
    echo 如需生成安装包，请安装 Inno Setup: https://jrsoftware.org/isdl.php
)

pause

@echo off
chcp 65001 >nul
REM Vibe-Lens 启动脚本 (Windows CMD)
REM ============================================
REM 用法:
REM   start.bat                    # 正常启动（自动场景检测）
REM   start.bat Classroom          # 模拟教室场景
REM   start.bat Hospital           # 模拟医院场景
REM   start.bat help               # 显示帮助
REM
REM 支持的场景:
REM   Classroom, Office, Hospital, Supermarket, Restaurant,
REM   Street, Home, Library, Gym, Park, Station, Mall
REM ============================================

set VENV_PYTHON=d:\MyTest\MyPy\Scripts\python.exe
set SCENE=%~1

REM 显示帮助
if /i "%SCENE%"=="help" goto :show_help
if /i "%SCENE%"=="-help" goto :show_help
if /i "%SCENE%"=="--help" goto :show_help
if /i "%SCENE%"=="/?" goto :show_help

REM 检查 Python
if not exist "%VENV_PYTHON%" (
    echo [ERROR] 找不到 Python: %VENV_PYTHON%
    echo 请确保虚拟环境已创建并安装依赖
    pause
    exit /b 1
)

REM 验证场景参数
if not "%SCENE%"=="" (
    echo %SCENE% | findstr /i "^Classroom$ ^Office$ ^Hospital$ ^Supermarket$ ^Restaurant$ ^Street$ ^Home$ ^Library$ ^Gym$ ^Park$ ^Station$ ^Mall$" >nul
    if errorlevel 1 (
        echo [ERROR] 无效的场景: %SCENE%
        echo 支持的场景: Classroom, Office, Hospital, Supermarket, Restaurant, Street, Home, Library, Gym, Park, Station, Mall
        echo 使用 start.bat help 查看详细帮助
        pause
        exit /b 1
    )
)

echo ========================================
echo      Vibe-Lens 情绪辅助工具
echo ========================================
echo.

cd /d "%~dp0"

REM 构建启动参数
if "%SCENE%"=="" (
    echo [INFO] 自动场景检测模式
    set EXTRA_ARGS=
) else (
    echo [INFO] 场景模拟模式: %SCENE%
    set EXTRA_ARGS=-- --simulate-scene=%SCENE%
)

echo [INFO] 正在启动 Streamlit 服务...
echo [INFO] 访问地址: http://localhost:8501
echo [INFO] 按 Ctrl+C 停止服务
echo.

"%VENV_PYTHON%" -m streamlit run app.py %EXTRA_ARGS%
goto :eof

:show_help
echo.
echo Vibe-Lens 启动脚本
echo ============================================
echo.
echo 用法:
echo   start.bat                    # 正常启动（自动场景检测）
echo   start.bat [SCENE]            # 模拟指定场景
echo   start.bat help               # 显示此帮助
echo.
echo 支持的场景:
echo   Classroom   - 教室/学校环境
echo   Office      - 办公室环境
echo   Hospital    - 医院环境
echo   Supermarket - 超市环境
echo   Restaurant  - 餐厅环境
echo   Street      - 街道环境
echo   Home        - 家庭环境
echo   Library     - 图书馆环境
echo   Gym         - 健身房环境
echo   Park        - 公园环境
echo   Station     - 车站环境
echo   Mall        - 商场环境
echo.
echo 示例:
echo   start.bat Classroom          # 演示教室场景
echo   start.bat Hospital           # 演示医院场景
echo.
pause
goto :eof

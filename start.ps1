# Vibe-Lens 启动脚本 (PowerShell)
# ============================================
# 用法:
#   .\start.ps1                    # 正常启动（自动场景检测）
#   .\start.ps1 -scene Classroom   # 模拟教室场景
#   .\start.ps1 -scene Hospital    # 模拟医院场景
#   .\start.ps1 -help              # 显示帮助
#
# 支持的场景:
#   Classroom, Office, Hospital, Supermarket, Restaurant,
#   Street, Home, Library, Gym, Park, Station, Mall
# ============================================

param(
    [string]$scene = "",
    [switch]$help
)

$ErrorActionPreference = "Stop"

# 虚拟环境路径
$VENV_PYTHON = "d:\MyTest\MyPy\Scripts\python.exe"

# 支持的场景列表
$VALID_SCENES = @("Classroom", "Office", "Hospital", "Supermarket", "Restaurant", 
                  "Street", "Home", "Library", "Gym", "Park", "Station", "Mall")

# 显示帮助信息
function Show-Help {
    Write-Host ""
    Write-Host "Vibe-Lens 启动脚本" -ForegroundColor Cyan
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "用法:" -ForegroundColor Yellow
    Write-Host "  .\start.ps1                    # 正常启动（自动场景检测）"
    Write-Host "  .\start.ps1 -scene <场景名>    # 模拟指定场景"
    Write-Host "  .\start.ps1 -help              # 显示此帮助"
    Write-Host ""
    Write-Host "支持的场景:" -ForegroundColor Yellow
    Write-Host "  🏫 Classroom   - 教室/学校环境"
    Write-Host "  🏢 Office      - 办公室环境"
    Write-Host "  🏥 Hospital    - 医院环境"
    Write-Host "  🛒 Supermarket - 超市环境"
    Write-Host "  🍽️ Restaurant  - 餐厅环境"
    Write-Host "  🛣️ Street      - 街道环境"
    Write-Host "  🏠 Home        - 家庭环境"
    Write-Host "  📚 Library     - 图书馆环境"
    Write-Host "  🏋️ Gym         - 健身房环境"
    Write-Host "  🌳 Park        - 公园环境"
    Write-Host "  🚉 Station     - 车站环境"
    Write-Host "  🏬 Mall        - 商场环境"
    Write-Host ""
    Write-Host "示例:" -ForegroundColor Yellow
    Write-Host "  .\start.ps1 -scene Classroom   # 演示教室场景"
    Write-Host "  .\start.ps1 -scene Hospital    # 演示医院场景"
    Write-Host ""
}

# 处理帮助参数
if ($help) {
    Show-Help
    exit 0
}

# 检查 Python 是否存在
if (-not (Test-Path $VENV_PYTHON)) {
    Write-Host "[ERROR] 找不到 Python: $VENV_PYTHON" -ForegroundColor Red
    Write-Host "请确保虚拟环境已创建并安装依赖" -ForegroundColor Yellow
    exit 1
}

# 验证场景参数
if ($scene -and $scene -notin $VALID_SCENES) {
    Write-Host "[ERROR] 无效的场景: $scene" -ForegroundColor Red
    Write-Host "支持的场景: $($VALID_SCENES -join ', ')" -ForegroundColor Yellow
    Write-Host "使用 -help 查看详细帮助" -ForegroundColor Yellow
    exit 1
}

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "     Vibe-Lens 情绪辅助工具" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# 切换到项目目录
Set-Location -Path $PSScriptRoot

# 构建启动参数
$EXTRA_ARGS = @()
if ($scene) {
    $EXTRA_ARGS += "--"
    $EXTRA_ARGS += "--simulate-scene=$scene"
    Write-Host "[INFO] 场景模拟模式: $scene" -ForegroundColor Magenta
} else {
    Write-Host "[INFO] 自动场景检测模式" -ForegroundColor Green
}

# 启动 Streamlit
Write-Host "[INFO] 正在启动 Streamlit 服务..." -ForegroundColor Green
Write-Host "[INFO] 访问地址: http://localhost:8501" -ForegroundColor Green
Write-Host "[INFO] 按 Ctrl+C 停止服务" -ForegroundColor Yellow
Write-Host ""

if ($EXTRA_ARGS.Count -gt 0) {
    & $VENV_PYTHON -m streamlit run app.py @EXTRA_ARGS
} else {
    & $VENV_PYTHON -m streamlit run app.py
}

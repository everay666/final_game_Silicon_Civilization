#Requires -Version 5.1
<#
  一键启动：检查环境 -> 准备模型配置 -> 启动后端(8765) -> 启动前端(5173)
  不再交互询问 Key；API Key / driver / model / base_url 请在网页「模型设置」里填写。
  用法：
    .\start-all.cmd                    自动提交默认开启(配置好模型后会真实调用模型并产生费用)
    .\start-all.cmd -NoAutoSubmit      关闭自动提交(手动命令不受影响)
    .\start-all.cmd -BaseUrl <网关> -Model <模型名>   覆盖首次生成配置的默认网关/模型
  模型配置文件在 silicon-agent\configs\llm.local.toml(已被 .gitignore 忽略，不会提交)
#>
param(
    [switch]$NoAutoSubmit,
    [string]$ApiKey = "",
    [string]$BaseUrl = "https://ailab.gbu.edu.cn/v1",
    [string]$Model = "gpt-6.1-sol"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "silicon-civilization-backend"
$frontend = Join-Path $root "silicon-civilization-frontend"
$agentDir = Join-Path $root "silicon-agent"
$configPath = Join-Path $agentDir "configs\llm.local.toml"

function Fail([string]$msg) { Write-Host "`n[错误] $msg" -ForegroundColor Red; exit 1 }
function Ok([string]$msg) { Write-Host "[OK] $msg" -ForegroundColor Green }

Write-Host "===== 一键启动：硅基文明 =====" -ForegroundColor Cyan

# 0) 清掉上次残留的模型环境变量，避免旧配置继续捣乱
foreach ($name in "SILICON_LLM_CONFIG","SILICON_LLM_AUTO_SUBMIT","SILICON_LLM_AUTO_PROFILE",
                  "SILICON_LLM_AUTO_MAX_STEPS","SILICON_LLM_AUTO_POLL_SECONDS",
                  "SILICON_LLM_AUTO_MAX_WALL_SECONDS","SILICON_LLM_AUTO_CONCURRENCY",
                  "SILICON_LLM_AUTO_FALLBACK_STORM","SILICON_LLM_AUTO_EXCLUDE_AGENTS",
                  "SILICON_LLM_AUTO_COUNCIL_INTERVAL","SILICON_DELIBERATION_MODE") {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}

# 1) 后端虚拟环境：项目依赖目前支持 Python 3.11–3.13（Python 3.14 会触发 pydantic-core 源码编译失败）
$python = Join-Path $backend ".venv\Scripts\python.exe"
$pythonOk = $false
if (Test-Path -LiteralPath $python) {
    $verText = & $python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
    if ($verText -match '^3\.(11|12|13)$') { $pythonOk = $true }
    else { Write-Host "现有虚拟环境使用 Python $verText，不兼容，正在重建..."; Remove-Item -Recurse -Force (Join-Path $backend '.venv') }
}
if (-not $pythonOk) {
    $venvDir = Join-Path $backend ".venv"
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    $created = $false
    if ($launcher) {
        foreach ($pyVer in @('-3.13','-3.12','-3.11')) {
            & $launcher.Source $pyVer -m venv $venvDir 2>$null
            if (Test-Path -LiteralPath $python) {
                $check = & $python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($check -match '^3\.(11|12|13)$') { $created = $true; break }
                Remove-Item -Recurse -Force $venvDir
            }
        }
    }
    if (-not $created) { Fail "没有找到可用的 Python 3.11–3.13。请安装 Python 3.13（勾选 Python Launcher）后重试" }
}
& $python -B -c "import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in ('uvicorn', 'fastapi', 'websockets', 'httpx', 'pydantic')) else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "正在安装/补全后端依赖（首次需要几分钟）..."
    & $python -m pip install -r (Join-Path $backend "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) { Fail "后端依赖安装失败，请检查上方错误" }
}
Ok "后端环境就绪"

# 2) 模型模块与配置：不交互。Key 一律在网页「模型设置」里填。
& $python -B -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('silicon_agent') else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "正在把模型模块装进后端环境..."
    & $python -m pip install -e "$agentDir[llm]"
    if ($LASTEXITCODE -ne 0) { Fail "模型模块安装失败，请检查网络后重试" }
}
New-Item -ItemType Directory -Force (Split-Path $configPath) | Out-Null
if (-not (Test-Path -LiteralPath $configPath)) {
    $toml = @"
# 一键启动生成；已被 .gitignore 忽略，不会提交
# API Key 请到网页「模型设置」填写并保存，不要手填本文件
[profiles.default]
enabled = true
driver = "openai"
provider = "compatible"
model = "$Model"
env_key = "SILICON_LLM_API_KEY"
base_url = "$BaseUrl"
max_concurrency = 6
max_requests_per_run = 240
max_output_tokens = 300
max_input_characters = 12000
timeout_wall_seconds = 13.5
max_retries = 1
"@
    [System.IO.File]::WriteAllText($configPath, $toml, (New-Object System.Text.UTF8Encoding($false)))
    Ok "已生成模型配置: $configPath"
} else {
    Write-Host "复用已有模型配置: $configPath"
}
$code = "from silicon_agent.llm.config import load_profiles; load_profiles(r'''$configPath''')"
$output = & $python -B -c $code 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) {
    Write-Host $output
    Fail "模型配置校验失败，上方是具体原因。修好或删除该文件后重跑（删除会用默认值重新生成）"
}
Ok "模型配置有效: $configPath"
if ($ApiKey) { $env:SILICON_LLM_API_KEY = $ApiKey }
$env:SILICON_LLM_CONFIG = $configPath
$env:SILICON_LLM_AUTO_SUBMIT = if ($NoAutoSubmit) { "0" } else { "1" }
# 议事节奏：每 30 模拟秒全体居民同步思考一次（唯一自动调用 MML 的途径），
# 每局 240 次派发上限（20 轮 × 12 人）、窗口 3600 秒（议事+冻结下整局约 15 分钟）。
$env:SILICON_LLM_AUTO_MAX_STEPS = "240"
$env:SILICON_LLM_AUTO_MAX_WALL_SECONDS = "3600"
# 12 车道 = 一轮议事里 12 人各占一条；上游实际并发由 llm.local.toml 的
# max_concurrency（默认 6）分批发出，避免对窄网关一次打 12 个请求。
$env:SILICON_LLM_AUTO_CONCURRENCY = "12"
$env:SILICON_LLM_AUTO_COUNCIL_INTERVAL = "30"
# 连续 5 次规则兜底就停自动派发（0 关闭）。
$env:SILICON_LLM_AUTO_FALLBACK_STORM = "5"
# 议事窗口：有居民在思考时冻结模拟时间，让决策落回它所观察的那个世界；
# 想恢复实时推进就设 SILICON_DELIBERATION_MODE=off。
$env:SILICON_DELIBERATION_MODE = "pause"
if ($NoAutoSubmit) {
    Write-Host "自动提交已关闭（-NoAutoSubmit）；手动 preview/suggest/submit 不受影响"
} else {
    Write-Host "注意：自动提交已开启（默认），仿真运行中会真实调用模型并产生费用" -ForegroundColor Yellow
}

# 3) 前端依赖检查
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { Fail "没有找到 Node.js（需要 20.19+ 或 22.12+），请先安装" }
if (-not (Test-Path -LiteralPath (Join-Path $frontend "node_modules"))) {
    Write-Host "正在安装前端依赖（首次需要几分钟）..."
    Push-Location $frontend
    cmd /c "npm.cmd install"
    if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "前端依赖安装失败，请检查网络后重试" }
    Pop-Location
}
Ok "前端环境就绪"

# 4) 启动后端并等待就绪
function Test-PortBusy([int]$port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $ar = $client.BeginConnect("127.0.0.1", $port, $null, $null)
        if (-not $ar.AsyncWaitHandle.WaitOne(300)) { return $false }
        $client.EndConnect($ar)
        return $true
    } catch { return $false } finally { $client.Close() }
}

if (Test-PortBusy 8765) { Fail "8765 端口已被占用（可能后端已在运行），请先关闭旧进程" }
$pyArgs = @("-B","-m","uvicorn","backend.app.main:app","--host","127.0.0.1","--port","8765","--workers","1")
$backendProc = Start-Process -FilePath $python -ArgumentList $pyArgs -WorkingDirectory $backend -PassThru
Write-Host "后端已启动 (PID $($backendProc.Id))，等待就绪..."
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 2
        if ($health.status -eq "ok") { $ready = $true; break }
    } catch {}
}
if (-not $ready) { Fail "后端 30 秒内未就绪，请查看新打开的后端窗口输出" }
Ok "后端就绪"

try {
    $status = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/agent-integration/model-status" -TimeoutSec 5
    Write-Host ("模型状态: installed={0} automatic={1} mode={2}" -f $status.installed, $status.automatic, $status.mode)
} catch { Write-Host "模型状态接口不可用（模块未装配到后端）" }

# 5) 启动前端；若 5173 被其他应用占用，改用 5174，避免误打开别的项目
$frontendPort = 5173
if (Test-PortBusy $frontendPort) {
    try {
        $existing = (Invoke-WebRequest -Uri "http://127.0.0.1:$frontendPort/" -UseBasicParsing -TimeoutSec 2).Content
        if ($existing -notmatch '硅基文明|Silicon Civilization') { $frontendPort = 5174 }
    } catch { $frontendPort = 5174 }
}
if (Test-PortBusy $frontendPort) {
    Fail "$frontendPort 端口已被占用，请关闭占用该端口的程序后重试"
} else {
    $frontProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/c","npm.cmd run dev -- --port $frontendPort" -WorkingDirectory $frontend -PassThru
    Write-Host "前端已启动 (PID $($frontProc.Id))"
}

Write-Host ""
Ok "全部启动完成"
Write-Host "后端:  http://127.0.0.1:8765/   （新窗口运行，关闭窗口即停止）"
Write-Host "前端:  http://127.0.0.1:$frontendPort/   （新窗口运行，关闭窗口即停止）"
Write-Host "模型设置: 打开前端 -> 入口 -> 真实联机 -> 侧栏「模型设置」填写 Key 等"

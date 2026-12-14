# 硅基文明 —— 一键打开
# 双击同目录下的「打开游戏.cmd」即可；已运行则直接开浏览器，缺哪个补哪个。
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$url = 'http://127.0.0.1:5173/'

function Test-Url([string]$u) {
  try { $null = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 3; return $true }
  catch { return $false }
}
function Test-Port([int]$port) {
  $c = New-Object System.Net.Sockets.TcpClient
  try {
    $r = $c.BeginConnect('127.0.0.1', $port, $null, $null)
    if (-not $r.AsyncWaitHandle.WaitOne(400)) { return $false }
    $c.EndConnect($r); return $true
  } catch { return $false } finally { $c.Close() }
}
function Wait-Url([string]$u, [int]$sec) {
  $end = (Get-Date).AddSeconds($sec)
  while ((Get-Date) -lt $end) { if (Test-Url $u) { return $true }; Start-Sleep -Milliseconds 500 }
  return $false
}

Write-Host '==================================================' -ForegroundColor Cyan
Write-Host '  硅基文明 Silicon Civilization · 一键打开' -ForegroundColor Cyan
Write-Host '==================================================' -ForegroundColor Cyan
Write-Host ''

$frontendUp = Test-Url $url
$backendUp = Test-Port 8765

if ($frontendUp -and $backendUp) {
  Write-Host '[OK] 前端与后端都已在运行。' -ForegroundColor Green
} else {
  if (-not $backendUp) {
    Write-Host '[启动] 后端未运行，启动后端（前端已在运行则自动跳过）...' -ForegroundColor Yellow
    & "$root\start-all.ps1"
  }
  if (-not $frontendUp) {
    Write-Host '[启动] 仅启动前端 ...' -ForegroundColor Yellow
    Start-Process cmd.exe -ArgumentList '/c', 'npm.cmd run dev' -WorkingDirectory (Join-Path $root 'silicon-civilization-frontend')
  }
  Write-Host '[等待] 等待前端就绪 ...' -ForegroundColor Yellow
  if (-not (Wait-Url $url 40)) {
    Write-Host '[提示] 40 秒内未就绪，可能仍在安装依赖；稍后刷新浏览器即可。' -ForegroundColor Yellow
  }
}

Start-Process $url
Write-Host "[OK] 已打开浏览器：$url" -ForegroundColor Green
Write-Host ''
Write-Host '提示：进入后点「新手教程」即可按步骤了解游戏。'
Write-Host '本窗口可关闭，不会影响已启动的游戏。'
Write-Host ''
Read-Host '按回车键关闭本窗口'

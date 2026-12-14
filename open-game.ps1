# 硅基文明 —— 一键打开
# 双击同目录下的「打开游戏.cmd」即可；已运行则直接开浏览器，缺哪个补哪个。
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$url = 'http://127.0.0.1:5173/'
$frontendPort = 5173

function Test-GameUrl([string]$u) {
  try {
    $response = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 3
    return ($response.Content -match '/src/main\.tsx')
  } catch { return $false }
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

$frontendUp = Test-GameUrl $url
$backendUp = Test-Port 8765

if (-not $frontendUp -and (Test-Port 5173)) {
  $frontendPort = 5174
  $url = 'http://127.0.0.1:5174/'
  $frontendUp = Test-GameUrl $url
  Write-Host '[提示] 5173 被其他程序占用，将使用 5174 打开游戏。' -ForegroundColor Yellow
}

if ($frontendUp -and $backendUp) {
  Write-Host '[OK] 前端与后端都已在运行。' -ForegroundColor Green
} else {
  if (-not $backendUp) {
    Write-Host '[启动] 后端未运行，启动后端（前端已在运行则自动跳过）...' -ForegroundColor Yellow
    & "$root\start-all.ps1"
    $frontendUp = Test-GameUrl $url
    if (-not $frontendUp -and (Test-GameUrl 'http://127.0.0.1:5173/')) {
      $frontendPort = 5173; $url = 'http://127.0.0.1:5173/'; $frontendUp = $true
    }
  }
  if (-not $frontendUp) {
    Write-Host "[启动] 启动前端（端口 $frontendPort）..." -ForegroundColor Yellow
    if (Test-Port $frontendPort) {
      Write-Host "[错误] $frontendPort 端口也被其他程序占用，请先关闭占用程序。" -ForegroundColor Red
      Read-Host '按回车键关闭本窗口'; exit 1
    }
    Start-Process cmd.exe -ArgumentList '/c', "npm.cmd run dev -- --port $frontendPort" -WorkingDirectory (Join-Path $root 'silicon-civilization-frontend')
  }
  Write-Host '[等待] 等待前端就绪 ...' -ForegroundColor Yellow
  $end = (Get-Date).AddSeconds(40)
  while ((Get-Date) -lt $end -and -not (Test-GameUrl $url)) { Start-Sleep -Milliseconds 500 }
  if (-not (Test-GameUrl $url)) {
    Write-Host "[错误] 游戏前端 40 秒内未就绪：$url。请查看前端窗口中的报错。" -ForegroundColor Red
    Read-Host '按回车键关闭本窗口'; exit 1
  }
}

Start-Process $url
Write-Host "[OK] 已打开浏览器：$url" -ForegroundColor Green
Write-Host ''
Write-Host '提示：进入后点「新手教程」即可按步骤了解游戏。'
Write-Host '本窗口可关闭，不会影响已启动的游戏。'
Write-Host ''
Read-Host '按回车键关闭本窗口'

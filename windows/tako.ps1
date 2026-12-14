<#
.SYNOPSIS
  启动 Tako 的 Windows 预览版：跑大脑，在默认浏览器里打开面板。

.DESCRIPTION
  这个版本没有 Mac 上那个 app，所以没有手：能看和改文件、跑命令、说话、记在 Tako 的文件夹里，
  不能操作别的窗口，也没有小章鱼。跑的是 Mac 版同一个大脑（Sources\brain）。
  运行数据在 %LOCALAPPDATA%\Tako（或你自己设的 TAKO_HOME）。

.EXAMPLE
  .\windows\tako.ps1

.EXAMPLE
  .\windows\tako.ps1 -NoBrowser -Port 8765
#>
param(
  [int]$Port = 0,
  [switch]$NoBrowser,
  [string]$Python = ''
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$server = Join-Path $root 'Sources\brain\tako_server.py'
if (-not (Test-Path -LiteralPath $server)) { throw "找不到 $server：这个脚本要在 Tako 文件夹里运行。" }

if (-not $env:TAKO_HOME) {
  $local = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $env:USERPROFILE 'AppData\Local' }
  $env:TAKO_HOME = Join-Path $local 'Tako'
}
New-Item -ItemType Directory -Force -Path $env:TAKO_HOME | Out-Null
$env:TAKO_NO_HANDS = '1'   # 这台电脑上没有那个有权限的 app，窗口上的事这里做不到，说了也没人做
$env:PYTHONUTF8 = '1'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$urlFile = Join-Path $env:TAKO_HOME 'panel.url'

function Open-Panel {
  if ($NoBrowser -or -not (Test-Path -LiteralPath $urlFile)) { return }
  $url = (Get-Content -LiteralPath $urlFile -TotalCount 1).Trim()
  if ($url) { Start-Process $url }
}

# 一次只跑一个：再开一次，打开已经开着的那个面板
$mutex = New-Object System.Threading.Mutex($false, 'Local\TakoPreview')
if (-not $mutex.WaitOne(0)) { Open-Panel; return }

try {
  if (-not $Python) {
    # Application, not an alias or a function: `python` can be a name the shell made up, and then there is no file to run.
    $found = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $found) { $found = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if ($found) { $Python = $found.Path }
  }
  if (-not $Python) { throw '没找到 Python 3.10 或更新的版本。先装一个（python.org 或 Microsoft Store），再运行一次。' }

  $arguments = @('-B', $server, '--port', "$Port")
  if (-not $NoBrowser) { $arguments += '--open-browser' }

  $url = ''
  & $Python @arguments 2>&1 | ForEach-Object {
    $text = "$_"
    if (-not $url -and $text -match '^(http://127\.0\.0\.1:\d+/\?t=\S+)$') {
      # 面板的地址和它的令牌，只在这台电脑上；下次再开时用它打开已经开着的面板
      $url = $Matches[1]
      Set-Content -LiteralPath $urlFile -Value $url -Encoding ascii
    }
    Write-Host $text
  }
  exit $LASTEXITCODE
}
finally {
  $mutex.ReleaseMutex()
}

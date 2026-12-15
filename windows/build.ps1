<#
.SYNOPSIS
  打一个不用装 Python 的 Windows 包：dist\Tako-Windows-<架构>\Tako.exe。

.DESCRIPTION
  给 CI 和本机用同一份：PyInstaller 把大脑和面板收进一个文件夹，tzdata 跟着一起（Windows 自己没有时区库）。
  哪个架构由跑它的那台电脑决定 —— arm64 的电脑上就是 arm64 包，x64 上是 x64 包。

.EXAMPLE
  .\windows\build.ps1
#>
param(
  [string]$Python = '',
  [string]$Dist = ''
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLower()
if ($arch -eq 'arm64') { $arch = 'arm64' } elseif ($arch -eq 'x64') { $arch = 'x64' } else { $arch = 'x86' }
if (-not $Dist) { $Dist = Join-Path $root "dist\Tako-Windows-$arch" }

if (-not $Python) {
  # Application, not an alias or a function: `python` can be a name the shell made up, and then there is no file to run.
  $found = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $found) { throw '需要一台装着 Python 3.10+ 的电脑来打这个包。' }
  $Python = $found.Path
}

& $Python -m pip install --disable-pip-version-check --quiet --upgrade pip pyinstaller
& $Python -m pip install --disable-pip-version-check --quiet -r (Join-Path $PSScriptRoot 'requirements.txt') pyinstaller

$brain = Join-Path $root 'Sources\brain'
& $Python -m PyInstaller --noconfirm --clean --console --onedir `
  --name Tako `
  --distpath $Dist --workpath (Join-Path $root 'build\windows') --specpath (Join-Path $root 'build\windows') `
  --paths $brain `
  --add-data "$brain\side.html;." `
  --add-data "$brain\vendor;vendor" `
  --hidden-import vendor.ontology_engine.ontology `
  --collect-data tzdata `
  (Join-Path $PSScriptRoot 'tako_entry.py')
if ($LASTEXITCODE -ne 0) { throw "打包失败（PyInstaller 退出码 $LASTEXITCODE）。" }

# 双击就能用：面板地址和“没有手”这两件事由 tako_entry.py 自己决定
Copy-Item -LiteralPath (Join-Path $root 'docs\WINDOWS.md') -Destination (Join-Path $Dist 'Tako\Windows.md') -ErrorAction SilentlyContinue

# `tako` in the package: the same exe under the name clients know, so an editor's ACP entry
# or an assistant's MCP entry can say `command: tako.cmd`, `args: ["acp"]`.
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'tako.cmd') -Destination (Join-Path $Dist 'Tako\tako.cmd') -ErrorAction SilentlyContinue

$zip = "$Dist.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $Dist 'Tako') -DestinationPath $zip
Write-Host "打好了：$zip"

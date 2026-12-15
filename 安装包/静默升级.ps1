param(
  [string]$Setup = (Join-Path $PSScriptRoot '输出\WF沃芙_标准色查询助手_安装包_v3.8.5.exe'),
  [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Setup)) {
  Write-Host "找不到安装包：$Setup"
  exit 2
}

# 先结束正在运行的程序，避免安装时文件被占用
Get-Process | Where-Object { $_.ProcessName -like 'WF沃芙_标准色查询助手*' } |
  Stop-Process -Force -ErrorAction SilentlyContinue

# 本机实测：/SILENT 会在初始化阶段退出 1，/VERYSILENT 正常退出 0
$p = Start-Process -FilePath $Setup `
  -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' `
  -Wait -PassThru

if ($p.ExitCode -eq 0) {
  Write-Host '静默安装完成。'
  if (-not $NoLaunch) {
    $appDir = Join-Path $env:LOCALAPPDATA 'Programs\标准色查询助手V2'
    $app = Get-ChildItem -LiteralPath $appDir -File -Filter 'WF沃芙_标准色查询助手_v*.exe' -ErrorAction SilentlyContinue |
      Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($app) {
      Start-Process -FilePath $app.FullName
      Write-Host "已启动：$($app.FullName)"
    }
  }
} else {
  Write-Host "静默安装失败，退出码 $($p.ExitCode)"
}

exit $p.ExitCode

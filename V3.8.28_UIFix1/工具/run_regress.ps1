# 并行跑 10,831 条全量回归（8 引擎分片 + 基线分片），最多同时 12 个进程
$ErrorActionPreference = 'Continue'
$tools = 'E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\工具'
Set-Location $tools

$SRC_NEW = 'E:\标准色查找器\new-chat\标准色助手\V3.8.28_UIFix1\源码'
$SRC_BASE = 'E:\标准色查找器\baseline_v3.8.28_src\源码'
$NSHARD = 40
$MAX = 10

$queue = New-Object System.Collections.ArrayList
for ($s = 0; $s -lt $NSHARD; $s++) { [void]$queue.Add(@{ tag = 'new'; src = $SRC_NEW; shard = $s }) }
for ($s = 0; $s -lt $NSHARD; $s++) { [void]$queue.Add(@{ tag = 'base'; src = $SRC_BASE; shard = $s }) }

$running = New-Object System.Collections.ArrayList
$idx = 0
$t0 = Get-Date
while ($idx -lt $queue.Count -or $running.Count -gt 0) {
    while ($running.Count -lt $MAX -and $idx -lt $queue.Count) {
        $j = $queue[$idx]; $idx++
        $outDir = "_rshard_" + $j.tag
        $log = Join-Path $tools ("rlog_" + $j.tag + "_" + $j.shard + ".txt")
        $p = Start-Process -FilePath 'python' `
            -ArgumentList @('regress_shard.py', 'dump', $j.src, $outDir, [string]$j.shard, [string]$NSHARD) `
            -WorkingDirectory $tools -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $log -RedirectStandardError ($log + '.err')
        [void]$running.Add([pscustomobject]@{ Proc = $p; Tag = $j.tag; Shard = $j.shard })
        Write-Output ("start {0} shard {1} pid {2}" -f $j.tag, $j.shard, $p.Id)
    }
    Start-Sleep -Seconds 8
    $still = New-Object System.Collections.ArrayList
    foreach ($r in $running) {
        if (-not $r.Proc.HasExited) { [void]$still.Add($r) }
        else { Write-Output ("done  {0} shard {1} rc {2}" -f $r.Tag, $r.Shard, $r.Proc.ExitCode) }
    }
    $running = $still
}
Write-Output ("ALL DONE in {0:N0}s" -f ((Get-Date) - $t0).TotalSeconds)

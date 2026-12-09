param([int]$Port = 54802)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$taskLog = Join-Path $taskRoot '.codex-notes\hardware\notifications.log'
New-Item -ItemType Directory -Force (Split-Path $taskLog) | Out-Null
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$taskIcon = New-Object System.Windows.Forms.NotifyIcon
$taskIcon.Icon = [System.Drawing.SystemIcons]::Information
$taskIcon.Visible = $true
Write-Host 'Watching AutoDL. Enter the SSH password once. Keep this window open; Ctrl+C stops watching only.'
Write-Host 'Notifications cannot automatically wake Codex. Return to the conversation after an alert.'
try {
  $taskAttempt = 0
  do {
  $taskAttempt++
  & ssh -T -p $Port -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new root@connect.westd.seetacloud.com '/root/miniconda3/bin/python -u /root/autodl-tmp/hardware-investigation/repo/experiments/stream_status.py' | ForEach-Object {
    $taskLine = $_
    try {
      $taskState = $taskLine | ConvertFrom-Json
      $taskMessage = "Stage: $($taskState.stage); exit: $($taskState.exit_code)"
      $taskEntry = "$(Get-Date -Format o) $taskMessage"
      Add-Content -LiteralPath $taskLog -Value $taskEntry
      if ($null -ne $taskState.exit_code) {
        Write-Progress -Activity 'Hardware experiments' -Completed
        if ($taskState.exit_code -eq 0) { $taskMessage = 'All experiments completed successfully.' }
        else { $taskMessage = "Experiments stopped with exit code $($taskState.exit_code). Return to Codex to inspect the failure." }
        Write-Host $taskMessage
        $taskIcon.ShowBalloonTip(10000, 'Hardware experiments finished', "$taskMessage`nReturn to Codex to continue.", [System.Windows.Forms.ToolTipIcon]::Info)
        [System.Media.SystemSounds]::Asterisk.Play()
      } elseif ($taskState.stage -in @('real_environment_setup', 'real_analysis_dependencies', 'real_model_verification', 'real_unit_tests', 'real_worker_validation', 'real_model_start', 'real_context_validation')) {
        Write-Progress -Activity 'Hardware experiments' -Status "Setup: $($taskState.stage); experiments have not started" -PercentComplete -1
      } elseif ($taskState.total -gt 0) {
        $taskPercent = [Math]::Min(99, [Math]::Floor(100 * $taskState.completed / $taskState.total))
        Write-Progress -Activity 'Hardware experiments' -Status "$taskPercent% overall ($($taskState.completed)/$($taskState.total) jobs); $($taskState.stage)" -PercentComplete $taskPercent
      } else {
        Write-Progress -Activity 'Hardware experiments' -Status 'Preparing / running' -PercentComplete -1
      }
    } catch { Write-Host $taskLine }
  }
  if ($LASTEXITCODE -ne 0) {
    $taskMessage = "SSH/status command exited with code $LASTEXITCODE. This may be a remote command error, not a lost connection. Remote jobs are independent of this watcher."
    Add-Content -LiteralPath $taskLog -Value "$(Get-Date -Format o) $taskMessage"
    Write-Warning $taskMessage
    $taskIcon.ShowBalloonTip(10000, 'AutoDL watcher disconnected', $taskMessage, [System.Windows.Forms.ToolTipIcon]::Warning)
    [System.Media.SystemSounds]::Exclamation.Play()
    if ($taskAttempt -lt 3) {
      Write-Host 'Retrying in 10 seconds. SSH may ask for the password again.'
      Start-Sleep -Seconds 10
    }
  }
  } while ($LASTEXITCODE -ne 0 -and $taskAttempt -lt 3)
  Read-Host 'Watcher ended. Press Enter to close'
} finally { $taskIcon.Dispose() }

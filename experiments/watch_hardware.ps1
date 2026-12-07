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
      Write-Host $taskEntry
      Add-Content -LiteralPath $taskLog -Value $taskEntry
      $taskIcon.ShowBalloonTip(10000, 'AutoDL project update', "$taskMessage`nReturn to Codex to continue.", [System.Windows.Forms.ToolTipIcon]::Info)
      [System.Media.SystemSounds]::Asterisk.Play()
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

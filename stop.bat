@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$pidFile = Join-Path '%~dp0' 'data\jarvis.pid';" ^
  "if (-not (Test-Path -LiteralPath $pidFile)) { Write-Output 'JARVIS is not running.'; exit 0 };" ^
  "$text = (Get-Content -LiteralPath $pidFile -Raw).Trim();" ^
  "if ($text -notmatch '^\d+$') { Write-Output 'Invalid JARVIS PID file; no process was stopped.'; exit 1 };" ^
  "$process = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $text);" ^
  "$script = Join-Path '%~dp0' 'jarvis.py';" ^
  "if ($null -eq $process -or [string]::IsNullOrWhiteSpace($process.CommandLine) -or -not $process.CommandLine.ToLowerInvariant().Contains($script.ToLowerInvariant())) { Remove-Item -LiteralPath $pidFile -ErrorAction SilentlyContinue; Write-Output 'JARVIS process is no longer running; stale PID removed.'; exit 0 };" ^
  "Stop-Process -Id ([int]$text) -ErrorAction Stop; Remove-Item -LiteralPath $pidFile -ErrorAction SilentlyContinue; Write-Output 'JARVIS stopped.'"
exit /b %errorlevel%

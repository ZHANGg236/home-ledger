@echo off
setlocal
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Requesting administrator permission...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
netsh advfirewall firewall delete rule name="HomeLedger demo 8766" >nul 2>&1
netsh advfirewall firewall add rule name="HomeLedger demo 8766" dir=in action=allow protocol=TCP localport=8766 profile=private,public remoteip=localsubnet
if %errorlevel% equ 0 (
  echo Firewall rule added: allow TCP 8766 from local subnet.
) else (
  echo Failed to add firewall rule.
)
pause

@echo off
rem Checks which tools are visible to normal (non-sandboxed) Windows programs.
echo === Commands on PATH
for %%c in (code nrfutil node npm git py ssh wsl nvidia-smi edge-impulse-daemon) do (
  where %%c >nul 2>&1 && (echo [OK]      %%c) || (echo [MISSING] %%c)
)
echo === Program folders
for %%d in ("%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" "%LOCALAPPDATA%\Programs\nrfconnect" "%ProgramFiles%\Raspberry Pi Ltd\Imager" "%ProgramFiles(x86)%\Raspberry Pi Imager" "%LOCALAPPDATA%\Microsoft\WinGet\Packages\NordicSemiconductor.nrfutil_Microsoft.Winget.Source_8wekyb3d8bbwe\nrfutil.exe" "%APPDATA%\npm\edge-impulse-daemon.cmd" "%USERPROFILE%\.nrfutil" "%USERPROFILE%\.vscode\extensions" "C:\ncs\v3.4.2" "C:\edge-ai\.venv\Scripts\python.exe" "%USERPROFILE%\.ssh\id_ed25519" "%USERPROFILE%\.wslconfig") do (
  if exist %%d (echo [OK]      %%~d) else (echo [MISSING] %%~d)
)
echo === VS Code extensions
if exist "%USERPROFILE%\.vscode\extensions" dir /b "%USERPROFILE%\.vscode\extensions" | findstr /i "nordic python jupyter remote"
echo === User PATH in registry
reg query HKCU\Environment /v Path
echo === WSL distros
wsl -l -q
echo CHECK-DONE

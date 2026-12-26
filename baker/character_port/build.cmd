@echo off
setlocal
if not defined VSROOT for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%i"
if not defined VSROOT exit /b 13
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 14
cl /nologo /O2 /EHsc /std:c++17 /D_CRT_SECURE_NO_WARNINGS "%~dp0weighted.cpp" d3d11.lib /Fe:weighted.exe
exit /b %errorlevel%

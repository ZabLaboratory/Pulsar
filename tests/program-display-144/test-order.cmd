@echo off
if not defined VSINSTALLDIR for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSINSTALLDIR=%%i\"
call "%VSINSTALLDIR%VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
cd /d "%~dp0..\..\build\display144"
cl /nologo /std:c++17 /EHsc /O2 /MD /W4 /WX "..\..\plugins\pulsar-browser\tests\ready-texture-order.cpp" /Fe:ready-texture-order.exe
if errorlevel 1 exit /b 1
ready-texture-order.exe
exit /b %errorlevel%

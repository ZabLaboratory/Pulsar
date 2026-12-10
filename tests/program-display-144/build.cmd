@echo off
if not defined VSINSTALLDIR for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSINSTALLDIR=%%i\"
call "%VSINSTALLDIR%VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
for %%i in ("%~dp0..\..") do set "TASK_ROOT=%%~fi"
set "TASK_RUNTIME=%~1"
if not defined TASK_RUNTIME (
  echo Usage: build.cmd absolute-runtime-path
  exit /b 2
)
if not exist "%TASK_ROOT%\build\display144\config" mkdir "%TASK_ROOT%\build\display144\config"
>"%TASK_ROOT%\build\display144\config\obsconfig.h" echo #pragma once
>>"%TASK_ROOT%\build\display144\config\obsconfig.h" echo #define OBS_RELEASE_CANDIDATE 0
>>"%TASK_ROOT%\build\display144\config\obsconfig.h" echo #define OBS_BETA 0
cd /d "%TASK_ROOT%\build\display144"
dumpbin /nologo /exports "%TASK_RUNTIME%\bin\64bit\obs.dll" >obs.exports.txt
dumpbin /nologo /exports "%TASK_RUNTIME%\bin\64bit\obs-frontend-api.dll" >obs-frontend-api.exports.txt
python "%TASK_ROOT%\tests\program-display-144\make-imports.py"
if errorlevel 1 exit /b 1
lib /nologo /machine:x64 /def:obs.def /out:obs.lib
if errorlevel 1 exit /b 1
lib /nologo /machine:x64 /def:obs-frontend-api.def /out:obs-frontend-api.lib
if errorlevel 1 exit /b 1
cl /nologo /std:c++17 /EHsc /O2 /MD /DUNICODE /D_UNICODE /LD /I"%TASK_ROOT%\build\display144\config" /I"%TASK_ROOT%\upstream\libobs" /I"%TASK_ROOT%\upstream\libobs-d3d11" /I"%TASK_ROOT%\upstream\deps\w32-pthreads" "%TASK_ROOT%\tests\program-display-144\program-display.cpp" /link obs.lib user32.lib /OUT:"%TASK_RUNTIME%\obs-plugins\64bit\pulsar-qualification-display.dll"
exit /b %errorlevel%

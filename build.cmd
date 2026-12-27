@echo off
setlocal
cd /d "%~dp0"
if not defined ODK80 set "ODK80=%CD%\..\ODK80-SDK"
if not defined ODK81 set "ODK81=%CD%\..\WinCC81-Backup\SDK\InstData\WinCCODK"
if not defined VC32 set "VC32=C:\Program Files\Microsoft Visual Studio\18\Professional\VC\Auxiliary\Build\vcvars32.bat"
dotnet publish -c Release --no-restore -o ..\server06 || exit /b 1
"%windir%\Microsoft.NET\Framework\v4.0.30319\csc.exe" /nologo /platform:x86 /r:System.Web.Extensions.dll /out:..\server06\RuntimeRead.exe RuntimeRead.cs.txt || exit /b 1
if exist "GraphicsDesigner-8.1.csv" copy /Y "GraphicsDesigner-8.1.csv" "..\server06\" >nul || exit /b 1
copy /Y patch_pdl.py ..\server06\ >nul || exit /b 1
if not defined OPCDA for /r "%windir%\Microsoft.NET\assembly\GAC_MSIL\OpcRcw.Da" %%F in (OpcRcw.Da.dll) do if exist "%%F" set "OPCDA=%%F"
if not defined OPCDA exit /b 1
"%windir%\Microsoft.NET\Framework\v4.0.30319\csc.exe" /nologo /platform:x86 /r:"%OPCDA%" /r:System.Web.Extensions.dll /out:..\server06\OpcDa32.exe OpcDa.cs.txt || exit /b 1
"%windir%\Microsoft.NET\Framework\v4.0.30319\csc.exe" /nologo /platform:x64 /r:"%OPCDA%" /r:System.Web.Extensions.dll /out:..\server06\OpcDa64.exe OpcDa.cs.txt || exit /b 1
copy /Y comap_profiles.json ..\server06\ >nul || exit /b 1
copy /Y device_views.py ..\server06\ >nul || exit /b 1
copy /Y opc_client.py ..\server06\ >nul || exit /b 1
copy /Y device_map.py ..\server06\ >nul || exit /b 1
copy /Y device_commands_lab.json ..\server06\ >nul || exit /b 1
for %%f in (library_ops.py picture_xml.py simulation.py models.py logging_ops.py simulator37.json simulator38.json logging38.json) do copy /Y %%f ..\server06\ >nul || exit /b 1
copy /Y device_io.py ..\server06\ >nul || exit /b 1
copy /Y device_lab.json ..\server06\ >nul || exit /b 1
python -m pip install --upgrade --target ..\server06\device_lib pyserial==3.5 asyncua==3.0.1 python-snap7==3.9.0 || exit /b 1
copy /Y tag_ops.py ..\server06\ >nul || exit /b 1
copy /Y tag_management.md ..\server06\ >nul || exit /b 1
copy /Y command_panel.py ..\server06\ >nul || exit /b 1
copy /Y status_panel.py ..\server06\ >nul || exit /b 1
copy /Y equipment.py ..\server06\ >nul || exit /b 1
copy /Y svg_extensions.py ..\server06\ >nul || exit /b 1
copy /Y vector_ops.py ..\server06\ >nul || exit /b 1
python -m pip install --upgrade --target ..\server06\svg_lib svgelements==1.9.6 defusedxml==0.7.1 || exit /b 1
copy /Y graphics.py ..\server06\ >nul || exit /b 1
copy /Y global.md ..\server06\ >nul || exit /b 1
copy /Y library.md ..\server06\ >nul || exit /b 1
copy /Y graphics.md ..\server06\ >nul || exit /b 1
for %%G in (check_profile.py profile_ssh.py test_local.py test_operations.py OPERATIONS.md) do copy /Y %%G ..\server06\ >nul || exit /b 1
copy /Y pdl.py ..\server06\ >nul || exit /b 1
python -c "import openpyxl,sys,olefile,PIL,win32com.client;open('../server06/python-path.txt','w',encoding='utf8').write(sys.executable)" || exit /b 1
"%windir%\Microsoft.NET\Framework\v4.0.30319\csc.exe" /nologo /nowarn:0649 /platform:x86 /r:Microsoft.CSharp.dll /r:System.Web.Extensions.dll /out:..\server06\ProjectGdo.exe ProjectGdo.cs.txt || exit /b 1
call "%VC32%" || exit /b 1
call :compile 80 "%ODK80%" || exit /b 1
call :compile 81 "%ODK81%" || exit /b 1
exit /b 0
:compile
echo SDK %1 %~2
cl /nologo /std:c++17 /utf-8 /MT /EHsc /O2 /DUNICODE /D_UNICODE /DODK_TARGET=%1 /I"%~2\include" worker.cpp /Foobj\worker%1.obj /Fe..\server06\wincc%1.exe /link "%~2\lib\dmclient.lib" "%~2\lib\pdlcs_s.lib" ole32.lib oleaut32.lib || exit /b 1
cl /nologo /std:c++17 /DEXPORT= /wd4828 /MT /EHsc /O2 /DUNICODE /D_UNICODE /I"%~2\include" global.cpp /Foobj\global%1.obj /Fe..\server06\global%1.exe /link "%~2\lib\dmclient.lib" "%~2\lib\apcli_S.lib" ole32.lib oleaut32.lib user32.lib || exit /b 1
cl /nologo /std:c++17 /DEXPORT= /wd4828 /utf-8 /MT /EHsc /O2 /DUNICODE /D_UNICODE /DODK_TARGET=%1 /I"%~2\include" logging.cpp /Foobj\logging%1.obj /Fe..\server06\logging%1.exe /link /LIBPATH:"%~2\lib" dmclient.lib MSCSCli.lib PdeCsCli.lib PdeRtCli.lib MsRtCli.lib Text_CS.lib Text_RT.lib Pass_s.lib UseGen.lib ole32.lib oleaut32.lib || exit /b 1
dumpbin /imports ..\server06\wincc%1.exe >obj\imports%1.txt
exit /b %errorlevel%

@echo off
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
set "INSTALL_DIR=%USERPROFILE%\AnexaFacil"
:: Nome usado ate a versao 1.3.0: a pasta e renomeada, com os dados e as credenciais
if not exist "%INSTALL_DIR%" if exist "%USERPROFILE%\QuickAttach" (
    ren "%USERPROFILE%\QuickAttach" AnexaFacil || set "INSTALL_DIR=%USERPROFILE%\QuickAttach"
)
set "APP_PY=%INSTALL_DIR%\app.py"

echo === Anexa Facil - Instalacao (Windows) ===
echo Origem  : %SCRIPT_DIR%
echo Destino : %INSTALL_DIR%
echo.

:: ── Verificar Python ─────────────────────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo ERRO: Python nao encontrado.
    echo       Instale em https://www.python.org/downloads/
    pause
    exit /b 1
)
for /f "tokens=*" %%i in ('python --version 2^>^&1') do echo Python: %%i
echo.

:: ── 0. Copiar scripts para pasta permanente ───────────────────────────────────
echo [1/4] Copiando arquivos para %INSTALL_DIR%...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
if /I not "%SCRIPT_DIR%"=="%INSTALL_DIR%\" (
    copy /Y "%SCRIPT_DIR%*.py" "%INSTALL_DIR%\" >nul || goto :erro
    copy /Y "%SCRIPT_DIR%quickattach.ico" "%INSTALL_DIR%\" >nul || goto :erro
    if not exist "%INSTALL_DIR%\interface" mkdir "%INSTALL_DIR%\interface"
    copy /Y "%SCRIPT_DIR%interface\*.*" "%INSTALL_DIR%\interface\" >nul || goto :erro
)
:: Copiar credentials apenas se ainda nao existir no destino (preserva senha salva)
if not exist "%INSTALL_DIR%\sienge_credentials.json" (
    if exist "%SCRIPT_DIR%sienge_credentials.json" (
        copy /Y "%SCRIPT_DIR%sienge_credentials.json" "%INSTALL_DIR%\sienge_credentials.json" >nul
    )
)
echo       OK
echo.

:: ── 1. Dependencias Python ───────────────────────────────────────────────────
echo [2/4] Instalando dependencias Python...
python -m pip install --quiet --upgrade pymupdf==1.27.2.2 playwright requests pdfplumber zxing-cpp==3.2.3 pillow pywebview==6.2.1
if errorlevel 1 goto :erro
echo       OK
echo.

:: ── 2. Playwright Chromium ───────────────────────────────────────────────────
echo [3/4] Instalando Chromium (Playwright)...
python -m playwright install chromium
if errorlevel 1 goto :erro
echo       OK
echo.

:: ── 3. Atalho no Desktop ─────────────────────────────────────────────────────
echo [4/4] Criando atalho de desktop...

for /f "tokens=*" %%i in ('where python 2^>nul') do (
    set "PYTHON_EXE=%%i"
    goto :got_python
)
:got_python
for %%i in ("%PYTHON_EXE%") do set "PYTHON_DIR=%%~dpi"
set "PYTHONW=%PYTHON_DIR%pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=%PYTHON_EXE%"

:: Cria e executa PowerShell temporario para gerar o atalho .lnk
set "PS1=%TEMP%\qa_install.ps1"
(
    echo Remove-Item "$env:USERPROFILE\Desktop\QuickAttach.lnk" -ErrorAction SilentlyContinue
    echo $lnk = "$env:USERPROFILE\Desktop\Anexa Facil.lnk"
    echo $s = (New-Object -COM WScript.Shell^).CreateShortcut($lnk^)
    echo $s.TargetPath = '%PYTHONW%'
    echo $s.Arguments = '"%APP_PY%"'
    echo $s.WorkingDirectory = '%INSTALL_DIR%'
    echo $s.Description = 'Anexa Facil - comprovantes, notas e recibos no SIENGE'
    echo $s.IconLocation = '%INSTALL_DIR%\quickattach.ico'
    echo $s.Save(^)
) > "%PS1%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%"
del "%PS1%" >nul 2>&1

echo       Atalho: %USERPROFILE%\Desktop\Anexa Facil.lnk
echo.
echo === Instalacao concluida. ===
echo     Arquivos instalados em: %INSTALL_DIR%
echo     Abra o Anexa Facil pelo icone no Desktop.
goto :fim

:erro
echo.
echo ERRO na instalacao. Verifique a saida acima.
pause
exit /b 1

:fim
pause

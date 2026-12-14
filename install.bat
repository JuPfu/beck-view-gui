
@echo off
setlocal EnableExtensions

title Beck View GUI - Production Build

REM ============================================================
REM CONFIGURATION
REM ============================================================

set "APP_NAME=beck-view-gui"
set "SPEC_FILE=beck-view-gui.spec"
set "EXE_NAME=%APP_NAME%.exe"
set "FINAL_DIR=dist\beck-view-gui-bundle"
set "FINAL_EXE=%FINAL_DIR%\%EXE_NAME%"

REM ============================================================
REM PROJECT DIRECTORY
REM ============================================================

pushd "%~dp0"

if errorlevel 1 (
    echo [ERROR] Cannot access project directory.
    exit /b 1
)

set "PROJECT_DIR=%CD%"

echo.
echo ============================================================
echo          BECK VIEW GUI - BUILD PROCESS
echo ============================================================
echo.
echo Project: %PROJECT_DIR%
echo.

REM ============================================================
REM 1. CHECK REQUIRED FILES
REM ============================================================

echo [1/8] Checking project files...

if not exist "setup.py" (
    echo [ERROR] setup.py not found.
    goto :ERROR
)

if not exist "%SPEC_FILE%" (
    echo [ERROR] PyInstaller spec file not found.
    goto :ERROR
)

if not exist "beck_view_gui.py" (
    echo [ERROR] Main application file not found.
    goto :ERROR
)

if not exist "beck-view-gui.ico" (
    echo [ERROR] Application icon not found.
    goto :ERROR
)

REM ============================================================
REM 2. CHECK PYTHON ENVIRONMENT
REM ============================================================

echo.
echo [2/8] Checking Python environment...

python --version

if errorlevel 1 goto :ERROR

python -c "import setuptools, Cython, PyInstaller, ttkbootstrap"

if errorlevel 1 (
    echo [ERROR] Missing Python build dependencies.
    echo.
    echo Install them using:
    echo python -m pip install setuptools wheel Cython PyInstaller
    goto :ERROR
)

echo [OK] Python build environment available.

REM ============================================================
REM 3. CLEAN PREVIOUS BUILD
REM ============================================================

echo.
echo [3/8] Cleaning previous build...

if exist "build" (
    rmdir /S /Q "build"

    if errorlevel 1 (
        echo [ERROR] Could not remove build directory.
        goto :ERROR
    )
)

if exist "dist" (
    rmdir /S /Q "dist"

    if errorlevel 1 (
        echo [ERROR] Could not remove dist directory.
        goto :ERROR
    )
)

REM ============================================================
REM 4. CREATE BUILD DIRECTORIES
REM ============================================================

echo.
echo [4/8] Preparing build directories...

mkdir "build"
if errorlevel 1 goto :ERROR

mkdir "build\cython_ext"
if errorlevel 1 goto :ERROR

mkdir "build\temp"
if errorlevel 1 goto :ERROR

REM ============================================================
REM 5. COMPILE CYTHON EXTENSIONS
REM ============================================================

echo.
echo [5/8] Compiling Cython extensions...

python setup.py build_ext ^
    --build-lib "build\cython_ext" ^
    --build-temp "build\temp"

if errorlevel 1 (
    echo [ERROR] Cython compilation failed.
    goto :ERROR
)

REM Verify generated extensions.

set "PYD_FOUND="

for %%F in ("build\cython_ext\*.pyd") do (
    if exist "%%~fF" (
        set "PYD_FOUND=1"
        echo [OK] Generated: %%~nxF
    )
)

if not defined PYD_FOUND (
    echo [ERROR] No compiled .pyd extensions found.
    goto :ERROR
)

REM ============================================================
REM 6. RUN PYINSTALLER
REM ============================================================

echo.
echo [6/8] Building executable with PyInstaller...

python -m PyInstaller "%SPEC_FILE%" ^
    --noconfirm ^
    --clean ^
    --distpath "dist" ^
    --workpath "build\pyinstaller"

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    goto :ERROR
)

REM ============================================================
REM 7. VERIFY BUILD OUTPUT
REM ============================================================

echo.
echo [7/8] Verifying executable...

if not exist "%FINAL_EXE%" (
    echo [ERROR] Executable was not generated.
    echo Expected location:
    echo %FINAL_EXE%
    goto :ERROR
)

for %%F in ("%FINAL_EXE%") do set "EXE_SIZE=%%~zF"

if "%EXE_SIZE%"=="0" (
    echo [ERROR] Executable is empty.
    goto :ERROR
)

echo [OK] Executable generated successfully.
echo [OK] Size: %EXE_SIZE% bytes

REM ============================================================
REM 8. COPY EXECUTABLE TO PROJECT ROOT
REM ============================================================

echo.
echo [8/8] Copying executable to project directory...

copy /Y "%FINAL_EXE%" "%PROJECT_DIR%\%EXE_NAME%" >nul

if errorlevel 1 (
    echo [ERROR] Could not copy executable.
    goto :ERROR
)

if not exist "%PROJECT_DIR%\%EXE_NAME%" (
    echo [ERROR] Final executable verification failed.
    goto :ERROR
)

REM ============================================================
REM SUCCESS
REM ============================================================

echo.
echo ============================================================
echo                  BUILD SUCCESSFUL
echo ============================================================
echo.
echo Executable:
echo %PROJECT_DIR%\%EXE_NAME%
echo.
echo Distribution:
echo %PROJECT_DIR%\%FINAL_DIR%
echo.
echo File size: %EXE_SIZE% bytes
echo.
echo ============================================================

popd
pause
exit /b 0

REM ============================================================
REM ERROR HANDLER
REM ============================================================

:ERROR

echo.
echo ============================================================
echo                    BUILD FAILED
echo ============================================================
echo.
echo Project directory:
echo %PROJECT_DIR%
echo.
echo Check the error messages above.
echo.
echo ============================================================

popd
pause
exit /b 1

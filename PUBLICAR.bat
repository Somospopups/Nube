@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title Nube - publicar en GitHub Pages

set "REPO_URL=https://github.com/Somospopups/Nube.git"
set "SETTINGS=https://github.com/Somospopups/Nube/settings/pages"
set "SITE=https://somospopups.github.io/Nube/"

where git >nul 2>nul
if errorlevel 1 (
  echo.
  echo No encontre Git instalado.
  echo Abriendo la pagina de descarga oficial. Instalalo y volve a ejecutar este archivo.
  start "" "https://git-scm.com/download/win"
  pause
  exit /b 1
)

set "TMP=%TEMP%\nube-publicar-%RANDOM%%RANDOM%"
set "SRC=%~dp0"
if "%SRC:~-1%"=="\" set "SRC=%SRC:~0,-1%"
if exist "%TMP%" rmdir /s /q "%TMP%"
mkdir "%TMP%" >nul 2>nul
if errorlevel 1 (
  echo No se pudo crear la carpeta temporal.
  pause
  exit /b 1
)

echo.
echo Clonando el repositorio Nube...
git clone --quiet "%REPO_URL%" "%TMP%\repo" 2>nul
if errorlevel 1 (
  echo No se pudo clonar el repositorio. Verificá que exista y tené acceso.
  pause
  exit /b 1
)
if not exist "%TMP%\repo\.git" (
  echo No se creo el repositorio local.
  pause
  exit /b 1
)
pushd "%TMP%\repo"
if errorlevel 1 (
  echo No se pudo entrar en la carpeta del repositorio.
  pause
  exit /b 1
)

if exist "%TMP%\repo\index.html" (
  echo.
  echo El repositorio ya contiene archivos. Para no sobrescribir nada, esta entrega se cancelo.
  echo Descargá el ZIP y revisalo conmigo antes de subir.
  pause
  exit /b 2
)

git checkout -b main 2>nul
if errorlevel 1 git symbolic-ref HEAD refs/heads/main

echo.
echo Copiando los archivos de la entrega...
robocopy "%SRC%" "%TMP%\repo" /E /XD .git .venv venv __pycache__ backend\.venv .pytest_cache /XF nube.db *.pyc .env *.zip >nul
if errorlevel 8 (
  echo No se pudieron copiar los archivos.
  pause
  exit /b 3
)

git add -A
git -c user.name="POPUPS" -c user.email="publicar@somospopups.local" commit -q -m "Nube - primera entrega v1.0.0"
if errorlevel 1 (
  echo No se pudo crear el commit inicial.
  pause
  exit /b 4
)

echo.
echo Subiendo a GitHub. Se puede abrir una ventana de autenticacion...
git push -u origin main
if errorlevel 1 (
  echo.
  echo El push no termino. No se forzo nada. Revisa el mensaje anterior.
  pause
  exit /b 5
)

echo.
echo Publicacion enviada. Ahora configurar Pages:
echo   Source: Deploy from a branch
echo   Branch: main
echo   Folder: ^(root^)
echo   Guardar.
echo.

start "" "%SETTINGS%"
start "" "%SITE%"
echo Listo. Si la pagina aun no aparece, esperá unos segundos y recargá.
pause
popd
endlocal

@echo off
setlocal
title VyshMarket - Gateway (8080)
pushd "%~dp0" || exit /b 1

if /i "%~1"=="--logs" goto logs
docker compose up -d --wait gateway
if errorlevel 1 goto failed

:logs
echo Gateway: http://localhost:8080/
echo Close this window to stop viewing logs. Containers keep running.
docker compose logs --follow --tail 50 gateway
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo Could not run Gateway. Check Docker Desktop and the error above.
popd
pause
exit /b 1

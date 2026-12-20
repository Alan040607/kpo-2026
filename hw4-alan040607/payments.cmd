@echo off
setlocal
title VyshMarket - Payments (8082)
pushd "%~dp0" || exit /b 1

if /i "%~1"=="--logs" goto logs
docker compose up -d --wait --build payments payments-worker
if errorlevel 1 goto failed

:logs
echo Payments: http://localhost:8082/accounts/docs
echo Close this window to stop viewing logs. Containers keep running.
docker compose logs --follow --tail 50 payments payments-worker
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo Could not run Payments. Check Docker Desktop and the error above.
popd
pause
exit /b 1

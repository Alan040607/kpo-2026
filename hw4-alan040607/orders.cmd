@echo off
setlocal
title VyshMarket - Orders (8081)
pushd "%~dp0" || exit /b 1

if /i "%~1"=="--logs" goto logs
docker compose up -d --wait --build orders orders-worker
if errorlevel 1 goto failed

:logs
echo Orders: http://localhost:8081/orders/docs
echo Close this window to stop viewing logs. Containers keep running.
docker compose logs --follow --tail 50 orders orders-worker
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo Could not run Orders. Check Docker Desktop and the error above.
popd
pause
exit /b 1

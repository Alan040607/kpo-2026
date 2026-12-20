@echo off
setlocal
title VyshMarket - Startup
pushd "%~dp0" || exit /b 1

docker compose up -d --build --wait
if errorlevel 1 (
    echo Could not start VyshMarket. Check Docker Desktop and the error above.
    popd
    pause
    exit /b 1
)

start "VyshMarket - Orders" "%ComSpec%" /d /c call orders.cmd --logs
start "VyshMarket - Payments" "%ComSpec%" /d /c call payments.cmd --logs
start "VyshMarket - Gateway" "%ComSpec%" /d /c call gateway.cmd --logs
popd
exit /b 0

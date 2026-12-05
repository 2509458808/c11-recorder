@echo off
setlocal
cd /d "%~dp0"
echo Local ON-DEMAND four-channel TEST publisher
set /p VEHICLE_URL=Server root URL (example http://127.0.0.1:8888): 
set /p VEHICLE_ACCOUNT=Vehicle account: 
python push_test_frames.py --url "%VEHICLE_URL%" --ask-password --duration 3600
pause

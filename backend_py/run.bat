@echo off
REM Double-click to start the backend (Windows). Run setup once first: see README.
call venv\Scripts\activate
uvicorn main:app --reload --port 8081
pause

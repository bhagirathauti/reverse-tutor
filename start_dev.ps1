# Launches ReverseTutor backend (FastAPI :8000) and frontend (Vite :5173) in two windows.
$ErrorActionPreference = "Stop"

Write-Host "Starting ReverseTutor backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location 'd:\ReverseTutor\backend'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"
)

Write-Host "Starting ReverseTutor frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location 'd:\ReverseTutor\frontend'; npm run dev"
)

Write-Host "Both servers launched. Open http://localhost:5173 in your browser." -ForegroundColor Green

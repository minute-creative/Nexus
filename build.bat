@echo off
echo === Building Nexus .exe ===
pip install pyinstaller

pyinstaller --onefile --windowed ^
  --name Nexus ^
  --icon ui\assets\icon.ico ^
  --add-data "ui;ui" ^
  --hidden-import PySide6.QtCore ^
  --hidden-import PySide6.QtWidgets ^
  --hidden-import PySide6.QtGui ^
  --hidden-import llama_cpp ^
  --hidden-import fastapi ^
  --hidden-import uvicorn ^
  --hidden-import mcp ^
  --hidden-import playwright ^
  main.py

echo.
echo === Build complete: dist\Nexus.exe ===
pause

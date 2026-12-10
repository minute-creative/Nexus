@echo off
echo === Building Nexus .exe ===

pip install pyinstaller
pip install -r requirements.txt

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
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols ^
  --hidden-import uvicorn.protocols.http ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.lifespan ^
  --hidden-import uvicorn.lifespan.on ^
  --hidden-import mcp ^
  --hidden-import playwright ^
  --hidden-import faster_whisper ^
  --hidden-import ctranslate2 ^
  --hidden-import tokenizers ^
  --hidden-import huggingface_hub ^
  --hidden-import sounddevice ^
  --hidden-import soundfile ^
  --hidden-import scipy ^
  --collect-all faster_whisper ^
  --collect-all ctranslate2 ^
  --collect-all sounddevice ^
  --collect-all soundfile ^
  main.py

echo.
echo === Build complete: dist\Nexus.exe ===
pause

@echo off
echo === Nexus Setup ===
python -m pip install --upgrade pip

echo Installing base dependencies...
pip install PySide6 fastapi "uvicorn[standard]" mcp httpx pydantic psutil playwright

echo Installing Playwright Chromium...
python -m playwright install chromium

echo Trying llama-cpp-python with Vulkan (Intel Iris Xe)...
set CMAKE_ARGS=-DGGML_VULKAN=on
pip install llama-cpp-python --no-cache-dir
if %ERRORLEVEL% NEQ 0 (
    echo Vulkan build failed, falling back to CPU...
    set CMAKE_ARGS=
    pip install llama-cpp-python --no-cache-dir
)

echo.
echo === Setup complete! Run: python main.py ===
pause

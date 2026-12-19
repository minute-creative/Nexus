# PyInstaller spec for Nexus
# Build: pyinstaller nexus.spec

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

block_cipher = None
root = Path(SPECPATH)

# Speech to text. The plugin for AI chips is large and not used.
speech_binaries, speech_datas, speech_imports = [], [], []
for package in ('faster_whisper', 'openvino', 'openvino_tokenizers'):
    datas, binaries, imports = collect_all(package)
    speech_datas += [d for d in datas if 'intel_npu' not in d[0]]
    speech_binaries += [b for b in binaries if 'intel_npu' not in b[0]]
    speech_imports += imports

a = Analysis(
    ['main.py'],
    pathex=[str(root)],
    binaries=speech_binaries,
    datas=[
        ('ui/assets', 'ui/assets'),
        ('config', 'config'),
    ] + speech_datas,
    hiddenimports=[
        # Qt
        'PySide6.QtSvg',
        'PySide6.QtXml',
        'PySide6.QtNetwork',
        # core backend
        'llama_cpp',
        'psutil',
        # API server
        'fastapi',
        'uvicorn',
        'uvicorn.logging',
        'uvicorn.loops',
        'uvicorn.loops.auto',
        'uvicorn.protocols',
        'uvicorn.protocols.http',
        'uvicorn.protocols.http.auto',
        'uvicorn.lifespan',
        'uvicorn.lifespan.on',
        # MCP
        'mcp',
        # Phase 4 – RAG / document indexing
        'tokenizers',
        'huggingface_hub',
        'pypdf',
        'docx',
        # Phase 5 – agent / tools
        'backend.agent_runner',
        'backend.automation',
        'backend.tool_executor',
        'backend.document_indexer',
        'backend.document_parser',
        'backend.embedding_engine',
        'backend.vector_store',
        'backend.rag_engine',
        'backend.cloud_folder_sync',
        # media / transcription
        'faster_whisper',
        'ctranslate2',
        'sounddevice',
        'soundfile',
        'scipy',
        'scipy.signal',
        # browser
        'playwright',
        'playwright.async_api',
        # utilities
        'PIL',
        'PIL.Image',
        'requests',
        'httpx',
        'gitpython',
        'git',
        'pydantic',
    ] + speech_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'notebook', 'jupyter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Nexus',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon='ui/assets/icon.ico',
    version='installer/version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Nexus',
)

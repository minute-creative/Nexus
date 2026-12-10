# PyInstaller spec for Nexus
# Build: pyinstaller nexus.spec

import sys
from pathlib import Path

block_cipher = None
root = Path(SPECPATH)

a = Analysis(
    ['main.py'],
    pathex=[str(root)],
    binaries=[],
    datas=[
        ('ui/assets', 'ui/assets'),
        ('config', 'config'),
    ],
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
        'sentence_transformers',
        'sentence_transformers.models',
        'sentence_transformers.losses',
        'transformers',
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
    ],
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

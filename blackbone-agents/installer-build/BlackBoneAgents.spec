# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['C:/Users/Angelo/Downloads/blackbone-agents/blackbone-agents/installer-build/stage/app.py'],
    pathex=[],
    binaries=[],
    datas=[('C:/Users/Angelo/Downloads/blackbone-agents/blackbone-agents/installer-build/stage/ui', 'ui'), ('C:/Users/Angelo/Downloads/blackbone-agents/blackbone-agents/installer-build/stage/agents', 'agents'), ('C:/Users/Angelo/Downloads/blackbone-agents/blackbone-agents/installer-build/stage/assets', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='BlackBoneAgents',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:/Users/Angelo/Downloads/blackbone-agents/blackbone-agents/installer-build/stage/assets/icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='BlackBoneAgents',
)

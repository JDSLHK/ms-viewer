# -*- mode: python ; coding: utf-8 -*-
# 正式版打包配置
#
# 注意事项（都是踩过的坑）：
#   1. upx=False —— UPX 压缩 Qt 的 DLL 会压坏，导致进程起来但窗口打不开
#   2. 不能 exclude PIL —— matplotlib.colors 强依赖 PIL，排除后启动即崩
#   3. 必须 exclude PyQt5/PyQt6 —— 本机三套 Qt 并存，matplotlib 会优先选
#      PyQt6，与代码用的 PySide6 控件类型不兼容
#   4. console=False —— 双击不弹黑窗；需要看报错时改用 MSViewer_debug.spec


a = Analysis(
    ['msviewer_app.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5', 'PyQt6', 'torch', 'IPython', 'pandas', 'notebook', 'jupyter'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='MSViewer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # 关键：不要压 UPX
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,             # 双击不弹黑窗
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

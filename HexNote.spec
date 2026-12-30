# -*- mode: python ; coding: utf-8 -*-
"""Windows one-file build. Build.ps1 supplies the version resource and bundled files."""
import re
import sys

from PyInstaller.utils.hooks import collect_submodules

version_file, watcher, *assets = sys.argv[1:]
analysis = Analysis(
    ['desktop.py'],
    datas=[(file, '.') for file in [watcher, *assets]],
    hiddenimports=collect_submodules('winrt'),
)

# Windows Graphics Capture supplies still frames. Only omit OpenCV's optional
# video-file backend. Keep its image codecs, extension and other dependencies.
video_plugin = re.compile(r'cv2[\\/]opencv_videoio_ffmpeg\d+_64\.dll', re.I)
binaries = [entry for entry in analysis.binaries if not video_plugin.fullmatch(entry[0])]

exe = EXE(
    PYZ(analysis.pure), analysis.scripts, binaries, analysis.datas, [],
    name='TFT-Round-Review', console=False, upx=False,
    version=version_file, icon=['TFT-Round-Review.ico'],
)

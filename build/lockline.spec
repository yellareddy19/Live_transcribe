# PyInstaller spec for Lockline Live (one-folder, windowed).
# Build with:  build\build.ps1   (or: .venv\Scripts\python.exe -m PyInstaller build\lockline.spec)
import os
from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [
    (os.path.join(ROOT, "chatgpt_prompt.md"), "."),
    (os.path.join(ROOT, "sample_profile.json"), "."),
    (os.path.join(ROOT, "assets", "lockline.ico"), "assets"),
]
binaries, hiddenimports = [], []
for pkg in ("spacy", "thinc", "en_core_web_sm", "srsly", "blis", "cymem", "preshed",
            "murmurhash", "catalogue", "confection", "wasabi", "langcodes",
            "pyaudiowpatch", "assemblyai", "keyring", "websockets"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += ["keyring.backends.Windows", "win32ctypes.core"]

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["PIL", "matplotlib", "IPython", "pytest", "notebook", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LocklineLive",
    console=False,
    icon=os.path.join(ROOT, "assets", "lockline.ico"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Lockline Live", upx=False)

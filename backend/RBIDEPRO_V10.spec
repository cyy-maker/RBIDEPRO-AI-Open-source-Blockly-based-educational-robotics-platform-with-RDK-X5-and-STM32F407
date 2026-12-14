# V9 compatible App/RBIDEPRO.exe + _internal/web_dist; rebuilt from source.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
datas = [(str(root / "frontend" / "dist"), "web_dist")]
binaries, hiddenimports = [], []
for package in ("uvicorn", "pydantic", "pydantic_core", "httpx", "httpcore", "certifi"):
    package_data, package_binaries, package_imports = collect_all(package)
    datas += package_data
    binaries += package_binaries
    hiddenimports += package_imports
a = Analysis([str(root / "backend" / "launcher.py")],
             pathex=[str(root / "backend")], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=["pytest", "tkinter"], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="RBIDEPRO",
          debug=False, strip=False, upx=False, console=False,
          icon=str(root / "installer" / "HuaguangRobot.ico"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="App")

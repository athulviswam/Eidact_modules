# PyInstaller recipe for the Pitot desktop app. Run through build_mac.sh,
# which is the only command you need:  ./desktop/build_mac.sh
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

HERE = Path(SPECPATH)
ROOT = HERE.parent

datas = [(str(ROOT / d), d) for d in ("web", "config", "contracts", "semantic", "sql", "migrations", "demo")]
binaries = []
hiddenimports = collect_submodules("uvicorn") + collect_submodules("eidact") + [
    "multipart", "python_multipart", "psycopg_pool", "zoneinfo", "tzdata", "openpyxl", "yaml"]

# The embedded Postgres is copied exactly as installed: its programs find their
# plug-ins by relative path, so PyInstaller mustn't move any of them.
import pgserver
PG = Path(pgserver.__file__).parent
datas.append((str(PG / "pginstall"), "pgserver/pginstall"))
hiddenimports += collect_submodules("pgserver")

# Other packages with their own binaries or data: DuckDB, the Postgres driver,
# the app window, and the time zone database.
for pkg in ("duckdb", "psycopg", "psycopg_binary", "webview", "tzdata"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:          # webview isn't needed for a test build on Linux
        print(f"skipping {pkg}: {e}")

a = Analysis([str(HERE / "pitot_app.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=["tkinter", "matplotlib", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Pitot", console=False, upx=False,
          icon=str(HERE / ("Pitot.icns" if sys.platform == "darwin" else "Pitot.ico")))
coll = COLLECT(exe, a.binaries, a.datas, name="Pitot", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll, name="Pitot.app", icon=str(HERE / "Pitot.icns"), bundle_identifier="com.eidact.pitot",
        info_plist={
            "CFBundleName": "Pitot",
            "CFBundleDisplayName": "Pitot",
            "CFBundleShortVersionString": "0.3.0",
            "CFBundleVersion": "0.3.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSHumanReadableCopyright": "© 2026 Eidact Technologies",
        })

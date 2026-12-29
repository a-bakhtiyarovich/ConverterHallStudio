# Сборка для Mac с чипом M: PyInstaller делает обычную программу .app.
import os
import sys
import sysconfig
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
import paths  # noqa: E402

LICENSES = ROOT / "build" / f"{paths.VERSION}-mac" / "Лицензии"
# PyAV собран для macOS 14. Python из Homebrew бывает новее, тогда и программе нужна система не старше.
own = str(sysconfig.get_config_var("MACOSX_DEPLOYMENT_TARGET") or "14.0")
minimum = max("14.0", own, key=lambda v: [int(n) for n in v.split(".")])

code = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "ui" / "static"), "ui/static"), (str(LICENSES), "licenses")],
    excludes=["tkinter", "matplotlib", "PIL", "IPython", "pytest", "setuptools", "pip", "PyQt5", "PyQt6", "PySide6", "gi", "cefpython3"],
)
exe = EXE(
    PYZ(code.pure), code.scripts, [],
    name=paths.NAME, exclude_binaries=True, console=False, upx=False,
    target_arch="arm64", codesign_identity=os.environ.get("CHS_SIGN"),
)
BUNDLE(
    COLLECT(exe, code.binaries, code.datas, name=paths.NAME, upx=False),
    name=f"{paths.NAME}.app",
    icon=str(ROOT / "setup" / "art" / "icon.icns"),
    bundle_identifier="uz.wolf-corp.carrozzeria-hall-studio",
    version=paths.VERSION,
    info_plist={
        "CFBundleDisplayName": paths.NAME,
        "CFBundleVersion": paths.VERSION,
        "CFBundleDevelopmentRegion": "ru",
        "LSMinimumSystemVersion": minimum,
        "LSApplicationCategoryType": "public.app-category.music",
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "© 2026 WolfCorp",
        # окно открывает страницу со своего же компьютера, http://127.0.0.1
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSAllowsArbitraryLoadsInWebContent": True},
    },
)

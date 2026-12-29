# Сборка программы: PyInstaller кладёт рядом с exe папку с компонентами.
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
import paths  # noqa: E402

number = tuple(int(n) for n in paths.VERSION.split(".")) + (0,)
about = VSVersionInfo(
    ffi=FixedFileInfo(filevers=number, prodvers=number),
    kids=[
        StringFileInfo([StringTable("041904B0", [
            StringStruct("CompanyName", "WolfCorp"),
            StringStruct("FileDescription", paths.NAME),
            StringStruct("ProductName", paths.NAME),
            StringStruct("FileVersion", paths.VERSION),
            StringStruct("ProductVersion", paths.VERSION),
            StringStruct("LegalCopyright", "© 2026 WolfCorp"),
            StringStruct("OriginalFilename", f"{paths.NAME}.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0419, 1200])]),
    ],
)
code = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "ui" / "static"), "ui/static")],
    excludes=["tkinter", "matplotlib", "PIL", "IPython", "pytest", "setuptools", "pip", "PyQt5", "PyQt6", "PySide6", "gi", "cefpython3"],
)
exe = EXE(
    PYZ(code.pure), code.scripts, [],
    name=paths.NAME, icon=str(ROOT / "ui" / "static" / "brand" / "wolfcorp.ico"), version=about,
    exclude_binaries=True, console=False, upx=False,
    # имя своё, а не «components»: при обновлении установщик очищает эту папку целиком
    contents_directory="hall-studio-components",
)
COLLECT(exe, code.binaries, code.datas, name=paths.NAME, upx=False)

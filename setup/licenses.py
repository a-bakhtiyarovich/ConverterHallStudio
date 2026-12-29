"""Собрать лицензии компонентов, которые едут вместе с программой: python setup/licenses.py <файл>"""
from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import paths  # noqa: E402

SOURCE = paths.UPDATES.split("/releases")[0]
HEAD = f"""{paths.NAME} {paths.VERSION}

Код программы открыт под лицензией MIT: {SOURCE}

В установленную программу входят компоненты под GNU GPL (pedalboard, mutagen, а также
x264 и x265 внутри PyAV), поэтому собранная программа целиком распространяется на
условиях GNU GPL версии 3: ею можно пользоваться и делиться, исходный код доступен всем
по ссылке выше. Исходный код компонентов: https://pypi.org/project/<имя>/<версия>/ и
https://github.com/PyAV-Org/pyav-ffmpeg (FFmpeg и его библиотеки).

Python {sys.version.split()[0]}: лицензия PSF, https://docs.python.org/3/license.html
"""


def bundled() -> dict[str, metadata.Distribution]:
    """Библиотеки из requirements.txt и всё, что нужно им самим."""
    wanted = re.findall(r"^([\w.-]+)==", (ROOT / "requirements.txt").read_text("utf-8"), re.M)
    found: dict[str, metadata.Distribution] = {}
    while wanted:
        name = re.sub(r"[-_.]+", "-", wanted.pop()).lower()
        if name in found:
            continue
        try:
            found[name] = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # зависимость не для Windows
        for need in found[name].requires or ():
            if "extra ==" not in need:
                wanted.append(re.match(r"[\w.-]+", need).group())
    return dict(sorted(found.items()))


def main(target: Path) -> None:
    parts = [HEAD]
    for name, dist in bundled().items():
        about = dist.metadata
        kind = about.get("License-Expression") or next(
            (c.split("::")[-1].strip() for c in about.get_all("Classifier") or () if c.startswith("License ::")), "") or (about.get("License") or "").split("\n")[0]
        parts.append(f"{'=' * 78}\n{name} {dist.version}: {kind}\n{'=' * 78}\n")
        for file in dist.files or ():
            if ".dist-info" in str(file) and re.search(r"licen[sc]e|copying|notice", file.name, re.I) and file.locate().is_file():
                parts.append(file.locate().read_text("utf-8", errors="replace").strip() + "\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(parts), "utf-8-sig", newline="\r\n")
    print("Лицензии:", target)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

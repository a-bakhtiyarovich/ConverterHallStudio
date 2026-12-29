#!/bin/bash
# Собрать программу и образ .dmg для Mac с чипом M:  setup/build_mac.sh
# Подпись: CHS_SIGN="Developer ID Application: …" setup/build_mac.sh. Без неё подпись местная, и чужой Mac предупредит.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1
if [[ "$(uname -s) $(uname -m)" != "Darwin arm64" ]]; then echo "Нужен Mac с чипом M и обычный терминал, без Rosetta."; exit 1; fi
python=.venv/bin/python
if [[ ! -x $python ]]; then echo "Сначала запустите ./run.sh: он поставит библиотеки."; exit 1; fi
if [[ "$($python -c 'import platform; print(platform.machine())')" != arm64 ]]; then echo "Python в .venv собран для Intel. Нужен Python для Apple Silicon."; exit 1; fi

version=$($python -c 'import paths; print(paths.VERSION)')
name=$($python -c 'import paths; print(paths.NAME)')
out="build/$version-mac"
dmg="build/CarrozzeriaHallStudio-$version-mac-arm64.dmg"

echo "Библиотеки"
$python -m pip install --disable-pip-version-check -q -r requirements.txt -r setup/requirements.txt
echo "Лицензии"
mkdir -p "$out/Лицензии"
$python setup/licenses.py "$out/Лицензии/Лицензии компонентов.txt"
cp LICENSE "$out/Лицензии/Лицензия.txt"
echo "Программа"
$python -m PyInstaller setup/hall_studio_mac.spec --noconfirm --distpath "$out" --workpath build/work-mac --log-level ERROR
codesign --verify --deep --strict "$out/$name.app"
echo "Образ для установки"
stage=$(mktemp -d)
ditto "$out/$name.app" "$stage/$name.app"
ditto "$out/Лицензии" "$stage/Лицензии"
ln -s /Applications "$stage/Программы"
hdiutil create -quiet -ov -format UDZO -volname "$name" -srcfolder "$stage" "$dmg"
echo "Нужна macOS $(/usr/libexec/PlistBuddy -c 'Print LSMinimumSystemVersion' "$out/$name.app/Contents/Info.plist") или новее"
du -h "$dmg"
shasum -a 256 "$dmg"

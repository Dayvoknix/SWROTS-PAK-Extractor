"""Build the single-file SWROTS_Pak_Extractor.exe.

Run this from the project folder:

    python build_exe.py

The result is a single EXE that runs on its own with no Python installed.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
ENTRY_POINT = HERE / 'pak_extractor_drop.py'
NAME = 'SWROTS_Pak_Extractor'

# Uncomment the example line below and point it at your .ico file to give the EXE an icon.
# ICON = Path(r'C:\<User>\Path\Example\my_icon.ico')

# The MSH and STX readers are loaded by path at run time, so they have to be
# shipped inside the executable.
DATA_FILES = [
    (HERE / 'msh_reader.py', 'extractor_lib'),
    (HERE / 'stx_reader.py', 'extractor_lib'),
]


def main():
    if not ENTRY_POINT.is_file():
        print(f'Cannot find {ENTRY_POINT}')
        return 1

    missing = [str(src) for src, _ in DATA_FILES if not src.is_file()]
    if missing:
        print('Cannot find: ' + ', '.join(missing))
        return 1

    args = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm',
        '--clean',
        '--onefile',
        '--console',
        '--name', NAME,
        '--distpath', str(HERE / 'dist'),
        '--workpath', str(HERE / 'build' / 'work'),
        '--specpath', str(HERE / 'build'),
    ]

    for src, dest in DATA_FILES:
        args += ['--add-data', f'{src}{os.pathsep}{dest}']

    # Uncomment these too when you set an ICON path above.
    # if ICON.is_file():
    #     args += ['--icon', str(ICON)]
    # else:
    #     print(f'Note: icon not found at {ICON}, building without one.')

    args.append(str(ENTRY_POINT))

    print('Building...')
    result = subprocess.run(args, cwd=str(HERE))
    if result.returncode != 0:
        print('Build failed.')
        return result.returncode

    built = HERE / 'dist' / f'{NAME}.exe'
    if not built.is_file():
        print('Build finished but the executable is missing.')
        return 1

    shutil.copy2(built, HERE / f'{NAME}.exe')
    print(f'Built {HERE / f"{NAME}.exe"} ({built.stat().st_size:,} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
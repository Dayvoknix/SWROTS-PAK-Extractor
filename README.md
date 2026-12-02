# SW:ROTS PAK Extractor

> ## ⚠️ This software was made by AI
> The whole program was written by an AI assistant, with a human giving the
> instructions, testing the results and deciding what to keep. An AI wrote the
> code, chose the file formats it understands and fixed the bugs. Please treat
> it with the same care you would give any new tool: back up your game files
> first.

A program that extracts the `.pak` archive files from
**Star Wars: Episode III – Revenge of the Sith** (Xbox).

---

## What it does, in one sentence

You give it a `.pak` file. It gives you all the stuff that was inside.

---

## How to use it

1. Find your game folder.

2. Inside it, find the `GameData` folder, and inside that the `pak` folder.

3. Pick the `.pak` file you want. Drag it onto **`SWROTS_Pak_Extractor.exe`**.
   (You can also drag several at once. You can also double-click the EXE and
   then drop the `.pak` files onto the black window it opens.)
   
4. Wait a moment.

5. Done! Look in the **`Output`** folder next to the EXE. Your files are in
   there, in a folder named after the `.pak` file you used.

### What comes out

The files keep the same names and the same folders they had inside the
archive, so `meshes\chars\...\*.msh` stays `meshes\chars\...\*.msh`.

```
Output\
└── res_m01_sep_hangar_01_extracted\
    ├── animation\
    ├── audio\
    ├── cinematics\
    ├── dialogue\
    ├── effects\
    ├── gameinfo\
    ├── interfc\
    ├── levels\
    ├── meshes\
    ├── textures\
    └── _segments\
```

If the `.pak` was not split into pieces, there is no `_segments` folder at all.

### The `_segments` folder

Some `.pak` files are split into pieces (see Additional info below). Each piece
is not only a bag of the same files as the main archive: it also carries two
blocks of data that the main file never mentions, the level's baked lighting and
its world geometry. They are kept here so nothing is quietly thrown away.

```
Output\res_m01_sep_hangar_01_extracted\_segments\
    res_m01_sep_hangar_01_seg00_lighting.bin
    res_m01_sep_hangar_01_seg00_geometry.bin
    res_m01_sep_hangar_01_seg01_lighting.bin
    res_m01_sep_hangar_01_seg01_geometry.bin
    ...
```

Together those blocks are about a fifth of each piece, so they are not padding.
They are saved as raw bytes because what is inside them is not understood yet.

### What if I run it twice?

The second run does not overwrite the first one. It makes a new folder with a
number on the end, like `res_m01_sep_hangar_01_extracted_2`.

### Is it safe?

Duh. The tool only ever writes inside the `Output` folder next to the EXE.
It also refuses to write any file whose name would try to escape that folder.

---

## Additional info

Some of the game's `.pak` files are split into pieces. You will see files
like this:

```
res_m01_sep_hangar_01.pak        <- the main file
res_m01_sep_hangar_01_seg00.pak  <- piece 0
res_m01_sep_hangar_01_seg01.pak  <- piece 1
res_m01_sep_hangar_01_seg02.pak  <- piece 2
res_m01_sep_hangar_01_seg03.pak  <- piece 3
```

The main file only says *where* the real data lives; the actual data is in the
`seg` pieces. The extractor understands this by itself.

- If you drop the **main** file, it finds the `seg` pieces next to it and
  puts everything back together for you.
- If you drop a **seg** piece, it looks for its main file next to it and uses
  that one instead.

So either way works, as long as the files are in the same folder. If a piece
is missing, the tool says so out loud instead of pretending everything is
fine.

---

## For people who want to look inside the code

| File | What it does |
| --- | --- |
| `pak_extractor_drop.py` | The main program. This is what the EXE runs. |
| `pakparse.py` | Reads the `.pak` archive format and hands out the files inside. |
| `msh_reader.py` | Works out the true length of a `.msh` mesh file. |
| `stx_reader.py` | Works out the true length of a `.stx` texture file. |
| `build_exe.py` | Packs the program into the single `SWROTS_Pak_Extractor.exe`. |

### Running it from Python

```bash
python pak_extractor_drop.py path/to/some.pak
```

### Building the EXE yourself

You need Python and PyInstaller.

```bash
pip install -r requirements.txt
python build_exe.py
```

The finished EXE appears next to `build_exe.py`.

---

## Credits

Thank you to **[jedijosh920/SWROTS-PC](https://github.com/jedijosh920/SWROTS-PC)**
for providing the documentation of the `.pak`, `.stx`, `.msh`, and other relevant file formats.
Their format notes are the reason this tool knows how to read the archives at
all. Please go and give them a star.

---

## License

GPL-3.0 — see [LICENSE](LICENSE).

Copyright (C) 2026  Dayvoknix

This program is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License as published by the Free
Software Foundation, version 3.

This program is distributed in the hope that it will be useful, but WITHOUT
ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
FOR A PARTICULAR PURPOSE.  See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program.  If not, see <https://www.gnu.org/licenses/>.

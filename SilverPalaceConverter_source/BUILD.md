# Building the portable release

1. Portable CPython 3.12 for Windows x64 (python-build-standalone) in `python/`.
2. `pip install numpy texture2ddecoder astc-encoder-py` into that Python.
3. In `tools/`: retoc.exe, repak.exe, 7z.exe, 7z.dll, adb.exe, AdbWinApi.dll, AdbWinUsbApi.dll (from their official releases).
4. Build the launcher with MinGW-w64, inside `launcher/`:

       windres launcher.rc launcher.o
       gcc -municode -mwindows -O2 -s launcher.c launcher.o -o ../SilverPalaceConverter.exe

Ship each third-party license in `licenses/`.

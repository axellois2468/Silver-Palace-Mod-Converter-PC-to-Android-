# Silver Palace Mod Converter (PC → Android)

## [Download from GameBanana](https://gamebanana.com/tools/25741)

Unofficial fan tool. Windows 64-bit. Nothing to install.

## Features

- Converts PC textures to the Android format (ASTC)
- Converts script mods (experimental)
- Enables a touch gesture for mods that already have a menu
- Adds auto-close to supported menus (SPModMenu)
- Processes several mods at once, including mod variants
- Accepts loose files, folders, `.zip`, `.rar` and `.7z`
- Optional shadow fix for each mod
- Sends converted mods to your phone over USB

## Quick start

1. Extract the **whole** folder (do not run it from inside the zip).
2. Run `SilverPalaceConverter.exe`.
3. Put your PC mods in the `Mods` folder, or choose another folder with **Browse**.
   Loose files and archives are moved into their own subfolders.
4. Select the mods and press **Convert selected**.
5. Press **Send to phone**, or copy the files of each folder inside `Converted` to:

```
Android/data/com.elementagames.silverpalace.google/files/UnrealGame/SilverPalace/SilverPalace/Saved/Paks/
```

## Send to phone (first time only)

1. Settings > About phone: tap **Build number** 7 times.
2. Settings > Developer options: enable **USB debugging**.
3. Connect the phone by USB and accept **Allow USB debugging?**

Turn USB debugging off when you no longer need it.

## Options

- **Menu gesture:** replaces the keyboard key of a mod's menu with a touch gesture (Touch3 = three fingers). It does not add menus to mods.
- **Shadow fix:** use it only if a mod shows stains or odd shadows on Android. Some shading detail is lost.
- Options that replace the same files cannot be selected together.

## Not supported

UE4SS, DLL, XXMI, ReShade and PC-only shaders. Not every mod will work: some meshes, scripts or menus behave differently on Android.

## Troubleshooting

- Windows SmartScreen or an antivirus may warn you because the program is not signed.
- If it does not open, check `error.log` in the program folder.
- Oodle-compressed mods may need an internet connection the first time.
- To remove a mod, delete its files from the `Paks` folder on the phone.

## Security and transparency

The source code is available in this repository. All rights reserved.

- The app's own code makes no internet connections. The bundled `retoc` tool may download Oodle (`oo2core_9_win64.dll`) if a mod needs it.
- **Send to phone** only copies files to the game's `Paks` folder.

**SHA-256 of the release zip:** `PASTE_HASH_HERE`
**VirusTotal report:** PASTE_LINK_HERE

## Disclaimer

Not affiliated with the developers or publisher of Silver Palace. Modding an online game may break its terms of service and put your account at risk. Use it at your own risk. Do not redistribute converted mods without their author's permission.

## Credits

License texts are in the `licenses` and `python` folders of the download.

[retoc](https://github.com/trumank/retoc) and [repak](https://github.com/trumank/repak) (trumank), [7-Zip](https://www.7-zip.org) (Igor Pavlov; includes unRAR code), Android Debug Bridge (AOSP), [Python](https://github.com/astral-sh/python-build-standalone), [NumPy](https://github.com/numpy/numpy), [texture2ddecoder](https://pypi.org/project/texture2ddecoder/), astc-encoder (Arm) with [astc-encoder-py](https://pypi.org/project/astc-encoder-py/), and archspec.

The Android robot is reproduced or modified from work created and shared by Google and used according to the Creative Commons 3.0 Attribution License.
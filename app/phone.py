"""Copies converted mods to a phone with adb (USB debugging)."""
import os, shlex, shutil, subprocess
import engine

PAKS = ("/sdcard/Android/data/com.elementagames.silverpalace.google/files/"
        "UnrealGame/SilverPalace/SilverPalace/Saved/Paks")
EXT = {".pak", ".utoc", ".ucas", ".sig"}
started = False

def adb(*args, serial=None, timeout=60):
    exe = engine.APP / "tools" / "adb.exe"
    exe = str(exe) if os.name == "nt" else shutil.which("adb")
    cmd = [exe] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, **engine.HIDE)

def detect():
    """('ok', serial), ('none', None), ('unauthorized', None) or ('many', None)."""
    global started
    exe = engine.APP / "tools" / "adb.exe"
    # the background server must not inherit our pipes, or the next call would never return
    subprocess.run([str(exe) if os.name == "nt" else shutil.which("adb"), "start-server"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, **engine.HIDE)
    started = True
    rows = [l.split("\t") for l in adb("devices").stdout.splitlines() if "\t" in l]
    ready = [r[0] for r in rows if r[1] == "device"]
    if len(ready) == 1:
        return "ok", ready[0]
    if ready:
        return "many", None
    return ("unauthorized" if any(r[1] == "unauthorized" for r in rows) else "none"), None

def send(mods, progress):
    """Returns (status, detail): ok, none, unauthorized, many, nofiles, clash, nogame or error."""
    files = [f for m in mods if (engine.OUTPUT / m).is_dir()
             for f in sorted((engine.OUTPUT / m).iterdir()) if f.suffix.lower() in EXT]
    if not files:
        return "nofiles", ""
    names = [f.name.lower() for f in files]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        return "clash", ", ".join(twice)
    state, serial = detect()
    if state != "ok":
        return state, ""
    if adb("shell", f"ls -d {shlex.quote(PAKS.rsplit('/', 1)[0])}", serial=serial).returncode:
        return "nogame", ""
    adb("shell", f"mkdir -p {shlex.quote(PAKS)}", serial=serial)
    total, done = sum(f.stat().st_size for f in files) or 1, 0
    present = list_mods(serial)
    home = {}                       # nombre del mod -> subcarpeta donde ya esta
    for m in sorted(present, key=lambda m: m["enabled"]):
        folder, _, stem = m["name"].rpartition("/")
        home[stem.lower()] = folder
    for f in files:
        folder = home.get(f.stem.lower(), "")
        remote = f"{PAKS}/{folder}/{f.name}" if folder else f"{PAKS}/{f.name}"
        r = adb("push", str(f), remote, serial=serial, timeout=3600)
        size = adb("shell", f"stat -c %s {shlex.quote(remote)}", serial=serial).stdout.strip()
        if r.returncode or size != str(f.stat().st_size):
            return "error", f"{f.name}: {(r.stderr or r.stdout).strip()[-200:] or 'size does not match'}"
        done += f.stat().st_size
        # las copias viejas se borran solo cuando la nueva ya llego completa
        old = [f"{PAKS if m['enabled'] else OFF}/{x}" for m in present for x in m["files"]
               if x.rsplit("/", 1)[-1].lower() == f.name.lower()]
        old = [x for x in old if x != remote]
        if old:
            adb("shell", "rm -f " + " ".join(q(x) for x in old), serial=serial)
        progress(done / total)
    unlock(serial)
    return "ok", f"{len(files)} file(s)"

def stop():
    if started:
        try:
            adb("kill-server", timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass

OFF = PAKS.rsplit("/", 1)[0] + "/ModsDisabled"      # outside Paks, so the game does not load it
q = shlex.quote

def is_mod(name):
    """Only patch files (_P) that are not the game's own Android packages."""
    stem, ext = os.path.splitext(name.rsplit("/", 1)[-1])
    low = stem.lower()
    return ext.lower() in EXT and low.endswith("_p") and "android" not in low and not low.startswith("global")

def unlock(serial):
    """Files copied with adb belong to adb: let other apps on the phone edit and delete them."""
    for folder in (PAKS, OFF):
        adb("shell", f"cd {q(folder)} 2>/dev/null && {{ chmod 777 . */ ; "
            "chmod 666 *_[pP].* */*_[pP].* ; } 2>/dev/null", serial=serial)

def list_mods(serial):
    unlock(serial)                  # tambien repara lo enviado por versiones anteriores
    mods = {}
    for folder, enabled in ((PAKS, True), (OFF, False)):
        out = adb("shell", f"cd {q(folder)} 2>/dev/null && stat -c '%s|%Y|%n' * */* 2>/dev/null", serial=serial).stdout
        for line in out.splitlines():
            parts = line.strip().split("|", 2)
            if len(parts) == 3 and is_mod(parts[2]):
                stem = os.path.splitext(parts[2])[0]
                m = mods.setdefault((stem, enabled), {"name": stem, "enabled": enabled, "files": [], "size": 0, "time": 0})
                m["files"].append(parts[2])
                m["size"] += int(parts[0])
                m["time"] = max(m["time"], int(parts[1]))
    return sorted(mods.values(), key=lambda m: m["name"].lower())

def change(mods, action, serial):
    """action: enable, disable or delete."""
    for m in mods:
        src = PAKS if m["enabled"] else OFF
        files = " ".join(q(f"{src}/{f}") for f in m["files"])
        if action == "delete":
            cmd = f"rm -f {files}"
        elif (action == "enable") != m["enabled"]:
            dest = PAKS if action == "enable" else OFF
            sub = m["files"][0].rpartition("/")[0]
            dest = f"{dest}/{sub}" if sub else dest
            cmd = f"mkdir -p {q(dest)} && mv -f {files} {q(dest)}/"
        else:
            continue
        r = adb("shell", cmd, serial=serial)
        if r.returncode:
            raise OSError((r.stderr or r.stdout).strip()[-200:] or f"could not {action} {m['name']}")

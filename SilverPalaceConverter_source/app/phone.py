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
    for f in files:
        remote = f"{PAKS}/{f.name}"
        r = adb("push", str(f), remote, serial=serial, timeout=3600)
        size = adb("shell", f"stat -c %s {shlex.quote(remote)}", serial=serial).stdout.strip()
        if r.returncode or size != str(f.stat().st_size):
            return "error", f"{f.name}: {(r.stderr or r.stdout).strip()[-200:] or 'size does not match'}"
        done += f.stat().st_size
        progress(done / total)
    return "ok", f"{len(files)} file(s)"

def stop():
    if started:
        try:
            adb("kill-server", timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass

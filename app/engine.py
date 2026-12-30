"""Scanning and conversion of Silver Palace mods (PC -> Android)."""
import json, os, re, shutil, subprocess, sys, tempfile, zlib
from pathlib import Path
import menu_tactil as menu
import sp_android as tx
import sp_scripts as sc

APP = Path(__file__).resolve().parent.parent
OUTPUT = APP / "Converted"
CACHE = Path(tempfile.gettempdir()) / "sp_converter_cache"
ARCHIVES = {".zip", ".rar", ".7z"}
MODFILES = {".pak", ".utoc", ".ucas", ".sig"}
SKIP = {"android", "para_el_telefono", "scripts_android", "convertido", "sin_boss", "converted"}
HIDE = {"creationflags": 0x08000000} if os.name == "nt" else {}

def files(folder):
    for p in sorted(Path(folder).rglob("*")):
        parts = [x.lower() for x in p.relative_to(folder).parts[:-1]]
        if p.is_file() and not any(x in SKIP or x.endswith("_android") for x in parts):
            yield p

def organize(mods, log):
    """Give every loose mod file or archive its own folder."""
    for f in sorted(Path(mods).iterdir()):
        if not f.is_file() or f.suffix.lower() not in MODFILES | ARCHIVES or f.stem == "global":
            continue
        dest = f.parent / (re.sub(r"\.part\d+$", "", f.stem).strip(" .") or "mod")
        if (dest / f.name).exists() or dest.is_file():
            log(f"Not moved, already exists: {dest.name}/{f.name}")
            continue
        dest.mkdir(exist_ok=True)
        f.rename(dest / f.name)

def extract(archive, dest, log):
    exe = APP / "tools" / "7z.exe"
    seven = str(exe) if exe.exists() and os.name == "nt" else shutil.which("7z")
    r = subprocess.run([seven, "x", "-y", "-p-", f"-o{dest}", str(archive)],
                       stdin=subprocess.DEVNULL, capture_output=True, **HIDE)
    if r.returncode:
        log(f"Could not extract {archive.name} (damaged or password protected)")
    return r.returncode == 0

def unpack(folder, archives, log):
    key = "".join(f"{a}{a.stat().st_size}{a.stat().st_mtime_ns}" for a in archives)
    dest = CACHE / f"{zlib.crc32(key.encode('utf-8', 'replace')):08x}"
    if (dest / ".done").exists():
        return dest
    shutil.rmtree(dest, ignore_errors=True)
    for i, a in enumerate(archives):
        if ".part" in a.name.lower() and not re.search(r"\.part0*1\.rar$", a.name, re.I):
            continue
        sub = dest / f"{i:02d}_{a.stem}"[:60]
        if extract(a, sub, log):
            for inner in [p for p in sub.rglob("*") if p.suffix.lower() in ARCHIVES]:
                extract(inner, inner.with_suffix(""), log)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / ".done").touch()
    return dest

def packages(folder):
    return [p for p in files(folder) if p.name != "global.utoc" and (p.suffix.lower() == ".utoc"
            or p.suffix.lower() == ".pak" and not p.with_suffix(".utoc").exists())]

def scan(mods, log):
    organize(mods, log)
    result, retoc = [], tx.find_retoc() if os.name == "nt" else shutil.which("retoc")
    for folder in sorted(p for p in Path(mods).iterdir() if p.is_dir()):
        if folder.name.lower() in SKIP or folder.name.lower().endswith("_android"):
            continue
        src, pk = folder, packages(folder)
        if not pk:
            archives = [p for p in files(folder) if p.suffix.lower() in ARCHIVES]
            if archives:
                log(f"Extracting {folder.name}...")
                src = unpack(folder, archives, log)
                pk = packages(src)
        pc = sorted({p.name for p in files(src) if p.suffix.lower() in (".dll", ".asi", ".lua", ".ini")})
        if pc:
            log(f"{folder.name}: PC-only files are ignored: {', '.join(pc)}")
        if not pk:
            log(f"{folder.name}: no convertible mod files")
            continue
        ids = [set() for _ in pk]
        if len(pk) > 1 and retoc:
            for i, p in enumerate(pk):
                if p.suffix.lower() == ".utoc":
                    r = subprocess.run([retoc, "list", str(p)], capture_output=True, text=True, errors="replace", **HIDE)
                    ids[i] = {x for x in r.stdout.split() if len(x) == 24 and x.endswith("01")}
        clash = [[j for j, q in enumerate(pk) if j != i and (q.stem.lower() == p.stem.lower() or ids[i] & ids[j])]
                 for i, p in enumerate(pk)]
        result.append({"name": folder.name, "src": str(src), "packages": [str(p) for p in pk],
                       "labels": [str(p.relative_to(src)) for p in pk], "clash": clash})
    return result

# ---- conversion (runs in its own process) ----
def menu_patch(gesture):
    menu.FORZADA, menu.GESTO = None, gesture
    def patch(d, name):
        try:
            info = menu.leer_nombres(d)
            if not info:
                return d
            if {b"OutfitTargets", b"OutfitOpened", b"SPPending"} <= set(info[1]):
                new = menu.parchar_cierre(d)
                print(f"  auto-close added to {name}")
                return new
            if not any(k in n for n in info[1] for k in menu.LECTURA) or gesture.encode() in info[1]:
                return d
            key = menu.elegir_tecla(d, info[1])
            if not key:
                print(f"  WARNING: {name} reads keys but the menu key was not recognized")
                return d
            new = menu.renombrar(d, key, gesture)
            print(f"  menu enabled in {name}: {key} -> {gesture}")
            return new
        except Exception as e:
            print(f"  WARNING: menu patch failed in {name}: {e}")
            return d
    return patch

def convert(mod, job, retoc, repak):
    tx.ARREGLAR = mod["shadow"]
    patch = menu_patch(job["gesture"]) if job["menu"] else None
    with tempfile.TemporaryDirectory() as t:
        new = Path(t)
        for k, f in enumerate(map(Path, mod["selected"])):
            def report(x, k=k):
                print(f"@progress {job['index']} {(k + x) / len(mod['selected']):.3f}")
            tx.PROGRESS = report
            report(0.01)
            pak = f.with_suffix(".pak")
            if f.suffix.lower() == ".utoc":
                tx.process(f, retoc, new, patch)
            else:
                shutil.copy(f, new / f.name)
                pak = f
            if pak.exists() and sc.PC in sc.correr(repak, "list", str(pak)):
                sc.convertir(pak, new, repak)
            report(1)
        out = OUTPUT / mod["name"]
        out.mkdir(parents=True, exist_ok=True)
        for old in out.iterdir():
            if old.is_file() and old.suffix.lower() in MODFILES:
                old.unlink()
        for f in new.iterdir():
            shutil.move(str(f), str(out / f.name))

def main(jobfile):
    sys.stdout.reconfigure(line_buffering=True)
    job = json.loads(Path(jobfile).read_text(encoding="utf-8"))
    retoc, repak = tx.find_retoc(), sc.repak_exe()
    for i, mod in enumerate(job["mods"]):
        job["index"] = i
        print(f"@start {i}\n== {mod['name']} ==")
        try:
            convert(mod, job, retoc, repak)
            print(f"@ok {i}")
        except Exception as e:
            print(f"  ERROR: {e}\n@fail {i}")

if __name__ == "__main__":
    main(sys.argv[1])

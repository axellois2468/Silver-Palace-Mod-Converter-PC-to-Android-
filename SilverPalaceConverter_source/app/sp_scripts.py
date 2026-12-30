#!/usr/bin/env python3
"""Pasa los scripts de un mod de Silver Palace de PC a Android.
Uso: python sp_scripts.py <carpeta, .pak o .zip del mod> [...]
Necesita repak.exe junto a este script (o en el PATH).
Solo cambia ScriptBytecode/PC por ScriptBytecode/MOBILE."""
import posixpath, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

PC, MOVIL = "ScriptBytecode/PC/", "ScriptBytecode/MOBILE/"
SALIDA = "SCRIPTS_ANDROID"

def repak_exe():
    aqui = Path(__file__).resolve().parent.parent / "tools"
    for c in (aqui / "repak.exe", aqui / "repak"):
        if c.exists():
            return str(c)
    return shutil.which("repak") or sys.exit("repak.exe not found in the tools folder.")

def correr(*args):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True).stdout

def convertir(pak, destino, repak):
    """Devuelve True si el pak tenia scripts y quedo convertido."""
    rutas = [r for r in correr(repak, "list", str(pak)).splitlines() if r]
    if not any(PC in r for r in rutas):
        print("  no PC scripts, left as is:", pak.name)
        return False
    with tempfile.TemporaryDirectory() as tmp:
        sacado = Path(tmp) / "x"
        correr(repak, "unpack", "-q", "-o", str(sacado), str(pak))
        archivos = [p.relative_to(sacado).as_posix() for p in sacado.rglob("*") if p.is_file()]
        nuevas = [a.replace(PC, MOVIL) for a in archivos]
        comun = posixpath.commonpath([posixpath.dirname(n) for n in nuevas])
        arbol = Path(tmp) / "y"
        arbol.mkdir()
        for viejo, nuevo in zip(archivos, nuevas):
            d = arbol / posixpath.relpath(nuevo, comun or ".")
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(sacado / viejo, d)
        destino.mkdir(parents=True, exist_ok=True)
        montaje = "../../../" + (comun + "/" if comun else "")
        correr(repak, "pack", "--version", "V11", "--mount-point", montaje, str(arbol), str(destino / pak.name))
    print(f"  scripts converted: {pak.name} ({len(archivos)} files)")
    copias = [posixpath.basename(a) for a in archivos if "_Orig" in a]
    if copias:
        print("  WARNING: contains copies of PC game scripts, they may fail:", ", ".join(copias))
    otros = [a for a in archivos if PC not in a]
    if otros:
        print(f"  WARNING: {len(otros)} non-script files were copied unconverted.")
    return True

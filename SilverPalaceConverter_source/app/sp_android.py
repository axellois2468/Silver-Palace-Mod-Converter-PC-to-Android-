#!/usr/bin/env python3
"""Convierte las texturas de un mod de Silver Palace (PC) a ASTC (Android).
Uso: python sp_android.py <carpeta_o_utoc_del_mod> [...]
Necesita retoc.exe junto a este script (o en el PATH)."""
import json, shutil, struct, subprocess, sys, tempfile, zipfile
from pathlib import Path
import numpy as np
import texture2ddecoder as t2d
from astc_encoder import ASTCConfig, ASTCContext, ASTCImage, ASTCProfile, ASTCSwizzle, ASTCType

BLOCK = 6                       # bloques ASTC 6x6
NEW = b"PF_ASTC_6x6"
FORMATS = {b"PF_DXT1": (8, t2d.decode_bc1), b"PF_DXT5": (16, t2d.decode_bc3),
           b"PF_BC4": (8, t2d.decode_bc4), b"PF_BC5": (16, t2d.decode_bc5),
           b"PF_BC7": (16, t2d.decode_bc7)}

def decode_dxt3(data, w, h):
    a = np.frombuffer(data, np.uint8).reshape(-1, 16)
    color = a.copy(); color[:, :8] = 0      # el color de DXT3 se decodifica igual que en DXT5
    px = np.frombuffer(t2d.decode_bc3(color.tobytes(), w, h), np.uint8).reshape(h, w, 4).copy()
    alfa = np.dstack([a[:, :8] & 15, a[:, :8] >> 4]).reshape(-1, 16) * 17
    px[:, :, 3] = alfa.reshape(h // 4, w // 4, 4, 4).swapaxes(1, 2).reshape(h, w)
    return px.tobytes()

FORMATS[b"PF_DXT3"] = (16, decode_dxt3)
# formatos que Android ya entiende: no hace falta tocarlos
NATIVOS = {"PF_B8G8R8A8", "PF_R8G8B8A8", "PF_G8", "PF_FloatRGBA", "PF_R8", "PF_G16", "PF_R16F"}
M = (1 << 64) - 1

def name_hash(s):               # CityHash64 para nombres de 9 a 16 letras
    s = s.lower(); n = len(s); k2 = 0x9ae16a3b2f90404f
    rot = lambda v, r: ((v >> r) | (v << (64 - r))) & M
    mul = (k2 + n * 2) & M
    a = (int.from_bytes(s[:8], "little") + k2) & M
    b = int.from_bytes(s[-8:], "little")
    c = (rot(b, 37) * mul + a) & M
    d = ((rot(a, 25) + b) * mul) & M
    x = ((c ^ d) * mul) & M; x ^= x >> 47
    y = ((d ^ x) * mul) & M; y ^= y >> 47
    return (y * mul) & M

ctx = ASTCContext(ASTCConfig(ASTCProfile.LDR, BLOCK, BLOCK, 1, 60))

def encode(data, w, h, fmt):
    advance(len(data))
    bw, bh = (w + 3) // 4, (h + 3) // 4
    if len(data) != bw * bh * FORMATS[fmt][0]:
        raise ValueError("unexpected mip size")
    px = np.frombuffer(FORMATS[fmt][1](data, bw * 4, bh * 4), np.uint8).reshape(bh * 4, bw * 4, 4)[:h, :w]
    rgba = px[:, :, [2, 1, 0, 3]].copy()
    if fmt == b"PF_BC5":        # normales en Android: R=G=B=X, A=Y
        x, y = rgba[:, :, 0].copy(), rgba[:, :, 1].copy()
        rgba = np.dstack([x, x, x, y])
    img = ASTCImage(ASTCType.U8, w, h, 1, rgba.tobytes())
    return ctx.compress(img, ASTCSwizzle.from_str("RGBA"))

OPCIONAL = b""          # datos opcionales (.uptnl) del paquete que se esta convirtiendo

ARREGLAR = False        # alisar los canales que Android interpreta distinto
ARREGLOS = {"_lbmaskps": 1, "_mra": 2}       # sufijo: canal (G de LBMaskPS, B de MRA)
arregladas = []

def alisar_canal(mips, fmt, canal):
    def rgba(data, w, h):
        bw, bh = (w + 3) // 4, (h + 3) // 4
        px = FORMATS[fmt][1](data, bw * 4, bh * 4)
        return np.frombuffer(px, np.uint8).reshape(bh * 4, bw * 4, 4)[:h, :w][:, :, [2, 1, 0, 3]]
    def caras(data, w, h):
        una = ((w + 3) // 4) * ((h + 3) // 4) * FORMATS[fmt][0]
        if not una or len(data) % una:
            raise ValueError("unexpected mip size")
        return [data[i:i + una] for i in range(0, len(data), una)]
    m = max(mips, key=lambda m: m[2])
    valor = np.uint8(np.median(rgba(caras(m[1], m[2], m[3])[0], m[2], m[3])[:, :, canal]))
    salida = []
    for _r, data, w, h, _z, _b in mips:
        partes = []
        for cara in caras(data, w, h):
            img = rgba(cara, w, h).copy()
            img[:, :, canal] = valor
            a = ASTCImage(ASTCType.U8, w, h, 1, img.tobytes())
            partes.append(ctx.compress(a, ASTCSwizzle.from_str("RGBA")))
        salida.append(b"".join(partes))
    return salida

PROGRESS = None          # funcion(fraccion 0..1) que avisa el avance
_bytes = [0, 1]          # hecho, total

def advance(n=0, done=None):
    _bytes[0] = done if done is not None else _bytes[0] + n
    if PROGRESS:
        PROGRESS(0.05 + 0.85 * min(1.0, _bytes[0] / _bytes[1]))

def buscar_texturas(exp, names):
    """Posiciones (salto, formato) de los datos de textura dentro de un objeto."""
    res = []
    for fmt in sorted({n for n in names if n.startswith(b"PF_")}):
        fstr = struct.pack("<i", len(fmt) + 1) + fmt + b"\0"
        s = exp.find(fstr)
        while s >= 0:
            for idx in (i for i, n in enumerate(names) if n == fmt):
                k = exp.rfind(struct.pack("<II", idx, 0), max(0, s - 64), s)
                if k >= 0:
                    res.append((s, k + 8, fmt)); break
            s = exp.find(fstr, s + 1)
    return sorted(res)

def leer_textura(exp, s, fmt, res, bulks):
    q = s + len(fmt) + 5
    first_mip, nmips = struct.unpack_from("<ii", exp, q); q += 8
    if not 0 < nmips <= 16:
        raise ValueError("virtual texture or unknown layout")
    mips = []
    for _ in range(nmips):
        r = struct.unpack_from("<i", exp, q)[0]; q += 4
        off, dup, n, flags, _c = res[r]
        if dup != -1 or flags & 0x1000:
            raise ValueError("unsupported data type")
        base = None
        if flags & 0x100:               # datos en .ubulk o .uptnl
            data = bulks[bool(flags & 0x800)][off:off + n]
        else:                           # datos dentro del propio paquete
            data = exp[q:q + n]; base = off - q; q += n
        if len(data) != n:
            raise ValueError("texture data is missing")
        w, h, z = struct.unpack_from("<iii", exp, q); q += 12
        mips.append((r, data, w, h, z, base))
    return first_mip, mips, q

def convertir_mips(mips, fmt):
    out = []
    for r, data, w, h, z, base in mips:
        una = ((w + 3) // 4) * ((h + 3) // 4) * FORMATS[fmt][0]     # tamano de una cara o capa
        if not una or len(data) % una:
            raise ValueError("unexpected mip size")
        out.append(b"".join(encode(data[i:i + una], w, h, fmt) for i in range(0, len(data), una)))
    return out

def convert(uasset, ubulk):
    """Devuelve None si no hay texturas, o (uasset, ubulk, formatos, uptnl, cantidad, avisos)."""
    d = bytearray(uasset)
    header = struct.unpack_from("<I", d, 4)[0]
    algo = d.find(struct.pack("<Q", 0xC1640000), 20, header)
    nm = algo - 8
    count, nbytes = struct.unpack_from("<II", d, nm)
    hashes = nm + 16; lens = hashes + 8 * count; text = lens + 2 * count
    names, p = [], text
    for i in range(count):
        n = struct.unpack_from(">H", d, lens + 2 * i)[0]
        if n & 0x8000:
            if any(x.startswith(b"PF_") for x in names):
                raise ValueError("UTF-16 names are not supported")
            return None
        names.append(bytes(d[p:p + n])); p += n
    strings_end = p
    if not any(n.startswith(b"PF_") for n in names):
        return None
    pad = struct.unpack_from("<Q", d, strings_end)[0]
    bm_size_off = strings_end + 8 + pad
    bm = bm_size_off + 8
    nres = struct.unpack_from("<q", d, bm_size_off)[0] // 32
    res = [list(struct.unpack_from("<qqqII", d, bm + 32 * i)) for i in range(nres)]
    offs = list(struct.unpack_from("<7i", d, 24))
    exp_map = offs[2]
    objetos = [struct.unpack_from("<I", d, exp_map + 72 * i + 16)[0] for i in range((offs[3] - exp_map) // 72)]
    exports = [struct.unpack_from("<QQ", d, exp_map + 72 * i) for i in range((offs[3] - exp_map) // 72)]
    datos = bytes(d[header:])
    bulks = {False: ubulk, True: OPCIONAL}

    # fase 1: localizar y convertir cada textura por separado
    hechas, avisos, fallidos, total = {}, [], set(), 0
    for e, (o, size) in enumerate(exports):
        exp = datos[o:o + size]
        for s, skip, fmt in buscar_texturas(exp, names):
            try:
                if fmt not in FORMATS:
                    if fmt.decode() not in NATIVOS:
                        avisos.append(fmt.decode() + " cannot be converted yet")
                    continue
                first_mip, mips, q = leer_textura(exp, s, fmt, res, bulks)
                nombre = names[objetos[e]].decode("latin1") if objetos[e] < len(names) else ""
                canal = next((c for suf, c in ARREGLOS.items() if nombre.lower().endswith(suf)), None)
                if ARREGLAR and canal is not None and fmt != b"PF_BC5":
                    conv = alisar_canal(mips, fmt, canal); arregladas.append(nombre)
                else:
                    conv = convertir_mips(mips, fmt)
                hechas.setdefault(e, []).append((s, skip, fmt, first_mip, mips, q, conv))
                total += 1
            except Exception as err:
                fallidos.add(fmt); avisos.append(f"{fmt.decode()}: {err}")
    if not total:
        if avisos:
            raise ValueError("; ".join(avisos))
        return None

    # nombres: se renombra el formato, o se agrega otro si alguna textura se queda igual
    nuevos = list(names)
    destino = {}
    for fmt in sorted({t[2] for l in hechas.values() for t in l}):
        iguales = [i for i, n in enumerate(names) if n == fmt]
        if fmt in fallidos:
            nuevos.append(NEW); destino[fmt] = len(nuevos) - 1
        else:
            for i in iguales:
                nuevos[i] = NEW

    # fase 2: reconstruir los objetos
    new_data, pos, colocados, convencion = bytearray(), 0, {}, None
    convertidos, internos = {}, {}
    for e in sorted(range(len(exports)), key=lambda i: exports[i][0]):
        o, size = exports[e]
        new_data += datos[pos:o]; pos = o + size
        exp = datos[o:o + size]
        out, prev, new_o = bytearray(), 0, len(new_data)
        for s, skip, fmt, first_mip, mips, q, conv in hechas.get(e, []):
            out += exp[prev:s]
            delta0 = len(out) - s
            new_skip = skip + delta0
            if fmt in destino:
                struct.pack_into("<II", out, new_skip - 8, destino[fmt], 0)
            out += struct.pack("<i", len(NEW) + 1) + NEW + b"\0" + struct.pack("<ii", first_mip, len(mips))
            for (r, data, w, h, z, base), nuevo in zip(mips, conv):
                out += struct.pack("<i", r)
                if base is None:
                    convertidos[r] = nuevo
                else:
                    if o:
                        convencion = "global" if base == o else "local"
                    internos[r] = (new_o if base == o and o else 0) + len(out)
                    out += nuevo
                res[r][2] = len(nuevo)
                out += struct.pack("<iii", w, h, z)
            skip_end = skip + struct.unpack_from("<q", exp, skip)[0]
            struct.pack_into("<q", out, new_skip, len(out) + (skip_end - q) - new_skip)
            prev = q
        out += exp[prev:]
        colocados[e] = (new_o, len(out))
        new_data += out
    new_data += datos[pos:]

    # otros datos internos que se desplazan si las posiciones son globales
    if convencion == "global":
        for r in range(nres):
            if r not in internos and not res[r][3] & 0x100:
                for e, (o, size) in enumerate(exports):
                    if o <= res[r][0] < o + size:
                        res[r][0] += colocados[e][0] - o; break
    for r, off in internos.items():
        res[r][0] = off

    # reconstruir .ubulk y .uptnl respetando el orden original
    salida = {}
    for opcional in (False, True):
        buf, visto = bytearray(), {}
        lista = [r for r in range(nres) if res[r][3] & 0x100 and bool(res[r][3] & 0x800) == opcional]
        orig = {r: struct.unpack_from("<qqq", d, bm + 32 * r) for r in lista}
        for r in sorted(lista, key=lambda r: orig[r][0]):
            off, _, n = orig[r]
            if (off, n) not in visto:
                visto[off, n] = (len(buf), res[r][2])
                buf += convertidos.get(r, bulks[opcional][off:off + n])
            res[r][0], res[r][2] = visto[off, n]
        salida[opcional] = bytes(buf) if lista else bulks[opcional]

    # reconstruir la cabecera
    largos = bytearray(d[lens:text]); hs = bytearray(d[hashes:lens])
    for i, n in enumerate(nuevos):
        if i >= count:
            largos += struct.pack(">H", len(n)); hs += struct.pack("<Q", name_hash(n))
        elif n != names[i]:
            struct.pack_into(">H", largos, 2 * i, len(n)); struct.pack_into("<Q", hs, 8 * i, name_hash(n))
    strings = b"".join(nuevos)
    pre = bytearray(d[:nm]) + struct.pack("<II", len(nuevos), len(strings)) + d[nm + 8:nm + 16] + hs + largos + strings
    new_pad = (-(len(pre) + 8)) % 8
    pre += struct.pack("<Q", new_pad) + b"\0" * new_pad
    delta = len(pre) - bm_size_off
    pre += d[bm_size_off:bm]
    for entrada in res:
        pre += struct.pack("<qqqII", *entrada)
    pre += d[bm + 32 * nres:header]
    struct.pack_into("<I", pre, 4, header + delta)
    struct.pack_into("<7i", pre, 24, *[o + delta for o in offs])
    for e, (o, size) in colocados.items():
        struct.pack_into("<QQ", pre, exp_map + delta + 72 * e, o, size)
    formatos = ", ".join(sorted({t[2].decode() for l in hechas.values() for t in l}))
    return bytes(pre + new_data), salida[False], formatos, salida[True], total, avisos

def find_retoc():
    here = Path(__file__).resolve().parent.parent / "tools"
    for c in (here / "retoc.exe", here / "retoc"):
        if c.exists():
            return str(c)
    return shutil.which("retoc") or sys.exit("retoc.exe not found in the tools folder.")

def process(utoc, retoc, out_dir, antes=None):
    """antes(bytes) -> bytes permite modificar cada paquete antes de convertirlo."""
    global OPCIONAL
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw"
        subprocess.run([retoc, "unpack-raw", str(utoc), str(raw)], check=True)
        paths = json.loads((raw / "manifest.json").read_text())["chunk_paths"]
        ok = bad = 0
        pesos = {}                  # tamano de cada paquete con texturas
        for chunk, path in paths.items():
            f = raw / "chunks" / chunk
            if path.endswith(".uasset") and b"PF_" in f.read_bytes():
                pesos[chunk] = f.stat().st_size + sum(x.stat().st_size for x in
                               (raw / "chunks" / (chunk[:-1] + n) for n in "23") if x.exists())
        _bytes[:] = [0, sum(pesos.values()) or 1]
        acumulado = 0
        advance()
        for chunk, path in paths.items():
            if not path.endswith(".uasset"):
                continue
            advance(done=acumulado)
            acumulado += pesos.get(chunk, 0)
            f = raw / "chunks" / chunk
            b = raw / "chunks" / (chunk[:-1] + "2")
            u = raw / "chunks" / (chunk[:-1] + "3")
            OPCIONAL = u.read_bytes() if u.exists() else b""
            if antes:
                d = f.read_bytes()
                nuevo = antes(d, Path(path).name)
                if nuevo != d:
                    f.write_bytes(nuevo)
            try:
                r = convert(f.read_bytes(), b.read_bytes() if b.exists() else b"")
            except Exception as e:
                print("  WARNING, left unchanged:", Path(path).name, "->", e); bad += 1
                continue
            if r:
                f.write_bytes(r[0])
                if b.exists():
                    b.write_bytes(r[1])
                if u.exists():
                    u.write_bytes(r[3])
                print(f"  converted: {Path(path).stem} [{r[2]}]" + (f" ({r[4]} textures)" if r[4] > 1 else ""))
                ok += r[4]
                for a in r[5]:
                    print("  WARNING:", Path(path).name, "->", a); bad += 1
        advance(done=_bytes[1])
        out_dir.mkdir(exist_ok=True)
        subprocess.run([retoc, "pack-raw", str(raw), str(out_dir / utoc.name)], check=True)
        pak = utoc.with_suffix(".pak")
        if pak.exists():
            shutil.copy(pak, out_dir / pak.name)
    print(f"  {ok} textures converted, {bad} warnings.")
    return ok

def paquetes(utoc, retoc):
    """Identificadores de lo que reemplaza un mod, para detectar opciones que chocan."""
    try:
        r = subprocess.run([retoc, "list", str(utoc)], capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError:
        return set()
    return {p for p in r.stdout.split() if len(p) == 24 and p.endswith("01")}

def elegir(lista, raiz, retoc):
    print("\nEste mod trae varias partes u opciones:")
    for i, f in enumerate(lista, 1):
        tam = f.with_suffix(".ucas" if f.suffix == ".utoc" else ".pak").stat().st_size / 1e6
        nota = "" if f.suffix == ".utoc" else "  (solo .pak: scripts u otros)"
        print(f"  {i}. {f.relative_to(raiz)}  {tam:.1f} MB{nota}")
    ids = {f: paquetes(f, retoc) for f in lista if f.suffix == ".utoc"}
    while True:
        txt = input("Numeros a instalar separados por coma (t = todos): ").strip().lower()
        try:
            if txt == "t":
                sel = list(lista)
            else:
                nums = sorted({int(x) for x in txt.replace(" ", ",").split(",") if x})
                if not nums or nums[0] < 1:
                    raise IndexError
                sel = [lista[n - 1] for n in nums]
        except (ValueError, IndexError):
            print("No entendi. Ejemplo: 1,3"); continue
        chocan = [(a.relative_to(raiz), b.relative_to(raiz)) for i, a in enumerate(sel) for b in sel[i + 1:]
                  if a.stem.lower() == b.stem.lower() or ids.get(a, set()) & ids.get(b, set())]
        if not chocan:
            return sel
        for a, b in chocan:
            print(f"  Chocan (cambian lo mismo): {a}  y  {b}")
        if input("Instalarlos asi de todos modos? (s/n): ").strip().lower() == "s":
            if len({f.stem.lower() for f in sel}) == len(sel):
                return sel
            print("No se puede: tienen el mismo nombre de archivo. Elige uno.")

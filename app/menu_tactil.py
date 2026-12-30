#!/usr/bin/env python3
"""Cambia la tecla del menu de un mod por un toque de tres dedos.
Uso: python menu_tactil.py carpeta_o_utoc [--gesto Touch4] [--tecla Slash] [--info]"""
import os, shutil, struct, subprocess, sys, tempfile
from pathlib import Path

GESTO = 'Touch3'
# Orden de preferencia: se cambia UNA sola tecla por asset
TECLAS = ['Tilde', 'Slash', 'Insert'] + [f'F{i}' for i in range(1, 13)]
LECTURA = {b'WasInputKeyJustPressed', b'IsInputKeyDown'}

# ---- CityHash64 (hash de la tabla de nombres) ----
M = (1 << 64) - 1
K0, K1, K2 = 0xc3a5c85c97cb3127, 0xb492b66fbe98f273, 0x9ae16a3b2f90404f
def rot(v, s): return ((v >> s) | (v << (64 - s))) & M
def f64(s, i): return struct.unpack_from('<Q', s, i)[0]
def f32(s, i): return struct.unpack_from('<I', s, i)[0]
def smix(v): return v ^ (v >> 47)
def h16(u, v, mul=0x9ddfea08eb382d69):
    a = ((u ^ v) * mul) & M; a ^= a >> 47
    b = ((v ^ a) * mul) & M; b ^= b >> 47
    return (b * mul) & M
def weak(s, i, a, b):
    w, x, y, z = (f64(s, i + 8 * k) for k in range(4))
    a = (a + w) & M; b = rot((b + a + z) & M, 21); c = a
    a = (a + x + y) & M; b = (b + rot(a, 44)) & M
    return (a + z) & M, (b + c) & M
def bswap(v): return int.from_bytes(v.to_bytes(8, 'little'), 'big')

def cityhash64(s):
    n = len(s)
    if n <= 16:
        if n >= 8:
            mul = K2 + n * 2
            a = (f64(s, 0) + K2) & M; b = f64(s, n - 8)
            c = (rot(b, 37) * mul + a) & M; d = ((rot(a, 25) + b) * mul) & M
            return h16(c, d, mul)
        if n >= 4:
            return h16((n + (f32(s, 0) << 3)) & M, f32(s, n - 4), K2 + n * 2)
        if n:
            y = s[0] + (s[n >> 1] << 8); z = n + (s[n - 1] << 2)
            return (smix((y * K2 ^ z * K0) & M) * K2) & M
        return K2
    if n <= 32:
        mul = K2 + n * 2
        a = (f64(s, 0) * K1) & M; b = f64(s, 8)
        c = (f64(s, n - 8) * mul) & M; d = (f64(s, n - 16) * K2) & M
        return h16((rot((a + b) & M, 43) + rot(c, 30) + d) & M,
                   (a + rot((b + K2) & M, 18) + c) & M, mul)
    if n <= 64:
        mul = K2 + n * 2
        a = (f64(s, 0) * K2) & M; b = f64(s, 8); c = f64(s, n - 24); d = f64(s, n - 32)
        e = (f64(s, 16) * K2) & M; f = (f64(s, 24) * 9) & M
        g = f64(s, n - 8); h = (f64(s, n - 16) * mul) & M
        u = (rot((a + g) & M, 43) + (rot(b, 30) + c) * 9) & M
        v = (((a + g) ^ d) + f + 1) & M
        w = (bswap((u + v) * mul & M) + h) & M
        x = (rot((e + f) & M, 42) + c) & M
        y = ((bswap((v + w) * mul & M) + g) * mul) & M
        z = (e + f + c) & M
        a = (bswap(((x + z) * mul + y) & M) + b) & M
        b = (smix(((z + a) * mul + d + h) & M) * mul) & M
        return (b + x) & M
    x = f64(s, n - 40); y = (f64(s, n - 16) + f64(s, n - 56)) & M
    z = h16((f64(s, n - 48) + n) & M, f64(s, n - 24))
    v = weak(s, n - 64, n, z); w = weak(s, n - 32, (y + K1) & M, x)
    x = (x * K1 + f64(s, 0)) & M
    for i in range(0, (n - 1) & ~63, 64):
        x = (rot((x + y + v[0] + f64(s, i + 8)) & M, 37) * K1) & M
        y = (rot((y + v[1] + f64(s, i + 48)) & M, 42) * K1) & M
        x ^= w[1]; y = (y + v[0] + f64(s, i + 40)) & M
        z = (rot((z + w[0]) & M, 33) * K1) & M
        v = weak(s, i, (v[1] * K1) & M, (x + w[0]) & M)
        w = weak(s, i + 32, (z + w[1]) & M, (y + f64(s, i + 16)) & M)
        z, x = x, z
    return h16((h16(v[0], w[0]) + smix(y) * K1 + z) & M, (h16(v[1], w[1]) + x) & M)

# ---- Asset Zen (UE 5.4) ----
def leer_nombres(d):
    base = next((o for o in range(0x30, min(0x800, len(d) - 16))
                 if struct.unpack_from('<Q', d, o + 8)[0] == 0xC1640000), None)
    if base is None:
        return None
    n = struct.unpack_from('<I', d, base)[0]
    p = base + 16 + 10 * n
    if p > len(d):
        return None
    nombres = []
    for i in range(n):
        j = base + 16 + 8 * n + 2 * i
        h = (d[j] << 8) | d[j + 1]
        largo = (h & 0x7fff) * (2 if h & 0x8000 else 1)
        if h & 0x8000 and p % 2:
            p += 1
        nombres.append(d[p:p + largo]); p += largo
    return base, nombres, p

def renombrar(d, viejo, nuevo):
    base, nombres, fin = leer_nombres(d)
    n = len(nombres)
    heads = d[base + 16 + 8 * n:base + 16 + 10 * n]
    if any(heads[2 * i] & 0x80 for i in range(n)):
        raise ValueError('UTF-16 names, check manually')
    i = nombres.index(viejo.encode())
    nombres[i] = nuevo.encode()
    hashes = bytearray(d[base + 16:base + 16 + 8 * n])
    hashes[8 * i:8 * i + 8] = struct.pack('<Q', cityhash64(nuevo.lower().encode()))
    heads = bytearray(heads); heads[2 * i:2 * i + 2] = struct.pack('>H', len(nuevo))
    blob = b''.join(nombres)
    cab = d[:base] + struct.pack('<II', n, len(blob)) + d[base + 8:base + 16] + hashes + heads + blob
    pad = struct.unpack_from('<q', d, fin)[0]
    npad = -(len(cab) + 8) % 8
    out = bytearray(cab + struct.pack('<q', npad) + bytes(npad) + d[fin + 8 + pad:])
    delta = len(out) - len(d)
    struct.pack_into('<I', out, 4, struct.unpack_from('<I', d, 4)[0] + delta)
    off = struct.unpack_from('<7I', d, 24)
    struct.pack_into('<7I', out, 24, *[o + delta for o in off])
    return bytes(out)

def tecla_de_lista(d, nombres):
    """Menus con tecla configurable: la primera de su lista es la predeterminada."""
    letras = [c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if c.encode() in nombres]
    if len(letras) < 15:
        return None
    validas = set(TECLAS) | set(letras)
    for o in range(struct.unpack_from('<I', d, 4)[0], len(d) - 9):
        if d[o] == 0x21:  # EX_NameConst
            i, num = struct.unpack_from('<II', d, o + 1)
            if num == 0 and i < len(nombres):
                t = nombres[i].decode('latin-1')
                if t in validas:
                    return t
    return None

def elegir_tecla(d, nombres):
    texto = [x.decode('latin-1') for x in nombres]
    if FORZADA:
        return FORZADA if FORZADA in texto else None
    if 'SPMenuKey' in texto:  # menu compartido SPModMenu: predeterminada "/"
        return 'Slash' if 'Slash' in texto else None
    lista = tecla_de_lista(d, nombres)
    if lista == 'A':  # lista alfabetica: la primera no indica la predeterminada
        return None
    return lista or next((t for t in TECLAS if t in texto), None)

# ---- SPModMenu: abrir y cerrar solo si el personaje se esta dibujando ----
# Funciones del motor que el parche necesita reconocer
CONOCIDOS = ['/Script/Engine/KismetArrayLibrary/Array_Length',
             '/Script/Engine/Default__KismetArrayLibrary',
             '/Script/Engine/KismetMathLibrary/Greater_IntInt',
             '/Script/UMG/UserWidget/IsInViewport', '/Script/UMG/Widget/IsInViewport',
             '/Script/UMG/UserWidget/AddToViewport']

def ref_motor(ruta):
    return (cityhash64(ruta.lower().encode('utf-16le')) & ((1 << 62) - 1)) | (1 << 62)

class Pkg:
    def __init__(s, d):
        s.d = d
        s.names = [x.decode('latin-1') for x in leer_nombres(d)[1]]
        s.hs = struct.unpack_from('<I', d, 4)[0]
        off = struct.unpack_from('<7I', d, 24)
        s.emap = off[2]
        s.imp = [struct.unpack_from('<Q', d, o)[0] for o in range(off[1], off[2], 8)]
        s.exp = []
        for o in range(off[2], off[3], 72):
            so, ss = struct.unpack_from('<QQ', d, o)
            ni = struct.unpack_from('<I', d, o + 16)[0] & 0x3fffffff
            s.exp.append((s.names[ni], so, ss))
        s.motor = {ref_motor(r): r.rsplit('/', 1)[1] for r in CONOCIDOS}
    def obj(s, i):
        if i > 0:
            return s.exp[i - 1][0]
        if i < 0:
            return s.motor.get(s.imp[-i - 1], 'imp%d' % i)
        return 'None'

class R:
    def __init__(s,P,b): s.P=P;s.b=b;s.o=0;s.mem=0
    def raw(s,k,mk=None): v=s.b[s.o:s.o+k]; assert len(v)==k; s.o+=k; s.mem+=k if mk is None else mk; return v
    def u8(s): return s.raw(1)[0]
    def i32(s): return struct.unpack('<i',s.raw(4))[0]
    def name(s):
        i,num=struct.unpack('<II',s.raw(8,12)); return s.P.names[i]+(f'_{num-1}' if num else '')
    def obj(s): return s.P.obj(struct.unpack('<i',s.raw(4,8))[0])
    def prop(s):
        c=struct.unpack('<i',s.raw(4,0))[0]; assert 0<=c<5
        nm=[s.name() for _ in range(c)]; s.mem-=12*c; s.raw(4,0); s.mem+=8
        return '.'.join(x.replace('CallFunc_','').replace('_ReturnValue','').replace('K2Node_','') for x in nm) or '_'
    def cstr(s):
        e=s.b.index(b'\0',s.o); return s.raw(e-s.o+1)[:-1].decode('latin1')
    def until(s,t):
        a=[]
        while s.b[s.o]!=t: a.append(s.ex())
        s.u8(); return a
    def ex(s):
        t=s.u8(); E=s.ex
        if t in(0,1,2,0x48,0x6c): return s.prop()
        if t==4: return 'return '+E()
        if t==6: return 'goto %d'%s.i32()
        if t==7: a=s.i32(); return f'ifnot {E()} goto {a}'
        if t==0xb: return ''
        if t==0xf: s.prop(); a=E(); return f'{a} = {E()}'
        if t in(0x14,0x43,0x44,0x5c,0x5f,0x60,0x62): a=E(); op={0x5c:'+=',0x62:'-='}.get(t,'='); return f'{a} {op} {E()}'
        if t==0x64: a=s.prop(); return f'{a} = {E()}'
        if t in(0x12,0x19,0x1a): a=E(); s.i32(); s.prop(); return f'{a}.{E()}'
        if t in(0x13,0x2e,0x52,0x54,0x55): a=s.obj(); return f'cast<{a}>({E()})'
        if t==0x17: return 'self'
        if t==0x18: s.i32(); return E()
        if t in(0x1b,0x45): a=s.name(); return f'{a}({", ".join(s.until(0x16))})'
        if t in(0x1c,0x46,0x63,0x68): a=s.obj(); return f'{a}({", ".join(s.until(0x16))})'
        if t==0x1d: return str(s.i32())
        if t==0x1e: return '%g'%struct.unpack('<f',s.raw(4))
        if t==0x37: return '%g'%struct.unpack('<d',s.raw(8))
        if t==0x1f: return repr(s.cstr())
        if t==0x34:
            a=s.o
            while s.b[s.o:s.o+2]!=b'\0\0': s.raw(2)
            r=s.b[a:s.o].decode('utf-16le'); s.raw(2); return repr(r)
        if t==0x20: return s.obj()
        if t==0x21: return "'"+s.name()+"'"
        if t in(0x22,0x23): s.raw(24); return 'vec'
        if t==0x41: s.raw(12); return 'vec'
        if t==0x2b: s.raw(80); return 'xform'
        if t in(0x24,0x2c): return str(s.u8())
        if t in(0x35,0x36): return str(struct.unpack('<q',s.raw(8))[0])
        if t==0x25: return '0'
        if t==0x26: return '1'
        if t==0x27: return 'true'
        if t==0x28: return 'false'
        if t in(0x2a,0x2d): return 'None'
        if t==0x29:
            k=s.u8()
            if k==0: return 'text""'
            if k==1: a=E();E();E(); return 'text'+a
            if k in(2,3): return 'text'+E()
            s.obj();E();return 'text'+E()
        if t==0x2f: a=s.obj(); s.i32(); return f'{a}{{{",".join(s.until(0x30))}}}'
        if t==0x31: a=E(); return f'{a} = [{",".join(s.until(0x32))}]'
        if t==0x65: s.prop(); s.i32(); return f'[{",".join(s.until(0x66))}]'
        if t==0x33: return s.prop()
        if t==0x38: s.u8(); return E()
        if t==0x42: a=s.prop(); return f'{E()}.{a}'
        if t==0x4b: return s.name()
        if t==0x4c: return 'push %d'%s.i32()
        if t==0x4d: return 'pop'
        if t==0x4e: return 'jump '+E()
        if t==0x4f: return 'popifnot '+E()
        if t==0x51: return E()
        if t==0x53: return 'END'
        if t==0x5b: return str(s.i32())
        if t==0x5d: return 'clear '+E()
        if t==0x61: a=s.name(); return f'bind {a} {E()} {E()}'
        if t==0x67: return 'soft '+E()
        if t==0x69:
            c=struct.unpack('<H',s.raw(2))[0]; s.i32(); i=E(); r=[]
            for _ in range(c): k=E(); s.i32(); r.append(f'{k}:{E()}')
            return f'switch({i}){{{",".join(r)}; else {E()}}}'
        if t==0x6b: a=E(); return f'{a}[{E()}]'
        raise ValueError('op %02x @%d'%(t,s.o-1))
    def script(s):
        out=[]
        while s.o<len(s.b):
            at=s.mem; out.append((at,s.ex()))
        return out

class Registro(R):
    """Ademas de leer el codigo, anota cada expresion y su posicion."""
    def __init__(s, *a):
        super().__init__(*a); s.log = []
    def ex(s):
        o, mm = s.o, s.mem
        t = super().ex()
        s.log.append((t.replace('CallFunc_', ''), s.b[o:s.o], s.mem - mm, mm))
        return t

def leer_codigo(P, prefijo):
    i, (_, so, ss) = next((i, e) for i, e in enumerate(P.exp) if e[0].startswith(prefijo))
    blob = P.d[P.hs + so:P.hs + so + ss]
    candidatos = []
    for o in range(len(blob) - 9):
        buf, st = struct.unpack_from('<ii', blob, o)
        if 0 < st <= len(blob) - o - 8 and 0 < buf <= st * 3 and blob[o + 8 + st - 1] == 0x53:
            candidatos.append((st, o, buf))
    for st, o, buf in sorted(candidatos, reverse=True):
        r = Registro(P, blob[o + 8:o + 8 + st])
        try:
            while r.o < len(r.b):
                r.ex()
        except Exception:
            continue
        if r.mem == buf:
            return i, so, ss, blob, o, st, buf, r
    raise ValueError('could not read the code of ' + prefijo)

def agregar_nombre(d, nuevo):
    base, nombres, fin = leer_nombres(d)
    n = len(nombres)
    hashes = d[base+16:base+16+8*n] + struct.pack('<Q', cityhash64(nuevo.lower().encode()))
    heads = d[base+16+8*n:base+16+10*n] + struct.pack('>H', len(nuevo))
    blob = b''.join(nombres) + nuevo.encode()
    cab = d[:base] + struct.pack('<II', n+1, len(blob)) + d[base+8:base+16] + hashes + heads + blob
    pad = struct.unpack_from('<q', d, fin)[0]
    npad = -(len(cab) + 8) % 8
    out = bytearray(cab + struct.pack('<q', npad) + bytes(npad) + d[fin+8+pad:])
    delta = len(out) - len(d)
    struct.pack_into('<I', out, 4, struct.unpack_from('<I', d, 4)[0] + delta)
    struct.pack_into('<7I', out, 24, *[x + delta for x in struct.unpack_from('<7I', d, 24)])
    return bytes(out)

def parchar_cierre(d, maximo=10):
    P = Pkg(d)
    nuevo = 'WasRecentlyRendered'
    if nuevo in P.names:
        raise ValueError('already patched')
    ni = len(P.names)
    P.names = P.names + [nuevo]
    ui, uso, uss, blob, SC, st, buf, r = leer_codigo(P, 'ExecuteUbergraph')
    code = r.b

    def unico(cond, que):
        for t, b, ms, mm in r.log:
            if cond(t, b):
                return t, b, ms, mm
        raise ValueError('different layout, missing ' + que)
    menu_en = unico(lambda t, b: t == 'menu.IsInViewport()', 'IsInViewport')
    targets = unico(lambda t, b: t == 'OutfitTargets' and b[0] == 1, 'OutfitTargets')
    largo = unico(lambda t, b: t == 'Default__KismetArrayLibrary.Array_Length(OutfitTargets)', 'Array_Length')
    abierto = unico(lambda t, b: t == 'OutfitOpened = false', 'OutfitOpened')
    mayor_ = unico(lambda t, b: t.startswith('Greater_IntInt(') and b[0] == 0x68, 'Greater_IntInt')
    poner = unico(lambda t, b: t.startswith('self.menu.AddToViewport(') or
                  t.startswith('menu.AddToViewport('), 'AddToViewport')
    ABRIR = poner[3]
    inicios = [(t, b, mm) for t, b, ms, mm in r.log]
    saltan = [(b, mm) for t, b, mm in inicios
              if b[0] in (6, 7) and struct.unpack_from('<I', b, 1)[0] == ABRIR]
    CERRAR_MENU = None
    for b, mm in saltan:
        if b[0] == 7:  # "si no esta en pantalla, abrir; si no, goto cerrar"
            sig = [x for x in r.log if x[3] == mm + 5 + next(
                ms for t, bb, ms, m2 in r.log if m2 == mm and bb == b) - 5 and x[1][0] == 6]
            if sig:
                CERRAR_MENU = struct.unpack_from('<I', sig[0][1], 1)[0]
    if CERRAR_MENU is None:
        raise ValueError('different layout, close routine not found')

    tick = leer_codigo(P, 'ReceiveTick')
    llamada = next(b for t, b, ms, mm in tick[7].log if b[0] == 0x1d)
    ENTRADA = struct.unpack_from('<i', llamada, 1)[0]

    def jmp(a): return b'\x06' + struct.pack('<I', a), 5
    def push(a): return b'\x4c' + struct.pack('<I', a), 5
    def ifnot(a, e): return b'\x07' + struct.pack('<I', a) + e[0], 5 + e[1]
    def mayor(i):
        return mayor_[1][:5] + largo[1] + b'\x2c' + bytes([i]) + b'\x16', 9 + largo[2] + 3
    def dibujado(i):
        obj = b'\x6b' + targets[1] + b'\x2c' + bytes([i]), 1 + targets[2] + 2
        call = (b'\x1b' + struct.pack('<II', ni, 0) + b'\x1e' + struct.pack('<f', 0.35) + b'\x16', 19)
        return (b'\x19' + obj[0] + struct.pack('<I', call[1]) + struct.pack('<ii', 0, 0) + call[0],
                1 + obj[1] + 12 + call[1])

    A = buf - 1  # donde estaba el fin del codigo
    tam = [(5 + mayor(i)[1], 5 + dibujado(i)[1]) for i in range(maximo)]
    cuerpo = sum(a + b + 5 for a, b in tam)

    # 1) en cada tick: si el menu esta abierto y nadie se dibuja, cerrarlo
    c_ini = A + ifnot(0, (menu_en[1], menu_en[2]))[1]
    CERRAR = c_ini + cuerpo
    extra = ifnot(ENTRADA, (menu_en[1], menu_en[2]))[0]
    pos = c_ini
    for i, (a, b) in enumerate(tam):
        extra += ifnot(CERRAR, mayor(i))[0] + ifnot(pos+a+b+5, dibujado(i))[0] + jmp(ENTRADA)[0]
        pos += a + b + 5
    extra += abierto[1] + push(ENTRADA)[0] + jmp(CERRAR_MENU)[0]
    G = CERRAR + abierto[2] + 10

    # 2) antes de abrir: solo si el personaje se dibuja
    fin_g = G + cuerpo
    pos = G
    for i, (a, b) in enumerate(tam):
        extra += ifnot(fin_g, mayor(i))[0] + ifnot(pos+a+b+5, dibujado(i))[0] + jmp(ABRIR)[0]
        pos += a + b + 5
    extra += b'\x4d'
    extra_mem = fin_g + 1 - A

    code2 = bytearray(code)
    for b, mm in saltan:
        if code.count(b) != 1:
            raise ValueError('different layout, repeated jump')
        struct.pack_into('<I', code2, code.find(b) + 1, G)
    nuevo_code = bytes(code2[:-1]) + extra + bytes(code2[-1:])

    # comprobacion: se lee entero, mide lo esperado y los saltos caen bien
    q = Registro(P, nuevo_code)
    while q.o < len(q.b):
        q.ex()
    validos = {mm for t, b, ms, mm in q.log}
    assert q.mem == buf + extra_mem, 'unexpected size'
    for t, b, ms, mm in q.log:
        if b[0] in (6, 7, 0x4c) and mm >= A:
            assert struct.unpack_from('<I', b, 1)[0] in validos, 'invalid jump'

    nuevo_blob = blob[:SC] + struct.pack('<ii', q.mem, len(nuevo_code)) + nuevo_code + blob[SC+8+st:]
    delta = len(nuevo_blob) - len(blob)
    out = bytearray(d[:P.hs+uso] + nuevo_blob + d[P.hs+uso+uss:])
    _, tso, tss = next(e for e in P.exp if e[0].startswith('ReceiveTick'))
    tpos = P.hs + tso + (delta if tso > uso else 0)
    k = out.find(b'\x1d' + struct.pack('<i', ENTRADA), tpos, tpos + tss)
    assert k > 0, 'ReceiveTick entry not found'
    struct.pack_into('<i', out, k + 1, A)
    for i, (n, so, ss) in enumerate(P.exp):
        if i == ui:
            struct.pack_into('<Q', out, P.emap + 72*i + 8, ss + delta)
        elif so > uso:
            struct.pack_into('<Q', out, P.emap + 72*i, so + delta)
    return agregar_nombre(bytes(out), nuevo)

def main():
    global GESTO, INFO, FORZADA
    args = sys.argv[1:]
    FORZADA = None
    if '--tecla' in args:
        i = args.index('--tecla')
        FORZADA = args[i + 1]
        del args[i:i + 2]
    INFO = '--info' in args
    if INFO:
        args.remove('--info')
    if '--gesto' in args:
        i = args.index('--gesto')
        GESTO = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        sys.exit(__doc__)
    ruta = Path(args[0]).resolve()
    if ruta.is_dir():
        mods = [p for p in sorted(ruta.rglob('*.utoc')) if 'convertido' not in p.parts]
    else:
        mods = [ruta] if ruta.suffix.lower() == '.utoc' and ruta.is_file() else []
    if not mods:
        sys.exit(f'No encuentro ningun .utoc en {ruta}')
    aqui = Path(__file__).resolve().parent
    retoc = next((str(aqui / x) for x in ('retoc.exe', 'retoc') if (aqui / x).is_file()),
                 shutil.which('retoc'))
    if not retoc:
        sys.exit('No encuentro retoc junto al script.')
    hechos = sum(convertir(retoc, utoc) for utoc in mods)
    if not INFO:
        print(f'{hechos} de {len(mods)} contenedores modificados.')

def convertir(retoc, utoc):
    print('Revisando', utoc.name)
    salida = utoc.parent / 'convertido'
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / 'raw'
        subprocess.run([retoc, 'unpack-raw', str(utoc), str(raw)], check=True)
        cambios = 0
        for chunk in (raw / 'chunks').iterdir():
            d = chunk.read_bytes()
            info = leer_nombres(d)
            if info and {b'OutfitTargets', b'OutfitOpened', b'SPPending'} <= set(info[1]) and not INFO:
                try:
                    chunk.write_bytes(parchar_cierre(d))
                    print(f'{chunk.name}: cierre automatico agregado'); cambios += 1
                except (ValueError, AssertionError, StopIteration) as e:
                    print(f'WARNING: {chunk.name} sin cierre automatico: {e}')
                continue
            if INFO:
                if info:
                    txt = [x.decode('latin-1') for x in info[1]]
                    pistas = [x for x in txt if any(k in x for k in
                              ('InputKey', 'KeyDown', 'JustPressed', 'InputAction',
                               'OnKey', 'Menu', 'SaveGame', 'Widget_C', 'WBP_'))]
                    teclas = [t for t in TECLAS + [c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'] if t in txt]
                    if pistas:
                        print(chunk.name, 'teclas:', teclas, 'pistas:', pistas[:12])
                continue
            if not info or not any(k in nom for nom in info[1] for k in LECTURA):
                continue
            nombres = set(info[1])
            if GESTO.encode() in nombres:
                print('Ya tiene', GESTO); continue
            tecla = elegir_tecla(d, info[1])
            if not tecla:
                print('WARNING: lee teclas pero ninguna conocida:', chunk.name); continue
            nuevo = renombrar(d, tecla, GESTO)
            chunk.write_bytes(nuevo)
            print(f'{chunk.name}: {tecla} -> {GESTO}'); cambios += 1
        if INFO:
            return False
        if not cambios:
            print('No se cambio nada.')
            return False
        salida.mkdir(exist_ok=True)
        subprocess.run([retoc, 'pack-raw', str(raw), str(salida / utoc.name)], check=True)
    pak = utoc.with_suffix('.pak')
    if pak.is_file():
        shutil.copy2(pak, salida / pak.name)
    print('Listo:', salida)
    return True

if __name__ == '__main__':
    main()

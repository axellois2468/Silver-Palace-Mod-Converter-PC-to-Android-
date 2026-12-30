import json, os, queue, subprocess, sys, tempfile, threading
import tkinter as tk
from tkinter import ttk, filedialog, font as tkfont
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine
import phone
import manager

SETTINGS = engine.APP / "settings.json"
BG, PANEL, FG, ACCENT = "#121212", "#1e1e1e", "#ececec", "#c9a45c"
ON, OFF = "☑", "☐"
STEPS = ("1. On the phone, open Settings > About phone and tap \"Build number\" 7 times.\n"
         "2. In Settings > Developer options, turn on \"USB debugging\".\n"
         "3. Connect the phone to the computer with a USB cable.\n"
         "4. Accept \"Allow USB debugging?\" on the phone screen.")

class RoundButton(tk.Canvas):
    def __init__(self, parent, text, command, gold=False, state="normal"):
        font = tkfont.Font(family="Segoe UI", size=11, weight="bold" if gold else "normal")
        w, h = font.measure(text) + 44, font.metrics("linespace") + 22
        super().__init__(parent, width=w, height=h, bg=BG, highlightthickness=0, cursor="hand2")
        self.command, self.state = command, state
        self.colors = (ACCENT, "#e0bd74", "#111111") if gold else ("#2c2c2c", "#3c3c3c", FG)
        r = h // 2.6
        pts = [r,0, r,0, w-r,0, w-r,0, w,0, w,r, w,r, w,h-r, w,h-r, w,h, w-r,h, w-r,h, r,h, r,h, 0,h, 0,h-r, 0,h-r, 0,r, 0,r, 0,0]
        self.shape = self.create_polygon(pts, smooth=True)
        self.label = self.create_text(w // 2, h // 2, text=text, font=font)
        self.bind("<Enter>", lambda e: self.draw(True))
        self.bind("<Leave>", lambda e: self.draw(False))
        self.bind("<ButtonRelease-1>", self.press)
        self.draw(False)

    def draw(self, hover):
        off = self.state == "disabled"
        self.itemconfigure(self.shape, fill="#1c1c1c" if off else self.colors[1 if hover else 0])
        self.itemconfigure(self.label, fill="#666666" if off else self.colors[2])

    def configure(self, **kw):
        if "state" in kw:
            self.state = kw.pop("state")
            super().configure(cursor="" if self.state == "disabled" else "hand2")
            self.draw(False)
        if kw:
            super().configure(**kw)

    def press(self, e):
        if self.state != "disabled" and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.command()

def dark_frame(root):
    """Paint the Windows title bar and border like the window (exact colour on Windows 11, dark on 10)."""
    import ctypes
    root.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
    bgr = lambda c: int(c[5:7] + c[3:5] + c[1:3], 16)
    for attr, value in ((19, 1), (20, 1), (34, bgr(BG)), (35, bgr(BG)), (36, bgr(FG))):
        v = ctypes.c_int(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)

def set_icon(root):
    """Give Windows an icon of the exact size it draws, so the taskbar does not upscale a small one."""
    import ctypes
    from ctypes import wintypes as w
    user = ctypes.windll.user32
    user.LoadImageW.restype = w.HANDLE
    user.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
    user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.HANDLE]
    user.GetParent.restype = w.HWND
    hwnd = user.GetParent(root.winfo_id())
    path = str(engine.APP / "app" / "icon.ico")
    for kind, size in ((0, user.GetSystemMetrics(49)), (1, 256)):     # small, big
        handle = user.LoadImageW(None, path, 1, size, size, 0x10)
        if handle:
            user.SendMessageW(hwnd, 0x80, kind, handle)              # WM_SETICON

def dialog(root, title, message, yes="OK", no=None, extra=None):
    """Dark modal message in the style of the program; returns True (main button), "extra" or False."""
    win = tk.Toplevel(root, bg=BG)
    win.withdraw()
    win.title(title)
    win.resizable(False, False)
    win.transient(root)
    result = [False]
    def close(value):
        result[0] = value
        win.destroy()
    tk.Label(win, text=title, bg=BG, fg=ACCENT, font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=24, pady=(20, 8))
    tk.Label(win, text=message, bg=BG, fg=FG, font=("Segoe UI", 10), justify="left").pack(anchor="w", padx=24)
    bar = tk.Frame(win, bg=BG)
    bar.pack(fill="x", padx=20, pady=20)
    RoundButton(bar, yes, lambda: close(True), gold=True).pack(side="right", padx=4)
    if no:
        RoundButton(bar, no, lambda: close(False)).pack(side="right", padx=4)
    if extra:
        RoundButton(bar, extra, lambda: close("extra")).pack(side="right", padx=4)
    win.bind("<Return>", lambda e: close(True))
    win.bind("<Escape>", lambda e: close(False))
    win.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
    y = root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 2
    win.geometry(f"+{max(0, x)}+{max(0, y)}")
    if os.name == "nt":
        dark_frame(win)
    win.deiconify()
    win.wait_visibility()
    win.grab_set()
    win.focus_force()
    root.wait_window(win)
    if isinstance(root, tk.Toplevel) and root.winfo_exists():
        root.grab_set()
    return result[0]

class App:
    def __init__(self, root):
        self.root, self.q, self.mods, self.proc, self.busy = root, queue.Queue(), [], None, False
        try:
            cfg = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        default = engine.APP / "Mods"
        default.mkdir(exist_ok=True)
        saved = cfg.get("folder", "")
        self.folder = tk.StringVar(value=saved if Path(saved).is_dir() and saved else str(default))
        self.gesture = tk.StringVar(value=cfg.get("gesture", "Touch3"))
        root.title("Silver Palace Mod Converter  ·  PC → Android")
        k = max(1.0, root.winfo_fpixels("1i") / 96)
        w = min(int(1120 * k), root.winfo_screenwidth() - 60)
        h = min(int(820 * k), root.winfo_screenheight() - 90)
        root.geometry(f"{w}x{h}+{max(0, (root.winfo_screenwidth() - w) // 2)}+10")
        root.minsize(min(int(900 * k), w), min(int(600 * k), h))
        root.configure(bg=BG)
        s = ttk.Style(root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, bordercolor=PANEL, font=("Segoe UI", 10))
        s.configure(".", lightcolor=PANEL, darkcolor=PANEL, bordercolor="#333333")
        s.configure("TProgressbar", background=ACCENT, troughcolor=PANEL)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, rowheight=26)
        s.configure("Treeview.Heading", background="#2a2a2a", relief="flat")
        s.map("Treeview.Heading", background=[("active", "#333333")])
        s.map("Treeview", background=[("selected", "#3a3a3a")])
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)])

        def row(**kw):
            f = ttk.Frame(root)
            f.pack(fill="x", padx=14, pady=5, **kw)
            return f
        def button(parent, text, cmd, side="left", **kw):
            b = RoundButton(parent, text, cmd, **kw)
            b.pack(side=side, padx=3)
            return b
        top = row()
        ttk.Label(top, text="Mods folder").pack(side="left")
        ttk.Entry(top, textvariable=self.folder, state="readonly").pack(side="left", fill="x", expand=True, padx=8)
        self.lockable = [button(top, "Browse…", self.browse), button(top, "Refresh", self.scan)]
        button(top, "Open", lambda: self.open(self.folder.get()))
        opts = row()
        ttk.Label(opts, text="Menu gesture").pack(side="left")
        ttk.Combobox(opts, textvariable=self.gesture, values=["Touch3", "Touch4"], width=8, state="readonly").pack(side="left", padx=8)
        ttk.Label(opts, text="Only for mods that already have a menu (Touch3 = three fingers).", foreground="#999999").pack(side="left")
        self.lockable += [button(opts, "Select all", lambda: self.all(True), "right"),
                          button(opts, "Select none", lambda: self.all(False), "right")]
        self.tree = ttk.Treeview(root, columns=("fix", "status"), height=10)
        for col, title, width in (("#0", "Mod  (click to select)", 520), ("fix", "Shadow fix", 110), ("status", "Status", 140)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col == "#0", anchor="w" if col == "#0" else "center")
        self.tree.pack(fill="both", expand=True, padx=14, pady=5)
        self.tree.bind("<Button-1>", self.click)
        ttk.Label(root, text="Shadow fix: turn it on only if a mod shows stains or odd shadows (slightly less shading).",
                  foreground="#999999").pack(anchor="w", padx=14)
        bar = row()
        self.go = button(bar, "Convert selected", self.convert, gold=True)
        self.stop = button(bar, "Cancel", self.cancel, state="disabled")
        self.lockable.append(button(bar, "Send to phone", self.send, "right"))
        self.lockable.append(button(bar, "Phone mods", lambda: manager.open_manager(self, sys.modules[__name__]), "right"))
        button(bar, "Open converted folder", lambda: self.open(engine.OUTPUT), "right")
        self.progress = ttk.Progressbar(bar)
        self.progress.pack(side="left", fill="x", expand=True, padx=10)
        self.text = tk.Text(root, height=10, bg="#0a0a0a", fg=FG, relief="flat", highlightthickness=0, font=("Consolas", 9), state="disabled")
        self.text.pack(fill="both", padx=14, pady=(4, 12))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()
        self.scan()

    def log(self, msg):
        self.q.put(("log", msg))

    def write(self, msg):
        self.text.configure(state="normal")
        self.text.insert("end", msg + "\n")
        self.text.see("end")
        self.text.configure(state="disabled")

    def lock(self, busy):
        self.busy = busy
        for w in self.lockable + [self.go]:
            w.configure(state="disabled" if busy else "normal")

    def open(self, path):
        Path(path).mkdir(exist_ok=True)
        os.startfile(path) if os.name == "nt" else None

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.folder.get())
        if d:
            out = engine.APP.resolve()
            if Path(d).resolve() in (out, engine.OUTPUT) or len(Path(d).resolve().parts) < 3:
                return dialog(self.root, "Mods folder", "Choose a folder that contains only mods.")
            if dialog(self.root, "Mods folder", "Loose mod files and archives in this folder\nwill be moved into their own subfolders.", "Continue", "Cancel"):
                self.folder.set(d)
                self.scan()

    def scan(self):
        if self.busy:
            return
        self.lock(True)
        self.tree.delete(*self.tree.get_children())
        self.write("Scanning mods…")
        folder = self.folder.get()
        def work():
            try:
                self.q.put(("mods", engine.scan(folder, self.log)))
            except Exception as e:
                self.log(f"Scan failed: {e}")
                self.q.put(("mods", []))
        threading.Thread(target=work, daemon=True).start()

    def show(self, mods):
        self.mods = mods
        for i, m in enumerate(mods):
            n = len(m["packages"])
            m["on"] = [not any(c < k for c in m["clash"][k]) for k in range(n)]
            m["shadow"] = False
            self.tree.insert("", "end", iid=str(i), open=n > 1)
            if n > 1:
                for k in range(n):
                    self.tree.insert(str(i), "end", iid=f"{i}:{k}")
            self.draw(i)
        self.lock(False)
        self.write(f"{len(mods)} mod(s) found." if mods else "No mods found. Put them in the mods folder and press Refresh.")

    def draw(self, i):
        m = self.mods[i]
        mark = ON if all(m["on"]) else "▣" if any(m["on"]) else OFF
        self.tree.item(str(i), text=f"{mark}  {m['name']}")
        self.tree.set(str(i), "fix", ON if m["shadow"] else OFF)
        if len(m["on"]) > 1:
            for k, label in enumerate(m["labels"]):
                note = "   (replaces the same files as another option)" if m["clash"][k] else ""
                self.tree.item(f"{i}:{k}", text=f"{ON if m['on'][k] else OFF}  {label}{note}")

    def click(self, event):
        item = self.tree.identify_row(event.y)
        if not item or self.busy or "indicator" in self.tree.identify_element(event.x, event.y).lower():
            return
        i, _, k = item.partition(":")
        m = self.mods[int(i)]
        if self.tree.identify_column(event.x) == "#1" and not k:
            m["shadow"] = not m["shadow"]
        elif k:
            k = int(k)
            m["on"][k] = not m["on"][k]
            if m["on"][k]:
                for c in m["clash"][k]:
                    m["on"][c] = False
        else:
            turn = not any(m["on"])
            m["on"] = [turn and not any(c < n for c in m["clash"][n]) for n in range(len(m["on"]))]
        self.draw(int(i))

    def all(self, value):
        for i, m in enumerate(self.mods):
            m["on"] = [value and not any(c < k for c in m["clash"][k]) for k in range(len(m["on"]))]
            self.draw(i)

    def save(self):
        try:
            SETTINGS.write_text(json.dumps({"folder": self.folder.get(), "gesture": self.gesture.get()}), encoding="utf-8")
        except OSError:
            pass

    def convert(self):
        self.rows, chosen, self.done = [], [], []
        for i, m in enumerate(self.mods):
            sel = [p for p, on in zip(m["packages"], m["on"]) if on]
            if sel:
                self.rows.append(str(i))
                chosen.append({"name": m["name"], "selected": sel, "shadow": m["shadow"]})
                self.tree.set(str(i), "status", "Waiting")
        if not chosen:
            return dialog(self.root, "Convert", "Select at least one mod.")
        self.save()
        job = Path(tempfile.gettempdir()) / "sp_converter_job.json"
        job.write_text(json.dumps({"mods": chosen, "menu": True, "gesture": self.gesture.get()}), encoding="utf-8")
        py = Path(sys.executable).with_name("python.exe") if os.name == "nt" else Path(sys.executable)
        self.proc = subprocess.Popen([str(py), "-X", "utf8", str(engine.APP / "app" / "engine.py"), str(job)],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", **engine.HIDE)
        self.lock(True)
        self.stop.configure(state="normal")
        self.progress.configure(maximum=len(chosen) * 100, value=0)
        self.current = 0
        def read(p):
            for line in p.stdout:
                self.q.put(("line", line.rstrip()))
            self.q.put(("end", p.wait()))
        threading.Thread(target=read, args=(self.proc,), daemon=True).start()

    def poll(self):
        while not self.q.empty():
            kind, val = self.q.get()
            if kind == "log":
                self.write(val)
            elif kind == "mods":
                self.show(val)
            elif kind == "sent":
                self.lock(False)
                self.sent(*val)
            elif kind == "call":
                val()
            elif kind == "bar":
                self.progress.configure(value=val)
            elif kind == "line" and val.startswith("@"):
                tag, n, *extra = val[1:].split()
                if tag == "progress":
                    self.current = int(n) * 100 + float(extra[0]) * 100
                    self.progress.configure(value=self.current)
                    continue
                self.tree.set(self.rows[int(n)], "status", {"start": "Converting…", "ok": "Done ✔", "fail": "Failed ✖"}[tag])
                if tag == "ok":
                    self.done.append(self.mods[int(self.rows[int(n)])]["name"])
                if tag != "start":
                    self.current = (int(n) + 1) * 100
                    self.progress.configure(value=self.current - 0.01)
            elif kind == "line":
                self.write(val)
            else:
                self.proc = None
                self.stop.configure(state="disabled")
                self.lock(False)
                self.write("Finished. Results are in the Converted folder." if val == 0 else "Conversion stopped.")
                if val == 0 and self.done:
                    self.finished()
        self.root.after(100, self.poll)

    def finished(self):
        failed = len(self.rows) - len(self.done)
        note = f"\n\n{failed} mod(s) failed. Check the log." if failed else ""
        choice = dialog(self.root, "Conversion finished",
                f"{len(self.done)} mod(s) converted.{note}\n\n"
                "Send them to your phone now, or copy the files of each Converted folder to:\n\n"
                "Android/data/com.elementagames.silverpalace.google/files/\n"
                "UnrealGame/SilverPalace/SilverPalace/Saved/Paks/",
                "Send to phone", "Close", "Open folder")
        if choice == "extra":
            self.open(engine.OUTPUT)
        elif choice:
            self.send(list(self.done))

    def send(self, names=None):
        if self.busy:
            return
        if names is None:
            names = [m["name"] for m in self.mods if any(m["on"])]
        self.sending = names
        self.lock(True)
        self.progress.configure(maximum=100, value=0)
        def work():
            try:
                result = phone.send(names, lambda x: self.q.put(("bar", 100 * x)))
            except Exception as e:
                result = ("error", str(e))
            self.q.put(("sent", result))
        threading.Thread(target=work, daemon=True).start()

    def sent(self, status, detail):
        if status == "ok":
            self.write(f"Sent to phone: {detail}.")
            return dialog(self.root, "Files sent", f"{detail} copied to the game folder on your phone.\n"
                          "Restart the game if it was open.")
        if status in ("none", "unauthorized"):
            title = "Connect your phone" if status == "none" else "Allow this computer"
            if dialog(self.root, title, STEPS, "Try again", "Cancel"):
                self.send(self.sending)
            return
        dialog(self.root, "Could not send", {
            "nofiles": "There are no converted files for the selected mods.\nConvert them first.",
            "many": "More than one Android device is connected.\nLeave only your phone connected.",
            "clash": f"Selected mods have files with the same name:\n{detail}\nSelect only one of them.",
            "nogame": "The game folder was not found on the phone.\nInstall the game and open it once.",
        }.get(status, f"The copy failed.\n{detail}"))

    def cancel(self):
        if self.proc:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True, **engine.HIDE)
            else:
                self.proc.kill()

    def close(self):
        self.cancel()
        phone.stop()
        self.save()
        self.root.destroy()

def main():
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SilverPalace.ModConverter")
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    if os.name == "nt":
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    if os.name == "nt":
        root.iconbitmap(default=str(engine.APP / "app" / "icon.ico"))
    App(root)
    if os.name == "nt":
        dark_frame(root)
        # repaint the frame once so Windows 10 applies the dark title bar
        root.withdraw()
        root.deiconify()
        root.after(200, set_icon, root)
    root.mainloop()

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        (engine.APP / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise

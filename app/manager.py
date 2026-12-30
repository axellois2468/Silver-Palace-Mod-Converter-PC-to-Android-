"""Window to enable, disable and delete the mods that are on the phone."""
import re, threading, time
import tkinter as tk
from tkinter import ttk
import phone

def open_manager(app, ui):
    win = tk.Toplevel(app.root, bg=ui.BG)
    win.title("Mods on your phone")
    w, h = int(app.root.winfo_width() * .8), int(app.root.winfo_height() * .75)
    win.geometry(f"{w}x{h}+{app.root.winfo_rootx() + (app.root.winfo_width() - w) // 2}+{app.root.winfo_rooty() + (app.root.winfo_height() - h) // 2}")
    win.transient(app.root)
    state = {"mods": [], "picked": set(), "serial": None, "busy": False}

    bar = tk.Frame(win, bg=ui.BG)
    bar.pack(side="bottom", fill="x", padx=12, pady=12)
    info = tk.Label(win, bg=ui.BG, fg="#999999", anchor="w")
    info.pack(side="bottom", fill="x", padx=14)
    tree = ttk.Treeview(win, columns=("state", "size", "date"))
    for col, title, width in (("#0", "Mod  (click to select)", 420), ("state", "State", 100), ("size", "Size", 90), ("date", "File date", 110)):
        tree.heading(col, text=title)
        tree.column(col, width=width, stretch=col == "#0", anchor="w" if col == "#0" else "center")
    tree.pack(fill="both", expand=True, padx=12, pady=(12, 6))

    def draw():
        tree.delete(*tree.get_children())
        base = lambda n: re.sub(r"(_\d+)?_p$", "", n.rsplit("/", 1)[-1].lower())
        names = [base(m["name"]) for m in state["mods"]]
        for i, m in enumerate(state["mods"]):
            note = "   (possible duplicate)" if names.count(names[i]) > 1 else ""
            tree.insert("", "end", iid=str(i), text=f"{ui.ON if i in state['picked'] else ui.OFF}  {m['name'].replace('/', '  /  ')}{note}",
                        values=("Enabled" if m["enabled"] else "Disabled", f"{m['size'] / 1e6:.1f} MB",
                                time.strftime("%Y-%m-%d", time.localtime(m["time"]))))

    def click(e):
        row = tree.identify_row(e.y)
        if row and not state["busy"]:
            state["picked"] ^= {int(row)}
            draw()
    tree.bind("<Button-1>", click)

    def run(action=None, chosen=()):
        if state["busy"]:
            return
        state["busy"] = True
        info.configure(text="Working…")
        def work():
            try:
                status, serial = phone.detect()
                mods = []
                if status == "ok":
                    # the list is only valid for the phone it was read from
                    if action and serial == state["serial"]:
                        phone.change(chosen, action, serial)
                    mods = phone.list_mods(serial)
                result = (status, serial, mods, "")
            except Exception as e:
                result = ("error", None, [], str(e))
            app.q.put(("call", lambda: done(*result)))
        threading.Thread(target=work, daemon=True).start()

    def done(status, serial, mods, error):
        if not win.winfo_exists():
            return
        state.update(busy=False, serial=serial, mods=mods, picked=set())
        draw()
        info.configure(text=f"{len(mods)} mod(s). Restart the game after making changes." if status == "ok" else "Not connected.")
        if status == "ok":
            return
        title, text = {"none": ("Connect your phone", ui.STEPS), "unauthorized": ("Allow this computer", ui.STEPS),
                       "many": ("Too many devices", "Leave only your phone connected.")}.get(status, ("Phone error", error))
        if ui.dialog(win, title, text, "Try again", "Cancel"):
            run()
        else:
            win.destroy()

    def act(action):
        chosen = [state["mods"][i] for i in sorted(state["picked"])]
        if not chosen:
            return ui.dialog(win, "Phone mods", "Select at least one mod.")
        if action == "delete" and not ui.dialog(win, "Delete mods", "These will be removed from the phone:\n\n"
                + "\n".join(m["name"] for m in chosen[:10]) + ("\n…" if len(chosen) > 10 else ""), "Delete", "Cancel"):
            return
        run(action, chosen)

    for text, command, gold in (("Enable", lambda: act("enable"), True), ("Disable", lambda: act("disable"), False),
                                ("Delete", lambda: act("delete"), False), ("Refresh", run, False)):
        ui.RoundButton(bar, text, command, gold=gold).pack(side="left", padx=4)
    ui.RoundButton(bar, "Close", win.destroy).pack(side="right", padx=4)
    if ui.os.name == "nt":
        ui.dark_frame(win)
    win.wait_visibility()
    win.grab_set()
    run()
    return win

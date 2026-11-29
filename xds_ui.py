"""Look of the window: a pink header with the logo, a window icon, and table styling. Also the self-check used by the
build (set FORZA_GUI_SELFTEST=1: the window opens, draws, closes itself and exits 0, or 1 if anything raised)."""
import os
import sys
import traceback

PINK, PURPLE = "#ee4d70", "#b84fc2"
LOGO_B64 = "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"
HEADER_H = 78


def _blend(t):
    a = tuple(int(PINK[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(PURPLE[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))


def logo():
    """The logo as a Tk image (None if this Tk cannot read PNG)."""
    import tkinter as tk
    try:
        return tk.PhotoImage(data=LOGO_B64)
    except tk.TclError:
        return None


def apply_theme(root):
    from tkinter import ttk
    style = ttk.Style(root)
    if sys.platform != "darwin":
        try:
            style.theme_use("clam")
        except Exception:
            pass
    style.configure("Treeview", rowheight=28, borderwidth=0)
    style.configure("Treeview.Heading", font=("TkDefaultFont", 10, "bold"), padding=(6, 6))
    style.map("Treeview", background=[("selected", PINK)], foreground=[("selected", "#ffffff")])
    style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))
    if sys.platform != "darwin":
        style.configure("Accent.TButton", background=PINK, foreground="#ffffff", padding=(12, 5))
        style.map("Accent.TButton", background=[("active", PURPLE)])
    img = logo()
    if img is not None:
        try:
            root.iconphoto(True, img)           # title bar and task bar icon
        except Exception:
            pass
    root._logo_image = img                       # keep a reference, or Tk drops the picture
    return img


def add_header(root, title, subtitle):
    """A pink gradient band with the logo, the program name and a one-line description."""
    import tkinter as tk
    canvas = tk.Canvas(root, height=HEADER_H, highlightthickness=0, bd=0)
    canvas.pack(fill="x", side="top")
    small = None
    if getattr(root, "_logo_image", None) is not None:
        factor = max(1, root._logo_image.height() // 60)
        small = root._logo_image.subsample(factor, factor)
        root._logo_small = small
    left = 16 + (small.width() + 14 if small else 0)

    def draw(_event=None):
        canvas.delete("all")
        w = max(canvas.winfo_width(), 400)
        step = 4
        for x in range(0, w, step):
            canvas.create_rectangle(x, 0, x + step, HEADER_H, outline="", fill=_blend(x / w))
        if small:
            canvas.create_image(16, HEADER_H // 2, image=small, anchor="w")
        canvas.create_text(left, 30, text=title, fill="#ffffff", anchor="w", font=("TkDefaultFont", 18, "bold"))
        canvas.create_text(left + 1, 55, text=subtitle, fill="#ffe8f0", anchor="w", font=("TkDefaultFont", 11))

    canvas.bind("<Configure>", draw)
    draw()
    return canvas


def selftest() -> bool:
    return bool(os.environ.get("FORZA_GUI_SELFTEST"))


def watch(root):
    """Record errors raised inside the window. In self-check mode close the window by itself after a moment."""
    failures = []

    def report(exc, val, tb):
        failures.append(val)
        traceback.print_exception(exc, val, tb)

    root.report_callback_exception = report
    if selftest():
        root.after(2500, root.destroy)
    return failures


def finish(failures):
    if selftest():
        sys.exit(1 if failures else 0)

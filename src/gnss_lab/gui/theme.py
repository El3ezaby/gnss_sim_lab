from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

THEMES = {
    "Slate Instrument": {
        "bg": "#141923",
        "bg_alt": "#1b2230",
        "panel": "#1f2738",
        "panel_border": "#33415c",
        "field": "#10141c",
        "field_border": "#364461",
        "text": "#ecf1f8",
        "text_muted": "#93a2bd",
        "accent": "#3b82f6",
        "accent_hover": "#5b93f7",
        "accent_active": "#2563eb",
        "danger": "#ef4444",
        "success": "#10b981",
        "warning": "#f59e0b",
        "texture_fg": "#283349",
    },
    "Obsidian Emerald": {
        "bg": "#111615",
        "bg_alt": "#171f1d",
        "panel": "#1c2623",
        "panel_border": "#2d3f39",
        "field": "#0d1110",
        "field_border": "#2f423b",
        "text": "#e7f3ef",
        "text_muted": "#8da89f",
        "accent": "#10b981",
        "accent_hover": "#34d399",
        "accent_active": "#059669",
        "danger": "#ef4444",
        "success": "#22c55e",
        "warning": "#eab308",
        "texture_fg": "#24332e",
    },
    "Carbon Amber": {
        "bg": "#161513",
        "bg_alt": "#201e1b",
        "panel": "#26231f",
        "panel_border": "#3d372f",
        "field": "#11100e",
        "field_border": "#423b32",
        "text": "#f5efe6",
        "text_muted": "#ada292",
        "accent": "#f59e0b",
        "accent_hover": "#fbbf24",
        "accent_active": "#d97706",
        "danger": "#ef4444",
        "success": "#22c55e",
        "warning": "#fb923c",
        "texture_fg": "#332e27",
    },
}

COLORS = dict(THEMES["Slate Instrument"])


def draw_subtle_texture(canvas: tk.Canvas, texture_mode: str = "Grid", color: str = "#283349") -> None:
    """Draw a lightweight repeatable texture pattern on a tk.Canvas."""
    if texture_mode == "None":
        return
    w = max(1, canvas.winfo_width())
    h = max(1, canvas.winfo_height())
    step = 18
    if texture_mode == "Grid":
        for x in range(0, w, step):
            canvas.create_line(x, 0, x, h, fill=color, tags="bg_texture")
        for y in range(0, h, step):
            canvas.create_line(0, y, w, y, fill=color, tags="bg_texture")
    elif texture_mode == "Dots":
        for x in range(8, w, step):
            for y in range(8, h, step):
                canvas.create_oval(x - 1, y - 1, x + 1, y + 1, fill=color, outline="", tags="bg_texture")
    elif texture_mode == "Diagonal":
        for offset in range(-h, w + h, step):
            canvas.create_line(offset, 0, offset + h, h, fill=color, tags="bg_texture")


def apply_theme(root: tk.Tk, theme_name: str = "Slate Instrument", scale_font: int = 0) -> ttk.Style:
    chosen = THEMES.get(theme_name, THEMES["Slate Instrument"])
    COLORS.clear()
    COLORS.update(chosen)

    families = set(tkfont.families(root))
    family = "Segoe UI" if "Segoe UI" in families else ("Ubuntu" if "Ubuntu" in families else "TkDefaultFont")
    sz = max(9, min(13, 10 + scale_font))

    base_font = (family, sz)
    bold_font = (family, sz, "bold")
    header_font = (family, sz + 4, "bold")
    sub_font = (family, max(8, sz - 1))

    root.option_add("*Font", base_font)
    root.configure(bg=COLORS["bg"])

    style = ttk.Style(root)
    for name in ("clam", "alt", "default"):
        if name in style.theme_names():
            style.theme_use(name)
            break

    style.configure(".", background=COLORS["bg"], foreground=COLORS["text"], font=base_font)
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Header.TFrame", background=COLORS["bg_alt"])
    style.configure("TLabelframe", background=COLORS["panel"], bordercolor=COLORS["panel_border"], borderwidth=1, relief="solid", padding=8)
    style.configure("TLabelframe.Label", background=COLORS["panel"], foreground=COLORS["accent"], font=bold_font, padding=(4, 2))
    style.configure("TLabel", background=COLORS["panel"], foreground=COLORS["text"], font=base_font)
    style.configure("Header.TLabel", background=COLORS["bg_alt"], foreground=COLORS["text"], font=header_font)
    style.configure("HeaderIcon.TLabel", background=COLORS["bg_alt"])

    style.configure("TButton", background=COLORS["field"], foreground=COLORS["text"], bordercolor=COLORS["field_border"], padding=(10, 6))
    style.map("TButton", background=[("active", COLORS["panel_border"])])

    style.configure("TEntry", fieldbackground=COLORS["field"], foreground=COLORS["text"], bordercolor=COLORS["field_border"], insertcolor=COLORS["text"], padding=4)
    style.configure("TCombobox", fieldbackground=COLORS["field"], background=COLORS["field"], foreground=COLORS["text"], arrowcolor=COLORS["text_muted"], bordercolor=COLORS["field_border"], padding=4)
    style.map("TCombobox", fieldbackground=[("readonly", COLORS["field"])], foreground=[("readonly", COLORS["text"])])

    style.configure("TCheckbutton", background=COLORS["panel"], foreground=COLORS["text"], focuscolor=COLORS["panel"])
    style.map("TCheckbutton", background=[("active", COLORS["panel"])])

    style.configure("Horizontal.TScale", background=COLORS["panel"], troughcolor=COLORS["field"])
    style.configure("TProgressbar", background=COLORS["accent"], troughcolor=COLORS["field"], bordercolor=COLORS["panel"])

    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0, tabmargins=(8, 6, 8, 0))
    style.configure("TNotebook.Tab", background=COLORS["bg_alt"], foreground=COLORS["text_muted"], padding=(14, 8), font=bold_font)
    style.map("TNotebook.Tab", background=[("selected", COLORS["panel"])], foreground=[("selected", COLORS["accent"])])

    return style

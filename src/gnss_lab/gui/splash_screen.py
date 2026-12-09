from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class EphemerisSplashScreen(tk.Toplevel):
    """Splash screen shown while ephemeris data is updated/downloaded."""

    def __init__(self, parent: tk.Misc, title: str = "GNSS Sim Lab — Ephemeris Update") -> None:
        super().__init__(parent)
        self.title(title)
        self.geometry("440x170")
        self.resizable(False, False)
        self.configure(bg="#151a22")
        self.overrideredirect(True)

        # Center over parent or screen
        self.update_idletasks()
        pw = parent.winfo_width() if parent.winfo_width() > 1 else self.winfo_screenwidth()
        ph = parent.winfo_height() if parent.winfo_height() > 1 else self.winfo_screenheight()
        px = parent.winfo_rootx() if parent.winfo_width() > 1 else 0
        py = parent.winfo_rooty() if parent.winfo_width() > 1 else 0
        x = px + max(0, (pw - 440) // 2)
        y = py + max(0, (ph - 170) // 2)
        self.geometry(f"440x170+{x}+{y}")

        border = tk.Frame(self, bg="#2b3548", padx=2, pady=2)
        border.pack(fill="both", expand=True)

        inner = tk.Frame(border, bg="#181f2c", padx=20, pady=18)
        inner.pack(fill="both", expand=True)

        tk.Label(
            inner,
            text="Updating GNSS Ephemeris",
            bg="#181f2c",
            fg="#eef3fb",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")

        self.status_var = tk.StringVar(value="Fetching latest broadcast ephemeris data...")
        tk.Label(
            inner,
            textvariable=self.status_var,
            bg="#181f2c",
            fg="#9aa8c2",
            font=("Segoe UI", 9),
            wraplength=390,
            justify="left",
        ).pack(anchor="w", pady=(6, 12))

        self.bar = ttk.Progressbar(inner, mode="indeterminate", length=390)
        self.bar.pack(fill="x")
        self.bar.start(12)

    def set_status(self, text: str) -> None:
        self.after(0, lambda: self.status_var.set(text))

    def close(self) -> None:
        try:
            self.bar.stop()
        except Exception:
            pass
        self.destroy()

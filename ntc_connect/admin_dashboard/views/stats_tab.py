import tkinter as tk
from tkinter import messagebox, ttk


class StatsTab(ttk.Frame):
    def __init__(self, parent, api_client):
        super().__init__(parent, padding=16)
        self.api_client = api_client
        self.cards = {}
        self._build_ui()

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill=tk.X, pady=(0, 12))
        ttk.Button(top, text="Refresh Metrics", command=self.refresh).pack(side=tk.LEFT)

        grid = ttk.Frame(self)
        grid.pack(fill=tk.BOTH, expand=True)

        metrics = [
            ("total_students", "Registered Students", 0, 0),
            ("total_categories", "Categories", 0, 1),
            ("total_groups", "Interest Groups", 1, 0),
            ("total_memberships", "Active Memberships", 1, 1),
        ]
        for key, label, r, c in metrics:
            frame = ttk.LabelFrame(grid, text=label, padding=16)
            frame.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")
            val_label = ttk.Label(frame, text="0", font=("Arial", 24, "bold"))
            val_label.pack()
            self.cards[key] = val_label

        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        grid.rowconfigure(0, weight=1)
        grid.rowconfigure(1, weight=1)

    def refresh(self):
        try:
            stats = self.api_client.get_stats()
        except Exception as exc:
            messagebox.showerror("API Error", str(exc))
            return
        for key, lbl in self.cards.items():
            lbl.config(text=str(stats.get(key, 0)))
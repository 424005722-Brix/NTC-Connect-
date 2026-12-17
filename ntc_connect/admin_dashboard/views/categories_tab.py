import tkinter as tk
from tkinter import messagebox, ttk


class CategoriesTab(ttk.Frame):
    def __init__(self, parent, api_client, on_data_change=None):
        super().__init__(parent, padding=12)
        self.api_client = api_client
        self.on_data_change = on_data_change
        self._build_ui()

    def _build_ui(self):
        form = ttk.LabelFrame(self, text="Add / Update Category", padding=10)
        form.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(form, text="Name:").grid(row=0, column=0, sticky=tk.W, padx=(0, 6))
        self.name_entry = ttk.Entry(form, width=28)
        self.name_entry.grid(row=0, column=1, padx=(0, 12))

        ttk.Label(form, text="Description:").grid(row=0, column=2, sticky=tk.W, padx=(0, 6))
        self.desc_entry = ttk.Entry(form, width=36)
        self.desc_entry.grid(row=0, column=3, padx=(0, 12))

        ttk.Button(form, text="Save Category", command=self._save_category).grid(row=0, column=4)

        columns = ("id", "name", "groups", "description")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=14)
        for col, text, width in [
            ("id", "ID", 50),
            ("name", "Category", 160),
            ("groups", "Groups", 80),
            ("description", "Description", 420),
        ]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=tk.W)
        self.tree.pack(fill=tk.BOTH, expand=True)

    def _save_category(self):
        name = self.name_entry.get().strip()
        desc = self.desc_entry.get().strip()
        if not name:
            messagebox.showwarning("Validation", "Category name is required.")
            return
        try:
            self.api_client.create_category(name, desc)
            self.name_entry.delete(0, tk.END)
            self.desc_entry.delete(0, tk.END)
            self.refresh()
            if self.on_data_change:
                self.on_data_change()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def refresh(self):
        try:
            cats = self.api_client.get_categories()
        except Exception as exc:
            messagebox.showerror("API Error", str(exc))
            return

        for item in self.tree.get_children():
            self.tree.delete(item)
        for c in cats:
            self.tree.insert("", tk.END, values=(c["id"], c["name"], c["group_count"], c["description"]))
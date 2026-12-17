import tkinter as tk
from tkinter import messagebox, ttk


class GroupsTab(ttk.Frame):
    def __init__(self, parent, api_client, on_data_change=None):
        super().__init__(parent, padding=12)
        self.api_client = api_client
        self.on_data_change = on_data_change
        self.groups_cache = {}
        self._build_ui()

    def _build_ui(self):
        filter_frame = ttk.Frame(self)
        filter_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(filter_frame, text="Status:").pack(side=tk.LEFT)
        self.status_var = tk.StringVar(value="")
        status_combo = ttk.Combobox(
            filter_frame,
            textvariable=self.status_var,
            values=["", "approved", "pending", "flagged", "archived"],
            state="readonly",
            width=14,
        )
        status_combo.pack(side=tk.LEFT, padx=(4, 12))
        status_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(filter_frame, text="Refresh", command=self.refresh).pack(side=tk.LEFT)

        columns = ("id", "name", "category", "creator", "status", "members")
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=12)
        for col, text, width in [
            ("id", "ID", 50),
            ("name", "Group Name", 220),
            ("category", "Category", 120),
            ("creator", "Host", 120),
            ("status", "Status", 100),
            ("members", "Members", 80),
        ]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=tk.W)
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        action_frame = ttk.Frame(self)
        action_frame.pack(fill=tk.X, pady=8)
        for label, status_val in [
            ("Approve", "approved"),
            ("Flag", "flagged"),
            ("Archive", "archived"),
        ]:
            ttk.Button(
                action_frame,
                text=label,
                command=lambda s=status_val: self._set_status(s),
            ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Label(self, text="Group Roster:").pack(anchor=tk.W)
        self.roster_box = tk.Listbox(self, height=5)
        self.roster_box.pack(fill=tk.X, pady=(4, 0))

    def _selected_group_id(self):
        sel = self.tree.selection()
        if not sel:
            return None
        values = self.tree.item(sel[0], "values")
        return int(values[0]) if values else None

    def _on_select(self, _event=None):
        gid = self._selected_group_id()
        self.roster_box.delete(0, tk.END)
        if gid and gid in self.groups_cache:
            for username in self.groups_cache[gid].get("members", []):
                self.roster_box.insert(tk.END, username)

    def _set_status(self, new_status):
        gid = self._selected_group_id()
        if not gid:
            messagebox.showwarning("No Selection", "Select a group first.")
            return
        try:
            self.api_client.moderate_group(gid, new_status)
            self.refresh()
            if self.on_data_change:
                self.on_data_change()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def refresh(self):
        try:
            groups = self.api_client.get_groups(status=self.status_var.get())
        except Exception as exc:
            messagebox.showerror("API Error", str(exc))
            return

        self.groups_cache = {g["id"]: g for g in groups}
        for item in self.tree.get_children():
            self.tree.delete(item)
        for g in groups:
            self.tree.insert(
                "",
                tk.END,
                values=(g["id"], g["name"], g["category_name"], g["creator"], g["status"], g["member_count"]),
            )
        self.roster_box.delete(0, tk.END)
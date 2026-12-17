import sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))

from api_client import ApiClient
from views import CategoriesTab, GroupsTab, StatsTab


class LoginDialog(tk.Toplevel):
    def __init__(self, parent, api_client, on_success):
        super().__init__(parent)
        self.title("NTC: Connect Admin Login")
        self.api_client = api_client
        self.on_success = on_success
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()

    def _build_ui(self):
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Staff Username:").grid(row=0, column=0, sticky=tk.W, pady=4)
        self.user_entry = ttk.Entry(frame, width=26)
        self.user_entry.grid(row=0, column=1, pady=4)
        self.user_entry.focus()

        ttk.Label(frame, text="Password:").grid(row=1, column=0, sticky=tk.W, pady=4)
        self.pass_entry = ttk.Entry(frame, show="*", width=26)
        self.pass_entry.grid(row=1, column=1, pady=4)

        ttk.Button(frame, text="Login", command=self._submit).grid(row=2, column=0, columnspan=2, pady=(12, 0))
        self.bind("<Return>", lambda _e: self._submit())

    def _submit(self):
        username = self.user_entry.get().strip()
        password = self.pass_entry.get()
        try:
            self.api_client.login(username, password)
        except Exception as exc:
            messagebox.showerror("Login Failed", str(exc), parent=self)
            return
        self.destroy()
        self.on_success()

    def _on_close(self):
        self.master.destroy()


class AdminDashboardApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NTC: Connect — Administrative Dashboard")
        self.geometry("820x560")
        self.api_client = ApiClient()
        self.withdraw()
        LoginDialog(self, self.api_client, self._show_dashboard)

    def _show_dashboard(self):
        self.deiconify()
        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.stats_tab = StatsTab(notebook, self.api_client)
        self.groups_tab = GroupsTab(notebook, self.api_client, on_data_change=self.stats_tab.refresh)
        self.categories_tab = CategoriesTab(notebook, self.api_client, on_data_change=self.stats_tab.refresh)

        notebook.add(self.groups_tab, text="Groups & Moderation")
        notebook.add(self.categories_tab, text="Categories")
        notebook.add(self.stats_tab, text="Overview Stats")

        self.groups_tab.refresh()
        self.categories_tab.refresh()
        self.stats_tab.refresh()


if __name__ == "__main__":
    AdminDashboardApp().mainloop()
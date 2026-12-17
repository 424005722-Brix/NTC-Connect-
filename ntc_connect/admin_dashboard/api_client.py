import requests
from config import API_BASE_URL, REQUEST_TIMEOUT


class ApiClient:
    def __init__(self, base_url=API_BASE_URL, timeout=REQUEST_TIMEOUT):
        self.base_url = base_url
        self.timeout = timeout
        self.username = ""
        self.password = ""

    def _headers(self):
        return {
            "X-Admin-User": self.username,
            "X-Admin-Password": self.password,
            "Content-Type": "application/json",
        }

    def login(self, username, password):
        resp = requests.post(
            f"{self.base_url}/login/",
            json={"username": username, "password": password},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        self.username = username
        self.password = password
        return resp.json()

    def get_stats(self):
        resp = requests.get(f"{self.base_url}/stats/", headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_groups(self, status="", category_id=""):
        params = {}
        if status:
            params["status"] = status
        if category_id:
            params["category_id"] = category_id
        resp = requests.get(
            f"{self.base_url}/groups/",
            headers=self._headers(),
            params=params,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json().get("groups", [])

    def moderate_group(self, group_id, status):
        resp = requests.post(
            f"{self.base_url}/groups/{group_id}/moderate/",
            headers=self._headers(),
            json={"status": status},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def get_categories(self):
        resp = requests.get(f"{self.base_url}/categories/", headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        return resp.json().get("categories", [])

    def create_category(self, name, description=""):
        resp = requests.post(
            f"{self.base_url}/categories/",
            headers=self._headers(),
            json={"name": name, "description": description},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()
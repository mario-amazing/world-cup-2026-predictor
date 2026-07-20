"""Minimal Supabase REST client for the TaxDome FC '26 prode.

URL + anon key are the app's public values (embedded in its JS bundle).
The user's email/password come from the environment, never hard-coded.
Writes mirror the app's own logic exactly (see bundle inspection notes in README).
"""
import json
import os
import urllib.parse
import urllib.request

SUPABASE_URL = "https://rncwukcvfkbttzrfxmwy.supabase.co"
ANON_KEY = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InJuY3d1"
    "a2N2ZmtidHR6cmZ4bXd5Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzExNjU4NzMsImV4cCI6MjA4"
    "Njc0MTg3M30.W4pvbKEnfGPNr1uHY-smfgbrfoKhu2XwEy7wXCZnI-g"
)


class Supabase:
    def __init__(self, email=None, password=None):
        self.email = email or os.environ["TDWC_EMAIL"]
        self.password = password or os.environ["TDWC_PASSWORD"]
        self.token = None
        self.user_id = None

    def _req(self, method, url, body=None, extra_headers=None):
        headers = {"apikey": ANON_KEY, "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if extra_headers:
            headers.update(extra_headers)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else None

    def login(self):
        url = f"{SUPABASE_URL}/auth/v1/token?grant_type=password"
        d = self._req("POST", url, {"email": self.email, "password": self.password})
        self.token = d["access_token"]
        self.user_id = d["user"]["id"]
        return self.user_id

    # ---- reads
    def select(self, table, query=""):
        url = f"{SUPABASE_URL}/rest/v1/{table}"
        if query:
            url += "?" + query
        return self._req("GET", url)

    def my(self, table, extra=""):
        q = f"user_id=eq.{self.user_id}&select=*"
        if extra:
            q += "&" + extra
        return self.select(table, q)

    # ---- writes (mirror the app)
    def update_prediction(self, pred_id, home, away):
        url = f"{SUPABASE_URL}/rest/v1/predictions?id=eq.{pred_id}"
        return self._req("PATCH", url, {"predicted_score_home": home, "predicted_score_away": away},
                         {"Prefer": "return=representation"})

    def insert_prediction(self, match_id, home, away, penalty_winner=None):
        body = {"user_id": self.user_id, "match_id": match_id,
                "predicted_score_home": home, "predicted_score_away": away}
        if penalty_winner:
            body["predicted_penalty_winner_team_id"] = penalty_winner
        url = f"{SUPABASE_URL}/rest/v1/predictions"
        return self._req("POST", url, body, {"Prefer": "return=representation"})

    def update_group_pick(self, row_id, team_id):
        url = f"{SUPABASE_URL}/rest/v1/bracket_group_predictions?id=eq.{row_id}"
        return self._req("PATCH", url, {"team_id": team_id}, {"Prefer": "return=representation"})

    def set_champion(self, team_id):
        url = f"{SUPABASE_URL}/rest/v1/bracket_predictions?on_conflict=user_id"
        return self._req("POST", url, {"user_id": self.user_id, "champion_team_id": team_id},
                         {"Prefer": "resolution=merge-duplicates,return=representation"})

    def knockout_predictions(self):
        return self.select(
            "bracket_knockout_predictions",
            f"user_id=eq.{self.user_id}"
            "&select=id,stage,slot,predicted_winner_team_id,prediction_version,superseded_at",
        )

    def save_knockout_pick(self, stage, slot, team_id, current_row):
        """Versioned write. The DB has a partial unique index `bracket_ko_unique_active`
        (one non-superseded pick per user/stage/slot), so we must supersede the active row(s)
        FIRST and only then insert the new active pick, else the insert 409s on two active rows.
        """
        import datetime
        rows = self.select(
            "bracket_knockout_predictions",
            f"user_id=eq.{self.user_id}&stage=eq.{stage}&slot=eq.{slot}"
            "&select=id,prediction_version,superseded_at")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        maxv = max([r["prediction_version"] for r in rows], default=0)
        for r in rows:
            if not r["superseded_at"]:
                self._req("PATCH",
                          f"{SUPABASE_URL}/rest/v1/bracket_knockout_predictions?id=eq.{r['id']}",
                          {"superseded_at": now})
        self._req("POST", f"{SUPABASE_URL}/rest/v1/bracket_knockout_predictions",
                  {"user_id": self.user_id, "stage": stage, "slot": slot,
                   "predicted_winner_team_id": team_id, "prediction_version": maxv + 1},
                  {"Prefer": "return=representation"})

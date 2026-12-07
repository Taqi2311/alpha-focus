import subprocess
import time
import json
import os
from datetime import datetime, timedelta

ROUTINES_FILE = "routines.json"
STATS_FILE = "focus_history.json"

class FocusAudioPlayer:
    def __init__(self):
        self.process = None

    def play_audio(self, source):
        self.stop_audio()
        if not source or source == "None":
            return
        if source == "Built-in Brown Noise":
            cmd = ["mpv", "--no-video", "--loop=inf", "lavfi://anoisesrc=color=brown:amplitude=0.35"]
        else:
            cmd = ["mpv", "--no-video", "--loop=inf", source]
        try:
            self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            pass

    def stop_audio(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process = None
        subprocess.run(["pkill", "-9", "-f", "mpv --no-video"], stderr=subprocess.DEVNULL)

class RoutineAndStatsManager:
    def __init__(self, on_trigger_routine):
        self.on_trigger_routine = on_trigger_routine
        self.triggered_today = set()
        self.data = self.load_all()

    def load_all(self):
        if os.path.exists(STATS_FILE):
            with open(STATS_FILE, "r") as f:
                return json.load(f)
        return {"total_focus_seconds": 0, "daily": {}}

    def save_all(self):
        with open(STATS_FILE, "w") as f:
            json.dump(self.data, f, indent=2)

    def _today_bucket(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if today not in self.data["daily"]:
            self.data["daily"][today] = {"focus_seconds": 0, "shorts_seconds": 0, "apps": {}}
        return self.data["daily"][today]

    def add_focus_second(self):
        self.data["total_focus_seconds"] = self.data.get("total_focus_seconds", 0) + 1
        bucket = self._today_bucket()
        bucket["focus_seconds"] += 1

    def add_usage(self, app_name, seconds, is_shorts=False):
        bucket = self._today_bucket()
        bucket["apps"][app_name] = bucket["apps"].get(app_name, 0) + seconds
        if is_shorts:
            bucket["shorts_seconds"] += seconds

    def get_weekly_report(self):
        total_hrs = self.data.get("total_focus_seconds", 0) / 3600.0
        lines = []
        week_secs = 0
        for i in range(6, -1, -1):
            day = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            label = (datetime.now() - timedelta(days=i)).strftime("%a (%d %b)")
            secs = self.data["daily"].get(day, {}).get("focus_seconds", 0)
            week_secs += secs
            mins = int(secs // 60)
            bar = "█" * min(20, mins // 5) if mins > 0 else "·"
            lines.append(f"{label}:  {bar}  {mins} min")

        if total_hrs >= 50:
            badge = f"Legendary Focus! You've focused for {total_hrs:.1f} hours total!"
        elif total_hrs >= 10:
            badge = f"Unstoppable! {total_hrs:.1f} hours of deep focus achieved!"
        elif total_hrs >= 1:
            badge = f"Great momentum! You've completed {total_hrs:.1f} hours of focus!"
        else:
            mins = int(self.data.get("total_focus_seconds", 0) // 60)
            badge = f"Awesome start! {mins} minutes focused so far—keep building your streak!"

        return badge, f"This Week: {week_secs / 3600.0:.1f} hrs  |  All-Time: {total_hrs:.1f} hrs", "\n".join(lines)

    def load_routines(self):
        if not os.path.exists(ROUTINES_FILE):
            return []
        with open(ROUTINES_FILE, "r") as f:
            return json.load(f)

    def add_routine(self, name, start_hhmm, duration_mins, strict=True, study_mode=True):
        routines = self.load_routines()
        routines.append({
            "name": name,
            "time": start_hhmm,
            "duration": int(duration_mins),
            "strict": strict,
            "study_mode": study_mode
        })
        with open(ROUTINES_FILE, "w") as f:
            json.dump(routines, f, indent=2)

    def check_routines_loop(self, is_running_fn):
        while is_running_fn():
            now_hhmm = datetime.now().strftime("%H:%M")
            today_key = f"{datetime.now().strftime('%Y-%m-%d')}_{now_hhmm}"
            if today_key not in self.triggered_today:
                for r in self.load_routines():
                    if r["time"] == now_hhmm:
                        self.triggered_today.add(today_key)
                        self.on_trigger_routine(r)
            time.sleep(10)

#!/usr/bin/env python3
import time, json, os, subprocess
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROUTINES_FILE = os.path.join(BASE_DIR, "routines.json")
TRIGGER_FLAG = "/tmp/alpha_auto_start_routine.json"

def parse_12h_to_24h(t_str):
    t_str = t_str.strip().upper()
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
        try:
            return datetime.strptime(t_str, fmt).strftime("%H:%M")
        except ValueError:
            pass
    return t_str

fired = set()
while True:
    now_24 = datetime.now().strftime("%H:%M")
    today_key = f"{datetime.now().strftime('%Y-%m-%d')}_{now_24}"
    if os.path.exists(ROUTINES_FILE) and today_key not in fired:
        try:
            routines = json.load(open(ROUTINES_FILE))
            for idx, r in enumerate(routines):
                start_24 = parse_12h_to_24h(r.get("start_time", r.get("time", "")))
                if start_24 == now_24:
                    fired.add(today_key)
                    r["index"] = idx
                    with open(TRIGGER_FLAG, "w") as f:
                        json.dump(r, f)
                    subprocess.Popen(["python3", os.path.join(BASE_DIR, "main.py")])
                    break
        except Exception:
            pass
    time.sleep(15)

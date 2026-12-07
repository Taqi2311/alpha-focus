import json, os, subprocess

WL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "study_whitelist.json")

def load_whitelist():
    if os.path.exists(WL_FILE):
        try:
            with open(WL_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"allowed_yt_channels": ["pw", "physics wallah", "next toppers", "lecture", "one shot"], "channel_links": {}}

def add_channel_to_whitelist(name):
    data = load_whitelist()
    chans = data.get("allowed_yt_channels", [])
    clean = name.strip().lower()
    if clean and clean not in [x.lower() for x in chans]:
        chans.append(clean)
        data["allowed_yt_channels"] = chans
        with open(WL_FILE, "w") as f:
            json.dump(data, f, indent=2)

def enforce_study_mode(title):
    if not title:
        return
    try:
        if os.path.exists("/tmp/alpha_yt_grace") and float(open("/tmp/alpha_yt_grace").read().strip()) > __import__("time").time():
            return
    except Exception:
        pass
    t = title.lower()
    if "shorts" in t:
        subprocess.run(["xdotool", "key", "ctrl+w"], stderr=subprocess.DEVNULL)
        return
    if "youtube" in t:
        try:
            ps_out = subprocess.check_output(["ps", "aux"], stderr=subprocess.DEVNULL).decode()
            if "alpha-study-profile" in ps_out:
                active_id = subprocess.check_output(["xdotool", "getactivewindow"], stderr=subprocess.DEVNULL).decode().strip()
                wm_out = subprocess.check_output(["wmctrl", "-lp"], stderr=subprocess.DEVNULL).decode()
                for line in wm_out.splitlines():
                    parts = line.split()
                    if len(parts) >= 3 and int(parts[0], 16) == int(active_id):
                        pid = parts[2]
                        cmd = open(f"/proc/{pid}/cmdline").read()
                        if "alpha-study-profile" in cmd:
                            return
        except Exception:
            pass
        data = load_whitelist()
        allowed = [x.lower().lstrip("@") for x in data.get("allowed_yt_channels", []) if x.lower() not in ("lecture", "one shot", "ncert")]
        if not allowed or not any(k in t for k in allowed if len(k) >= 2):
            subprocess.run(["xdotool", "key", "ctrl+w"], stderr=subprocess.DEVNULL)

def get_active_window_title():
    try:
        win_id = subprocess.check_output(["xdotool", "getactivewindow"], stderr=subprocess.DEVNULL).decode().strip()
        return subprocess.check_output(["xdotool", "getwindowname", win_id], stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return ""

def kill_blacklisted_apps(blocked_apps):
    for proc in psutil.process_iter(["name"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if any(b.lower() in pname for b in blocked_apps):
                proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

import time
import numpy as np
from blocker_daemon import load_whitelist

FEED_SITES = ["instagram", "reddit", "x /", "twitter", "shorts", "reels", "facebook"]

class ScrollVisionGuard:
    def __init__(self, on_doomscroll_callback):
        self.on_doomscroll = on_doomscroll_callback
        self.swipe_timestamps = []
        self.prev_gray = None

    def is_safe_reading_context(self, title):
        t = title.lower()
        safe_apps = load_whitelist().get("safe_study_apps", [])
        if any(app in t for app in safe_apps) or ".pdf" in t:
            return True
        return not any(feed in t for feed in FEED_SITES)

    def detect_rapid_swipe(self, prev_gray, curr_gray):
        h, _ = prev_gray.shape
        template = prev_gray[int(h * 0.45):int(h * 0.75), :]
        for shift in range(25, 70, 10):
            candidate = curr_gray[int(h * 0.45) - shift:int(h * 0.75) - shift, :]
            diff = np.mean(np.abs(template.astype(np.float32) - candidate.astype(np.float32)))
            if diff < 16.0:
                return True
        return False

    def process_frame(self, sct, region, active_title):
        if self.is_safe_reading_context(active_title):
            self.prev_gray = None
            self.swipe_timestamps.clear()
            return
        raw = np.array(sct.grab(region))
        curr_gray = raw[:, :, :3].mean(axis=2).astype(np.uint8)
        now = time.time()
        if self.prev_gray is not None and self.detect_rapid_swipe(self.prev_gray, curr_gray):
            self.swipe_timestamps.append(now)
        self.prev_gray = curr_gray
        self.swipe_timestamps = [t for t in self.swipe_timestamps if now - t <= 15.0]
        if len(self.swipe_timestamps) >= 4:
            self.swipe_timestamps.clear()
            self.on_doomscroll()

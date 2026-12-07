import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gdk
import threading
import subprocess
import time
import json
import os
import re
import random
from datetime import datetime, timedelta
import mss

from blocker_daemon import (
    get_active_window_title,
    enforce_study_mode,
    kill_blacklisted_apps,
    load_whitelist,
    add_channel_to_whitelist,
)
from scroll_vision import ScrollVisionGuard
from scheduler_audio import FocusAudioPlayer, RoutineAndStatsManager
from study_room import StudyRoomView

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

THEMES = {
    "Regain Aurora Forest": ("#06140e", "#0f3d28", "#6ee7b7"),
    "Northern Lights Teal": ("#061318", "#0d3b4c", "#67e8f9"),
    "Midnight Violet Glow": ("#0f0a1c", "#2e1654", "#c4b5fd"),
    "Sunset Ember": ("#1a0b0e", "#4c1622", "#fda4af"),
}

SUBJECTS = ["General Study", "Physics", "Chemistry", "Maths", "Biology", "Coding", "Revision"]

STUDY_QUOTES = [
    "“Success is the sum of small efforts, repeated day in and day out.” — Robert Collier",
    "“The secret of getting ahead is getting started.” — Mark Twain",
    "“Don’t watch the clock; do what it does. Keep going.” — Sam Levenson",
    "“Discipline is choosing between what you want now and what you want most.”",
    "“Focus on being productive instead of busy.” — Tim Ferriss",
    "“Your future self is watching you right now through memories. Make them proud.”",
    "“One hour of deep, distraction-free study beats four hours of scrolling.”"
]

class AlphaApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="io.github.alpha.FocusApp")
        GLib.set_prgname("io.github.alpha.FocusApp")
        GLib.set_application_name("Alpha")
        self.running = True
        self.timer_seconds = 25 * 60
        self.last_set_minutes = 25
        self.timer_active = False
        self.is_break_phase = False
        self.pomodoro_auto = False
        self.strict_mode = False
        self.study_mode = True
        self.vision_guard_enabled = True
        self.zen_win = None
        self.locked_input_ids = []
        self.blocked_apps = ["steam", "discord"]

        saved = self.load_settings()
        self.wallpaper_path = saved.get("wallpaper_path", "")
        self.current_theme = saved.get("theme", "Regain Aurora Forest")
        self.current_subject = saved.get("subject", "General Study")
        self.subject_minutes = saved.get("subject_minutes", {})
        self.saved_lectures = saved.get("saved_lectures", [])
        self.blocked_sites = saved.get("blocked_sites", ["instagram.com", "reddit.com", "x.com", "facebook.com"])
        self.gemini_api_key = saved.get("gemini_api_key", "")
        self.ai_config = saved.get("ai_config", {"provider": "🌐 Free Web AI (No Key)", "keys": {"✨ Google Gemini API": self.gemini_api_key}})

        self.audio = FocusAudioPlayer()
        self.manager = RoutineAndStatsManager(self.on_routine_triggered)
        self.vision = ScrollVisionGuard(self.on_doomscroll_detected)

    def load_settings(self):
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def save_settings(self):
        try:
            with open(SETTINGS_FILE, "w") as f:
                json.dump({
                    "wallpaper_path": self.wallpaper_path,
                    "theme": self.current_theme,
                    "subject": self.current_subject,
                    "subject_minutes": self.subject_minutes,
                    "saved_lectures": self.saved_lectures,
                    "blocked_sites": self.blocked_sites,
                    "gemini_api_key": self.gemini_api_key,
                    "ai_config": self.ai_config,
                }, f, indent=2)
        except Exception:
            pass

    def do_activate(self):
        Gtk.Window.set_default_icon_name("alpha-focus")
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        self.win = Adw.ApplicationWindow(application=self)
        self.win.set_title("Alpha")
        self.win.set_icon_name("alpha-focus")
        self.win.set_default_size(840, 760)
        self.win.connect("close-request", self.on_window_close)

        self.root_overlay = Gtk.Overlay()
        self.bg_picture = Gtk.Picture()
        self.bg_picture.set_content_fit(Gtk.ContentFit.COVER)
        self.bg_picture.set_can_shrink(True)
        if self.wallpaper_path and os.path.exists(self.wallpaper_path):
            self.bg_picture.set_filename(self.wallpaper_path)
        self.root_overlay.set_child(self.bg_picture)

        self.gradient_scrim = Gtk.Box()
        self.gradient_scrim.add_css_class("aurora-scrim")
        self.root_overlay.add_overlay(self.gradient_scrim)

        self.toolbar_view = Adw.ToolbarView()
        self.toolbar_view.add_css_class("transparent-ui")
        header = Adw.HeaderBar()
        header.add_css_class("flat")
        self.stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.NARROW)
        header.set_title_widget(switcher)
        fs_btn = Gtk.Button(icon_name="view-fullscreen-symbolic", tooltip_text="Toggle Fullscreen")
        fs_btn.connect("clicked", lambda _: self.win.unfullscreen() if self.win.is_fullscreen() else self.win.fullscreen())
        header.pack_end(fs_btn)
        self.toolbar_view.add_top_bar(header)

        self.apply_regain_theme(self.current_theme)

        self.build_home_page()
        self.build_report_page()
        self.build_study_room_page()
        self.build_study_page()
        self.build_routines_page()

        self.toolbar_view.set_content(self.stack)
        self.root_overlay.add_overlay(self.toolbar_view)
        self.win.set_content(self.root_overlay)
        self.win.present()
        if os.path.exists('/tmp/alpha_auto_start_routine.json'):
            try:
                r_data = json.load(open('/tmp/alpha_auto_start_routine.json'))
                os.remove('/tmp/alpha_auto_start_routine.json')
                self.on_routine_triggered(r_data)
            except Exception: pass

        threading.Thread(target=self.monitor_loop, daemon=True).start()
        threading.Thread(target=self.manager.check_routines_loop, args=(lambda: self.running,), daemon=True).start()
        GLib.timeout_add_seconds(1, self.tick_timer)

    def apply_regain_theme(self, name):
        deep, mid, accent = THEMES.get(name, THEMES["Regain Aurora Forest"])
        has_wall = bool(self.wallpaper_path and os.path.exists(self.wallpaper_path))
        scrim_opacity = "0.22" if has_wall else "0.42"

        css = f"""
        window.background {{
            background-color: rgba(10, 18, 28, 0.38);
        }}
        headerbar {{
            background-color: rgba(10, 18, 28, 0.28);
            border-bottom: 1px solid rgba(255, 255, 255, 0.12);
        }}
        .aurora-scrim {{
            background: radial-gradient(circle at 50% 18%, rgba(16, 185, 129, 0.35) 0%, transparent 55%),
                        linear-gradient(180deg, {mid} 0%, {deep} 85%);
            opacity: {scrim_opacity};
        }}
        .zen-scrim {{
            background: linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,0.45) 100%);
        }}
        .transparent-ui {{
            background: transparent;
        }}
        .timer-ring {{
            border-radius: 999px;
            border: 3px solid {accent};
            background-color: rgba(0, 0, 0, 0.42);
            box-shadow: 0 0 32px rgba(16, 185, 129, 0.32);
            min-width: 240px;
            min-height: 240px;
        }}
        .timer-digits {{
            font-size: 42px;
            font-weight: 800;
            color: #ffffff;
        }}
        .zen-digits {{
            font-size: 72px;
            font-weight: 800;
            color: #ffffff;
            text-shadow: 0 4px 20px rgba(0,0,0,0.75);
        }}
        .sub-pill {{
            background-color: rgba(0, 0, 0, 0.52);
            border: 1px solid rgba(255, 255, 255, 0.18);
            border-radius: 999px;
            padding: 6px 14px;
            color: {accent};
            font-weight: 700;
        }}
        .regain-cta {{
            background: #ffffff;
            color: #06140e;
            font-weight: 800;
            font-size: 14px;
            border-radius: 999px;
            padding: 10px 24px;
        }}
        button {{
            background-image: linear-gradient(180deg, rgba(255,255,255,0.20) 0%, rgba(255,255,255,0.05) 100%);
            background-color: rgba(255, 255, 255, 0.08);
            border: 1px solid rgba(255, 255, 255, 0.28);
            border-radius: 14px;
            color: #ffffff;
        }}
        button:hover {{
            background-image: linear-gradient(180deg, rgba(110,231,183,0.35) 0%, rgba(56,189,248,0.18) 100%);
            border-color: rgba(255, 255, 255, 0.65);
        }}
        .modern-card {{
            background-color: rgba(15, 23, 42, 0.56);
            border: 1px solid rgba(255, 255, 255, 0.20);
            border-radius: 22px;
            padding: 20px;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
        }}
        .sound-playing {{
            background-image: linear-gradient(180deg, #10b981 0%, #059669 100%);
            background-color: #10b981;
            border-color: #6ee7b7;
            color: #ffffff;
        }}
        .channel-chip {{
            background-color: rgba(56, 189, 248, 0.14);
            border: 1px solid rgba(125, 211, 252, 0.35);
            border-radius: 999px;
            padding: 4px 12px;
            color: #e0f2fe;
            font-weight: 600;
        }}
        progressbar trough {{
            min-height: 10px;
            border-radius: 999px;
            background-color: rgba(255, 255, 255, 0.12);
        }}
        progressbar progress {{
            min-height: 10px;
            border-radius: 999px;
            background-image: linear-gradient(90deg, #10b981 0%, #38bdf8 100%);
        }}
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.current_theme = name
        self.save_settings()

    def build_home_page(self):
        scroll = Gtk.ScrolledWindow()
        clamp = Adw.Clamp(maximum_size=640, margin_top=12, margin_bottom=24, margin_start=18, margin_end=18)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        top_pills = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.streak_pill = Gtk.Label(label="🔥 0-Day Streak")
        self.streak_pill.add_css_class("sub-pill")
        self.focus_pill = Gtk.Label(label="Focus: 0m / 120m")
        self.focus_pill.add_css_class("sub-pill")
        self.shorts_pill = Gtk.Label(label="Shorts: 0m")
        self.shorts_pill.add_css_class("sub-pill")
        top_pills.append(self.streak_pill)
        top_pills.append(self.focus_pill)
        top_pills.append(self.shorts_pill)
        box.append(top_pills)

        quote_card = Gtk.Box(spacing=10)
        quote_card.add_css_class("modern-card")
        self.quote_lbl = Gtk.Label(label=random.choice(STUDY_QUOTES), wrap=True, xalign=0, hexpand=True)
        self.quote_lbl.set_opacity(0.92)
        next_q_btn = Gtk.Button(label="✨ New Thought")
        next_q_btn.connect("clicked", lambda _: self.quote_lbl.set_label(random.choice(STUDY_QUOTES)))
        quote_card.append(self.quote_lbl)
        quote_card.append(next_q_btn)
        box.append(quote_card)

        ring = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        ring.add_css_class("timer-ring")
        ring_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True, vexpand=True)
        self.mode_tag = Gtk.Label(label="DEEP FOCUS TIMER")
        self.mode_tag.set_opacity(0.85)
        self.timer_label = Gtk.Label(label="00:25:00")
        self.timer_label.add_css_class("timer-digits")

        subj_drop = Gtk.DropDown.new_from_strings(SUBJECTS)
        if self.current_subject in SUBJECTS:
            subj_drop.set_selected(SUBJECTS.index(self.current_subject))
        subj_drop.connect("notify::selected", lambda d, _: self.on_subject_changed(SUBJECTS[d.get_selected()]))

        ring_inner.append(self.mode_tag)
        ring_inner.append(self.timer_label)
        ring_inner.append(subj_drop)
        ring.append(ring_inner)
        box.append(ring)

        custom_row = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        self.hrs_entry = Gtk.Entry(placeholder_text="Hrs", width_chars=6)
        self.mins_entry = Gtk.Entry(placeholder_text="Mins", width_chars=7)
        set_btn = Gtk.Button(label="Set Timer")
        set_btn.connect("clicked", self.on_set_custom_timer)
        custom_row.append(self.hrs_entry)
        custom_row.append(self.mins_entry)
        custom_row.append(set_btn)
        for label, mins in (("12m", 12), ("25m", 25), ("1h", 60), ("2h", 120)):
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _, m=mins: self.set_duration_minutes(m))
            custom_row.append(b)
        box.append(custom_row)

        cta_row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self.start_btn = Gtk.Button(label="Start Focus Now")
        self.start_btn.add_css_class("regain-cta")
        self.start_btn.connect("clicked", self.on_start_clicked)
        self.stop_btn = Gtk.Button(label="Stop")
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.connect("clicked", self.on_stop_clicked)
        zen_btn = Gtk.Button(label="Zen Screen")
        zen_btn.connect("clicked", lambda _: self.open_zen_fullscreen())
        cta_row.append(self.start_btn)
        cta_row.append(self.stop_btn)
        cta_row.append(zen_btn)
        box.append(cta_row)

        lec_grp = Adw.PreferencesGroup(title="Single-Lecture Lock &amp; Bookmarks", description="Paste 1 YouTube lecture URL to watch distraction-free or save for later")
        lec_row = Gtk.Box(spacing=8, margin_top=6, margin_bottom=6)
        self.single_lec_entry = Gtk.Entry(placeholder_text="Paste YouTube lecture URL here...")
        self.single_lec_entry.set_hexpand(True)
        lec_btn = Gtk.Button(label="Lock &amp; Watch")
        lec_btn.add_css_class("regain-cta")
        lec_btn.connect("clicked", self.on_lock_single_lecture)
        save_lec_btn = Gtk.Button(label="★ Save")
        save_lec_btn.connect("clicked", self.on_save_lecture_bookmark)
        lec_row.append(self.single_lec_entry)
        lec_row.append(lec_btn)
        lec_row.append(save_lec_btn)
        lec_grp.add(lec_row)

        self.bookmarks_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, row_spacing=6, column_spacing=6, margin_top=4)
        lec_grp.add(self.bookmarks_flow)
        box.append(lec_grp)
        self.refresh_bookmarks_ui()

        group = Adw.PreferencesGroup(title="Controls &amp; Customization")
        pomo_row = Adw.SwitchRow(title="Pomodoro Auto-Break Cycles", subtitle="Automatically triggers a 5-minute break when your focus timer finishes")
        pomo_row.connect("notify::active", lambda r, _: setattr(self, "pomodoro_auto", r.get_active()))
        group.add(pomo_row)

        strict_row = Adw.SwitchRow(title="Strict Mode", subtitle="Locks Stop button, window close and keyboard/mouse in Zen Screen")
        strict_row.connect("notify::active", self.on_strict_toggled)
        group.add(strict_row)

        study_row = Adw.SwitchRow(title="YouTube Study Mode", subtitle="Allows whitelisted lectures and blocks Shorts &amp; distracting feeds")
        study_row.set_active(True)
        study_row.connect("notify::active", lambda r, _: setattr(self, "study_mode", r.get_active()))
        group.add(study_row)

        vision_row = Adw.SwitchRow(title="Screen-Vision Doomscroll Blocker", subtitle="Stops rapid feed scrolling (ignores PDFs and articles)")
        vision_row.set_active(True)
        vision_row.connect("notify::active", lambda r, _: setattr(self, "vision_guard_enabled", r.get_active()))
        group.add(vision_row)

        music_row = Adw.ActionRow(title="Focus Audio")
        self.music_combo = Gtk.DropDown.new_from_strings(["None", "Built-in Brown Noise", "Choose Audio File..."])
        self.music_combo.connect("notify::selected", self.on_music_changed)
        music_row.add_suffix(self.music_combo)
        group.add(music_row)

        theme_row = Adw.ActionRow(title="Aurora Gradient Theme")
        theme_keys = list(THEMES.keys())
        theme_drop = Gtk.DropDown.new_from_strings(theme_keys)
        if self.current_theme in theme_keys:
            theme_drop.set_selected(theme_keys.index(self.current_theme))
        theme_drop.connect("notify::selected", lambda d, _: self.apply_regain_theme(theme_keys[d.get_selected()]))
        theme_row.add_suffix(theme_drop)
        group.add(theme_row)

        wall_row = Adw.ActionRow(title="Custom Wallpaper")
        wall_btn = Gtk.Button(label="Change Wallpaper")
        wall_btn.connect("clicked", self.on_choose_wallpaper)
        clear_wall_btn = Gtk.Button(label="Reset")
        clear_wall_btn.connect("clicked", self.on_clear_wallpaper)
        wall_row.add_suffix(wall_btn)
        wall_row.add_suffix(clear_wall_btn)
        group.add(wall_row)

        box.append(group)
        clamp.set_child(box)
        scroll.set_child(clamp)
        self.stack.add_titled_with_icon(scroll, "home", "Home", "alarm-symbolic")

    def build_report_page(self):
        scroll = Gtk.ScrolledWindow()
        clamp = Adw.Clamp(maximum_size=680, margin_top=24, margin_bottom=24, margin_start=20, margin_end=20)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.add_css_class("modern-card")
        badge_tag = Gtk.Label(label="PRODUCTIVITY ANALYTICS", xalign=0)
        badge_tag.set_opacity(0.7)
        self.congrats_title = Gtk.Label(label="Congratulations! Keep Focusing!", wrap=True, xalign=0)
        self.congrats_title.add_css_class("title-1")
        self.totals_lbl = Gtk.Label(label="This Week: 0.0 hrs  |  All-Time: 0.0 hrs", xalign=0)
        self.totals_lbl.add_css_class("sub-pill")
        hero.append(badge_tag)
        hero.append(self.congrats_title)
        hero.append(self.totals_lbl)
        box.append(hero)

        chart_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        chart_card.add_css_class("modern-card")
        chart_hdr = Gtk.Label(label="7-Day Focus Breakdown (Daily Goal: 120m)", xalign=0)
        chart_hdr.add_css_class("title-3")
        chart_card.append(chart_hdr)
        self.day_bars_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        chart_card.append(self.day_bars_box)
        box.append(chart_card)

        subj_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        subj_card.add_css_class("modern-card")
        subj_hdr = Gtk.Label(label="Per-Subject Focus Breakdown", xalign=0)
        subj_hdr.add_css_class("title-3")
        subj_card.append(subj_hdr)
        self.subject_bars_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        subj_card.append(self.subject_bars_box)
        box.append(subj_card)

        clamp.set_child(box)
        scroll.set_child(clamp)
        self.refresh_report_ui()
        self.stack.add_titled_with_icon(scroll, "report", "Report", "starred-symbolic")

    def build_study_room_page(self):
        self.study_room = StudyRoomView(
            load_whitelist,
            lambda: self.ai_config,
            lambda cfg: (setattr(self, "ai_config", cfg), self.save_settings())
        )
        self.stack.add_titled_with_icon(self.study_room, "room", "Study Room", "media-playback-start-symbolic")

    def build_study_page(self):
        scroll = Gtk.ScrolledWindow()
        clamp = Adw.Clamp(maximum_size=680, margin_top=24, margin_bottom=24, margin_start=20, margin_end=20)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        card.add_css_class("modern-card")
        title = Gtk.Label(label="Allowed YouTube Study Channels", xalign=0)
        title.add_css_class("title-2")
        sub = Gtk.Label(label="Click ▶ on any channel to open it in a distraction-free browser window", xalign=0)
        sub.set_opacity(0.75)

        add_box = Gtk.Box(spacing=8)
        self.channel_entry = Gtk.Entry(placeholder_text="Channel Name (e.g. PW)")
        self.channel_entry.set_hexpand(True)
        self.channel_url_entry = Gtk.Entry(placeholder_text="Channel URL (e.g. https://youtube.com)")
        self.channel_url_entry.set_hexpand(True)
        add_btn = Gtk.Button(label="+ Add")
        add_btn.add_css_class("regain-cta")
        add_btn.connect("clicked", self.on_add_channel)
        add_box.append(self.channel_entry)
        add_box.append(self.channel_url_entry)
        add_box.append(add_btn)

        self.channels_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, row_spacing=8, column_spacing=8, max_children_per_line=3)
        self.refresh_channels_label()

        card.append(title)
        card.append(sub)
        card.append(add_box)
        card.append(self.channels_flow)
        box.append(card)

        site_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        site_card.add_css_class("modern-card")
        stitle = Gtk.Label(label="Distracting Website Blocker", xalign=0)
        stitle.add_css_class("title-2")
        ssub = Gtk.Label(label="Websites blocked system-wide during active focus sessions", xalign=0)
        ssub.set_opacity(0.75)

        srow = Gtk.Box(spacing=8)
        self.site_entry = Gtk.Entry(placeholder_text="e.g., instagram.com, x.com, netflix.com")
        self.site_entry.set_hexpand(True)
        sadd = Gtk.Button(label="+ Block Site")
        sadd.add_css_class("regain-cta")
        sadd.connect("clicked", self.on_add_blocked_site)
        srow.append(self.site_entry)
        srow.append(sadd)

        self.sites_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, row_spacing=8, column_spacing=8, max_children_per_line=4)
        self.refresh_sites_ui()

        site_card.append(stitle)
        site_card.append(ssub)
        site_card.append(srow)
        site_card.append(self.sites_flow)
        box.append(site_card)

        clamp.set_child(box)
        scroll.set_child(clamp)
        self.stack.add_titled_with_icon(scroll, "study", "Study Mode", "school-symbolic")

    def build_routines_page(self):
        scroll = Gtk.ScrolledWindow()
        clamp = Adw.Clamp(maximum_size=760, margin_top=24, margin_bottom=24, margin_start=20, margin_end=20)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        card.add_css_class("modern-card")
        title = Gtk.Label(label="Scheduled Daily Timetable", xalign=0)
        title.add_css_class("title-2")
        sub = Gtk.Label(label="Set From -> To time (AM/PM). Alpha auto-opens at start time even if closed & tracks separate streaks.", xalign=0, wrap=True)
        sub.set_opacity(0.75)

        row_box = Gtk.Box(spacing=8)
        self.routine_name = Gtk.Entry(placeholder_text="Subject (e.g. Science)")
        self.routine_name.set_hexpand(True)
        self.start_time_entry = Gtk.Entry(placeholder_text="08:00", width_chars=6)
        self.start_ampm = Gtk.DropDown.new_from_strings(["AM", "PM"])
        to_lbl = Gtk.Label(label="to")
        self.end_time_entry = Gtk.Entry(placeholder_text="09:30", width_chars=6)
        self.end_ampm = Gtk.DropDown.new_from_strings(["AM", "PM"])
        save_btn = Gtk.Button(label="Add to Timetable")
        save_btn.add_css_class("regain-cta")
        save_btn.connect("clicked", self.on_save_routine)

        row_box.append(self.routine_name)
        row_box.append(self.start_time_entry)
        row_box.append(self.start_ampm)
        row_box.append(to_lbl)
        row_box.append(self.end_time_entry)
        row_box.append(self.end_ampm)
        row_box.append(save_btn)

        self.routines_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8)
        self.refresh_routines_label()

        card.append(title)
        card.append(sub)
        card.append(row_box)
        card.append(self.routines_box)
        box.append(card)

        clamp.set_child(box)
        scroll.set_child(clamp)
        self.stack.add_titled_with_icon(scroll, "routines", "Schedules", "view-list-symbolic")

    def set_hardware_input_lock(self, lock):
        try:
            if lock:
                out = subprocess.check_output(["xinput", "list", "--short"], stderr=subprocess.DEVNULL).decode()
                self.locked_input_ids = []
                for line in out.splitlines():
                    if "slave  pointer" in line or "slave  keyboard" in line:
                        if "Power Button" in line or "Sleep Button" in line or "XTEST" in line:
                            continue
                        m = re.search(r"id=(\d+)", line)
                        if m:
                            dev_id = m.group(1)
                            subprocess.run(["xinput", "disable", dev_id], stderr=subprocess.DEVNULL)
                            self.locked_input_ids.append(dev_id)
            else:
                for dev_id in self.locked_input_ids:
                    subprocess.run(["xinput", "enable", dev_id], stderr=subprocess.DEVNULL)
                self.locked_input_ids = []
        except Exception:
            pass

    def format_hms(self, total_secs):
        h, rem = divmod(total_secs, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def on_subject_changed(self, subj):
        self.current_subject = subj
        self.save_settings()

    def set_duration_minutes(self, mins):
        if not (self.strict_mode and self.timer_active):
            self.last_set_minutes = int(mins)
            self.timer_seconds = int(mins) * 60
            self.is_break_phase = False
            self.mode_tag.set_label("DEEP FOCUS TIMER")
            self.timer_label.set_label(self.format_hms(self.timer_seconds))

    def on_set_custom_timer(self, _):
        if self.strict_mode and self.timer_active:
            return
        h_txt = self.hrs_entry.get_text().strip()
        m_txt = self.mins_entry.get_text().strip()
        hrs = int(h_txt) if h_txt.isdigit() else 0
        mins = int(m_txt) if m_txt.isdigit() else 0
        total = (hrs * 60) + mins
        if total > 0:
            self.set_duration_minutes(total)

    def on_lock_single_lecture(self, _):
        u = self.single_lec_entry.get_text().strip()
        if not u:
            return
        self.study_mode = True
        self.timer_active = True
        self.toggle_hosts_block(True)
        if hasattr(self, "study_room"):
            self.study_room.load_study_url(u)
            self.stack.set_visible_child_name("room")
            return
        def lock_title():
            try:
                t = subprocess.check_output(["/usr/bin/yt-dlp", "--get-title", "--no-playlist", u], stderr=subprocess.DEVNULL).decode().strip()
                if t:
                    wl = os.path.join(BASE_DIR, "study_whitelist.json")
                    data = load_whitelist()
                    data["allowed_yt_channels"] = [t[:35]]
                    with open(wl, "w") as f:
                        json.dump(data, f, indent=2)
                    GLib.idle_add(self.refresh_channels_label)
            except Exception:
                pass
        threading.Thread(target=lock_title, daemon=True).start()

    def on_save_lecture_bookmark(self, _):
        u = self.single_lec_entry.get_text().strip()
        if not u:
            return
        label = u.split("v=")[-1][:12] if "v=" in u else u[-18:]
        self.saved_lectures.append({"title": f"Lecture ({label})", "url": u})
        self.save_settings()
        self.refresh_bookmarks_ui()
        def fetch_name():
            try:
                t = subprocess.check_output(["/usr/bin/yt-dlp", "--get-title", "--no-playlist", u], stderr=subprocess.DEVNULL).decode().strip()
                if t:
                    for item in self.saved_lectures:
                        if item["url"] == u:
                            item["title"] = t[:28]
                    self.save_settings()
                    GLib.idle_add(self.refresh_bookmarks_ui)
            except Exception:
                pass
        threading.Thread(target=fetch_name, daemon=True).start()

    def on_remove_bookmark(self, url):
        self.saved_lectures = [b for b in self.saved_lectures if b["url"] != url]
        self.save_settings()
        self.refresh_bookmarks_ui()

    def refresh_bookmarks_ui(self):
        if not hasattr(self, "bookmarks_flow"):
            return
        while child := self.bookmarks_flow.get_first_child():
            self.bookmarks_flow.remove(child)
        for item in self.saved_lectures:
            pill = Gtk.Box(spacing=4)
            pill.add_css_class("channel-chip")
            play_btn = Gtk.Button(label=f"▶ {item['title']}")
            play_btn.add_css_class("flat")
            play_btn.connect("clicked", lambda _, u=item["url"]: (self.single_lec_entry.set_text(u), self.on_lock_single_lecture(None)))
            del_btn = Gtk.Button(label="×")
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _, u=item["url"]: self.on_remove_bookmark(u))
            pill.append(play_btn)
            pill.append(del_btn)
            self.bookmarks_flow.append(pill)


    def on_start_clicked(self, _):
        self.timer_active = True
        self.toggle_hosts_block(True)
        if self.strict_mode:
            self.stop_btn.set_sensitive(False)

    def on_stop_clicked(self, _):
        if self.strict_mode and self.timer_active:
            return
        if not self.timer_active:
            return
        dlg = Adw.MessageDialog(
            transient_for=self.win,
            heading="Stop Focus Session?",
            body="Your streak will go to zero if you stop now! Are you sure you want to exit focus?"
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("exit", "Exit Focus")
        dlg.set_response_appearance("exit", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.connect("response", self.on_stop_dialog_response)
        dlg.present()

    def on_stop_dialog_response(self, dialog, response):
        if response == "exit":
            self.timer_active = False
            self.is_break_phase = False
            self.mode_tag.set_label("DEEP FOCUS TIMER")
            self.toggle_hosts_block(False)
            self.audio.stop_audio()
            idx = getattr(self, "active_routine_idx", None)
            if idx is not None:
                r_path = os.path.join(BASE_DIR, "routines.json")
                if os.path.exists(r_path):
                    routines = json.load(open(r_path))
                    if 0 <= idx < len(routines):
                        routines[idx]["streak"] = 0
                        json.dump(routines, open(r_path, "w"), indent=2)
                self.active_routine_idx = None
                self.refresh_routines_label()
            today_key = datetime.now().strftime("%Y-%m-%d")
            if today_key in self.manager.data.get("daily", {}):
                self.manager.data["daily"][today_key]["focus_seconds"] = 0
            self.manager.save_all()
            self.refresh_report_ui()

    def on_strict_toggled(self, row, _):
        self.strict_mode = row.get_active()
        self.stop_btn.set_sensitive(not (self.strict_mode and self.timer_active))

    def on_music_changed(self, dropdown, _):
        choice = dropdown.get_selected()
        if choice == 0:
            self.audio.stop_audio()
        elif choice == 1:
            self.audio.play_audio("Built-in Brown Noise")
        elif choice == 2:
            Gtk.FileDialog().open(self.win, None, self.on_audio_file_selected)

    def on_audio_file_selected(self, dialog, result):
        try:
            f = dialog.open_finish(result)
            if f:
                self.audio.play_audio(f.get_path())
        except Exception:
            pass

    def on_choose_wallpaper(self, _):
        Gtk.FileDialog().open(self.win, None, self.on_wallpaper_selected)

    def on_wallpaper_selected(self, dialog, result):
        try:
            f = dialog.open_finish(result)
            if f:
                self.wallpaper_path = f.get_path()
                self.bg_picture.set_filename(self.wallpaper_path)
                self.apply_regain_theme(self.current_theme)
        except Exception:
            pass

    def on_clear_wallpaper(self, _):
        self.wallpaper_path = ""
        self.bg_picture.set_filename(None)
        self.apply_regain_theme(self.current_theme)

    def on_add_channel(self, _):
        name = self.channel_entry.get_text().strip()
        url = self.channel_url_entry.get_text().strip() if hasattr(self, "channel_url_entry") else ""
        if not name and url:
            name = url.rstrip("/").split("/")[-1].lstrip("@") or "Study Channel"
        if name:
            add_channel_to_whitelist(name)
            if url:
                if not url.startswith("http"):
                    url = "https://" + url
                wl_path = os.path.join(BASE_DIR, "study_whitelist.json")
                data = load_whitelist()
                links = data.get("channel_links", {})
                links[name.lower()] = url
                data["channel_links"] = links
                with open(wl_path, "w") as f:
                    json.dump(data, f, indent=2)
            self.channel_entry.set_text("")
            if hasattr(self, "channel_url_entry"):
                self.channel_url_entry.set_text("")
            self.refresh_channels_label()

    def on_remove_channel(self, name):
        wl_path = os.path.join(BASE_DIR, "study_whitelist.json")
        data = load_whitelist()
        chans = [ch for ch in data.get("allowed_yt_channels", []) if ch.lower() != name.lower()]
        links = data.get("channel_links", {})
        links.pop(name.lower(), None)
        data["allowed_yt_channels"] = chans
        data["channel_links"] = links
        with open(wl_path, "w") as f:
            json.dump(data, f, indent=2)
        self.refresh_channels_label()

    def on_open_study_channel(self, name, url):
        target = url or f"https://youtube.com{name.replace(' ', '+')}"
        self.study_mode = True
        add_channel_to_whitelist(name)
        if hasattr(self, "study_room"):
            self.study_room.load_study_url(target)
            self.stack.set_visible_child_name("room")

    def refresh_channels_label(self):
        data = load_whitelist()
        chans = data.get("allowed_yt_channels", [])
        links = data.get("channel_links", {})
        if hasattr(self, "channels_flow"):
            while child := self.channels_flow.get_first_child():
                self.channels_flow.remove(child)
            for ch in chans:
                url = links.get(ch.lower(), "")
                pill = Gtk.Box(spacing=4)
                pill.add_css_class("channel-chip")
                open_btn = Gtk.Button(label=f"▶ {ch}")
                open_btn.add_css_class("flat")
                open_btn.connect("clicked", lambda _, n=ch, u=url: self.on_open_study_channel(n, u))
                del_btn = Gtk.Button(label="×")
                del_btn.add_css_class("flat")
                del_btn.connect("clicked", lambda _, n=ch: self.on_remove_channel(n))
                pill.append(open_btn)
                pill.append(del_btn)
                self.channels_flow.append(pill)

    def on_add_blocked_site(self, _):
        s = self.site_entry.get_text().strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
        if s and s not in self.blocked_sites:
            self.blocked_sites.append(s)
            self.save_settings()
            self.site_entry.set_text("")
            self.refresh_sites_ui()

    def on_remove_blocked_site(self, site):
        self.blocked_sites = [x for x in self.blocked_sites if x != site]
        self.save_settings()
        self.refresh_sites_ui()

    def refresh_sites_ui(self):
        if not hasattr(self, "sites_flow"):
            return
        while child := self.sites_flow.get_first_child():
            self.sites_flow.remove(child)
        for s in self.blocked_sites:
            pill = Gtk.Box(spacing=4)
            pill.add_css_class("channel-chip")
            lbl = Gtk.Label(label=f"🚫 {s}")
            del_btn = Gtk.Button(label="×")
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _, site=s: self.on_remove_blocked_site(site))
            pill.append(lbl)
            pill.append(del_btn)
            self.sites_flow.append(pill)

    def on_save_routine(self, _):
        name = self.routine_name.get_text().strip() or "Study Session"
        s_raw = self.start_time_entry.get_text().strip() or "08:00"
        e_raw = self.end_time_entry.get_text().strip() or "09:00"
        s_ap = "AM" if self.start_ampm.get_selected() == 0 else "PM"
        e_ap = "AM" if self.end_ampm.get_selected() == 0 else "PM"
        start_str = f"{s_raw} {s_ap}"
        end_str = f"{e_raw} {e_ap}"
        try:
            t1 = datetime.strptime(start_str, "%I:%M %p")
            t2 = datetime.strptime(end_str, "%I:%M %p")
            mins = int((t2 - t1).total_seconds() // 60)
            if mins <= 0:
                mins += 24 * 60
        except Exception:
            mins = 60

        r_path = os.path.join(BASE_DIR, "routines.json")
        routines = self.manager.load_routines()
        routines.append({
            "name": name,
            "start_time": start_str,
            "end_time": end_str,
            "time": datetime.strptime(start_str, "%I:%M %p").strftime("%H:%M") if ":" in s_raw else start_str,
            "duration": mins,
            "streak": 0,
            "strict": False,
            "study_mode": True
        })
        with open(r_path, "w") as f:
            json.dump(routines, f, indent=2)
        self.routine_name.set_text("")
        self.refresh_routines_label()

    def on_remove_routine(self, idx):
        routines = self.manager.load_routines()
        if 0 <= idx < len(routines):
            routines.pop(idx)
            r_path = os.path.join(BASE_DIR, "routines.json")
            with open(r_path, "w") as f:
                json.dump(routines, f, indent=2)
            self.refresh_routines_label()

    def refresh_routines_label(self):
        routines = self.manager.load_routines()
        if hasattr(self, "routines_box"):
            while child := self.routines_box.get_first_child():
                self.routines_box.remove(child)
            if not routines:
                empty = Gtk.Label(label="No timetable slots yet — add a From -> To schedule above.", xalign=0)
                empty.set_opacity(0.65)
                self.routines_box.append(empty)
            else:
                for idx, r in enumerate(routines):
                    row = Gtk.Box(spacing=12)
                    row.add_css_class("sub-pill")
                    st = r.get("start_time", r.get("time", ""))
                    et = r.get("end_time", "")
                    time_txt = f"⏰ {st}  →  {et}" if et else f"⏰ {st}"
                    streak_val = r.get("streak", 0)
                    t_lbl = Gtk.Label(label=time_txt, xalign=0)
                    n_lbl = Gtk.Label(label=f"📚 {r['name']} ({r['duration']}m)", xalign=0, hexpand=True)
                    s_lbl = Gtk.Label(label=f"🔥 {streak_val}d", xalign=1)
                    del_btn = Gtk.Button(label="×")
                    del_btn.add_css_class("flat")
                    del_btn.connect("clicked", lambda _, i=idx: self.on_remove_routine(i))
                    row.append(t_lbl)
                    row.append(n_lbl)
                    row.append(s_lbl)
                    row.append(del_btn)
                    self.routines_box.append(row)

    def refresh_report_ui(self):
        badge, totals, chart = self.manager.get_weekly_report()
        self.congrats_title.set_label(badge)
        self.totals_lbl.set_label(totals)
        if hasattr(self, "day_bars_box"):
            while child := self.day_bars_box.get_first_child():
                self.day_bars_box.remove(child)
            for line in chart.splitlines():
                if ":" in line:
                    day_part, val_part = line.split(":", 1)
                    mins = int("".join(filter(str.isdigit, val_part)) or 0)
                    r = Gtk.Box(spacing=12)
                    d_lbl = Gtk.Label(label=day_part.strip(), width_chars=14, xalign=0)
                    pbar = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
                    pbar.set_fraction(min(1.0, mins / 120.0))
                    m_lbl = Gtk.Label(label=f"{mins}m", width_chars=5, xalign=1)
                    r.append(d_lbl)
                    r.append(pbar)
                    r.append(m_lbl)
                    self.day_bars_box.append(r)

        if hasattr(self, "subject_bars_box"):
            while child := self.subject_bars_box.get_first_child():
                self.subject_bars_box.remove(child)
            if not self.subject_minutes:
                empty = Gtk.Label(label="Select a subject on the Home timer and complete a session to see per-subject stats.", xalign=0)
                empty.set_opacity(0.65)
                self.subject_bars_box.append(empty)
            else:
                max_m = max(1, max(self.subject_minutes.values()))
                for subj, mins in sorted(self.subject_minutes.items(), key=lambda x: x[1], reverse=True):
                    r = Gtk.Box(spacing=12)
                    s_lbl = Gtk.Label(label=subj, width_chars=14, xalign=0)
                    pbar = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
                    pbar.set_fraction(min(1.0, mins / max_m))
                    m_lbl = Gtk.Label(label=f"{mins}m", width_chars=5, xalign=1)
                    r.append(s_lbl)
                    r.append(pbar)
                    r.append(m_lbl)
                    self.subject_bars_box.append(r)

    def show_congrats_popup(self):
        total_hrs = self.manager.data.get("total_focus_seconds", 0) / 3600.0
        dlg = Adw.MessageDialog(
            transient_for=self.win,
            heading="Congratulations! Focus Session Complete!",
            body=f"You've now completed {total_hrs:.2f} total hours of focused study ({self.current_subject})."
        )
        dlg.add_response("ok", "Awesome!")
        dlg.present()

    def on_routine_triggered(self, routine):
        def start():
            self.active_routine_idx = routine.get("index", None)
            self.current_subject = routine.get("name", self.current_subject)
            self.set_duration_minutes(routine.get("duration", 60))
            self.strict_mode = False
            self.study_mode = True
            self.on_start_clicked(None)
            self.stack.set_visible_child_name("home")
            self.win.present()
        GLib.idle_add(start)

    def close_zen_fullscreen(self):
        self.set_hardware_input_lock(False)
        if self.zen_win is not None:
            try:
                self.zen_win.destroy()
            except Exception:
                pass
            self.zen_win = None

    def on_toggle_zen_noise(self, btn):
        if getattr(self, "zen_noise_playing", False):
            self.audio.stop_audio()
            self.zen_noise_playing = False
            btn.remove_css_class("sound-playing")
            btn.set_label("🎧 Sound")
        else:
            self.audio.play_audio("Built-in Brown Noise")
            self.zen_noise_playing = True
            btn.add_css_class("sound-playing")
            btn.set_label("🔊 Sound")

    def open_zen_fullscreen(self, warning_text=None):
        self.close_zen_fullscreen()
        zen = Gtk.Window(application=self)
        zen.fullscreen()
        zen.set_decorated(False)
        self.zen_win = zen

        overlay = Gtk.Overlay()
        if self.wallpaper_path and os.path.exists(self.wallpaper_path):
            pic = Gtk.Picture.new_for_filename(self.wallpaper_path)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            overlay.set_child(pic)
            scrim = Gtk.Box()
            scrim.add_css_class("zen-scrim")
            overlay.add_overlay(scrim)
        else:
            scrim = Gtk.Box()
            scrim.add_css_class("aurora-scrim")
            overlay.set_child(scrim)

        center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True, vexpand=True)
        title_lbl = Gtk.Label(label=warning_text or f"ALPHA ZEN MODE — {self.current_subject.upper()}")
        title_lbl.add_css_class("title-1")
        self.zen_clock = Gtk.Label(label=self.timer_label.get_label())
        self.zen_clock.add_css_class("zen-digits")
        zen_quote = Gtk.Label(label=random.choice(STUDY_QUOTES), wrap=True, justify=Gtk.Justification.CENTER)
        zen_quote.set_opacity(0.82)
        center_box.append(title_lbl)
        center_box.append(self.zen_clock)
        center_box.append(zen_quote)

        if self.strict_mode and self.timer_active and not warning_text:
            lock_note = Gtk.Label(label="Strict Mode Active: Keyboard and mouse locked until timer finishes")
            lock_note.add_css_class("sub-pill")
            center_box.append(lock_note)
            self.set_hardware_input_lock(True)
        elif not warning_text:
            zen_btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            noise_btn = Gtk.Button(label="🎧 Sound")
            noise_btn.connect("clicked", self.on_toggle_zen_noise)
            exit_btn = Gtk.Button(label="Exit Zen Screen")
            exit_btn.add_css_class("regain-cta")
            exit_btn.connect("clicked", lambda _: self.close_zen_fullscreen())
            zen_btns.append(noise_btn)
            zen_btns.append(exit_btn)
            center_box.append(zen_btns)

        overlay.add_overlay(center_box)
        zen.set_child(overlay)
        zen.present()

        if warning_text:
            GLib.timeout_add_seconds(15, lambda: self.close_zen_fullscreen() or False)

    def on_doomscroll_detected(self):
        GLib.idle_add(lambda: self.open_zen_fullscreen("DOOMSCROLLING DETECTED — 15s COOLDOWN"))

    def toggle_hosts_block(self, enable):
        marker = "# ALPHA_FOCUS_BLOCK"
        if enable:
            entries = "\\n".join([f"127.0.0.1 {s} www.{s} {marker}" for s in self.blocked_sites])
            cmd = f'pkexec bash -c "grep -q \'{marker}\' /etc/hosts || printf \'\\n{entries}\\n\' >> /etc/hosts"'
            subprocess.Popen(cmd, shell=True)
        else:
            cmd = f"pkexec sed -i '/{marker}/d' /etc/hosts"
            subprocess.Popen(cmd, shell=True)

    def monitor_loop(self):
        with mss.MSS() as sct:
            mon = sct.monitors[-1]
            region = {
                "top": mon["top"] + (mon["height"] // 2) - 200,
                "left": mon["left"] + (mon["width"] // 2) - 150,
                "width": 300,
                "height": 400,
            }
            while self.running:
                title = get_active_window_title()
                if title:
                    app_name = title.split(" - ")[-1][:30]
                    is_shorts = "shorts" in title.lower()
                    self.manager.add_usage(app_name, 0.25, is_shorts=is_shorts)
                if self.study_mode:
                    enforce_study_mode(title)
                if self.timer_active:
                    kill_blacklisted_apps(self.blocked_apps)
                if self.vision_guard_enabled:
                    self.vision.process_frame(sct, region, title)
                time.sleep(0.25)

    def get_study_streak(self):
        hist_path = os.path.join(BASE_DIR, "focus_history.json")
        if not os.path.exists(hist_path):
            return 1 if self.manager._today_bucket().get("focus_seconds", 0) > 0 else 0
        try:
            with open(hist_path, "r") as f:
                hist = json.load(f)
            streak = 0
            day = datetime.now().date()
            while True:
                key = day.strftime("%Y-%m-%d")
                secs = hist.get(key, {}).get("focus_seconds", 0) if isinstance(hist.get(key), dict) else 0
                if key == datetime.now().strftime("%Y-%m-%d"):
                    secs = max(secs, self.manager._today_bucket().get("focus_seconds", 0))
                if secs > 0:
                    streak += 1
                    day -= timedelta(days=1)
                elif key == datetime.now().strftime("%Y-%m-%d"):
                    day -= timedelta(days=1)
                else:
                    break
            return streak
        except Exception:
            return 0

    def tick_timer(self):
        if self.timer_active and self.timer_seconds > 0:
            self.timer_seconds -= 1
            if not self.is_break_phase:
                self.manager.add_focus_second()
            txt = self.format_hms(self.timer_seconds)
            self.timer_label.set_label(txt)
            if hasattr(self, "zen_clock") and self.zen_clock.get_root():
                self.zen_clock.set_label(txt)
        elif self.timer_active and self.timer_seconds == 0:
            if not self.is_break_phase:
                self.subject_minutes[self.current_subject] = self.subject_minutes.get(self.current_subject, 0) + self.last_set_minutes
                self.save_settings()
                self.manager.save_all()
                self.refresh_report_ui()
                if self.pomodoro_auto:
                    self.is_break_phase = True
                    self.timer_seconds = 5 * 60
                    self.mode_tag.set_label("☕ 5-MIN POMODORO BREAK")
                    self.toggle_hosts_block(False)
                    subprocess.Popen(["notify-send", "Break Time!", "5-minute Pomodoro break started."])
                else:
                    self.timer_active = False
                    self.strict_mode = False
                    self.stop_btn.set_sensitive(True)
                    self.close_zen_fullscreen()
                    self.toggle_hosts_block(False)
                    self.audio.stop_audio()
                    self.show_congrats_popup()
            else:
                self.is_break_phase = False
                self.timer_seconds = self.last_set_minutes * 60
                self.mode_tag.set_label("DEEP FOCUS TIMER")
                self.toggle_hosts_block(True)
                subprocess.Popen(["notify-send", "Break Over!", "Back to deep focus!"])

        today_bucket = self.manager._today_bucket()
        if hasattr(self, "streak_pill"):
            self.streak_pill.set_label(f"🔥 {self.get_study_streak()}-Day Streak")
        self.focus_pill.set_label(f"Focus: {int(today_bucket['focus_seconds'] // 60)}m / 120m")
        self.shorts_pill.set_label(f"Shorts: {int(today_bucket['shorts_seconds'] // 60)}m")
        return self.running

    def on_window_close(self, _):
        if self.strict_mode and self.timer_active:
            return True
        self.running = False
        self.close_zen_fullscreen()
        self.toggle_hosts_block(False)
        self.audio.stop_audio()
        self.manager.save_all()
        return False

if __name__ == "__main__":
    app = AlphaApp()
    app.run(None)

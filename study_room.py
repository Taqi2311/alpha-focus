import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("WebKit", "6.0")
from gi.repository import Gtk, Adw, WebKit, GLib, Gdk
import json
import os
import threading
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOTES_FILE = os.path.join(BASE_DIR, "lecture_notes.json")
WEB_DATA_DIR = os.path.expanduser("~/.local/share/alpha-study-web")
os.makedirs(WEB_DATA_DIR, exist_ok=True)

YT_CLEAN_CSS = """
ytd-browse[page-subtype="home"],
ytd-rich-grid-renderer,
ytd-reel-shelf-renderer,
#shorts-container,
a[title="Shorts"],
ytd-guide-entry-renderer:has(a[title="Shorts"]),
ytd-mini-guide-entry-renderer[aria-label="Shorts"],
#secondary,
#related,
#comments,
ytd-merch-shelf-renderer {
    display: none !important;
}
"""

AI_PROVIDERS = [
    "🌐 Free Web AI (No Key)",
    "✨ Google Gemini API",
    "🤖 OpenAI GPT API",
    "⚡ Groq (Free Fast API)"
]

class StudyRoomView(Gtk.Box):
    def __init__(self, get_whitelist_fn, get_ai_cfg_fn, save_ai_cfg_fn):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
        self.get_whitelist_fn = get_whitelist_fn
        self.get_ai_cfg_fn = get_ai_cfg_fn
        self.save_ai_cfg_fn = save_ai_cfg_fn

        browser_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, vexpand=True)
        self.nav_bar = Gtk.Box(spacing=6)
        back_btn = Gtk.Button(label="◀")
        back_btn.connect("clicked", lambda _: self.webview.go_back())
        reload_btn = Gtk.Button(label="↻")
        reload_btn.connect("clicked", lambda _: self.webview.reload())
        login_btn = Gtk.Button(label="🔑 Sign In")
        login_btn.connect("clicked", lambda _: self.webview.load_uri("https://google.com"))

        self.url_bar = Gtk.Entry(placeholder_text="Paste YouTube lecture URL or channel link...")
        self.url_bar.set_hexpand(True)
        self.url_bar.connect("activate", lambda _: self.load_study_url(self.url_bar.get_text()))

        go_btn = Gtk.Button(label="Load")
        go_btn.add_css_class("regain-cta")
        go_btn.connect("clicked", lambda _: self.load_study_url(self.url_bar.get_text()))

        self.ai_toggle_btn = Gtk.Button(label="✨ AI Doubt & Notes")
        self.ai_toggle_btn.connect("clicked", self.toggle_ai_panel)

        self.nav_bar.append(back_btn)
        self.nav_bar.append(reload_btn)
        self.nav_bar.append(login_btn)
        self.nav_bar.append(self.url_bar)
        self.nav_bar.append(go_btn)
        self.nav_bar.append(self.ai_toggle_btn)
        browser_box.append(self.nav_bar)

        self.net_session = WebKit.NetworkSession.new(
            os.path.join(WEB_DATA_DIR, "data"),
            os.path.join(WEB_DATA_DIR, "cache")
        )
        cm = self.net_session.get_cookie_manager()
        cm.set_persistent_storage(
            os.path.join(WEB_DATA_DIR, "cookies.sqlite"),
            WebKit.CookiePersistentStorage.SQLITE
        )

        ucm = WebKit.UserContentManager()
        ucm.add_style_sheet(WebKit.UserStyleSheet(
            YT_CLEAN_CSS,
            WebKit.UserContentInjectedFrames.ALL_FRAMES,
            WebKit.UserStyleLevel.USER,
            None,
            None
        ))

        settings = WebKit.Settings()
        settings.set_enable_webgl(True)
        settings.set_enable_media_stream(True)
        settings.set_enable_fullscreen(True)
        settings.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.ALWAYS)

        self.webview = WebKit.WebView(
            network_session=self.net_session,
            user_content_manager=ucm,
            settings=settings
        )
        self.webview.set_hexpand(True)
        self.webview.set_vexpand(True)
        self.webview.connect("decide-policy", self.on_decide_policy)
        self.webview.connect("load-changed", self.on_load_changed)
        self.webview.connect("enter-fullscreen", self.on_enter_video_fs)
        self.webview.connect("leave-fullscreen", self.on_leave_video_fs)

        frame = Gtk.Frame()
        frame.set_child(self.webview)
        browser_box.append(frame)
        self.append(browser_box)

        self.side_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=330)
        self.side_panel.add_css_class("modern-card")

        ai_hdr = Gtk.Label(label="✨ AI Study Doubt & Notes", xalign=0)
        ai_hdr.add_css_class("title-3")
        self.side_panel.append(ai_hdr)

        cfg = self.get_ai_cfg_fn() or {}
        self.provider_drop = Gtk.DropDown.new_from_strings(AI_PROVIDERS)
        saved_prov = cfg.get("provider", AI_PROVIDERS[0])
        if saved_prov in AI_PROVIDERS:
            self.provider_drop.set_selected(AI_PROVIDERS.index(saved_prov))
        self.provider_drop.connect("notify::selected", self.on_provider_changed)
        self.side_panel.append(self.provider_drop)

        self.key_row = Gtk.Box(spacing=6)
        self.api_entry = Gtk.Entry(placeholder_text="Paste API Key for selected model...")
        self.api_entry.set_visibility(False)
        self.api_entry.set_hexpand(True)
        save_key_btn = Gtk.Button(label="Save")
        save_key_btn.connect("clicked", self.on_save_key)
        self.key_row.append(self.api_entry)
        self.key_row.append(save_key_btn)
        self.side_panel.append(self.key_row)

        doubt_box = Gtk.Box(spacing=6)
        self.doubt_entry = Gtk.Entry(placeholder_text="Ask a doubt about this lecture...")
        self.doubt_entry.set_hexpand(True)
        self.doubt_entry.connect("activate", lambda _: self.ask_ai_doubt())
        ask_btn = Gtk.Button(label="Ask AI")
        ask_btn.add_css_class("regain-cta")
        ask_btn.connect("clicked", lambda _: self.ask_ai_doubt())
        doubt_box.append(self.doubt_entry)
        doubt_box.append(ask_btn)
        self.side_panel.append(doubt_box)

        self.ai_stack = Gtk.Stack()
        self.ai_stack.set_vexpand(True)

        ans_scroll = Gtk.ScrolledWindow(min_content_height=160, vexpand=True)
        self.ai_answer_lbl = Gtk.Label(label="Ask any doubt above! Use '🌐 Free Web AI (No Key)' for free browser AI, or pick an API model.", wrap=True, xalign=0, yalign=0)
        self.ai_answer_lbl.set_selectable(True)
        ans_scroll.set_child(self.ai_answer_lbl)
        self.ai_stack.add_named(ans_scroll, "api_view")

        self.ai_webview = WebKit.WebView(network_session=self.net_session, settings=settings)
        self.ai_webview.set_vexpand(True)
        ai_web_frame = Gtk.Frame()
        ai_web_frame.set_child(self.ai_webview)
        self.ai_stack.add_named(ai_web_frame, "web_view")

        self.side_panel.append(self.ai_stack)

        notes_hdr = Gtk.Label(label="📝 Quick Lecture Notes", xalign=0)
        notes_hdr.add_css_class("heading")
        self.side_panel.append(notes_hdr)

        notes_scroll = Gtk.ScrolledWindow(min_content_height=110)
        self.notes_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD)
        self.load_notes()
        self.notes_view.get_buffer().connect("changed", lambda _: self.save_notes())
        notes_scroll.set_child(self.notes_view)
        self.side_panel.append(notes_scroll)

        self.append(self.side_panel)
        self.on_provider_changed(self.provider_drop, None)
        self.show_welcome_screen()

    def on_provider_changed(self, dropdown, _):
        prov = AI_PROVIDERS[dropdown.get_selected()]
        cfg = self.get_ai_cfg_fn() or {}
        keys = cfg.get("keys", {})
        if "Free Web AI" in prov:
            self.key_row.set_visible(False)
            self.ai_stack.set_visible_child_name("web_view")
            if not self.ai_webview.get_uri() or self.ai_webview.get_uri() == "about:blank":
                self.ai_webview.load_uri("https://google.com")
        else:
            self.key_row.set_visible(True)
            self.api_entry.set_text(keys.get(prov, ""))
            self.ai_stack.set_visible_child_name("api_view")
        cfg["provider"] = prov
        self.save_ai_cfg_fn(cfg)

    def on_save_key(self, _):
        prov = AI_PROVIDERS[self.provider_drop.get_selected()]
        cfg = self.get_ai_cfg_fn() or {}
        keys = cfg.get("keys", {})
        keys[prov] = self.api_entry.get_text().strip()
        cfg["keys"] = keys
        cfg["provider"] = prov
        self.save_ai_cfg_fn(cfg)
        self.ai_answer_lbl.set_label(f"✅ Saved API key for {prov}!")

    def show_welcome_screen(self):
        html = """
        <html><body style="background:#0b1320;color:#e2e8f0;font-family:sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;height:90vh;text-align:center;">
        <h2 style="color:#6ee7b7;margin-bottom:8px;">Alpha Distraction-Free Study Room</h2>
        <p style="max-width:440px;opacity:0.85;">Click <b>🔑 Sign In</b> above to stay logged into your Google/YouTube account, or click any saved channel in <b>Study Mode</b>.<br><br>Shorts, Homepage Feeds, and Comments are automatically removed.</p>
        </body></html>
        """
        self.webview.load_html(html, "about:blank")

    def on_enter_video_fs(self, webview):
        win = self.get_root()
        if win:
            win.fullscreen()
            app = win.get_application()
            if app and hasattr(app, "toolbar_view"):
                app.toolbar_view.set_reveal_top_bars(False)
        self.set_margin_top(0)
        self.set_margin_bottom(0)
        self.set_margin_start(0)
        self.set_margin_end(0)
        self.nav_bar.set_visible(False)
        self.side_panel.set_visible(False)
        return False

    def on_leave_video_fs(self, webview):
        win = self.get_root()
        if win:
            win.unfullscreen()
            app = win.get_application()
            if app and hasattr(app, "toolbar_view"):
                app.toolbar_view.set_reveal_top_bars(True)
        self.set_margin_top(10)
        self.set_margin_bottom(10)
        self.set_margin_start(12)
        self.set_margin_end(12)
        self.nav_bar.set_visible(True)
        return False

    def toggle_ai_panel(self, _):
        self.side_panel.set_visible(not self.side_panel.get_visible())

    def load_study_url(self, url):
        u = url.strip()
        if not u:
            return
        if not u.startswith("http"):
            u = "https://" + u
        if "/shorts/" in u.lower():
            self.ai_answer_lbl.set_label("🚫 YouTube Shorts are blocked in Study Room.")
            return
        self.url_bar.set_text(u)
        self.webview.load_uri(u)

    def on_decide_policy(self, webview, decision, decision_type):
        if decision_type == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri().lower()
            if "/shorts/" in uri or uri.rstrip("/") in ("https://youtube.com", "https://youtube.com", "https://youtube.com"):
                decision.ignore()
                return True
        return False

    def on_load_changed(self, webview, load_event):
        uri = webview.get_uri()
        if uri and uri != "about:blank":
            self.url_bar.set_text(uri)

    def load_notes(self):
        if os.path.exists(NOTES_FILE):
            try:
                self.notes_view.get_buffer().set_text(open(NOTES_FILE).read())
            except Exception:
                pass

    def save_notes(self):
        buf = self.notes_view.get_buffer()
        txt = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        try:
            open(NOTES_FILE, "w").write(txt)
        except Exception:
            pass

    def ask_ai_doubt(self):
        q = self.doubt_entry.get_text().strip()
        if not q:
            return
        prov = AI_PROVIDERS[self.provider_drop.get_selected()]
        title = self.webview.get_title() or "Current Study Lecture"
        full_prompt = f"I am studying '{title}'. Please explain this doubt clearly in simple language:\n{q}"
        self.doubt_entry.set_text("")

        if "Free Web AI" in prov:
            clipboard = Gdk.Display.get_default().get_clipboard()
            clipboard.set(full_prompt)
            self.ai_stack.set_visible_child_name("web_view")
            if "https://google.com" not in (self.ai_webview.get_uri() or ""):
                self.ai_webview.load_uri("https://google.com")
            return

        api_key = self.api_entry.get_text().strip()
        if not api_key:
            self.ai_answer_lbl.set_label(f"💡 Paste an API key for {prov} above, or switch to '🌐 Free Web AI (No Key)'!")
            return

        self.ai_answer_lbl.set_label("⏳ Thinking...")

        def call_api():
            try:
                if "Gemini" in prov:
                    url = f"https://googleapis.com{api_key}"
                    payload = json.dumps({"contents": [{"parts": [{"text": full_prompt}]}]}).encode("utf-8")
                    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                        ans = res["candidates"][0]["content"]["parts"][0]["text"]
                elif "OpenAI" in prov:
                    url = "https://openai.com"
                    payload = json.dumps({"model": "gpt-4o-mini", "messages": [{"role": "user", "content": full_prompt}]}).encode("utf-8")
                    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                        ans = res["choices"][0]["message"]["content"]
                else:
                    url = "https://groq.com"
                    payload = json.dumps({"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": full_prompt}]}).encode("utf-8")
                    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                        ans = res["choices"][0]["message"]["content"]

                GLib.idle_add(self.ai_answer_lbl.set_label, ans)
            except Exception as e:
                GLib.idle_add(self.ai_answer_lbl.set_label, f"⚠️ API Error: {e}")

        threading.Thread(target=call_api, daemon=True).start()

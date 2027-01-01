"""The settings window. Runs with the system's Python, which has GTK; tray.py opens it.

Every change is saved at once in prefs.json, and Mumbles picks it up by itself.
"""
import glob
import json
import math
import os
import sys
import threading
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mumbles import actor, prefs as P, usage  # noqa: E402
from mumbles.config import Config  # noqa: E402
from mumbles.control import ask  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SOCKETS = os.path.join(GLib.get_user_runtime_dir(), "ninelives-kitty-*")
LANGUAGES = (("auto", "Automatic"), ("en", "English"), ("es", "Spanish"), ("fr", "French"),
             ("de", "German"), ("it", "Italian"), ("pt", "Portuguese"), ("nl", "Dutch"), ("pl", "Polish"),
             ("cs", "Czech"), ("sv", "Swedish"), ("da", "Danish"), ("no", "Norwegian"), ("fi", "Finnish"),
             ("ro", "Romanian"), ("hu", "Hungarian"), ("tr", "Turkish"), ("id", "Indonesian"))  # plain letters only
COLOURS = tuple((name, "Automatic" if name == "ninelives" else name.capitalize()) for name in P.CHOICES["colours"])
STYLE = """
.dim-label, row .subtitle, preferencesgroup .description { opacity: 0.78; }
"""
LIGHT = "@define-color accent_bg_color #5b3fd6; @define-color accent_color #4a2fd0;"  # the icon's purple
DARK = "@define-color accent_bg_color #6a50e0; @define-color accent_color #b9abff;"
HEADLINES = {
    "ready": ("Hold the mic key and talk", "Mumbles is ready"),
    "listening": ("Listening", "Let go of the key when you are done"),
    "working": ("Working on it", "Your words are on their way"),
    "unplugged": ("Plug in the Vibe Key", "Mumbles can't find it"),
    None: ("Mumbles isn't running", "Open it from the app menu"),
}
METERS = (("bars", "Bars"), ("wave", "Wave"), ("hearts", "Hearts"), ("stars", "Stars"))
OUTFITS = (("scarf", "Red scarf"), ("bear-scarf", "Bear hood and scarf"), ("bear-bow", "Bear hood with a bow"),
           ("bear-hat", "Bear sun hat"),
           ("bear-black", "Black bear, green bow"), ("bear-black-red", "Black bear, red bow"),
           ("halloween", "Halloween costume"), ("leather-jacket", "Leather Jacket Midlife Crisis"))
SIDES = (("left", "Bottom left"), ("right", "Bottom right"))


class Byte(Gtk.DrawingArea):
    """Byte at the top of the window: looks at the pointer, and reacts to clicks and changes."""
    def __init__(self, prefs):
        super().__init__(accessible_role=Gtk.AccessibleRole.IMG, content_width=190, content_height=158, halign=Gtk.Align.CENTER)
        self.prefs, self.clicks, self.last = prefs, 0, 0
        self.began = None  # when it began what it does now
        self.actor = actor.Byte(95)
        self.actor.wears = self.actor.wants = prefs["outfit"]
        self.actor.up.goal = self.actor.up.value = 1.0
        self.art = {}
        self.set_draw_func(self.draw)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Byte, the Mumbles mascot"])
        click = Gtk.GestureClick()
        click.connect("pressed", self.poked)
        self.add_controller(click)
        self.add_tick_callback(self.tick)

    def poked(self, *_):
        self.clicks += 1
        self.do(("tada", "poke", "wave")[self.clicks % 3])

    def do(self, act):
        self.actor.do(act)
        self.began = None
        self.queue_draw()

    def watch(self, x):
        """Looks to the side the pointer is on. x is counted from Byte's middle."""
        self.actor.look = 0 if abs(x) < 60 or not self.moves() else (1 if x > 0 else -1)

    def tick(self, _widget, clock):
        now, moves = clock.get_frame_time() / 1e6, self.moves()
        self.began = self.began or now
        if self.actor.does != "stand" and now - self.began > 2.4:
            self.do("stand")  # also when it keeps still: it would wave for ever
        if self.actor.does == "stand" and self.actor.t > 9:
            self.actor.t = 5.0  # it stays awake here
        # Only breathing: 20 pictures a second are plenty. Hidden windows don't tick at all.
        if self.last and now - self.last < (0.05 if self.actor.quiet and self.actor.t > 1 else 0):
            return True
        self.actor.wants = self.prefs["outfit"]
        if moves:
            self.actor.move(min(0.1, now - self.last) if self.last else 0.016)
            self.queue_draw()
        self.last = now
        return True

    def moves(self):
        return self.prefs["animations"] and Gtk.Settings.get_default().props.gtk_enable_animations

    def picture(self, outfit, name):
        if (outfit, name) not in self.art:
            self.art[outfit, name] = cairo.ImageSurface.create_from_png(str(P.drawings(outfit) / f"{name}.png"))
        return self.art[outfit, name]

    def draw(self, _area, cr, width, height):
        byte, floor = self.actor, height - 10
        if not self.moves():
            byte.still()
        air = 1 - min(0.6, byte.lift / 40)
        cr.save()
        cr.translate(width / 2, floor)
        cr.scale(34 * air, 4 * air)
        cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgba(0, 0, 0, 0.16 * air)
        cr.fill()
        across, up = byte.shape
        cr.translate(width / 2, floor - byte.height * 1.1)
        cr.rotate(byte.lean.value)
        cr.scale(across * 0.55, up * 0.55)
        cr.set_source_surface(self.picture(byte.wears, byte.drawing), -150, -270)
        cr.paint()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Mumbles", default_width=520, default_height=760)
        self.prefs = P.Prefs()
        if not self.prefs.path.exists():
            try:
                self.prefs["byte"] = self.prefs["byte"]  # saves the file, so this opens by itself only once
            except OSError:
                pass  # each change says so when it can't be saved
        self.styles = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.styles,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        manager = Adw.StyleManager.get_default()
        manager.connect("notify::dark", self.wear)
        self.wear(manager)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        self.toasts = Adw.ToastOverlay()
        view.set_content(self.toasts)
        self.set_content(view)
        page = Adw.PreferencesPage()
        self.toasts.set_child(page)

        top = Adw.PreferencesGroup()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.byte = Byte(self.prefs)
        pointer = Gtk.EventControllerMotion()
        pointer.connect("motion", lambda _, x, y: self.byte.watch(x - self.get_width() / 2))
        pointer.connect("leave", lambda *_: self.byte.watch(0))
        self.add_controller(pointer)
        self.hello = Gtk.Label(css_classes=["title-2"], wrap=True, justify=Gtk.Justification.CENTER)
        self.state = Gtk.Label(css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER)
        for part in (self.byte, self.hello, self.state):
            box.append(part)
        self.asking = None
        if self.prefs["usage"] is None:
            self.asking = Gtk.Revealer(child=self.question(), reveal_child=True)
            self.asking.connect("notify::child-revealed", lambda *_: self.asking.set_visible(False))
            box.append(self.asking)
        top.add(box)
        page.add(top)

        talking = Adw.PreferencesGroup(title="Talking")
        page.add(talking)
        self.language = self.choice("language", "Language you speak", LANGUAGES, "Picking one is about twice as fast")
        talking.add(self.language)
        ninelives = bool(glob.glob(SOCKETS))  # those choices mean nothing without it
        if ninelives:
            talking.add(self.switch("right_tab", "Go back to NineLives",
                                    "If you began there, your words go there, even if you switch windows"))
        talking.add(self.switch("battery", "Low battery warning", "Byte tells you when the Vibe Key needs charging"))
        talking.add(self.switch("lights_text", "Light up after I talk", "The Vibe Key glows while ✓, ✗ and the knob work on your words"))
        login = Adw.SwitchRow(title="Start when I log in", active=P.at_login())
        login.connect("notify::active", self.login_changed)
        talking.add(login)

        self.badge = look = Adw.PreferencesGroup(title="Badge", description=" ")
        page.add(look)
        look.add(self.choice("colours", "Colours", COLOURS, "Automatic matches NineLives when it is open" if ninelives else "", act="poke", show=True))
        look.add(self.choice("meter", "Sound meter", METERS, act="poke", show=True))
        look.add(self.choice("side", "Place", SIDES, act="poke", show=True))

        fun = Adw.PreferencesGroup(title="Byte")
        page.add(fun)
        fun.add(self.switch("byte", "Stand on the badge", act="wave", show=True))
        self.outfit = self.choice("outfit", "Outfit", OUTFITS, act="wave", show=True)
        fun.add(self.outfit)
        fun.add(self.switch("animations", "Move around", "Off keeps Byte and the badge still", act="poke", show=True))
        fun.add(self.switch("sounds", "Sounds", "Soft notes when it listens, types or takes back"))
        fun.add(self.switch("celebrate", "Celebrate", "A little party after 10, 25, 50, 100 phrases", act="tada"))
        self.bedtime = self.switch("bedtime", "Bedtime", "Byte gets drowsy after 11 in the evening", act="sleepy")
        fun.add(self.bedtime)
        self.only_with_byte()

        agents = Adw.PreferencesGroup(title="AI agents", description="Your answer goes to the agent that asked, which may "
                                      "send it on to its AI service.")
        page.add(agents)
        agents.add(self.switch("questions", "Let AI agents ask me", "A question shows on the badge. Hold the mic key to "
                               "answer", act="wave"))
        self.lights = self.switch("lights", "Light up the Vibe Key", "While a question waits, if the key is awake")
        self.lights.set_sensitive(self.prefs["questions"])  # there is nothing to light up for without questions
        agents.add(self.lights)

        private = Adw.PreferencesGroup(title="Privacy", description="Your voice and words stay on this computer, unless "
                                       "you set up a speech server or answer an AI agent.")
        page.add(private)
        self.counts = self.switch("usage", "Anonymous counts", "Kept on this computer for now. Nothing is sent.")
        private.add(self.counts)
        self.shown = Adw.ExpanderRow(title="See exactly what is counted")
        self.report = Gtk.Label(xalign=0, selectable=True, wrap=True, css_classes=["monospace"], margin_top=12,
                                margin_bottom=12, margin_start=12, margin_end=12)
        self.shown.add_row(self.report)
        self.shown.connect("notify::expanded", lambda *_: self.refresh_report())
        private.add(self.shown)

        thanks = Adw.PreferencesGroup()
        page.add(thanks)
        row = Adw.ActionRow(title="Mumbles is free", subtitle="If it helps you, you can help it back")
        heart = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text="Opens GitHub Sponsors in your browser",
                           child=Adw.ButtonContent(icon_name="emote-love-symbolic", label="Sponsor"),
                           css_classes=["suggested-action"])
        heart.connect("clicked", self.sponsor)
        row.add_suffix(heart)
        thanks.add(row)

        self.refresh_report()
        self.refresh_state()
        GLib.timeout_add_seconds(2, self.refresh_state)
        self.byte.do("wave")

    def wear(self, manager, *_):
        self.styles.load_from_string(STYLE + (DARK if manager.get_dark() else LIGHT))

    def only_with_byte(self):
        """These change nothing on the badge while Byte isn't there."""
        for row in (self.outfit, self.bedtime):
            row.set_sensitive(self.prefs["byte"])

    def question(self):
        group = Adw.PreferencesGroup(margin_top=18, title="May Mumbles count how it's used?",
                                     description="Only numbers, like how many phrases you spoke this month. Never your "
                                     "words, voice or window names. They stay on this computer for now. You can change "
                                     "this any time under Privacy.")
        buttons = Gtk.Box(spacing=12, homogeneous=True)
        for label, answer in (("No thanks", False), ("Yes, count", True)):
            button = Gtk.Button(label=label, css_classes=["pill"])
            button.connect("clicked", lambda _, a=answer: self.answered(a))
            buttons.append(button)
        group.add(buttons)
        return group

    def answered(self, answer):
        self.changed("usage", answer, "tada" if answer else "wave", False)
        self.counts.set_active(bool(self.prefs["usage"]))

    def switch(self, name, title, subtitle="", act=None, show=False):
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=bool(self.prefs[name]))
        row.connect("notify::active", lambda r, _: self.changed(name, r.get_active(), act, show) or
                    r.set_active(bool(self.prefs[name])))  # shows what is saved, also if saving failed
        return row

    @staticmethod
    def names(row, wide, tick=False):
        """Shows the names of a choice in full, in its open list with a tick at the picked one."""
        def setup(_, item):
            box = Gtk.Box(spacing=6)
            box.append(Gtk.Label(xalign=0 if tick else 1, ellipsize=Pango.EllipsizeMode.END, max_width_chars=wide))
            if tick:
                box.append(Gtk.Image(icon_name="object-select-symbolic", accessible_role=Gtk.AccessibleRole.PRESENTATION))
            item.set_child(box)

        def bind(_, item):
            box, words = item.get_child(), item.get_item()
            box.get_first_child().set_label(words.get_string())
            box.get_first_child().set_width_chars(min(12, len(words.get_string())))  # rather wrap what stands beside it
            if tick:
                def mark(*_):
                    box.get_last_child().set_opacity(row.get_selected_item() == words)
                mark()
                item.watch = row.connect("notify::selected-item", mark)

        def unbind(_, item):
            if tick:
                row.disconnect(item.watch)
        factory = Gtk.SignalListItemFactory()
        for signal, do in (("setup", setup), ("bind", bind), ("unbind", unbind)):
            factory.connect(signal, do)
        return factory

    def choice(self, name, title, options, subtitle="", act=None, show=False):
        if name == "language":
            now = self.prefs[name] or Config.load().whisper_language  # config.toml, when nothing was picked here
            if now and now not in dict(options):
                options = (*options, (now, f"Other ({now})"))
        values = [value for value, _ in options]
        longest = max(len(words) for _, words in options)
        row = Adw.ComboRow(title=title, subtitle=subtitle, model=Gtk.StringList.new([words for _, words in options]))
        if longest > 20 or subtitle:  # GTK's own list cuts off longer names, and any beside a long line in large text
            row.set_factory(self.names(row, longest))
            row.set_list_factory(self.names(row, longest, tick=True))

        def saved():
            value = self.prefs[name]
            if name == "language" and not value:  # nothing picked here yet: config.toml decides
                value = Config.load().whisper_language
            return values.index(value) if value in values else 0
        row.set_selected(saved())
        row.connect("notify::selected", lambda r, _: self.changed(name, values[r.get_selected()], act, show) or
                    r.set_selected(saved()))
        return row

    def changed(self, name, value, act, show):
        if value == self.prefs[name]:
            return
        try:
            self.prefs[name] = value
        except OSError:
            self.toasts.add_toast(Adw.Toast(title="Couldn't save that. Is the disk full?"))
            return
        if name == "usage":
            if not value:
                usage.forget()
            self.refresh_report()
            if self.asking and self.asking.get_reveal_child():  # answered, here or under Privacy
                if self.asking.get_focus_child():
                    self.language.grab_focus()  # or the keyboard would have lost its place
                self.asking.set_transition_duration(300 if self.byte.moves() else 0)
                self.asking.set_reveal_child(False)
        if name == "byte":
            self.only_with_byte()
        if name == "questions":
            self.lights.set_sensitive(value)
        if name == "sounds" and value:
            threading.Thread(target=ask, args=("chime",), daemon=True).start()
        if act:
            self.byte.do(act)
        if show:
            threading.Thread(target=ask, args=("show",), daemon=True).start()

    def login_changed(self, row, _):
        try:
            P.set_at_login(row.get_active())
        except OSError:
            self.toasts.add_toast(Adw.Toast(title="Couldn't change that. Run install.sh again first."))
            if row.get_active() != P.at_login():
                row.set_active(P.at_login())

    def refresh_report(self):
        words = json.dumps(usage.report(), indent=2) if self.prefs["usage"] else "Nothing. Counting is off."
        if words != self.report.get_label():  # else a selection would be lost each time
            self.report.set_label(words)

    def refresh_state(self):
        def look():
            GLib.idle_add(say, ask("state"))

        def say(state):
            title, below = HEADLINES.get(state, HEADLINES[None])
            if title != self.hello.get_label() and hasattr(self.hello, "announce"):  # GTK 4.14; for screen readers
                self.hello.announce(f"{title}. {below}", Gtk.AccessibleAnnouncementPriority.MEDIUM)
            self.hello.set_label(title)
            self.state.set_label(below)
            self.badge.set_description("Each change shows on the real badge" if state
                                       else "Changes show the next time Mumbles runs")
            return False
        threading.Thread(target=look, daemon=True).start()
        if self.shown.get_expanded():
            self.refresh_report()
        return True

    def sponsor(self, *_):
        self.byte.do("tada")
        Gtk.UriLauncher.new(P.SPONSOR).launch(self, None, None)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="net.vyechi.Mumbles.Settings", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()


if __name__ == "__main__":
    App().run([])

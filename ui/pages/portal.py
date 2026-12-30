"""Time Portal: CHRONOS' signature observatory for the present moment."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..holo import HoloClock
from ..theme import display_font
from ..widgets import PageScroll, divider, eyebrow, label, page_header


class PortalPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=18)
        self.controller = controller
        self.theme = theme
        self._last_stat_second = -1
        self._greeting_hour = -1

        self.content.addWidget(page_header(
            "Time Portal",
            "A living window onto now. Your clock, your rhythm, your horizon.",
            "CHRONOS · Temporal Observatory",
        ))

        # ----------------------------------------------------------- hero portal
        hero = QFrame()
        hero.setProperty("role", "hero")
        hero.setMinimumHeight(438)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 12, 30, 18)
        hero_layout.setSpacing(20)

        self.holo = HoloClock(theme)
        self.holo.setMinimumWidth(450)
        self.holo.setMinimumHeight(400)
        self.holo.set_timezone_label("LOCAL")
        hero_layout.addWidget(self.holo, 11)

        info = QVBoxLayout()
        info.setContentsMargins(0, 24, 0, 10)
        info.setSpacing(10)
        info.addWidget(eyebrow("LIVE FROM YOUR TIME ZONE"))
        self.greeting = label("Good evening.", "h1")
        self.greeting.setFont(display_font(38, weight=QFont.Weight.Bold))
        info.addWidget(self.greeting)
        self.date_label = label("", "h2")
        self.date_label.setFont(display_font(23, weight=QFont.Weight.DemiBold))
        info.addWidget(self.date_label)
        self.zone_label = label("", "muted")
        info.addWidget(self.zone_label)
        info.addSpacing(4)
        info.addWidget(divider())

        insight_frame = QFrame()
        insight_frame.setProperty("role", "inset")
        insight_layout = QVBoxLayout(insight_frame)
        insight_layout.setContentsMargins(16, 13, 16, 13)
        insight_layout.setSpacing(6)
        insight_layout.addWidget(eyebrow("TODAY'S DISPATCH"))
        self.insight = label("", "body", wrap=True)
        insight_layout.addWidget(self.insight)
        info.addWidget(insight_frame)
        info.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.focus_button = QPushButton("Begin a focus period")
        self.focus_button.setProperty("role", "primary")
        self.focus_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.focus_button.setMinimumHeight(42)
        self.focus_button.clicked.connect(lambda: self.controller.set_page("focus"))
        self.capsule_button = QPushButton("Write to the future")
        self.capsule_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.capsule_button.setMinimumHeight(42)
        self.capsule_button.clicked.connect(lambda: self.controller.set_page("capsules"))
        actions.addWidget(self.focus_button)
        actions.addWidget(self.capsule_button)
        actions.addStretch(1)
        info.addLayout(actions)
        hero_layout.addLayout(info, 9)
        self.content.addWidget(hero)

        # ---------------------------------------------------------- quick stats
        stats_row = QHBoxLayout()
        stats_row.setSpacing(14)
        self.stat_values: dict[str, QLabel] = {}
        self.stat_details: dict[str, QLabel] = {}
        specs = (
            ("alarm", "NEXT ALARM", "Alarms", "alarms"),
            ("timers", "TIMERS", "Timers", "timers"),
            ("focus", "FOCUS TODAY", "Focus", "focus"),
            ("weather", "WEATHER CLOCK", "Weather", "weather"),
        )
        for key, heading, action_text, page_key in specs:
            frame, layout = self._stat_card(heading, action_text, page_key)
            value = label("—", "h2")
            value.setFont(display_font(25, weight=QFont.Weight.DemiBold))
            detail = label("", "muted", wrap=True)
            layout.addWidget(value)
            layout.addWidget(detail)
            layout.addStretch(1)
            self.stat_values[key] = value
            self.stat_details[key] = detail
            stats_row.addWidget(frame, 1)
        self.content.addLayout(stats_row)

        # ---------------------------------------------------------- observatory
        observatory = QHBoxLayout()
        observatory.setSpacing(14)
        self.shortcut_values: dict[str, QLabel] = {}
        self.shortcut_details: dict[str, QLabel] = {}
        for key, heading, action_text, page_key in (
            ("world", "WORLD OBSERVATORY", "Open World Clock", "world"),
            ("capsules", "TIME CAPSULES", "Open Time Capsule", "capsules"),
            ("studio", "CLOCK STUDIO", "Open Studio", "studio"),
        ):
            frame, layout = self._stat_card(heading, action_text, page_key, compact=True)
            value = label("—", "h3")
            detail = label("", "muted", wrap=True)
            layout.addWidget(value)
            layout.addWidget(detail)
            self.shortcut_values[key] = value
            self.shortcut_details[key] = detail
            observatory.addWidget(frame, 1)
        self.content.addLayout(observatory)
        self.content.addSpacing(4)
        self.on_show()

    def _stat_card(self, heading: str, action_text: str, page_key: str, *, compact: bool = False) -> tuple[QFrame, QVBoxLayout]:
        frame, layout = card_frame(margins=(18, 14, 18, 12) if compact else (20, 16, 20, 14), spacing=4)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(eyebrow(heading))
        top.addStretch(1)
        open_button = QPushButton(action_text + "  →")
        open_button.setProperty("role", "ghost")
        open_button.setProperty("density", "compact")
        open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        open_button.clicked.connect(lambda checked=False, k=page_key: self.controller.set_page(k))
        top.addWidget(open_button)
        layout.addLayout(top)
        return frame, layout

    # ------------------------------------------------------------------ refresh
    def on_show(self) -> None:
        self._last_stat_second = -1
        now = datetime.now().astimezone()
        self.holo.set_time(now)
        self.holo.set_timezone_label(now.tzname() or "Local")
        self._update_greeting(now)
        self._update_stats(now)

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        self.holo.set_time(now)
        if now.hour != self._greeting_hour:
            self._update_greeting(now)
        if now.second != self._last_stat_second:
            self._update_stats(now)

    def _update_greeting(self, now: datetime) -> None:
        self._greeting_hour = now.hour
        if now.hour < 5:
            greeting = "Deep night."
        elif now.hour < 12:
            greeting = "Good morning."
        elif now.hour < 18:
            greeting = "Good afternoon."
        else:
            greeting = "Good evening."
        self.greeting.setText(greeting)
        self.date_label.setText(now.strftime("%A, %d %B %Y"))
        offset = now.strftime("%z")
        offset_fmt = f"UTC{offset[:3]}:{offset[3:]}" if len(offset) == 5 else offset
        self.zone_label.setText(f"{now.tzname() or 'Local time'}  ·  {offset_fmt}  ·  Live portal")

    def _update_stats(self, now: datetime) -> None:
        self._last_stat_second = now.second
        c = self.controller
        alarms = c.alarms
        timers = c.timers
        focus = c.focus
        weather = c.weather
        capsules = c.capsules
        studio = c.studio
        tservice = c.time_service

        # Next alarm
        enabled = [a for a in alarms.alarms if a.enabled and a.next_fire is not None]
        if enabled:
            nxt = min(enabled, key=lambda a: a.next_fire)
            self.stat_values["alarm"].setText(f"{nxt.display_time()} {nxt.period()}")
            self.stat_details["alarm"].setText(f"{nxt.label} · {alarms.time_until_text(nxt, now)}")
        else:
            self.stat_values["alarm"].setText("No alarms")
            self.stat_details["alarm"].setText("A quiet morning. Schedule one when you're ready.")
        running = [t for t in timers.timers if t.state == "running"]
        if running:
            nearest = min(running, key=lambda t: t.remaining_ms)
            secs = nearest.remaining_ms // 1000
            h, rem = divmod(secs, 3600)
            m, s = divmod(rem, 60)
            clock = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
            self.stat_values["timers"].setText(f"{len(running)} running")
            self.stat_details["timers"].setText(f"Next: {nearest.name} in {clock}")
        else:
            self.stat_values["timers"].setText("All quiet")
            self.stat_details["timers"].setText(f"{len(timers.timers)} timers ready when you are.")
        today = focus.today_minutes()
        goal = int(focus.settings["daily_goal_minutes"])
        streak = focus.streak_days()
        self.stat_values["focus"].setText(f"{today} min")
        self.stat_details["focus"].setText(f"of a {goal}-minute goal · {streak}-day streak")
        w = weather.weather
        self.stat_values["weather"].setText(f"{w['temperature']:.0f}{weather.degree()}")
        self.stat_details["weather"].setText(f"{weather.condition_label} · {w['city']} · {w['source']}")

        # Shortcuts
        cities = c.world_city_ids()
        self.shortcut_values["world"].setText(f"{len(cities)} cities on watch")
        if cities:
            city = tservice.get_city(cities[0])
            if city is not None:
                local_dt = tservice.city_datetime(city, now)
                if local_dt is not None:
                    self.shortcut_details["world"].setText(f"{city.name}: {tservice.format_time(local_dt)} · {tservice.narrow_difference(local_dt, now)}")
                else:
                    self.shortcut_details["world"].setText(city.display_name)
            else:
                self.shortcut_details["world"].setText("Compare day, night and offsets.")
        counts = capsules.summary()
        ready = counts["ready"]
        self.shortcut_values["capsules"].setText(f"{counts['sealed']} sealed · {ready} ready")
        self.shortcut_details["capsules"].setText(f"{counts['opened']} opened. Letters that wait for the right moment.")
        st = studio.settings
        self.shortcut_values["studio"].setText(f"{st['face']} · {st['palette']}")
        self.shortcut_details["studio"].setText("Sculpt your own analog face, palette and glow.")

        if now.hour < 5:
            dispatch = "The world is hushed. Protect your rest, or set a gentle alarm for the first light."
        elif now.hour < 12:
            dispatch = "A clear horizon. Choose one intention before the day chooses for you."
        elif now.hour < 18:
            dispatch = "The day is at full brightness. One focused interval can still change its direction."
        else:
            dispatch = "The observatory lights are on. Let a calm focus period bring the day to a graceful close."
        if running:
            dispatch = f"Your {nearest.name} timer is counting down. Stay with it — the portal is keeping watch."
        elif ready:
            dispatch = f"{ready} time capsule{'s are' if ready != 1 else ' is'} ready to open. Someone in the past left you a letter."
        self.insight.setText(dispatch)


def card_frame(*, margins: tuple[int, int, int, int] = (20, 16, 20, 14), spacing: int = 4) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("role", "card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout

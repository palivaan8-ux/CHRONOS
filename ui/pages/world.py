"""Advanced World Clock: luminous daylight map, time lens and city cards."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from services import time_service as ts
from services.paths import MAPS_DIR
from ..theme import display_font
from ..widgets import IconButton, PageScroll, card, divider, eyebrow, label, page_header

DEFAULT_CITY_IDS = ("redmond", "new_york", "london", "tokyo")
MAX_CITIES = 12


@lru_cache(maxsize=1)
def _land_polygons() -> tuple:
    path = MAPS_DIR / "ne_110m_land.geojson"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return tuple()
    polygons: list = []
    for feature in data.get("features", []):
        geom = feature.get("geometry") or {}
        kind = geom.get("type")
        coords = geom.get("coordinates") or []
        if kind == "Polygon":
            polygons.append(coords)
        elif kind == "MultiPolygon":
            polygons.extend(coords)
    return tuple(polygons)


class WorldMap(QWidget):
    """Equirectangular daylight map, painted natively."""

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self._pins: list[tuple[float, float, str]] = []
        self._reference = datetime.now(timezone.utc)
        self.setMinimumHeight(250)
        self.setMaximumHeight(310)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("World map with daylight terminator and saved city pins")
        theme.changed.connect(self.update)

    def set_pins(self, pins: list[tuple[float, float, str]]) -> None:
        self._pins = pins
        self.update()

    def set_reference(self, utc: datetime) -> None:
        self._reference = utc.astimezone(timezone.utc)
        self.update()

    def _label_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def _label_rects(self, w: float, h: float) -> list[QRectF]:
        """Place every city label without overlaps, closest to its pin first.

        Neighbouring cities (London and Paris, for example) are only a few
        pixels apart on a world map. A fixed "above the pin" label collides
        there, so try nearby positions, reject collisions with labels and
        markers, and keep the least displaced readable option.
        """
        metrics = QFontMetrics(self._label_font())
        points = [((lon + 180.0) / 360.0 * w, (90.0 - lat) / 180.0 * h)
                  for lat, lon, _name in self._pins]
        placed: list[QRectF] = []
        label_h = 17.0
        for index, ((_lat, _lon, name), (x, y)) in enumerate(zip(self._pins, points)):
            label_w = float(metrics.horizontalAdvance(name) + 10)
            best: QRectF | None = None
            best_score = float("inf")
            # Rows further from the pin are a last resort, but let even a
            # dense twelve-city watchlist spread its labels cleanly.
            for row in range(5):
                for side, band_top in ((0, y - 9.0 - label_h), (1, y + 9.0)):
                    top = band_top + (row * (label_h + 4.0) * (-1 if side == 0 else 1))
                    for h_rank, anchor in enumerate(("center", "right", "left")):
                        if anchor == "center":
                            raw_left = x - label_w / 2.0
                        elif anchor == "right":
                            raw_left = x + 8.0
                        else:
                            raw_left = x - 8.0 - label_w
                        raw_top = top
                        left = max(6.0, min(raw_left, w - label_w - 6.0))
                        clamped_top = max(4.0, min(raw_top, h - label_h - 4.0))
                        rect = QRectF(left, clamped_top, label_w, label_h)
                        score = float(row * 30 + h_rank * 6 + side * 2)
                        score += (abs(left - raw_left) + abs(clamped_top - raw_top)) * 40.0
                        for other in placed:
                            overlap = rect.adjusted(-4.0, -3.0, 4.0, 3.0).intersected(other)
                            if not overlap.isEmpty():
                                score += 100000.0 + overlap.width() * overlap.height() * 100.0
                        for other_index, (px, py) in enumerate(points):
                            if rect.adjusted(-1.0, -1.0, 1.0, 1.0).contains(QPointF(px, py)):
                                score += 60000.0 if other_index != index else 200000.0
                        if score < best_score:
                            best_score = score
                            best = rect
            assert best is not None
            placed.append(best)
        return placed

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 20 or h < 20:
            return
        dark = self.theme.resolved == "dark"
        rect = QRectF(0, 0, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 16, 16)
        p.setClipPath(clip)

        ocean_top = QColor("#071226" if dark else "#D7EAFB")
        ocean_bottom = QColor("#0B1E3B" if dark else "#EAF4FD")
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, ocean_top)
        grad.setColorAt(1.0, ocean_bottom)
        p.fillRect(rect, grad)

        # Graticule
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(90, 160, 235, 24 if dark else 44), 1.0))
        for lon in range(-180, 181, 30):
            x = (lon + 180) / 360 * w
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        for lat in range(-60, 61, 30):
            y = (90 - lat) / 180 * h
            p.drawLine(QPointF(0, y), QPointF(w, y))

        land = QColor("#17375B" if dark else "#FFFFFF")
        edge = QColor("#4D84BD" if dark else "#7CA8D8")
        p.setPen(QPen(edge, 0.8))
        p.setBrush(land)
        for polygon in _land_polygons():
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.OddEvenFill)
            for ring in polygon:
                if not ring:
                    continue
                for i, coord in enumerate(ring):
                    try:
                        lon, lat = float(coord[0]), float(coord[1])
                    except (TypeError, ValueError, IndexError):
                        continue
                    x = (lon + 180.0) / 360.0 * w
                    y = (90.0 - lat) / 180.0 * h
                    if i == 0:
                        path.moveTo(x, y)
                    else:
                        path.lineTo(x, y)
                path.closeSubpath()
            p.drawPath(path)

        # Daylight ellipse approximation from solar declination and UTC hour.
        now = self._reference
        doy = now.timetuple().tm_yday
        utc_hours = now.hour + now.minute / 60.0 + now.second / 3600.0
        declination = -23.44 * math.cos(math.radians(360.0 * (doy + 10) / 365.0))
        subsolar_lon = -15.0 * (utc_hours - 12.0)
        sx = (subsolar_lon + 180.0) / 360.0 * w
        sy = (90.0 - declination) / 180.0 * h
        night = QColor("#020713" if dark else "#163259")
        night_alpha = 138 if dark else 64
        # fill the whole map with night, then carve out daylight with a clear gradient
        night_grad = QRadialGradient(QPointF(sx, sy), w * 0.78)
        for pos, a in ((0.0, 0.0), (0.30, 0.0), (0.44, 0.30), (0.60, 0.78), (0.72, 1.0), (1.0, 1.0)):
            col = QColor(night)
            col.setAlpha(int(night_alpha * a))
            night_grad.setColorAt(pos, col)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.fillRect(rect, night_grad)

        # soft terminator ring and sun glint
        for ring, a in ((1.0, 46), (0.994, 22)):
            p.setPen(QPen(QColor(255, 209, 102, a if dark else a + 30), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(sx, sy), w * 0.56 * ring, h * 0.72 * ring)
        sun = QRadialGradient(QPointF(sx, sy), 36)
        sun.setColorAt(0.0, QColor(255, 236, 173, 235))
        sun.setColorAt(0.22, QColor(255, 200, 94, 120))
        sun.setColorAt(1.0, QColor(255, 190, 80, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sun)
        p.drawEllipse(QPointF(sx, sy), 36, 36)

        # city pins
        accent = QColor(str(self.theme.tokens["accent"])) if dark else QColor("#0089D6")
        hot = QColor(str(self.theme.tokens["hot"]))
        label_font = self._label_font()
        label_rects = self._label_rects(w, h)
        pin_colors = [hot if index == 0 else accent for index in range(len(self._pins))]
        # Draw every leader first, underneath all markers and label pills, so
        # a displaced label never paints a line across a neighbour's caption.
        for index, (lat, lon, name) in enumerate(self._pins):
            x = (lon + 180.0) / 360.0 * w
            y = (90.0 - lat) / 180.0 * h
            label_rect = label_rects[index]
            near_x = min(max(x, label_rect.left()), label_rect.right())
            near_y = min(max(y, label_rect.top()), label_rect.bottom())
            if math.hypot(near_x - x, near_y - y) > 13.0:
                color = pin_colors[index]
                p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 130), 1.0))
                p.drawLine(QPointF(x, y), QPointF(near_x, near_y))
        for index, (lat, lon, name) in enumerate(self._pins):
            x = (lon + 180.0) / 360.0 * w
            y = (90.0 - lat) / 180.0 * h
            color = pin_colors[index]
            label_rect = label_rects[index]
            glow = QRadialGradient(QPointF(x, y), 18)
            glow.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), 120))
            glow.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(x, y), 18, 18)
            p.setBrush(color)
            p.drawEllipse(QPointF(x, y), 4.6, 4.6)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(x, y), 1.9, 1.9)
            p.setFont(label_font)
            p.setBrush(QColor(5, 12, 28, 185 if dark else 205))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(label_rect, 7, 7)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, name)


class _CityCard(QFrame):
    def __init__(self, theme, city: ts.City | None, *, on_remove=None, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.city = city
        self._on_remove = on_remove
        self.setProperty("role", "inset")
        self.setMinimumHeight(136)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 14, 14)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name_label = label("Local time" if city is None else city.name, "h3")
        top.addWidget(self.name_label, 1)
        if city is not None:
            self.remove_button = IconButton(theme, "close", f"Remove {city.name}", size=28, icon_size=13, color_key="muted", object_name=f"world_remove_{city.id}")
            self.remove_button.clicked.connect(self._remove)
            top.addWidget(self.remove_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        self.time_label = label("00:00", "h2")
        self.time_label.setFont(display_font(35, QFont.Weight.DemiBold, numeric=True))
        layout.addWidget(self.time_label)
        self.detail_label = label("", "muted", wrap=True)
        layout.addWidget(self.detail_label)
        self.meta_label = label("", "caption", wrap=True)
        layout.addWidget(self.meta_label)
        layout.addStretch(1)

    def _remove(self) -> None:
        if self._on_remove is not None and self.city is not None:
            self._on_remove(self.city.id)

    def refresh(self, reference_utc: datetime) -> None:
        local_dt = ts.local_datetime(reference_utc)
        if self.city is None:
            dt = local_dt
            self.time_label.setText(dt.strftime("%H:%M"))
            self.detail_label.setText(dt.strftime("%A, %d %B"))
            self.meta_label.setText("Your local time · UTC" + dt.strftime("%z")[:3] + ":" + dt.strftime("%z")[3:])
            return
        dt = ts.city_datetime(self.city, reference_utc) or local_dt
        self.time_label.setText(dt.strftime("%H:%M"))
        self.detail_label.setText(f"{dt.strftime('%A, %d %B')} · {ts.narrow_difference(dt, local_dt)}")
        day_badge = "Daylight" if ts.is_daytime(dt) else "Night"
        self.meta_label.setText(f"{day_badge} · {self.city.admin + ', ' if self.city.admin else ''}{self.city.country}")


class WorldPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self._lens_minutes = 0
        self._last_second = -1
        self._reference = datetime.now(timezone.utc)
        self._city_ids: list[str] = []
        self._cards: list[_CityCard] = []
        self._local_card: _CityCard | None = None
        self._load_ids()

        self.content.addWidget(page_header(
            "World Clock",
            "Observe daylight sweep across the planet and hold up to twelve cities in view.",
            "PLANETARY OBSERVATORY",
        ))

        # ------------------------------------------------------------ map card
        map_card, map_layout = card(margins=(18, 16, 18, 16), spacing=10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(eyebrow("TERMINATOR · LIVE DAYLIGHT"))
        top.addStretch(1)
        for color_hex, text in (("#FFD166", "Sunlit"), ("#4D84BD", "Twilight"), ("#0B1E3B", "Night")):
            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background-color: {color_hex}; border-radius: 4px;")
            top.addWidget(dot)
            top.addWidget(label(text, "caption"))
            top.addSpacing(4)
        self.lens_badge = label("LIVE", "pillAccent")
        top.addSpacing(6)
        top.addWidget(self.lens_badge)
        map_layout.addLayout(top)

        self.map = WorldMap(theme)
        map_layout.addWidget(self.map)

        lens_row = QHBoxLayout()
        lens_row.setSpacing(12)
        lens_row.addWidget(label("Time lens", "caption"))
        self.lens_slider = QSlider(Qt.Orientation.Horizontal)
        self.lens_slider.setRange(-12 * 60, 12 * 60)
        self.lens_slider.setSingleStep(15)
        self.lens_slider.setPageStep(60)
        self.lens_slider.setValue(0)
        self.lens_slider.setToolTip("Preview the planet up to 12 hours ahead or behind")
        self.lens_slider.setAccessibleName("World Clock time lens")
        self.lens_slider.valueChanged.connect(self._lens_changed)
        lens_row.addWidget(self.lens_slider, 1)
        self.lens_value = label("Now", "accent")
        self.lens_value.setMinimumWidth(84)
        self.lens_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lens_row.addWidget(self.lens_value)
        self.live_button = QPushButton("Return to now")
        self.live_button.setProperty("role", "ghost")
        self.live_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.live_button.setEnabled(False)  # already live at zero offset
        self.live_button.clicked.connect(lambda: self.lens_slider.setValue(0))
        lens_row.addWidget(self.live_button)
        map_layout.addLayout(lens_row)
        self.content.addWidget(map_card)

        # --------------------------------------------------------- main columns
        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        list_head = QHBoxLayout()
        list_head.addWidget(eyebrow("YOUR OBSERVATORY"))
        list_head.addStretch(1)
        self.count_label = label("", "pill")
        list_head.addWidget(self.count_label)
        left.addLayout(list_head)

        self._cards_wrap = QWidget()
        self._cards_wrap.setObjectName("Transparent")
        self._cards_layout = QVBoxLayout(self._cards_wrap)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(12)
        left.addWidget(self._cards_wrap)
        left.addStretch(1)
        columns.addLayout(left, 1)

        add_card, add_layout = card(margins=(20, 18, 20, 18), spacing=10)
        add_card.setFixedWidth(318)
        add_layout.addWidget(eyebrow("ADD A PLACE"))
        add_layout.addWidget(label("Extend the horizon", "h3"))
        add_layout.addWidget(label("Search the offline atlas of 177 cities by name, country or time zone.", "muted", wrap=True))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Try “Osaka”, “Kenya” or “IST”…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setAccessibleName("Search cities")
        self.search_input.textChanged.connect(self._search_changed)
        self.search_input.returnPressed.connect(self.add_selected)
        add_layout.addWidget(self.search_input)
        self.results = QListWidget()
        self.results.setFixedHeight(178)
        self.results.setAccessibleName("City search results")
        self.results.itemDoubleClicked.connect(lambda _item: self.add_selected())
        add_layout.addWidget(self.results)
        self.search_hint = label("Type to explore the atlas.", "caption", wrap=True)
        self.search_hint.setMinimumHeight(34)
        add_layout.addWidget(self.search_hint)
        self.add_button = QPushButton("Add to observatory")
        self.add_button.setProperty("role", "primary")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self.add_selected)
        add_layout.addWidget(self.add_button)
        add_layout.addWidget(divider())
        tip = label("Daylight is approximated from solar declination and UTC. Offsets update live, including daylight saving time.", "caption", wrap=True)
        add_layout.addWidget(tip)
        columns.addWidget(add_card, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addLayout(columns)
        self._rebuild_cards()
        self.refresh(datetime.now().astimezone())

    # --------------------------------------------------------------- persistence
    def _load_ids(self) -> None:
        raw = self.controller.storage.get("world_cities")
        loaded: list[str] = []
        if isinstance(raw, list):
            for cid in raw:
                if isinstance(cid, str) and cid not in loaded and ts.get_city(cid) is not None and len(loaded) < MAX_CITIES:
                    loaded.append(cid)
        else:
            loaded = [cid for cid in DEFAULT_CITY_IDS if ts.get_city(cid) is not None]
            self.controller.storage.set("world_cities", loaded)
        self._city_ids = loaded

    def _save_ids(self) -> None:
        self.controller.storage.set("world_cities", list(self._city_ids))

    def city_ids(self) -> list[str]:
        return list(self._city_ids)

    # -------------------------------------------------------------------- UI
    def _rebuild_cards(self) -> None:
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards = []
        self._local_card = _CityCard(self.theme, None)
        self._cards_layout.addWidget(self._local_card)
        grid_host = QWidget()
        grid_host.setObjectName("Transparent")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        if not self._city_ids:
            empty = QFrame()
            empty.setProperty("role", "inset")
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(20, 18, 20, 18)
            empty_layout.addWidget(label("Only local time is in view.", "h3"))
            empty_layout.addWidget(label("Add a city from the atlas to start comparing the planet.", "muted", wrap=True))
            grid.addWidget(empty, 0, 0, 1, 2)
        for index, cid in enumerate(self._city_ids):
            city = ts.get_city(cid)
            if city is None:
                continue
            card_widget = _CityCard(self.theme, city, on_remove=self.remove_city)
            self._cards.append(card_widget)
            grid.addWidget(card_widget, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._cards_layout.addWidget(grid_host)
        self.count_label.setText(f"{len(self._city_ids)} / {MAX_CITIES} cities · + local")

        # map pins ordered so the first city is highlighted (hot accent).
        pins = []
        for cid in self._city_ids:
            city = ts.get_city(cid)
            if city is not None:
                pins.append((city.lat, city.lon, city.name))
        self.map.set_pins(pins)
        self._refresh_cards()

    def _refresh_cards(self) -> None:
        if self._local_card is not None:
            self._local_card.refresh(self._reference)
        for card_widget in self._cards:
            card_widget.refresh(self._reference)
        self.map.set_reference(self._reference)

    def refresh(self, now: datetime | None = None) -> None:
        now = now or datetime.now().astimezone()
        self._reference = now.astimezone(timezone.utc) + timedelta(minutes=self._lens_minutes)
        self._refresh_cards()

    def on_show(self) -> None:
        self._last_second = -1
        self.refresh()

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        if now.second == self._last_second:
            return
        self._last_second = now.second
        self._reference = now.astimezone(timezone.utc) + timedelta(minutes=self._lens_minutes)
        self._refresh_cards()

    # ------------------------------------------------------------------ actions
    def _lens_changed(self, value: int) -> None:
        self._lens_minutes = int(value)
        if self._lens_minutes == 0:
            self.lens_value.setText("Now")
            self.lens_badge.setText("LIVE")
            self.live_button.setEnabled(False)
        else:
            sign = "+" if self._lens_minutes > 0 else "−"
            hours, minutes = divmod(abs(self._lens_minutes), 60)
            text = f"{sign}{hours}h" + (f" {minutes}m" if minutes else "")
            self.lens_value.setText(text)
            self.lens_badge.setText(f"PREVIEW {text.upper()}")
            self.live_button.setEnabled(True)
        self.refresh()

    def _search_changed(self, text: str) -> None:
        self.results.clear()
        query = text.strip()
        if not query:
            self.search_hint.setText("Type to explore the atlas.")
            return
        matches = ts.search_cities(query, limit=7)
        if not matches:
            self.search_hint.setText(f"No city matches “{query}”. Try a nearby major city.")
            return
        for city in matches:
            item = QListWidgetItem(f"{city.name} · {city.country}   ({city.tz.replace('_', ' ')})")
            item.setData(Qt.ItemDataRole.UserRole, city.id)
            self.results.addItem(item)
        self.results.setCurrentRow(0)
        self.search_hint.setText(f"{len(matches)} match{'es' if len(matches) != 1 else ''}. Double-click or press Add.")

    def add_selected(self) -> bool:
        item = self.results.currentItem()
        if item is None and self.results.count() > 0:
            item = self.results.item(0)
        if item is None:
            self.search_hint.setText("Choose a city from the results first.")
            return False
        city = ts.get_city(item.data(Qt.ItemDataRole.UserRole))
        if city is None:
            return False
        ok, message = self.add_city(city)
        self.search_hint.setText(message)
        return ok

    def add_city(self, city: ts.City) -> tuple[bool, str]:
        if city.id in self._city_ids:
            return False, f"{city.name} is already on your watchlist."
        if len(self._city_ids) >= MAX_CITIES:
            return False, f"World Clock holds up to {MAX_CITIES} cities. Remove one to make room."
        self._city_ids.append(city.id)
        self._save_ids()
        self._rebuild_cards()
        self.controller._invalidate_portal()
        self.controller.show_toast(f"{city.name} added to World Clock")
        return True, f"{city.name} added to your observatory."

    def remove_city(self, city_id: str) -> bool:
        if city_id not in self._city_ids:
            return False
        city = ts.get_city(city_id)
        self._city_ids.remove(city_id)
        self._save_ids()
        self._rebuild_cards()
        self.controller._invalidate_portal()
        self.controller.show_toast(f"{city.name if city else 'City'} removed from World Clock")
        return True

"""CHRONOS Intelligence: a transparent front end for the local intent engine."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from services.assistant_service import SUGGESTIONS, AssistantReply
from services.sound_service import AMBIENT_FILES
from ..theme import display_font
from ..widgets import PageScroll, card, divider, label, page_header

MAX_HISTORY = 60
WELCOME_TEXT = (
    "Welcome to CHRONOS Intelligence. I\u2019m a local intent engine for time \u2014 "
    "not a cloud LLM. Ask me to set an alarm, start a timer, begin a focus period "
    "or look up a world clock."
)

CAPABILITIES = (
    ("Alarms", "\u201cSet an alarm for 7:30 am called Standup\u201d"),
    ("Timers", "\u201cStart a 20 minute timer called Tea\u201d"),
    ("Focus", "\u201cStart a 45 minute focus session\u201d, \u201cPause focus\u201d, \u201cEnd focus\u201d"),
    ("World time", "\u201cWhat time is in Tokyo?\u201d"),
    ("Weather", "\u201cWhat\u2019s the weather?\u201d"),
)


class _Bubble(QWidget):
    """One plain-text chat bubble. Content is never interpreted as rich text."""

    def __init__(self, theme, role: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Transparent")
        self.theme = theme
        self.role = role
        user = role == "user"
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.bubble = QFrame()
        self.bubble.setProperty("role", "chatUser" if user else "chatBot")
        self.bubble.setMaximumWidth(640)
        self.bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        inner = QVBoxLayout(self.bubble)
        inner.setContentsMargins(15, 10, 15, 11)
        inner.setSpacing(4)
        if not user:
            speaker = label("CHRONOS  \u00b7  ON-DEVICE INTENT ENGINE", "faint")
            inner.addWidget(speaker)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("chatBubbleText")
        self.text_label.setProperty("role", "chatUserText" if user else "chatBotText")
        self.text_label.setTextFormat(Qt.TextFormat.PlainText)
        self.text_label.setWordWrap(True)
        self.text_label.setMaximumWidth(606)
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        inner.addWidget(self.text_label)
        if user:
            row.addStretch(1)
            row.addWidget(self.bubble, 0, Qt.AlignmentFlag.AlignTop)
        else:
            row.addWidget(self.bubble, 0, Qt.AlignmentFlag.AlignTop)
            row.addStretch(1)


class AssistantPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.service = controller.assistant
        self._history: list[dict[str, str]] = []
        self._suggestions: list[str] = list(SUGGESTIONS)
        self._last_reply: AssistantReply | None = None
        self._loading_history = False
        self._load_history()

        self.content.addWidget(page_header(
            "CHRONOS Intelligence",
            "A private local assistant for time \u2014 set alarms and timers, begin focus, and ask about the world without leaving your PC.",
            "ON-DEVICE INTENT ENGINE",
        ))

        columns = QHBoxLayout()
        columns.setSpacing(16)

        # ---------------------------------------------------------- chat card
        chat, cl = card(margins=(20, 18, 20, 18), spacing=11)
        chat.setMinimumHeight(578)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = label("Local conversation", "h3")
        title.setFont(display_font(18, QFont.Weight.Bold))
        top.addWidget(title)
        top.addStretch(1)
        self.local_pill = label("PRIVATE  \u00b7  OFFLINE", "pillAccent")
        top.addWidget(self.local_pill)
        cl.addLayout(top)
        self.engine_note = label(
            "Deterministic, private, on-device intent engine \u2014 not a cloud LLM. No model, account, API key or network request is involved.",
            "caption",
            wrap=True,
        )
        self.engine_note.setObjectName("assistantDisclosure")
        cl.addWidget(self.engine_note)

        # ----------------------------------------------------------- chat log
        self.log_scroll = QScrollArea()
        self.log_scroll.setObjectName("ChatLogScroll")
        self.log_scroll.setWidgetResizable(True)
        self.log_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.log_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.log_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.log_scroll.setMinimumHeight(318)
        self.log_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.log_scroll.setAccessibleName("Assistant conversation history")
        self.log_scroll.viewport().setObjectName("Transparent")
        self.log_scroll.viewport().setAutoFillBackground(False)
        self.log_host = QWidget()
        self.log_host.setObjectName("ChatLog")
        self.log_layout = QVBoxLayout(self.log_host)
        self.log_layout.setContentsMargins(2, 4, 8, 4)
        self.log_layout.setSpacing(10)
        self.log_layout.addStretch(1)
        self.log_scroll.setWidget(self.log_host)
        cl.addWidget(self.log_scroll, 1)

        # ------------------------------------------------------- suggestions
        cl.addWidget(divider())
        prompt_caption = QHBoxLayout()
        prompt_caption.addWidget(label("TRY A COMMAND", "faint"))
        prompt_caption.addStretch(1)
        self.prompt_hint = label("Click to send", "caption")
        prompt_caption.addWidget(self.prompt_hint)
        cl.addLayout(prompt_caption)
        self.suggestions_host = QWidget()
        self.suggestions_host.setObjectName("Transparent")
        self.suggestions_layout = QVBoxLayout(self.suggestions_host)
        self.suggestions_layout.setContentsMargins(0, 0, 0, 0)
        self.suggestions_layout.setSpacing(6)
        cl.addWidget(self.suggestions_host)
        self._suggestion_buttons: list[QPushButton] = []
        self._render_suggestions()

        # ------------------------------------------------------------ composer
        composer = QHBoxLayout()
        composer.setSpacing(8)
        self.input = QLineEdit()
        self.input.setObjectName("assistantInput")
        self.input.setAccessibleName("Message to CHRONOS Intelligence")
        self.input.setPlaceholderText("Ask CHRONOS to set an alarm, start a timer\u2026")
        self.input.setMaxLength(300)
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self.send)
        self.input.textChanged.connect(self._input_changed)
        composer.addWidget(self.input, 1)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("assistantSendButton")
        self.send_button.setProperty("role", "primary")
        self.send_button.setMinimumHeight(40)
        self.send_button.setMinimumWidth(88)
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(lambda: self.send())
        composer.addWidget(self.send_button)
        cl.addLayout(composer)
        self.status_label = label("", "caption", wrap=True)
        self.status_label.setObjectName("assistantStatus")
        self.status_label.setMinimumHeight(16)
        cl.addWidget(self.status_label)

        columns.addWidget(chat, 1)

        # ---------------------------------------------------------- side rail
        rail = QWidget()
        rail.setObjectName("Transparent")
        rail.setFixedWidth(336)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(14)

        local_card, lcl = card(margins=(22, 20, 22, 20), spacing=9)
        lcl.addWidget(label("PRIVATE BY DESIGN", "eyebrow"))
        promise = label("Yours alone. Always local.", "h3")
        promise.setFont(display_font(19, QFont.Weight.Bold))
        lcl.addWidget(promise)
        promise_body = label(
            "CHRONOS Intelligence is a deterministic, private on-device intent engine. "
            "It matches words against a fixed set of time commands using local rules \u2014 "
            "it is not a cloud LLM and does not contact any AI provider.",
            "muted",
            wrap=True,
        )
        lcl.addWidget(promise_body)
        pills = QHBoxLayout()
        pills.setSpacing(6)
        for text in ("No account", "No API key", "No telemetry"):
            pills.addWidget(label(text, "pill"))
        lcl.addLayout(pills)
        lcl.addWidget(divider())
        privacy_text = label(
            "Messages stay in this local conversation log on this PC. Use Clear conversation "
            "to erase it from your CHRONOS profile.",
            "caption",
            wrap=True,
        )
        lcl.addWidget(privacy_text)
        rl.addWidget(local_card)

        ability_card, acl = card(margins=(22, 18, 22, 18), spacing=8)
        acl.addWidget(label("WHAT IT CAN DO", "eyebrow"))
        for name, example in CAPABILITIES:
            row = QVBoxLayout()
            row.setSpacing(1)
            row.addWidget(label(name, "accent"))
            example_label = label(example, "caption", wrap=True)
            row.addWidget(example_label)
            acl.addLayout(row)
        acl.addWidget(divider())
        acl.addWidget(label(
            "Anything outside this focused command set gets an honest \u201cI didn\u2019t catch a time command\u201d reply \u2014 never a fabricated answer.",
            "caption",
            wrap=True,
        ))
        rl.addWidget(ability_card)
        rl.addStretch(1)

        self.clear_button = QPushButton("Clear conversation")
        self.clear_button.setObjectName("assistantClearButton")
        self.clear_button.setProperty("role", "ghost")
        self.clear_button.setMinimumHeight(38)
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear_history)
        rl.addWidget(self.clear_button)
        note = label("Local log \u00b7 kept on this PC only", "caption", align=Qt.AlignmentFlag.AlignHCenter)
        rl.addWidget(note)

        columns.addWidget(rail, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addLayout(columns, 1)
        self.content.addStretch(0)

        self._render_messages()
        self._update_send_state()

    # ------------------------------------------------------------- persistence
    def _load_history(self) -> None:
        raw = self.controller.storage.get("assistant_history")
        loaded: list[dict[str, str]] = []
        if isinstance(raw, list):
            for entry in raw[-MAX_HISTORY:]:
                if not isinstance(entry, dict):
                    continue
                role = entry.get("role")
                text = entry.get("text")
                if role in ("user", "bot") and isinstance(text, str) and text.strip():
                    loaded.append({"role": role, "text": text[:4000]})
        self._history = loaded

    def _save_history(self) -> None:
        self.controller.storage.set("assistant_history", self._history[-MAX_HISTORY:])

    # ----------------------------------------------------------------- render
    def _clear_log_widgets(self) -> None:
        while self.log_layout.count():
            item = self.log_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _render_messages(self) -> None:
        self._clear_log_widgets()
        self.log_layout.addWidget(_Bubble(self.theme, "bot", WELCOME_TEXT))
        for entry in self._history:
            self.log_layout.addWidget(_Bubble(self.theme, entry["role"], entry["text"]))
        self.log_layout.addStretch(1)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        bar = self.log_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _render_suggestions(self) -> None:
        while self.suggestions_layout.count():
            item = self.suggestions_layout.takeAt(0)
            if item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    child = sub.takeAt(0)
                    if child.widget() is not None:
                        child.widget().deleteLater()
                sub.deleteLater()
            elif item.widget() is not None:
                item.widget().deleteLater()
        self._suggestion_buttons = []
        prompts = list(dict.fromkeys(self._suggestions))[:5]
        for start in range(0, len(prompts), 2):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            for prompt in prompts[start:start + 2]:
                button = QPushButton(prompt)
                button.setProperty("role", "chip")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setMinimumHeight(31)
                button.setToolTip("Send this command")
                button.setAccessibleName(f"Suggested command: {prompt}")
                button.setObjectName("assistantSuggestion_" + str(self._suggestion_buttons.__len__()))
                button.clicked.connect(lambda checked=False, p=prompt: self.send(p))
                row.addWidget(button, 1)
                self._suggestion_buttons.append(button)
            if len(prompts[start:start + 2]) == 1:
                row.addStretch(1)
            self.suggestions_layout.addLayout(row)

    def _input_changed(self, text: str) -> None:
        self._update_send_state()
        if self.status_label.property("role") == "error" and text.strip():
            self._set_status("")

    def _update_send_state(self) -> None:
        self.send_button.setEnabled(bool(self.input.text().strip()))

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status_label.setText(text)
        role = "error" if error and text else "caption"
        if self.status_label.property("role") != role:
            self.status_label.setProperty("role", role)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

    # ---------------------------------------------------------------- actions
    def send(self, text: str | None = None) -> AssistantReply | None:
        """Interpret one message through the local engine and update the log."""
        if text is not None:
            self.input.setText(str(text))
        raw = self.input.text().strip()
        if not raw:
            self._set_status("Type a time command first \u2014 or pick one of the suggestions above.", error=True)
            self.input.setFocus()
            return None
        self.input.blockSignals(True)
        self.input.clear()
        self.input.blockSignals(False)
        self._update_send_state()
        reply = self.service.handle(raw)
        self._last_reply = reply
        self._history.append({"role": "user", "text": raw})
        self._history.append({"role": "bot", "text": reply.text})
        self._history = self._history[-MAX_HISTORY:]
        self._save_history()
        if reply.suggestions:
            self._suggestions = list(reply.suggestions)
        self._render_suggestions()
        self._render_messages()
        self._apply_action(reply.action)
        self._set_status(
            "Handled on this PC \u00b7 no network request" if reply.ok else "Not completed \u00b7 try one of the suggested commands",
            error=not reply.ok,
        )
        self.input.setFocus()
        return reply

    def _apply_action(self, action: dict | None) -> None:
        if not action:
            return
        kind = action.get("type")
        c = self.controller
        if kind == "alarm_created":
            c.on_alarms_changed()
        elif kind == "timer_started":
            c.on_timers_changed()
        elif kind == "focus_started":
            # Mirror FocusPage.start_session(): Focus owns the ambience channel
            # for the whole session, so a configured "None" also stops any
            # Ambient Clock sound that was playing before the session began.
            ambient = AMBIENT_FILES.get(str(c.focus.settings.get("ambient_sound", "None")))
            c.sound.set_ambient(ambient)
            c.on_focus_changed()
        elif kind == "focus_ended":
            c.sound.stop_ambient()
            c.on_focus_changed()
        elif kind in ("focus_paused", "focus_resumed", "focus_skipped_break", "focus_settings_changed"):
            c.on_focus_changed()
        elif kind == "world_add":
            city_id = str(action.get("city_id", ""))
            if city_id:
                ok, message = c.add_world_city(city_id)
                c.show_toast(message if message else ("Added to World Clock" if ok else "World Clock is full"))

    def clear_history(self) -> bool:
        if not self._history:
            self._set_status("The conversation is already empty.")
            return False
        self._history = []
        self._save_history()
        self._last_reply = None
        self._suggestions = list(SUGGESTIONS)
        self._render_suggestions()
        self._render_messages()
        self._set_status("Conversation cleared from this local profile.")
        self.controller.show_toast("Assistant conversation cleared")
        return True

    # ------------------------------------------------------------------ hooks
    def on_show(self) -> None:
        self.input.setFocus()
        QTimer.singleShot(0, self._scroll_to_bottom)

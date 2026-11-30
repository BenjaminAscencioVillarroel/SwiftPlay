"""Diálogo de Ajustes de SwiftPlay (Reproductor Dual, Descargas, Cuenta DPAPI, Sistema)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QRectF,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from swiftplay.browser_auth import login_with_browser
from swiftplay.config import AppConfig, DEFAULT_DISCORD_SOUND_VOLUMES, save_config
from swiftplay.media_keys import parse_hotkey_string
from swiftplay.paths import (
    APP_ROOT,
    IS_ISOLATED_PROFILE,
    PROFILE_NAME,
    RAM_LOG_PATH,
)
from swiftplay.ram_logger import RamLogger
from swiftplay.sound_effects import SOUND_EVENTS, SOUND_PACKS
from swiftplay.security import (
    clear_credentials,
    clear_discord_token,
    has_discord_token,
    has_saved_session,
    load_account_profile,
    save_cookies_encrypted,
    save_discord_token_encrypted,
)
from swiftplay.themes import (
    NOTIFICATION_COLORS,
    THEMES,
    ThemePalette,
    apply_windows_dark_titlebar,
    get_notification_color,
    get_theme,
    normalize_hex_color,
)
from swiftplay.thumb_cache import ThumbnailCache
from swiftplay.ui.icons import render_icon
from swiftplay.ui.shortcuts_dialog import OutsideClickDismissFilter
from swiftplay.windows_os import (
    get_process_memory_mb,
    is_startup_enabled,
    open_folder_in_explorer,
    set_startup_enabled,
)
from swiftplay.youtube_service import YouTubeService


class _WorkerSignals(QObject):
    finished = Signal(bool, str)
    progress = Signal(str)


class _UpdateMotorTask(QRunnable):
    def __init__(self, yt: YouTubeService) -> None:
        super().__init__()
        self.yt = yt
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            ok, msg = self.yt.update_yt_dlp()
            self.signals.finished.emit(ok, msg)
        except Exception as exc:
            self.signals.finished.emit(False, str(exc))


class _BrowserLoginTask(QRunnable):
    def __init__(self, yt: YouTubeService, cancel_event: threading.Event) -> None:
        super().__init__()
        self.yt = yt
        self.cancel_event = cancel_event
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            netscape = login_with_browser(
                status_cb=self.signals.progress.emit,
                cancel_event=self.cancel_event,
            )
            count = save_cookies_encrypted(netscape)
            self.yt.reload_auth()
            prof = self.yt.fetch_account_profile()
            who = f" ({prof.name})" if prof and prof.name else ""
            self.signals.finished.emit(
                True,
                f"Sesión vinculada{who}: {count} cookies de YouTube cifradas con Windows DPAPI.",
            )
        except Exception as exc:
            self.signals.finished.emit(False, str(exc))


_QT_SPECIAL_KEY_MAP: dict[int, str] = {
    int(Qt.Key.Key_Space): "Space",
    int(Qt.Key.Key_Pause): "Pause",
    int(Qt.Key.Key_Insert): "Insert",
    int(Qt.Key.Key_Delete): "Delete",
    int(Qt.Key.Key_Home): "Home",
    int(Qt.Key.Key_End): "End",
    int(Qt.Key.Key_PageUp): "PageUp",
    int(Qt.Key.Key_PageDown): "PageDown",
    int(Qt.Key.Key_ScrollLock): "ScrollLock",
    int(Qt.Key.Key_Print): "PrintScreen",
    int(Qt.Key.Key_Up): "Up",
    int(Qt.Key.Key_Down): "Down",
    int(Qt.Key.Key_Left): "Left",
    int(Qt.Key.Key_Right): "Right",
    int(Qt.Key.Key_Minus): "-",
    int(Qt.Key.Key_Equal): "=",
    int(Qt.Key.Key_BracketLeft): "[",
    int(Qt.Key.Key_BracketRight): "]",
    int(Qt.Key.Key_Semicolon): ";",
    int(Qt.Key.Key_Apostrophe): "'",
    int(Qt.Key.Key_Comma): ",",
    int(Qt.Key.Key_Period): ".",
    int(Qt.Key.Key_Slash): "/",
    int(Qt.Key.Key_QuoteLeft): "`",
    int(Qt.Key.Key_Backslash): "\\",
    int(Qt.Key.Key_Asterisk): "Numpad*",
    int(Qt.Key.Key_Plus): "Numpad+",
}


def _qt_key_to_token(key: int, modifiers: Qt.KeyboardModifier) -> str:
    if int(Qt.Key.Key_A) <= key <= int(Qt.Key.Key_Z):
        return chr(key)
    if int(Qt.Key.Key_0) <= key <= int(Qt.Key.Key_9):
        if modifiers & Qt.KeyboardModifier.KeypadModifier:
            return f"Numpad{chr(key)}"
        return chr(key)
    if int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F24):
        return f"F{key - int(Qt.Key.Key_F1) + 1}"
    return _QT_SPECIAL_KEY_MAP.get(key, "")


class _HotkeyCaptureEdit(QLineEdit):
    """Campo de captura interactiva para grabar atajos globales sin interferencia."""

    hotkey_changed = Signal(str)
    recording_changed = Signal(bool)
    invalid_hotkey = Signal(str)

    def __init__(self, initial: str = "", parent: QWidget | None = None) -> None:
        super().__init__(initial, parent)
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setPlaceholderText("Sin asignar (haz clic y pulsa teclas)")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def focusInEvent(self, event: QFocusEvent) -> None:
        self.recording_changed.emit(True)
        self.setPlaceholderText("Pulsa la combinación ahora... (Esc cancela)")
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.recording_changed.emit(False)
        self.setPlaceholderText("Sin asignar (haz clic y pulsa teclas)")
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = int(event.key())
        if key in (
            int(Qt.Key.Key_Control),
            int(Qt.Key.Key_Shift),
            int(Qt.Key.Key_Alt),
            int(Qt.Key.Key_AltGr),
            int(Qt.Key.Key_Meta),
            int(Qt.Key.Key_Super_L),
            int(Qt.Key.Key_Super_R),
            int(Qt.Key.Key_unknown),
        ):
            event.accept()
            return

        mods = event.modifiers()
        clean_mods = mods & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.ShiftModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        if key == int(Qt.Key.Key_Escape) and clean_mods == Qt.KeyboardModifier.NoModifier:
            self.clearFocus()
            event.accept()
            return

        token = _qt_key_to_token(key, mods)
        if not token:
            self.invalid_hotkey.emit("Tecla no soportada para atajo global.")
            event.accept()
            return

        parts: list[str] = []
        if clean_mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if clean_mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if clean_mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if clean_mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")
        parts.append(token)
        combo = "+".join(parts)

        if parse_hotkey_string(combo) is None:
            self.invalid_hotkey.emit(
                "Usa Ctrl/Alt/Shift + tecla, o una tecla especial (F1–F24, Pause, etc.)."
            )
            event.accept()
            return

        self.setText(combo)
        self.hotkey_changed.emit(combo)
        self.clearFocus()
        event.accept()


class _ThemeSwatchButton(QPushButton):
    """Botón visual de 3 colores (Base · Secundario · Terciario) para seleccionar la paleta."""

    def __init__(self, spec: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self._selected = False
        self._hovered = False
        self.setFixedSize(140, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        mode_tag = "Clara" if spec.is_light else "Oscura"
        self.setToolTip(
            f"{spec.name} ({mode_tag}) · Base {spec.base} · Sec {spec.accent} · Ter {spec.tertiary}"
        )

    def set_selected(self, selected: bool) -> None:
        val = bool(selected)
        if self._selected != val:
            self._selected = val
            self.update()

    def enterEvent(self, event) -> None:  # noqa: ANN001
        if not self._hovered:
            self._hovered = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        if self._hovered:
            self._hovered = False
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        w = float(self.width())
        h = float(self.height())
        if w <= 0 or h <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(1.5, 1.5, w - 3.0, h - 3.0)
        bg = QColor(self.spec.surface2 if (self._selected or self._hovered) else self.spec.surface1)
        border_col = QColor(self.spec.accent if self._selected else self.spec.border_bright)
        p.setBrush(bg)
        p.setPen(QPen(border_col, 2.0 if self._selected else 1.2))
        p.drawRoundedRect(rect, 10.0, 10.0)

        # Barra de 4 bloques: Color 1 Base | Superficie | Color 2 Secundario | Color 3 Terciario
        bar_x = 9.0
        bar_y = 9.0
        bar_w = w - (34.0 if self._selected else 18.0)
        bar_h = 14.0
        shades = (self.spec.base, self.spec.surface2, self.spec.accent, self.spec.tertiary)
        seg_w = bar_w / float(len(shades))
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 4.5, 4.5)
        p.save()
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        for idx, sh in enumerate(shades):
            p.setBrush(QColor(sh))
            p.drawRect(QRectF(bar_x + idx * seg_w, bar_y, seg_w + 0.8, bar_h))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(self.spec.border_bright), 0.9))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 4.5, 4.5)

        if self._selected:
            cx = w - 15.0
            cy = 16.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.spec.accent))
            p.drawEllipse(QRectF(cx - 6.5, cy - 6.5, 13.0, 13.0))
            p.setPen(
                QPen(
                    QColor(self.spec.accent_text),
                    1.8,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            p.drawLine(int(cx - 3), int(cy), int(cx - 1), int(cy + 2))
            p.drawLine(int(cx - 1), int(cy + 2), int(cx + 3), int(cy - 2))

        font = QFont(self.font())
        font.setPointSizeF(9.0)
        font.setBold(self._selected)
        p.setFont(font)
        p.setPen(QColor(self.spec.text if (self._selected or self._hovered) else self.spec.text2))
        p.drawText(
            QRectF(9.0, 28.0, w - 18.0, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.spec.name,
        )
        p.end()


def _make_section_line() -> QFrame:
    line = QFrame()
    line.setObjectName("SettingsSectionLine")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line


def _scroll_wrap(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.setWidget(content)
    return scroll


class SettingsDialog(QDialog):
    """Ventana de configuración de SwiftPlay."""

    normalization_changed = Signal(bool)
    config_updated = Signal()
    theme_changed = Signal(str)
    account_changed = Signal()
    discord_token_changed = Signal()
    discord_hotkeys_changed = Signal()
    discord_ui_settings_changed = Signal()
    discord_overlay_settings_changed = Signal()
    discord_overlay_preview_requested = Signal(int)
    discord_overlay_edit_requested = Signal()
    discord_sound_preview_requested = Signal(str)
    discord_notify_color_changed = Signal(str)
    discord_notify_preview_requested = Signal()
    hotkey_recording_changed = Signal(bool)
    trim_memory_requested = Signal()

    def __init__(
        self,
        config: AppConfig,
        yt_service: YouTubeService,
        thumb_cache: ThumbnailCache | None = None,
        discord_channels: list[tuple[str, str]] | None = None,
        discord_share_targets: list[tuple[str, str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = config
        self.yt = yt_service
        self._thumb_cache = thumb_cache
        self._avatar_connected = False
        self._discord_channels: list[tuple[str, str]] = list(discord_channels or [])
        self._discord_share_targets: list[tuple[str, str]] = list(discord_share_targets or [])
        self._pool = QThreadPool(self)
        self._active_tasks: set[_WorkerSignals] = set()
        self._login_cancel: threading.Event | None = None
        self._picking_color: bool = False
        self._profile_avatar_url = ""

        self.setWindowTitle("Ajustes — SwiftPlay")
        self.resize(700, 580)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        self.tabs = QTabWidget()
        self._tab_fade_target: QWidget | None = None
        self._tab_fade_anim = QVariantAnimation(self)
        self._tab_fade_anim.setDuration(150)
        self._tab_fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._tab_fade_anim.setStartValue(0.65)
        self._tab_fade_anim.setEndValue(1.0)
        self._tab_fade_anim.valueChanged.connect(self._on_tab_fade_step)
        self._tab_fade_anim.finished.connect(self._on_tab_fade_finished)
        self._sounds_accordion_anim: QPropertyAnimation | None = None

        self.tabs.addTab(self._build_appearance_tab(), "Apariencia")
        self.tabs.addTab(self._build_playback_downloads_tab(), "Reproducción")
        self.tabs.addTab(self._build_accounts_tab(), "Cuentas")
        self.tabs.addTab(self._build_discord_ux_tab(), "Discord y Avisos")
        self.tabs.addTab(self._build_discord_shortcuts_tab(), "Atajos")
        self.tabs.addTab(self._build_system_tab(), "Sistema")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        close_btn = QPushButton("Cerrar")
        close_btn.setObjectName("AccentBtn")
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        root.addLayout(bottom)

        if self._thumb_cache is not None:
            self._thumb_cache.ready.connect(self._on_avatar_ready)
            self._avatar_connected = True

        self._ram_timer = QTimer(self)
        self._ram_timer.setInterval(2000)
        self._ram_timer.timeout.connect(self._refresh_ram_label)
        self._ram_timer.start()
        self._refresh_ram_label()
        self._refresh_session_status()
        cur_pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        apply_windows_dark_titlebar(int(self.winId()), cur_pal.base, is_light=cur_pal.is_light)
        self._outside_filter = OutsideClickDismissFilter(
            self,
            should_ignore_deactivate=lambda: (
                self._picking_color
                or (self._login_cancel is not None and not self._login_cancel.is_set())
            ),
        )

    def select_appearance_tab(self) -> None:
        self.tabs.setCurrentIndex(0)

    def select_account_tab(self) -> None:
        self.tabs.setCurrentIndex(2)

    def select_discord_tab(self) -> None:
        self.tabs.setCurrentIndex(2 if not has_discord_token() else 3)

    def select_discord_shortcuts_tab(self) -> None:
        self.tabs.setCurrentIndex(4)

    def select_system_tab(self) -> None:
        self.tabs.setCurrentIndex(5)

    # --- Tab 1: Reproducción y Descargas ---

    def _build_playback_downloads_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)

        dual_title = QLabel("Reproductor Dual (Música y Video en paralelo)")
        dual_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(dual_title)

        self.auto_pause_check = QCheckBox(
            "Pausar automáticamente el otro reproductor (Auto-pausa inteligente)"
        )
        self.auto_pause_check.setChecked(self.cfg.auto_pause_other_player)
        self.auto_pause_check.toggled.connect(self._on_auto_pause_toggled)
        lay.addWidget(self.auto_pause_check)

        dual_hint = QLabel(
            "Activado (por defecto): al darle play a un video, la música se pausa en ese segundo exacto "
            "sin perder tu playlist (y viceversa).\n"
            "Desactivado: Música y Video pueden sonar simultáneamente."
        )
        dual_hint.setObjectName("MutedLabel")
        dual_hint.setWordWrap(True)
        lay.addWidget(dual_hint)

        lay.addWidget(_make_section_line())

        audio_title = QLabel("Audio")
        audio_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(audio_title)

        self.norm_check = QCheckBox("Normalizar volumen (filtro dynaudnorm de mpv)")
        self.norm_check.setChecked(self.cfg.audio_normalization)
        self.norm_check.toggled.connect(self._on_norm_toggled)
        lay.addWidget(self.norm_check)

        norm_hint = QLabel(
            "Desactivado por defecto para mantener el audio 100% original y cero CPU extra. "
            "Al activarlo, iguala el volumen entre pistas en ambos reproductores."
        )
        norm_hint.setObjectName("MutedLabel")
        norm_hint.setWordWrap(True)
        lay.addWidget(norm_hint)

        lay.addWidget(_make_section_line())

        dl_title = QLabel("Carpetas de descarga (persistentes y separadas)")
        dl_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(dl_title)

        lay.addWidget(QLabel("Carpeta para descargas de Música (.m4a):"))
        music_row = QHBoxLayout()
        self.music_dir_edit = QLineEdit(self.cfg.music_download_dir)
        self.music_dir_edit.setReadOnly(True)
        music_row.addWidget(self.music_dir_edit, 1)
        m_pick = QPushButton("Elegir...")
        m_pick.clicked.connect(self._pick_music_dir)
        music_row.addWidget(m_pick)
        m_open = QPushButton("Abrir")
        m_open.clicked.connect(lambda: open_folder_in_explorer(self.cfg.music_download_dir))
        music_row.addWidget(m_open)
        lay.addLayout(music_row)

        lay.addWidget(QLabel("Carpeta para descargas de Video (.mp4):"))
        video_row = QHBoxLayout()
        self.video_dir_edit = QLineEdit(self.cfg.video_download_dir)
        self.video_dir_edit.setReadOnly(True)
        video_row.addWidget(self.video_dir_edit, 1)
        v_pick = QPushButton("Elegir...")
        v_pick.clicked.connect(self._pick_video_dir)
        video_row.addWidget(v_pick)
        v_open = QPushButton("Abrir")
        v_open.clicked.connect(lambda: open_folder_in_explorer(self.cfg.video_download_dir))
        video_row.addWidget(v_open)
        lay.addLayout(video_row)

        lay.addStretch()
        return w

    def _on_auto_pause_toggled(self, checked: bool) -> None:
        self.cfg.auto_pause_other_player = checked
        save_config(self.cfg)
        self.config_updated.emit()

    def _on_norm_toggled(self, checked: bool) -> None:
        self.cfg.audio_normalization = checked
        save_config(self.cfg)
        self.normalization_changed.emit(checked)

    def _pick_music_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Elegir carpeta para Música", self.cfg.music_download_dir
        )
        if chosen:
            self.cfg.music_download_dir = str(Path(chosen))
            self.music_dir_edit.setText(self.cfg.music_download_dir)
            save_config(self.cfg)
            self.config_updated.emit()

    def _pick_video_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Elegir carpeta para Video", self.cfg.video_download_dir
        )
        if chosen:
            self.cfg.video_download_dir = str(Path(chosen))
            self.video_dir_edit.setText(self.cfg.video_download_dir)
            save_config(self.cfg)
            self.config_updated.emit()

    # --- Tab 2: Cuentas (YouTube DPAPI + Discord Bot DPAPI) ---

    def _build_accounts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        yt_hdr = QLabel("Cuenta de YouTube / Google (Cifrado Windows DPAPI)")
        yt_hdr.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(yt_hdr)

        acc_card = QWidget()
        acc_card.setObjectName("TransparentBox")
        acc_lay = QHBoxLayout(acc_card)
        acc_lay.setContentsMargins(2, 2, 2, 4)
        acc_lay.setSpacing(12)

        self.acc_avatar_lbl = QLabel()
        self.acc_avatar_lbl.setFixedSize(44, 44)
        self.acc_avatar_lbl.setScaledContents(True)
        self.acc_avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        acc_lay.addWidget(self.acc_avatar_lbl)

        acc_text = QVBoxLayout()
        acc_text.setSpacing(2)
        self.acc_name_lbl = QLabel("Sin sesión vinculada")
        self.acc_name_lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        acc_text.addWidget(self.acc_name_lbl)

        self.session_status_lbl = QLabel("")
        self.session_status_lbl.setObjectName("MutedLabel")
        acc_text.addWidget(self.session_status_lbl)
        acc_lay.addLayout(acc_text, 1)
        lay.addWidget(acc_card)

        login_row = QHBoxLayout()
        login_row.setSpacing(8)
        self.browser_login_btn = QPushButton("Iniciar sesión con Google (Navegador)")
        self.browser_login_btn.setObjectName("AccentBtn")
        self.browser_login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browser_login_btn.clicked.connect(self._on_browser_login)
        login_row.addWidget(self.browser_login_btn)

        self.cancel_login_btn = QPushButton("Cancelar")
        self.cancel_login_btn.setVisible(False)
        self.cancel_login_btn.clicked.connect(self._on_cancel_browser_login)
        login_row.addWidget(self.cancel_login_btn)
        login_row.addStretch()
        lay.addLayout(login_row)

        adv_row = QHBoxLayout()
        import_file_btn = QPushButton("Importar cookies.txt")
        import_file_btn.clicked.connect(self._import_cookies_file)
        adv_row.addWidget(import_file_btn)

        paste_btn = QPushButton("Pegar cookies")
        paste_btn.clicked.connect(self._paste_cookies_dialog)
        adv_row.addWidget(paste_btn)

        self.clear_btn = QPushButton("Cerrar sesión")
        self.clear_btn.setObjectName("DangerBtn")
        self.clear_btn.clicked.connect(self._on_clear_credentials)
        adv_row.addWidget(self.clear_btn)
        adv_row.addStretch()
        lay.addLayout(adv_row)

        sec_note = QLabel(
            "Seguridad 100% local: solo guarda cookies de YouTube/YT Music cifradas con Windows DPAPI."
        )
        sec_note.setObjectName("MutedLabel")
        sec_note.setWordWrap(True)
        lay.addWidget(sec_note)

        self.session_feedback_lbl = QLabel("")
        self.session_feedback_lbl.setObjectName("MutedLabel")
        self.session_feedback_lbl.setWordWrap(True)
        lay.addWidget(self.session_feedback_lbl)

        lay.addWidget(_make_section_line())

        dc_hdr = QLabel("Bot Token oficial de Discord (Cifrado Windows DPAPI)")
        dc_hdr.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(dc_hdr)

        self.discord_status_lbl = QLabel("")
        self.discord_status_lbl.setObjectName("MutedLabel")
        self.discord_status_lbl.setWordWrap(True)
        lay.addWidget(self.discord_status_lbl)

        tok_row = QHBoxLayout()
        tok_row.setSpacing(8)
        self.discord_token_edit = QLineEdit()
        self.discord_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.discord_token_edit.setPlaceholderText("Pega aquí tu Discord Bot Token...")
        tok_row.addWidget(self.discord_token_edit, 1)

        self.discord_show_btn = QPushButton("Mostrar")
        self.discord_show_btn.setCheckable(True)
        self.discord_show_btn.toggled.connect(
            lambda checked: self.discord_token_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        tok_row.addWidget(self.discord_show_btn)
        lay.addLayout(tok_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        save_btn = QPushButton("Cifrar y guardar token")
        save_btn.setObjectName("AccentBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save_discord_token)
        act_row.addWidget(save_btn)

        self.discord_clear_btn = QPushButton("Borrar token")
        self.discord_clear_btn.setObjectName("DangerBtn")
        self.discord_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_clear_btn.clicked.connect(self._on_clear_discord_token)
        act_row.addWidget(self.discord_clear_btn)
        act_row.addStretch()
        lay.addLayout(act_row)

        guide = QLabel(
            "Guía rápida: Discord Developers → Bot → Reset Token · Activa Presence, Server Members y Message Content Intents · "
            "En OAuth2 marca 'bot' + View Channels, Connect, Speak, Read Message History y Send Messages."
        )
        guide.setObjectName("MutedLabel")
        guide.setWordWrap(True)
        lay.addWidget(guide)

        self.discord_feedback_lbl = QLabel("")
        self.discord_feedback_lbl.setObjectName("MutedLabel")
        self.discord_feedback_lbl.setWordWrap(True)
        lay.addWidget(self.discord_feedback_lbl)

        lay.addStretch()
        self._refresh_discord_status()
        return _scroll_wrap(w)

    def _refresh_session_status(self) -> None:
        pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        has_sess = has_saved_session()
        prof = load_account_profile() if has_sess else None

        self._profile_avatar_url = prof.avatar_url if prof else ""
        if has_sess:
            if prof and prof.name:
                title = f"{prof.name} ({prof.handle})" if prof.handle else prof.name
                self.acc_name_lbl.setText(title)
            else:
                self.acc_name_lbl.setText("Cuenta de YouTube conectada")
            self.session_status_lbl.setText(
                "Sesión activa cifrada con Windows DPAPI — Feeds personalizados activos"
            )
            self.clear_btn.setEnabled(True)
        else:
            self.acc_name_lbl.setText("Modo local sin cuenta")
            self.session_status_lbl.setText(
                "Inicia sesión para ver tu feed de YouTube, 'Volver a escuchar' y tu foto"
            )
            self.clear_btn.setEnabled(False)

        if self._profile_avatar_url and self._thumb_cache is not None:
            pix = self._thumb_cache.get_or_fetch(
                self._profile_avatar_url, QSize(44, 44), circular=True
            )
            if pix is not None:
                self.acc_avatar_lbl.setPixmap(pix)
                self.acc_avatar_lbl.setStyleSheet("background-color: transparent; border: none;")
                return

        self.acc_avatar_lbl.setPixmap(
            render_icon("user", pal.text2, 24).pixmap(QSize(24, 24))
        )
        self.acc_avatar_lbl.setStyleSheet(
            f"background-color: {pal.surface2}; border-radius: 22px; border: 1px solid {pal.border};"
        )

    def _on_avatar_ready(self, url: str, pix: QPixmap) -> None:
        if self._profile_avatar_url and url == self._profile_avatar_url:
            self.acc_avatar_lbl.setPixmap(pix)
            self.acc_avatar_lbl.setStyleSheet("background-color: transparent; border: none;")

    def _on_browser_login(self) -> None:
        self._login_cancel = threading.Event()
        self.browser_login_btn.setEnabled(False)
        self.cancel_login_btn.setVisible(True)
        self.session_feedback_lbl.setText("Iniciando ventana segura de Google...")

        task = _BrowserLoginTask(self.yt, self._login_cancel)
        self._active_tasks.add(task.signals)
        task.signals.progress.connect(self.session_feedback_lbl.setText)
        task.signals.finished.connect(
            lambda ok, msg, sig=task.signals: self._on_browser_login_done(sig, ok, msg)
        )
        self._pool.start(task)

    def _on_cancel_browser_login(self) -> None:
        if self._login_cancel is not None:
            self._login_cancel.set()
            self.session_feedback_lbl.setText("Cancelando inicio de sesión...")

    def _on_browser_login_done(self, sig: _WorkerSignals, ok: bool, msg: str) -> None:
        self._active_tasks.discard(sig)
        self._login_cancel = None
        self.browser_login_btn.setEnabled(True)
        self.cancel_login_btn.setVisible(False)
        self.session_feedback_lbl.setText(msg)
        self._refresh_session_status()
        if ok:
            self.account_changed.emit()

    def _import_cookies_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar cookies.txt exportado de Chrome",
            str(Path.home()),
            "Cookies (*.txt);;Todos (*.*)",
        )
        if not path:
            return
        try:
            raw = Path(path).read_text(encoding="utf-8", errors="ignore")
            count = save_cookies_encrypted(raw)
            self.yt.reload_auth()
            self.yt.fetch_account_profile()
            self._refresh_session_status()
            self.session_feedback_lbl.setText(
                f"Listo: {count} cookies de YouTube guardadas y cifradas con Windows DPAPI."
            )
            self.account_changed.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Error al importar cookies", str(exc))

    def _paste_cookies_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Pegar cookies de YouTube")
        dlg.resize(520, 320)
        lay = QVBoxLayout(dlg)
        lay.addWidget(
            QLabel(
                "Pega aquí el contenido de cookies.txt (Netscape) o el encabezado Cookie: de YouTube.\n"
                "Solo se conservarán cookies de .youtube.com y music.youtube.com."
            )
        )
        editor = QPlainTextEdit()
        editor.setPlaceholderText("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t...")
        lay.addWidget(editor, 1)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(dlg.reject)
        row.addWidget(cancel)
        save_btn = QPushButton("Cifrar y guardar")
        save_btn.setObjectName("AccentBtn")
        save_btn.clicked.connect(dlg.accept)
        row.addWidget(save_btn)
        lay.addLayout(row)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                count = save_cookies_encrypted(editor.toPlainText())
                self.yt.reload_auth()
                self.yt.fetch_account_profile()
                self._refresh_session_status()
                self.session_feedback_lbl.setText(
                    f"Listo: {count} cookies de YouTube cifradas con Windows DPAPI."
                )
                self.account_changed.emit()
            except Exception as exc:
                QMessageBox.warning(self, "Cookies inválidas", str(exc))

    def _on_clear_credentials(self) -> None:
        clear_credentials()
        self.yt.reload_auth()
        self._refresh_session_status()
        self.session_feedback_lbl.setText(
            "Credenciales sobrescritas y eliminadas por completo de tu PC."
        )
        self.account_changed.emit()

    # --- Tab 0: Apariencia (Paletas 3 Colores) ---

    def _build_appearance_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        tc_hdr = QHBoxLayout()
        tc_title = QLabel("Apariencia del sistema (3 colores: Base · Secundario · Terciario)")
        tc_title.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        tc_hdr.addWidget(tc_title, 1)
        cur_spec = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        self.theme_active_lbl = QLabel(cur_spec.name)
        self.theme_active_lbl.setObjectName("DeckTag")
        tc_hdr.addWidget(self.theme_active_lbl)
        lay.addLayout(tc_hdr)

        tc_hint = QLabel(
            "Elige una paleta combinada (clara u oscura) o personaliza Color 1 (Base), "
            "Color 2 (Interacción) y Color 3 (Acentos y avisos)."
        )
        tc_hint.setObjectName("MutedLabel")
        tc_hint.setWordWrap(True)
        lay.addWidget(tc_hint)

        self.theme_color_btns: dict[str, _ThemeSwatchButton] = {}

        dark_lbl = QLabel("Paletas Oscuras Combinadas")
        dark_lbl.setObjectName("SectionHeader")
        lay.addWidget(dark_lbl)
        dark_grid = QGridLayout()
        dark_grid.setContentsMargins(0, 2, 0, 2)
        dark_grid.setSpacing(8)
        dark_items = [(k, s) for k, s in THEMES.items() if not s.is_light]
        for idx, (tkey, tspec) in enumerate(dark_items):
            btn = _ThemeSwatchButton(tspec)
            btn.clicked.connect(lambda _c=False, k=tkey: self._on_theme_selected(k))
            self.theme_color_btns[tkey] = btn
            r, c = divmod(idx, 4)
            dark_grid.addWidget(btn, r, c)
        lay.addLayout(dark_grid)

        light_lbl = QLabel("Paletas Claras Combinadas")
        light_lbl.setObjectName("SectionHeader")
        lay.addWidget(light_lbl)
        light_grid = QGridLayout()
        light_grid.setContentsMargins(0, 2, 0, 2)
        light_grid.setSpacing(8)
        light_items = [(k, s) for k, s in THEMES.items() if s.is_light]
        for idx, (tkey, tspec) in enumerate(light_items):
            btn = _ThemeSwatchButton(tspec)
            btn.clicked.connect(lambda _c=False, k=tkey: self._on_theme_selected(k))
            self.theme_color_btns[tkey] = btn
            r, c = divmod(idx, 4)
            light_grid.addWidget(btn, r, c)
        lay.addLayout(light_grid)

        cust_lbl = QLabel("Personalización libre (3 Colores)")
        cust_lbl.setObjectName("SectionHeader")
        lay.addWidget(cust_lbl)

        cust_row = QHBoxLayout()
        cust_row.setSpacing(8)
        self.custom_base_btn = QPushButton("1. Base (Fondo)")
        self.custom_secondary_btn = QPushButton("2. Secundario (Botones)")
        self.custom_tertiary_btn = QPushButton("3. Terciario (Acentos)")
        for btn, attr, title in (
            (self.custom_base_btn, "custom_theme_base", "Elige Color 1: Base / Fondo general"),
            (self.custom_secondary_btn, "custom_theme_secondary", "Elige Color 2: Secundario / Botones"),
            (self.custom_tertiary_btn, "custom_theme_tertiary", "Elige Color 3: Terciario / Avisos y etiquetas"),
        ):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(32)
            btn.clicked.connect(
                lambda _c=False, a=attr, t=title: self._pick_custom_theme_color(a, t)
            )
            cust_row.addWidget(btn, 1)

        self.custom_apply_btn = QPushButton("Usar")
        self.custom_apply_btn.setObjectName("PillBtn")
        self.custom_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_apply_btn.clicked.connect(lambda: self._on_theme_selected("custom"))
        cust_row.addWidget(self.custom_apply_btn)

        self.custom_reset_btn = QPushButton("Reset")
        self.custom_reset_btn.setObjectName("PillBtn")
        self.custom_reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_reset_btn.clicked.connect(self._reset_custom_theme_colors)
        cust_row.addWidget(self.custom_reset_btn)
        lay.addLayout(cust_row)

        self._refresh_theme_swatches()
        lay.addStretch()
        return _scroll_wrap(w)

    # --- Tab 5: Sistema, Pruebas y Motor ---

    def _build_system_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        win_title = QLabel("Comportamiento en Windows")
        win_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(win_title)

        self.startup_check = QCheckBox("Abrir SwiftPlay al iniciar Windows (en YouTube)")
        self.startup_check.setChecked(is_startup_enabled() or self.cfg.start_with_windows)
        self.startup_check.toggled.connect(self._on_startup_toggled)
        lay.addWidget(self.startup_check)

        self.tray_check = QCheckBox(
            "Minimizar a la bandeja del reloj al cerrar (X) para seguir escuchando"
        )
        self.tray_check.setChecked(self.cfg.minimize_to_tray)
        self.tray_check.toggled.connect(self._on_tray_toggled)
        lay.addWidget(self.tray_check)

        lay.addWidget(_make_section_line())

        test_title = QLabel("Instancia de prueba aislada (WatchParty / Chats)")
        test_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(test_title)

        test_desc = QLabel(
            "Abre una segunda ventana independiente (--profile test) con su propio código WatchParty y sesión temporal "
            "para probar salas, mensajes y transmisiones sin afectar tu perfil principal."
        )
        test_desc.setObjectName("MutedLabel")
        test_desc.setWordWrap(True)
        lay.addWidget(test_desc)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.launch_test_instance_btn = QPushButton("Abrir instancia de prueba")
        self.launch_test_instance_btn.setObjectName("AccentBtn")
        self.launch_test_instance_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.launch_test_instance_btn.clicked.connect(self._on_launch_test_instance)
        test_row.addWidget(self.launch_test_instance_btn)

        self.test_instance_feedback_lbl = QLabel("")
        self.test_instance_feedback_lbl.setObjectName("MutedLabel")
        self.test_instance_feedback_lbl.setWordWrap(True)
        test_row.addWidget(self.test_instance_feedback_lbl, 1)
        lay.addLayout(test_row)

        lay.addWidget(_make_section_line())

        mem_title = QLabel("Memoria y motor de reproducción")
        mem_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(mem_title)

        ram_lay = QHBoxLayout()
        ram_lay.setContentsMargins(0, 2, 0, 2)
        self.ram_lbl = QLabel("RAM activa: -- MB  ·  Privada: -- MB")
        self.ram_lbl.setStyleSheet("font-size: 13.5px; font-weight: 600;")
        ram_lay.addWidget(self.ram_lbl)
        ram_lay.addStretch()
        self.open_ram_log_btn = QPushButton("Abrir log de RAM")
        self.open_ram_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_ram_log_btn.setToolTip(f"Abrir {RAM_LOG_PATH}")
        self.open_ram_log_btn.clicked.connect(self._on_open_ram_log_clicked)
        ram_lay.addWidget(self.open_ram_log_btn)
        self.trim_ram_btn = QPushButton("Liberar memoria")
        self.trim_ram_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trim_ram_btn.clicked.connect(self._on_trim_memory_clicked)
        ram_lay.addWidget(self.trim_ram_btn)
        lay.addLayout(ram_lay)

        ram_path_lbl = QLabel(f"Registro histórico de RAM: {RAM_LOG_PATH}")
        ram_path_lbl.setObjectName("MutedLabel")
        ram_path_lbl.setWordWrap(True)
        lay.addWidget(ram_path_lbl)

        motor_row = QHBoxLayout()
        try:
            ver = pkg_version("yt-dlp")
        except PackageNotFoundError:
            ver = "desconocida"
        self.motor_ver_lbl = QLabel(f"Motor yt-dlp actual: {ver}")
        self.motor_ver_lbl.setObjectName("MutedLabel")
        motor_row.addWidget(self.motor_ver_lbl, 1)

        self.update_motor_btn = QPushButton("Actualizar motor (yt-dlp)")
        self.update_motor_btn.setObjectName("AccentBtn")
        self.update_motor_btn.clicked.connect(self._on_update_motor)
        motor_row.addWidget(self.update_motor_btn)
        lay.addLayout(motor_row)

        self.motor_log_lbl = QLabel("")
        self.motor_log_lbl.setObjectName("MutedLabel")
        self.motor_log_lbl.setWordWrap(True)
        lay.addWidget(self.motor_log_lbl)

        lay.addStretch()
        return _scroll_wrap(w)

    def _on_launch_test_instance(self) -> None:
        from swiftplay.main import build_test_instance_command

        target_profile = (
            "test2"
            if (IS_ISOLATED_PROFILE and PROFILE_NAME.lower() == "test")
            else "test"
        )
        cmd = build_test_instance_command(profile_name=target_profile, initial_page="watchparty")
        flags = 0
        if sys.platform == "win32":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
            )
        try:
            subprocess.Popen(
                cmd,
                cwd=str(APP_ROOT),
                creationflags=flags,
                close_fds=True,
                env=os.environ.copy(),
            )
            self.test_instance_feedback_lbl.setText(
                f"Instancia de prueba (--profile {target_profile}) iniciada en una ventana aparte."
            )
        except Exception as exc:
            self.test_instance_feedback_lbl.setText(f"No se pudo abrir la instancia: {exc}")

    def _refresh_custom_color_swatches(self) -> None:
        if not hasattr(self, "custom_base_btn"):
            return
        cur_is_custom = self.cfg.theme == "custom"
        for btn, attr, label in (
            (self.custom_base_btn, "custom_theme_base", "1. Base"),
            (self.custom_secondary_btn, "custom_theme_secondary", "2. Sec."),
            (self.custom_tertiary_btn, "custom_theme_tertiary", "3. Terc."),
        ):
            hx = normalize_hex_color(getattr(self.cfg, attr, "#111318"))
            c = QColor(hx)
            lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255.0
            fg = "#0B0C0E" if lum > 0.55 else "#F8FAFC"
            btn.setText(f"{label}: {hx}")
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hx}; color: {fg}; "
                f"border: 1px solid rgba(128,128,128,110); border-radius: 9px; "
                "padding: 5px 8px; font-size: 11.5px; font-weight: 700; }}"
            )
        if hasattr(self, "custom_apply_btn"):
            self.custom_apply_btn.setProperty("active", "true" if cur_is_custom else "false")
            self.custom_apply_btn.style().unpolish(self.custom_apply_btn)
            self.custom_apply_btn.style().polish(self.custom_apply_btn)

    def _pick_custom_theme_color(self, attr: str, title: str) -> None:
        cur_hex = normalize_hex_color(getattr(self.cfg, attr, "#111318"))
        self._picking_color = True
        try:
            chosen = QColorDialog.getColor(QColor(cur_hex), self, title)
        finally:
            self._picking_color = False
        if not chosen.isValid():
            return
        setattr(self.cfg, attr, chosen.name().upper())
        self._on_theme_selected("custom")

    def _reset_custom_theme_colors(self) -> None:
        self.cfg.custom_theme_base = "#111318"
        self.cfg.custom_theme_secondary = "#6366F1"
        self.cfg.custom_theme_tertiary = "#F59E0B"
        self._on_theme_selected("custom")

    def _refresh_theme_swatches(self) -> None:
        cur = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        if hasattr(self, "theme_active_lbl"):
            self.theme_active_lbl.setText(cur.name)
        for tkey, btn in getattr(self, "theme_color_btns", {}).items():
            btn.set_selected(tkey == cur.key)
        self._refresh_custom_color_swatches()

    def _on_theme_selected(self, theme_key: str) -> None:
        spec = get_theme(
            theme_key,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        self.cfg.theme = spec.key
        save_config(self.cfg)
        self._refresh_theme_swatches()
        apply_windows_dark_titlebar(int(self.winId()), spec.base, is_light=spec.is_light)
        self.theme_changed.emit(spec.key)

    def on_theme_applied(self, theme_key: str) -> None:
        spec = get_theme(
            theme_key,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        self._refresh_theme_swatches()
        self._refresh_notify_color_swatches()
        apply_windows_dark_titlebar(int(self.winId()), spec.base, is_light=spec.is_light)
        self._refresh_session_status()
        for test_btn in getattr(self, "discord_sound_test_btns", {}).values():
            test_btn.setIcon(render_icon("play", spec.text, 11))

    def _on_tab_fade_step(self, val: object) -> None:
        w = self._tab_fade_target
        if w is None:
            return
        eff = w.graphicsEffect()
        if isinstance(eff, QGraphicsOpacityEffect):
            eff.setOpacity(max(0.0, min(1.0, float(val))))

    def _on_tab_fade_finished(self) -> None:
        w = self._tab_fade_target
        self._tab_fade_target = None
        if w is not None:
            try:
                w.setGraphicsEffect(None)
            except RuntimeError:
                pass

    def _stop_tab_fade(self) -> None:
        try:
            self._tab_fade_anim.stop()
        except RuntimeError:
            pass
        if self._tab_fade_target is not None:
            try:
                self._tab_fade_target.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._tab_fade_target = None

    def _on_tab_changed(self, _index: int) -> None:
        # Cambio 100% instantáneo (0 ms) sin QGraphicsOpacityEffect.
        self._stop_tab_fade()

    # --- Tab 3: Discord y Avisos (Overlay + Notificaciones + Sonidos + Canales) ---

    def _build_discord_ux_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        ui_title = QLabel("Interfaz y Overlay flotante (Discord + WatchParty)")
        ui_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(ui_title)

        self.discord_show_locked_check = QCheckBox("Mostrar canales de voz sin permiso")
        self.discord_show_locked_check.setChecked(self.cfg.discord_show_locked_channels)
        self.discord_show_locked_check.toggled.connect(self._on_show_locked_channels_toggled)
        lay.addWidget(self.discord_show_locked_check)

        ov_row = QHBoxLayout()
        ov_row.setSpacing(10)
        ov_lbl = QLabel("Overlay flotante:")
        ov_row.addWidget(ov_lbl)
        self.discord_overlay_mode_combo = QComboBox()
        self.discord_overlay_mode_combo.addItem("Sin overlay", "off")
        self.discord_overlay_mode_combo.addItem("Simple (estado / ojito WatchParty)", "status")
        self.discord_overlay_mode_combo.addItem("Extendido (personas + íconos)", "full")
        ov_idx = self.discord_overlay_mode_combo.findData(self.cfg.discord_overlay_mode)
        self.discord_overlay_mode_combo.setCurrentIndex(max(0, ov_idx))
        self.discord_overlay_mode_combo.currentIndexChanged.connect(
            self._on_discord_overlay_mode_changed
        )
        ov_row.addWidget(self.discord_overlay_mode_combo, 1)
        lay.addLayout(ov_row)

        op_row = QHBoxLayout()
        op_row.setSpacing(10)
        op_lbl = QLabel("Opacidad del overlay:")
        op_lbl.setObjectName("MutedLabel")
        op_row.addWidget(op_lbl)

        self.discord_overlay_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.discord_overlay_opacity_slider.setRange(10, 100)
        self.discord_overlay_opacity_slider.setSingleStep(5)
        self.discord_overlay_opacity_slider.setPageStep(10)
        self.discord_overlay_opacity_slider.setValue(self.cfg.discord_overlay_opacity)
        self.discord_overlay_opacity_slider.setEnabled(self.cfg.discord_overlay_mode != "off")
        self.discord_overlay_opacity_slider.valueChanged.connect(
            self._on_discord_overlay_opacity_changed
        )
        op_row.addWidget(self.discord_overlay_opacity_slider, 1)

        self.discord_overlay_opacity_lbl = QLabel(f"{self.cfg.discord_overlay_opacity}%")
        self.discord_overlay_opacity_lbl.setFixedWidth(40)
        self.discord_overlay_opacity_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        op_row.addWidget(self.discord_overlay_opacity_lbl)
        lay.addLayout(op_row)

        pos_row = QHBoxLayout()
        pos_row.setSpacing(8)
        pos_lbl = QLabel("Posición en pantalla:")
        pos_lbl.setObjectName("MutedLabel")
        pos_row.addWidget(pos_lbl)
        pos_row.addStretch(1)

        self.discord_overlay_move_btn = QPushButton("Mover posición")
        self.discord_overlay_move_btn.setObjectName("PillBtn")
        self.discord_overlay_move_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_overlay_move_btn.setEnabled(self.cfg.discord_overlay_mode != "off")
        self.discord_overlay_move_btn.setToolTip(
            "Cierra Ajustes temporalmente para arrastrar el overlay donde quieras en tu pantalla"
        )
        self.discord_overlay_move_btn.clicked.connect(self._on_discord_overlay_move_clicked)
        pos_row.addWidget(self.discord_overlay_move_btn)

        self.discord_overlay_reset_pos_btn = QPushButton("Restablecer posición")
        self.discord_overlay_reset_pos_btn.setObjectName("PillBtn")
        self.discord_overlay_reset_pos_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_overlay_reset_pos_btn.setEnabled(self.cfg.discord_overlay_mode != "off")
        self.discord_overlay_reset_pos_btn.setToolTip("Volver a la esquina superior izquierda por defecto")
        self.discord_overlay_reset_pos_btn.clicked.connect(self._on_discord_overlay_reset_pos_clicked)
        pos_row.addWidget(self.discord_overlay_reset_pos_btn)
        lay.addLayout(pos_row)

        lay.addWidget(_make_section_line())

        notif_title = QLabel("Notificaciones y Sonidos")
        notif_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(notif_title)

        self.discord_notify_chat_check = QCheckBox(
            "Mostrar notificaciones estilo Discord y avisos para DMs y canales con campana"
        )
        self.discord_notify_chat_check.setChecked(self.cfg.discord_notify_chat_enabled)
        self.discord_notify_chat_check.toggled.connect(self._on_notify_chat_toggled)
        lay.addWidget(self.discord_notify_chat_check)

        color_row = QHBoxLayout()
        color_row.setSpacing(8)
        color_lbl = QLabel("Color de notificaciones:")
        color_lbl.setObjectName("MutedLabel")
        color_row.addWidget(color_lbl)

        self.discord_notify_color_btns: dict[str, QPushButton] = {}
        for ckey, cspec in NOTIFICATION_COLORS.items():
            sw = QPushButton()
            sw.setFixedSize(22, 22)
            sw.setToolTip(cspec.name)
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.clicked.connect(lambda _c=False, k=ckey: self._on_notify_color_selected(k))
            self.discord_notify_color_btns[ckey] = sw
            color_row.addWidget(sw)

        self.discord_notify_theme_btn = QPushButton("Color 3 paleta")
        self.discord_notify_theme_btn.setObjectName("PillBtn")
        self.discord_notify_theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_notify_theme_btn.setToolTip("Usar automáticamente el Color 3 (Terciario) de tu paleta activa")
        self.discord_notify_theme_btn.clicked.connect(lambda: self._on_notify_color_selected("theme"))
        color_row.addWidget(self.discord_notify_theme_btn)
        self._refresh_notify_color_swatches()

        color_row.addStretch()
        self.discord_notify_preview_btn = QPushButton("Probar")
        self.discord_notify_preview_btn.setObjectName("PillBtn")
        self.discord_notify_preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_notify_preview_btn.setToolTip("Mostrar una notificación de prueba abajo a la derecha")
        self.discord_notify_preview_btn.clicked.connect(self.discord_notify_preview_requested.emit)
        color_row.addWidget(self.discord_notify_preview_btn)
        lay.addLayout(color_row)

        notify_row = QHBoxLayout()
        notify_row.setSpacing(8)
        self.discord_notify_summary_lbl = QLabel()
        self.discord_notify_summary_lbl.setObjectName("MutedLabel")
        self._refresh_notify_summary()
        notify_row.addWidget(self.discord_notify_summary_lbl, 1)

        self.discord_mute_all_ch_btn = QPushButton("Silenciar todos")
        self.discord_mute_all_ch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_mute_all_ch_btn.setEnabled(bool(self.cfg.discord_notify_channels))
        self.discord_mute_all_ch_btn.clicked.connect(self._on_clear_notify_channels)
        notify_row.addWidget(self.discord_mute_all_ch_btn)
        lay.addLayout(notify_row)

        self._discord_sounds_expanded = False
        self.discord_sounds_toggle_btn = QPushButton()
        self.discord_sounds_toggle_btn.setObjectName("NavBtn")
        self.discord_sounds_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_sounds_toggle_btn.setToolTip(
            "Expandir o contraer el volumen individual de cada sonido de Discord"
        )
        self.discord_sounds_toggle_btn.clicked.connect(self._toggle_discord_sounds_section)
        lay.addWidget(self.discord_sounds_toggle_btn)

        self.discord_sounds_body = QWidget()
        self.discord_sounds_body.setVisible(False)
        sb_lay = QVBoxLayout(self.discord_sounds_body)
        sb_lay.setContentsMargins(6, 2, 6, 4)
        sb_lay.setSpacing(7)

        self.discord_sounds_enabled_check = QCheckBox(
            "Activar sonidos de Discord (voz y notificaciones)"
        )
        self.discord_sounds_enabled_check.setChecked(self.cfg.discord_sounds_enabled)
        self.discord_sounds_enabled_check.toggled.connect(
            self._on_discord_sounds_enabled_toggled
        )
        sb_lay.addWidget(self.discord_sounds_enabled_check)

        pack_row = QHBoxLayout()
        pack_row.setSpacing(10)
        pack_lbl = QLabel("Estilo de sonido:")
        pack_lbl.setObjectName("MutedLabel")
        pack_row.addWidget(pack_lbl)
        self.discord_sound_pack_combo = QComboBox()
        for pack_id, pack_label in SOUND_PACKS:
            self.discord_sound_pack_combo.addItem(pack_label, pack_id)
        pk_idx = self.discord_sound_pack_combo.findData(self.cfg.discord_sound_pack)
        self.discord_sound_pack_combo.setCurrentIndex(max(0, pk_idx))
        self.discord_sound_pack_combo.currentIndexChanged.connect(
            self._on_discord_sound_pack_changed
        )
        pack_row.addWidget(self.discord_sound_pack_combo, 1)
        sb_lay.addLayout(pack_row)

        hint_lbl = QLabel("Ajusta cada evento (0% lo silencia) · Pulsa reproducir para probar:")
        hint_lbl.setObjectName("MutedLabel")
        sb_lay.addWidget(hint_lbl)

        self.discord_sound_sliders: dict[str, QSlider] = {}
        self.discord_sound_val_lbls: dict[str, QLabel] = {}
        self.discord_sound_test_btns: dict[str, QPushButton] = {}
        _init_pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        for ev_id, ev_label, ev_def in SOUND_EVENTS:
            vol_val = int(self.cfg.discord_sound_volumes.get(ev_id, ev_def))
            ev_row = QHBoxLayout()
            ev_row.setSpacing(8)
            nm_lbl = QLabel(ev_label)
            nm_lbl.setFixedWidth(165)
            ev_row.addWidget(nm_lbl)

            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 100)
            sl.setSingleStep(5)
            sl.setPageStep(10)
            sl.setValue(vol_val)
            sl.setEnabled(self.cfg.discord_sounds_enabled)
            sl.valueChanged.connect(
                lambda val, k=ev_id: self._on_discord_sound_volume_changed(k, val)
            )
            ev_row.addWidget(sl, 1)

            val_lbl = QLabel("Off" if vol_val == 0 else f"{vol_val}%")
            val_lbl.setFixedWidth(38)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ev_row.addWidget(val_lbl)

            test_btn = QPushButton()
            test_btn.setObjectName("IconBtn")
            test_btn.setFixedSize(26, 26)
            test_btn.setIcon(render_icon("play", _init_pal.text, 11))
            test_btn.setToolTip(f"Probar sonido: {ev_label}")
            test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            test_btn.clicked.connect(lambda _c=False, k=ev_id: self._on_test_discord_sound(k))
            ev_row.addWidget(test_btn)

            sb_lay.addLayout(ev_row)
            self.discord_sound_sliders[ev_id] = sl
            self.discord_sound_val_lbls[ev_id] = val_lbl
            self.discord_sound_test_btns[ev_id] = test_btn

        reset_row = QHBoxLayout()
        reset_row.addStretch()
        self.discord_sounds_reset_btn = QPushButton("Restablecer volúmenes")
        self.discord_sounds_reset_btn.setObjectName("PillBtn")
        self.discord_sounds_reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_sounds_reset_btn.clicked.connect(self._on_reset_discord_sounds)
        reset_row.addWidget(self.discord_sounds_reset_btn)
        sb_lay.addLayout(reset_row)

        lay.addWidget(self.discord_sounds_body)
        self._refresh_sounds_toggle_header()

        lay.addWidget(_make_section_line())

        hc_hdr = QHBoxLayout()
        hc_hdr.setSpacing(8)
        hc_title = QLabel("Canales ocultos de Discord (voz y texto)")
        hc_title.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        hc_hdr.addWidget(hc_title, 1)

        self.discord_unhide_all_btn = QPushButton("Mostrar todos")
        self.discord_unhide_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_unhide_all_btn.clicked.connect(self._on_unhide_all_channels)
        hc_hdr.addWidget(self.discord_unhide_all_btn)
        lay.addLayout(hc_hdr)

        hc_desc = QLabel(
            "Los canales ocultos no se mostrarán hasta que los reactives aquí. "
            "También puedes hacer clic derecho en cualquier canal de Discord → 'Ocultar este canal siempre'."
        )
        hc_desc.setObjectName("MutedLabel")
        hc_desc.setWordWrap(True)
        lay.addWidget(hc_desc)

        add_hide_row = QHBoxLayout()
        add_hide_row.setSpacing(8)
        self.discord_hide_combo = QComboBox()
        self.discord_hide_combo.setToolTip("Elige un canal de voz o texto para ocultarlo siempre")
        add_hide_row.addWidget(self.discord_hide_combo, 1)

        self.discord_hide_btn = QPushButton("Ocultar canal")
        self.discord_hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_hide_btn.clicked.connect(self._on_hide_channel_from_combo)
        add_hide_row.addWidget(self.discord_hide_btn)
        lay.addLayout(add_hide_row)

        hidden_box = QWidget()
        self.discord_hidden_list_lay = QVBoxLayout(hidden_box)
        self.discord_hidden_list_lay.setContentsMargins(0, 2, 0, 0)
        self.discord_hidden_list_lay.setSpacing(5)
        lay.addWidget(hidden_box)

        lay.addWidget(_make_section_line())

        ac_hdr = QHBoxLayout()
        ac_hdr.setSpacing(8)
        ac_title = QLabel("Destinos automáticos de transmisión (pantalla compartida)")
        ac_title.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        ac_hdr.addWidget(ac_title, 1)

        self.discord_clear_auto_share_btn = QPushButton("Quitar todos")
        self.discord_clear_auto_share_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_clear_auto_share_btn.clicked.connect(self._on_clear_auto_share_targets)
        ac_hdr.addWidget(self.discord_clear_auto_share_btn)
        lay.addLayout(ac_hdr)

        ac_desc = QLabel(
            "Mientras tengas canales #texto o @DMs aquí, SwiftPlay enviará el enlace siempre al iniciar una transmisión (por diálogo o atajo)."
        )
        ac_desc.setObjectName("MutedLabel")
        ac_desc.setWordWrap(True)
        lay.addWidget(ac_desc)

        add_share_row = QHBoxLayout()
        add_share_row.setSpacing(8)
        self.discord_auto_share_combo = QComboBox()
        self.discord_auto_share_combo.setToolTip(
            "Elige un canal #texto o @DM para enviar el enlace automáticamente siempre"
        )
        add_share_row.addWidget(self.discord_auto_share_combo, 1)

        self.discord_add_auto_share_btn = QPushButton("Agregar destino")
        self.discord_add_auto_share_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_add_auto_share_btn.clicked.connect(self._on_add_auto_share_target)
        add_share_row.addWidget(self.discord_add_auto_share_btn)
        lay.addLayout(add_share_row)

        auto_share_box = QWidget()
        self.discord_auto_share_list_lay = QVBoxLayout(auto_share_box)
        self.discord_auto_share_list_lay.setContentsMargins(0, 2, 0, 0)
        self.discord_auto_share_list_lay.setSpacing(5)
        lay.addWidget(auto_share_box)

        self._refresh_auto_share_ui()
        self._refresh_hidden_channels_ui()
        lay.addStretch()
        return _scroll_wrap(w)

    # --- Tab 4: Atajos globales ---

    def _build_discord_shortcuts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        title = QLabel("Atajos globales de Discord (funcionan en cualquier ventana o juego)")
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        lay.addWidget(title)

        desc = QLabel(
            "Haz clic en un campo y pulsa la combinación deseada (ej. Ctrl+Shift+M, Alt+M o F9). "
            "La opción prioritaria intercepta el atajo a nivel de teclado en Windows para no fallar al cambiar de pestaña o ventana."
        )
        desc.setObjectName("MutedLabel")
        desc.setWordWrap(True)
        lay.addWidget(desc)

        self.hotkey_mute_prio_check = QCheckBox(
            "Prioridad máxima global para silenciar micrófono (siempre activo sobre otras apps y pestañas)"
        )
        self.hotkey_mute_prio_check.setChecked(self.cfg.discord_hotkey_mute_priority)
        self.hotkey_mute_prio_check.toggled.connect(self._on_mute_priority_toggled)
        lay.addWidget(self.hotkey_mute_prio_check)

        lay.addWidget(_make_section_line())

        self._hk_edits: dict[str, _HotkeyCaptureEdit] = {}
        self._hk_status_labels: dict[str, QLabel] = {}

        rows_spec = (
            ("mute", "Silenciar / Activar micrófono (Prioritario)", "discord_hotkey_mute"),
            ("deafen", "Ensordecer / Activar audio Discord", "discord_hotkey_deafen"),
            ("hangup", "Colgar / Salir del canal de voz", "discord_hotkey_hangup"),
            ("share_start", "Compartir pantalla (última config)", "discord_hotkey_share_start"),
            ("share_stop", "Cortar transmisión de pantalla", "discord_hotkey_share_stop"),
        )
        form_lay = QVBoxLayout()
        form_lay.setContentsMargins(0, 2, 0, 2)
        form_lay.setSpacing(10)

        for key, label_txt, attr in rows_spec:
            row = QHBoxLayout()
            row.setSpacing(10)
            lbl = QLabel(label_txt)
            lbl.setMinimumWidth(235)
            row.addWidget(lbl)

            edit = _HotkeyCaptureEdit(getattr(self.cfg, attr, ""))
            edit.setFixedWidth(165)
            edit.recording_changed.connect(self.hotkey_recording_changed.emit)
            edit.hotkey_changed.connect(lambda val, k=key, a=attr: self._on_hotkey_edited(k, a, val))
            edit.invalid_hotkey.connect(self._on_hotkey_invalid)
            row.addWidget(edit)

            clr_btn = QPushButton("Limpiar")
            clr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            clr_btn.clicked.connect(lambda _c=False, k=key, a=attr, e=edit: self._clear_hotkey(k, a, e))
            row.addWidget(clr_btn)

            st_lbl = QLabel("")
            st_lbl.setObjectName("MutedLabel")
            st_lbl.setMinimumWidth(120)
            row.addWidget(st_lbl, 1)

            self._hk_edits[key] = edit
            self._hk_status_labels[key] = st_lbl
            form_lay.addLayout(row)

        lay.addLayout(form_lay)

        bottom_row = QHBoxLayout()
        reset_btn = QPushButton("Restablecer predeterminados")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self._on_reset_hotkeys)
        bottom_row.addWidget(reset_btn)
        bottom_row.addStretch()
        lay.addLayout(bottom_row)

        self.hotkey_feedback_lbl = QLabel("")
        self.hotkey_feedback_lbl.setObjectName("MutedLabel")
        self.hotkey_feedback_lbl.setWordWrap(True)
        lay.addWidget(self.hotkey_feedback_lbl)
        lay.addStretch()
        return _scroll_wrap(w)

    def _on_mute_priority_toggled(self, checked: bool) -> None:
        self.cfg.discord_hotkey_mute_priority = bool(checked)
        save_config(self.cfg)
        self.discord_hotkeys_changed.emit()

    def _on_hotkey_edited(self, _key: str, attr: str, value: str) -> None:
        setattr(self.cfg, attr, str(value or "").strip())
        save_config(self.cfg)
        self.hotkey_feedback_lbl.setText(f"Atajo actualizado: {value}")
        self.hotkey_feedback_lbl.setStyleSheet("")
        self.discord_hotkeys_changed.emit()

    def _clear_hotkey(self, _key: str, attr: str, edit: _HotkeyCaptureEdit) -> None:
        edit.setText("")
        setattr(self.cfg, attr, "")
        save_config(self.cfg)
        self.hotkey_feedback_lbl.setText("Atajo desactivado.")
        self.hotkey_feedback_lbl.setStyleSheet("")
        self.discord_hotkeys_changed.emit()

    def _on_hotkey_invalid(self, msg: str) -> None:
        pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        self.hotkey_feedback_lbl.setText(msg)
        self.hotkey_feedback_lbl.setStyleSheet(f"color: {pal.tertiary};")

    def _on_reset_hotkeys(self) -> None:
        defaults = {
            "mute": ("discord_hotkey_mute", "Ctrl+Shift+M"),
            "deafen": ("discord_hotkey_deafen", "Ctrl+Shift+D"),
            "hangup": ("discord_hotkey_hangup", "Ctrl+Shift+H"),
            "share_start": ("discord_hotkey_share_start", "Ctrl+Alt+S"),
            "share_stop": ("discord_hotkey_share_stop", "Ctrl+Alt+X"),
        }
        for key, (attr, val) in defaults.items():
            setattr(self.cfg, attr, val)
            if key in self._hk_edits:
                self._hk_edits[key].setText(val)
        self.cfg.discord_hotkey_mute_priority = True
        self.hotkey_mute_prio_check.blockSignals(True)
        self.hotkey_mute_prio_check.setChecked(True)
        self.hotkey_mute_prio_check.blockSignals(False)
        save_config(self.cfg)
        self.hotkey_feedback_lbl.setText("Atajos restablecidos a los valores predeterminados.")
        self.hotkey_feedback_lbl.setStyleSheet("")
        self.discord_hotkeys_changed.emit()

    def update_discord_hotkey_statuses(self, statuses: dict[str, str]) -> None:
        pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        labels = {
            "global_hook": ("Activo · Prioridad máxima", f"color: {pal.success}; font-weight: 600;"),
            "global_os": ("Activo · Global", f"color: {pal.accent}; font-weight: 600;"),
            "disabled": ("Desactivado", ""),
            "conflict": ("Conflicto con otra app", f"color: {pal.danger};"),
            "invalid": ("Tecla inválida", f"color: {pal.tertiary};"),
        }
        for key, st_lbl in self._hk_status_labels.items():
            raw_st = str(statuses.get(key) or "disabled")
            txt, css = labels.get(raw_st, (raw_st, ""))
            st_lbl.setText(txt)
            st_lbl.setStyleSheet(css)

    def _refresh_discord_status(self) -> None:
        has_tok = has_discord_token()
        self.discord_clear_btn.setEnabled(has_tok)
        if has_tok:
            self.discord_status_lbl.setText(
                "Token guardado y cifrado localmente con Windows DPAPI (discord_token.dpapi)."
            )
        else:
            self.discord_status_lbl.setText(
                "No hay Bot Token configurado. Pega uno abajo para habilitar Discord Voz."
            )

    def _on_save_discord_token(self) -> None:
        raw = self.discord_token_edit.text()
        try:
            save_discord_token_encrypted(raw)
        except Exception as exc:
            QMessageBox.warning(self, "Token inválido", str(exc))
            return
        self.discord_token_edit.clear()
        self._refresh_discord_status()
        self.discord_feedback_lbl.setText(
            "Bot Token cifrado y guardado con Windows DPAPI correctamente."
        )
        self.discord_token_changed.emit()

    def _on_clear_discord_token(self) -> None:
        clear_discord_token()
        self.discord_token_edit.clear()
        self._refresh_discord_status()
        self.discord_feedback_lbl.setText(
            "Bot Token sobrescrito y eliminado por completo de tu PC."
        )
        self.discord_token_changed.emit()

    def _on_show_locked_channels_toggled(self, checked: bool) -> None:
        self.cfg.discord_show_locked_channels = bool(checked)
        save_config(self.cfg)
        self.discord_ui_settings_changed.emit()

    def _on_discord_overlay_mode_changed(self, _idx: int) -> None:
        mode = str(self.discord_overlay_mode_combo.currentData() or "status")
        if mode not in ("off", "status", "full"):
            mode = "status"
        self.cfg.discord_overlay_mode = mode
        self.cfg.discord_overlay_enabled = mode != "off"
        enabled = mode != "off"
        self.discord_overlay_opacity_slider.setEnabled(enabled)
        self.discord_overlay_move_btn.setEnabled(enabled)
        self.discord_overlay_reset_pos_btn.setEnabled(enabled)
        save_config(self.cfg)
        self.discord_overlay_settings_changed.emit()
        if enabled:
            self.discord_overlay_preview_requested.emit(self.cfg.discord_overlay_opacity)

    def _on_discord_overlay_move_clicked(self) -> None:
        self.discord_overlay_edit_requested.emit()
        self.accept()

    def _on_discord_overlay_reset_pos_clicked(self) -> None:
        self.cfg.discord_overlay_x = None
        self.cfg.discord_overlay_y = None
        save_config(self.cfg)
        self.discord_overlay_settings_changed.emit()
        if self.cfg.discord_overlay_mode != "off":
            self.discord_overlay_preview_requested.emit(self.cfg.discord_overlay_opacity)

    def _on_discord_overlay_opacity_changed(self, value: int) -> None:
        val = max(10, min(100, int(value)))
        self.discord_overlay_opacity_lbl.setText(f"{val}%")
        self.cfg.discord_overlay_opacity = val
        save_config(self.cfg)
        self.discord_overlay_settings_changed.emit()
        self.discord_overlay_preview_requested.emit(val)

    def _refresh_sounds_toggle_header(self) -> None:
        arrow = "▾" if self._discord_sounds_expanded else "▸"
        state = "Activos" if self.cfg.discord_sounds_enabled else "Desactivados"
        pack_label = "Ultra-sutil" if self.cfg.discord_sound_pack == "minimal" else "Suave"
        self.discord_sounds_toggle_btn.setText(
            f"{arrow}  Sonidos de Discord · {state} ({pack_label})"
        )

    def _toggle_discord_sounds_section(self) -> None:
        self._discord_sounds_expanded = not self._discord_sounds_expanded
        self._refresh_sounds_toggle_header()
        body = self.discord_sounds_body
        if self._sounds_accordion_anim is None:
            anim = QPropertyAnimation(body, b"maximumHeight", self)
            anim.setDuration(160)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(self._on_sounds_accordion_finished)
            self._sounds_accordion_anim = anim
        self._sounds_accordion_anim.stop()
        if self._discord_sounds_expanded:
            body.setVisible(True)
            body.setMaximumHeight(16777215)
            target_h = max(120, body.sizeHint().height())
            body.setMaximumHeight(0)
            self._sounds_accordion_anim.setStartValue(0)
            self._sounds_accordion_anim.setEndValue(target_h)
            self._sounds_accordion_anim.start()
        else:
            cur_h = max(0, body.height())
            if cur_h <= 0:
                body.setVisible(False)
                body.setMaximumHeight(16777215)
            else:
                self._sounds_accordion_anim.setStartValue(cur_h)
                self._sounds_accordion_anim.setEndValue(0)
                self._sounds_accordion_anim.start()

    def _on_sounds_accordion_finished(self) -> None:
        if self._discord_sounds_expanded:
            self.discord_sounds_body.setMaximumHeight(16777215)
        else:
            self.discord_sounds_body.setVisible(False)
            self.discord_sounds_body.setMaximumHeight(16777215)

    def _on_discord_sounds_enabled_toggled(self, checked: bool) -> None:
        on = bool(checked)
        self.cfg.discord_sounds_enabled = on
        for sl in self.discord_sound_sliders.values():
            sl.setEnabled(on)
        save_config(self.cfg)
        self._refresh_sounds_toggle_header()

    def _on_discord_sound_pack_changed(self, _idx: int) -> None:
        pack = str(self.discord_sound_pack_combo.currentData() or "soft")
        self.cfg.discord_sound_pack = pack if pack in ("soft", "minimal") else "soft"
        save_config(self.cfg)
        self._refresh_sounds_toggle_header()

    def _on_discord_sound_volume_changed(self, event_id: str, value: int) -> None:
        val = max(0, min(100, int(value)))
        lbl = self.discord_sound_val_lbls.get(event_id)
        if lbl is not None:
            lbl.setText("Off" if val == 0 else f"{val}%")
        self.cfg.discord_sound_volumes[event_id] = val
        save_config(self.cfg)

    def _on_test_discord_sound(self, event_id: str) -> None:
        self.discord_sound_preview_requested.emit(event_id)

    def _on_reset_discord_sounds(self) -> None:
        for ev_id, def_val in DEFAULT_DISCORD_SOUND_VOLUMES.items():
            sl = self.discord_sound_sliders.get(ev_id)
            if sl is not None:
                sl.setValue(def_val)
            else:
                self.cfg.discord_sound_volumes[ev_id] = def_val
        save_config(self.cfg)

    def _refresh_notify_summary(self) -> None:
        cnt = len(self.cfg.discord_notify_channels)
        self.discord_notify_summary_lbl.setText(f"Canales con aviso activo: {cnt}")
        if hasattr(self, "discord_mute_all_ch_btn"):
            self.discord_mute_all_ch_btn.setEnabled(cnt > 0)

    def _on_notify_chat_toggled(self, checked: bool) -> None:
        self.cfg.discord_notify_chat_enabled = bool(checked)
        save_config(self.cfg)
        self.discord_ui_settings_changed.emit()

    def _refresh_notify_color_swatches(self) -> None:
        pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        cur = get_notification_color(self.cfg.discord_notify_color, palette=pal).key
        for ckey, btn in getattr(self, "discord_notify_color_btns", {}).items():
            cspec = NOTIFICATION_COLORS[ckey]
            is_sel = ckey == cur
            border_css = (
                f"2px solid {pal.text}" if is_sel else f"1px solid {pal.border_bright}"
            )
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {cspec.badge_bg}; border: {border_css}; "
                f"border-radius: 11px; padding: 0px; }}"
                f"QPushButton:hover {{ border: 2px solid {cspec.hover_border}; }}"
            )
        if hasattr(self, "discord_notify_theme_btn"):
            self.discord_notify_theme_btn.setProperty("active", "true" if cur == "theme" else "false")
            self.discord_notify_theme_btn.style().unpolish(self.discord_notify_theme_btn)
            self.discord_notify_theme_btn.style().polish(self.discord_notify_theme_btn)

    def _on_notify_color_selected(self, color_key: str) -> None:
        pal = get_theme(
            self.cfg.theme,
            custom_base=self.cfg.custom_theme_base,
            custom_secondary=self.cfg.custom_theme_secondary,
            custom_tertiary=self.cfg.custom_theme_tertiary,
        )
        spec = get_notification_color(color_key, palette=pal)
        self.cfg.discord_notify_color = spec.key
        save_config(self.cfg)
        self._refresh_notify_color_swatches()
        self.discord_notify_color_changed.emit(spec.key)

    def _on_clear_notify_channels(self) -> None:
        self.cfg.discord_notify_channels = []
        save_config(self.cfg)
        self._refresh_notify_summary()
        self.discord_ui_settings_changed.emit()

    def _refresh_hidden_channels_ui(self) -> None:
        if not hasattr(self, "discord_hidden_list_lay"):
            return
        while self.discord_hidden_list_lay.count() > 0:
            item = self.discord_hidden_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        hidden_ids = list(self.cfg.discord_hidden_channels)
        hidden_set = set(hidden_ids)
        label_by_id: dict[str, str] = dict(self.cfg.discord_hidden_channel_names)
        for cid, lbl in self._discord_channels:
            if cid and lbl:
                label_by_id.setdefault(cid, lbl)

        self.discord_hide_combo.clear()
        for cid, lbl in self._discord_channels:
            if cid and cid not in hidden_set:
                self.discord_hide_combo.addItem(lbl, cid)
        if self.discord_hide_combo.count() == 0:
            self.discord_hide_combo.addItem("Conecta Discord para listar más canales", "")
            self.discord_hide_btn.setEnabled(False)
        else:
            self.discord_hide_btn.setEnabled(True)

        self.discord_unhide_all_btn.setEnabled(len(hidden_ids) > 0)
        if not hidden_ids:
            empty_lbl = QLabel("No tienes canales ocultos actualmente.")
            empty_lbl.setObjectName("MutedLabel")
            self.discord_hidden_list_lay.addWidget(empty_lbl)
            return

        for cid in hidden_ids:
            row = QFrame()
            row.setObjectName("DiscordChannelRow")
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(10, 5, 8, 5)
            r_lay.setSpacing(8)
            disp = label_by_id.get(cid) or f"Canal {cid}"
            lbl = QLabel(disp)
            lbl.setWordWrap(False)
            r_lay.addWidget(lbl, 1)

            show_btn = QPushButton("Mostrar")
            show_btn.setObjectName("PillBtn")
            show_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            show_btn.clicked.connect(lambda _c=False, ch_id=cid: self._on_unhide_channel(ch_id))
            r_lay.addWidget(show_btn)
            self.discord_hidden_list_lay.addWidget(row)

    def _on_hide_channel_from_combo(self) -> None:
        cid = str(self.discord_hide_combo.currentData() or "").strip()
        if not cid:
            return
        label = str(self.discord_hide_combo.currentText() or "").strip()
        if cid not in self.cfg.discord_hidden_channels:
            self.cfg.discord_hidden_channels = list(self.cfg.discord_hidden_channels) + [cid]
        if label:
            names = dict(self.cfg.discord_hidden_channel_names)
            names[cid] = label
            self.cfg.discord_hidden_channel_names = names
        save_config(self.cfg)
        self._refresh_hidden_channels_ui()
        self.discord_ui_settings_changed.emit()

    def _on_unhide_channel(self, channel_id: str) -> None:
        cid = str(channel_id or "").strip()
        if not cid:
            return
        self.cfg.discord_hidden_channels = [
            x for x in self.cfg.discord_hidden_channels if x != cid
        ]
        names = dict(self.cfg.discord_hidden_channel_names)
        names.pop(cid, None)
        self.cfg.discord_hidden_channel_names = names
        save_config(self.cfg)
        self._refresh_hidden_channels_ui()
        self.discord_ui_settings_changed.emit()

    def _on_unhide_all_channels(self) -> None:
        if not self.cfg.discord_hidden_channels and not self.cfg.discord_hidden_channel_names:
            return
        self.cfg.discord_hidden_channels = []
        self.cfg.discord_hidden_channel_names = {}
        save_config(self.cfg)
        self._refresh_hidden_channels_ui()
        self.discord_ui_settings_changed.emit()

    def _refresh_auto_share_ui(self) -> None:
        if not hasattr(self, "discord_auto_share_list_lay"):
            return
        while self.discord_auto_share_list_lay.count() > 0:
            item = self.discord_auto_share_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        active_keys = list(self.cfg.discord_share_auto_targets)
        active_set = set(active_keys)
        label_by_key: dict[str, str] = dict(self.cfg.discord_share_auto_target_names)
        for key, lbl in self._discord_share_targets:
            if key and lbl:
                label_by_key.setdefault(key, lbl)

        self.discord_auto_share_combo.clear()
        for key, lbl in self._discord_share_targets:
            if key and key not in active_set:
                self.discord_auto_share_combo.addItem(lbl, key)
        if self.discord_auto_share_combo.count() == 0:
            self.discord_auto_share_combo.addItem("Conecta Discord para listar canales o DMs", "")
            self.discord_add_auto_share_btn.setEnabled(False)
        else:
            self.discord_add_auto_share_btn.setEnabled(True)

        self.discord_clear_auto_share_btn.setEnabled(len(active_keys) > 0)
        if not active_keys:
            empty_lbl = QLabel("Sin destinos automáticos configurados (solo presencia nativa SwiftPlay).")
            empty_lbl.setObjectName("MutedLabel")
            self.discord_auto_share_list_lay.addWidget(empty_lbl)
            return

        for key in active_keys:
            row = QFrame()
            row.setObjectName("DiscordChannelRow")
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(10, 5, 8, 5)
            r_lay.setSpacing(8)
            disp = label_by_key.get(key) or key
            lbl = QLabel(disp)
            lbl.setWordWrap(False)
            r_lay.addWidget(lbl, 1)

            rm_btn = QPushButton("Quitar")
            rm_btn.setObjectName("PillBtn")
            rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rm_btn.clicked.connect(lambda _c=False, tkey=key: self._on_remove_auto_share_target(tkey))
            r_lay.addWidget(rm_btn)
            self.discord_auto_share_list_lay.addWidget(row)

    def _on_add_auto_share_target(self) -> None:
        key = str(self.discord_auto_share_combo.currentData() or "").strip()
        if not key:
            return
        label = str(self.discord_auto_share_combo.currentText() or "").strip()
        if key not in self.cfg.discord_share_auto_targets:
            self.cfg.discord_share_auto_targets = list(self.cfg.discord_share_auto_targets) + [key]
        if label:
            names = dict(self.cfg.discord_share_auto_target_names)
            names[key] = label
            self.cfg.discord_share_auto_target_names = names
        save_config(self.cfg)
        self._refresh_auto_share_ui()

    def _on_remove_auto_share_target(self, target_key: str) -> None:
        key = str(target_key or "").strip()
        if not key:
            return
        self.cfg.discord_share_auto_targets = [
            x for x in self.cfg.discord_share_auto_targets if x != key
        ]
        names = dict(self.cfg.discord_share_auto_target_names)
        names.pop(key, None)
        self.cfg.discord_share_auto_target_names = names
        save_config(self.cfg)
        self._refresh_auto_share_ui()

    def _on_clear_auto_share_targets(self) -> None:
        if not self.cfg.discord_share_auto_targets and not self.cfg.discord_share_auto_target_names:
            return
        self.cfg.discord_share_auto_targets = []
        self.cfg.discord_share_auto_target_names = {}
        save_config(self.cfg)
        self._refresh_auto_share_ui()

    def _on_startup_toggled(self, checked: bool) -> None:
        try:
            set_startup_enabled(checked)
            self.cfg.start_with_windows = checked
            save_config(self.cfg)
        except Exception as exc:
            QMessageBox.warning(self, "Inicio con Windows", str(exc))

    def _on_tray_toggled(self, checked: bool) -> None:
        self.cfg.minimize_to_tray = checked
        save_config(self.cfg)

    def _on_trim_memory_clicked(self) -> None:
        self.trim_memory_requested.emit()
        QTimer.singleShot(150, self._refresh_ram_label)

    def _on_open_ram_log_clicked(self) -> None:
        try:
            if not RAM_LOG_PATH.exists():
                ws, priv = get_process_memory_mb()
                RamLogger(RAM_LOG_PATH).log_sample(
                    "manual_open",
                    gui_ws_mb=ws,
                    gui_priv_mb=priv,
                )
            if sys.platform == "win32":
                os.startfile(str(RAM_LOG_PATH))  # noqa: S606
        except Exception as exc:
            QMessageBox.warning(self, "Log de RAM", str(exc))

    def _refresh_ram_label(self) -> None:
        ws, priv = get_process_memory_mb()
        self.ram_lbl.setText(f"RAM activa: {ws:.1f} MB  ·  Privada: {priv:.1f} MB")

    def _on_update_motor(self) -> None:
        self.update_motor_btn.setEnabled(False)
        self.motor_log_lbl.setText("Actualizando yt-dlp con uv...")
        task = _UpdateMotorTask(self.yt)
        self._active_tasks.add(task.signals)
        task.signals.finished.connect(
            lambda ok, msg, sig=task.signals: self._on_update_motor_done(sig, ok, msg)
        )
        self._pool.start(task)

    def _on_update_motor_done(self, sig: _WorkerSignals, ok: bool, msg: str) -> None:
        self._active_tasks.discard(sig)
        self.update_motor_btn.setEnabled(True)
        self.motor_log_lbl.setText(msg)
        if ok:
            self.motor_ver_lbl.setText(
                "Motor yt-dlp actualizado (reinicia la app para aplicar en memoria)."
            )

    def _cleanup_dialog(self) -> None:
        self._stop_tab_fade()
        if self._sounds_accordion_anim is not None:
            try:
                self._sounds_accordion_anim.stop()
            except RuntimeError:
                pass
        if hasattr(self, "_outside_filter"):
            self._outside_filter.uninstall()
        self.hotkey_recording_changed.emit(False)
        self._ram_timer.stop()
        if self._login_cancel is not None:
            self._login_cancel.set()
        self._pool.clear()
        if self._thumb_cache is not None and self._avatar_connected:
            self._avatar_connected = False
            try:
                self._thumb_cache.ready.disconnect(self._on_avatar_ready)
            except Exception:
                pass

    def done(self, result: int) -> None:
        self._cleanup_dialog()
        super().done(result)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._cleanup_dialog()
        super().closeEvent(event)

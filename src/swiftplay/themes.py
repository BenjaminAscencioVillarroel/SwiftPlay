"""Motor de temas de 3 colores (Base, Secundario, Terciario) + QSS limpio de SwiftPlay."""

from __future__ import annotations

import ctypes
import re
import sys
from dataclasses import dataclass

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def normalize_hex_color(value: str, fallback: str = "#111318") -> str:
    raw = str(value or "").strip()
    if raw and not raw.startswith("#") and len(raw) == 6:
        raw = "#" + raw
    if _HEX_RE.match(raw):
        return raw.upper()
    fb = str(fallback or "#111318").strip()
    return fb.upper() if _HEX_RE.match(fb) else "#111318"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = normalize_hex_color(hex_color).lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r))))
    gi = max(0, min(255, int(round(g))))
    bi = max(0, min(255, int(round(b))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _mix_hex(hex_a: str, hex_b: str, t: float) -> str:
    ratio = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_to_rgb(hex_a)
    r2, g2, b2 = _hex_to_rgb(hex_b)
    return _rgb_to_hex(
        r1 + (r2 - r1) * ratio,
        g1 + (g2 - g1) * ratio,
        b1 + (b2 - b1) * ratio,
    )


def _relative_luminance(hex_color: str) -> float:
    r8, g8, b8 = _hex_to_rgb(hex_color)
    channels = []
    for c in (r8 / 255.0, g8 / 255.0, b8 / 255.0):
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast_text(bg_hex: str) -> str:
    return "#0B0C0E" if _relative_luminance(bg_hex) > 0.42 else "#F8FAFC"


def _hex_to_rgba(hex_color: str, alpha: int) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r}, {g}, {b}, {max(0, min(255, int(alpha)))})"


@dataclass(frozen=True)
class ThemePalette:
    key: str
    name: str
    base: str
    surface1: str
    surface2: str
    border: str
    border_bright: str
    text: str
    text2: str
    accent: str
    accent_hover: str
    accent_text: str
    surface_hover: str = "#212630"
    active_bg: str = "#2D3647"
    active_hover: str = "#384358"
    accent_grad_top: str = "#323B4D"
    accent_grad_bot: str = "#252C3A"
    accent_hover_top: str = "#3E4A60"
    accent_hover_bot: str = "#2E3749"
    accent_pressed: str = "#1F2531"
    play_grad_top: str = "#EAEEF4"
    play_grad_bot: str = "#C2C9D4"
    play_hover_top: str = "#F6F8FB"
    play_hover_bot: str = "#D3D9E3"
    play_border: str = "#F2F4F8"
    play_pressed: str = "#AEB7C4"
    row_hover: str = "#24272F"
    # Sistema semántico de 3 colores (Color 3 = tertiary) + soporte claro/oscuro
    tertiary: str = "#8B5CF6"
    tertiary_hover: str = "#A78BFA"
    tertiary_text: str = "#FFFFFF"
    is_light: bool = False
    active_text: str = ""
    subtle_fill: str = "rgba(255, 255, 255, 10)"
    subtle_fill_hover: str = "rgba(255, 255, 255, 18)"
    subtle_border: str = "rgba(255, 255, 255, 18)"
    divider: str = "rgba(255, 255, 255, 14)"
    track_bg: str = "rgba(255, 255, 255, 26)"
    scroll_handle: str = "rgba(255, 255, 255, 26)"
    scroll_handle_hover: str = "rgba(255, 255, 255, 58)"
    success: str = "#22C55E"
    success_bg: str = "#16221B"
    success_border: str = "#2F6F52"
    danger: str = "#F87171"
    danger_bg: str = "#2A1B20"
    danger_border: str = "#7F1D1D"


@dataclass(frozen=True)
class NotifyColorSpec:
    key: str
    name: str
    badge_bg: str
    border: str
    hover_border: str
    tint_rgba: str
    hover_tint_rgba: str
    badge_text: str


def build_custom_palette(
    base_hex: str,
    secondary_hex: str,
    tertiary_hex: str,
    *,
    key: str = "custom",
    name: str = "Personalizado",
) -> ThemePalette:
    """Construye una paleta completa clara u oscura a partir de 3 colores (Base, Secundario, Terciario)."""
    base = normalize_hex_color(base_hex, "#111318")
    sec = normalize_hex_color(secondary_hex, "#6366F1")
    ter = normalize_hex_color(tertiary_hex, "#F59E0B")
    is_light = _relative_luminance(base) > 0.42

    if is_light:
        if _relative_luminance(base) > 0.88:
            surface1 = _mix_hex(base, "#0F172A", 0.045)
            surface2 = _mix_hex(base, "#0F172A", 0.095)
        else:
            surface1 = _mix_hex(base, "#FFFFFF", 0.55)
            surface2 = _mix_hex(base, "#0F172A", 0.065)
        if len({base, surface1, surface2}) < 3:
            surface1 = _mix_hex(base, "#0F172A", 0.05)
            surface2 = _mix_hex(base, "#0F172A", 0.11)
        surface_hover = _mix_hex(surface2, "#0F172A", 0.065)
        row_hover = _mix_hex(base, "#0F172A", 0.075)
        border = _mix_hex(base, "#0F172A", 0.14)
        border_bright = _mix_hex(base, "#0F172A", 0.28)
        text = "#111827"
        text2 = "#4B5563"
        active_bg = _mix_hex(base, sec, 0.19)
        if active_bg in (base, surface1, surface2):
            active_bg = _mix_hex(base, sec, 0.26)
        active_hover = _mix_hex(base, sec, 0.28)
        active_text = _contrast_text(active_bg)
        accent_hover = _mix_hex(sec, "#000000", 0.14)
        accent_text = _contrast_text(sec)
        accent_grad_top = sec
        accent_grad_bot = _mix_hex(sec, "#000000", 0.12)
        accent_hover_top = _mix_hex(sec, "#FFFFFF", 0.10)
        accent_hover_bot = sec
        accent_pressed = _mix_hex(sec, "#000000", 0.22)
        play_grad_top = _mix_hex(sec, "#FFFFFF", 0.12)
        play_grad_bot = sec
        play_hover_top = _mix_hex(sec, "#FFFFFF", 0.24)
        play_hover_bot = _mix_hex(sec, "#FFFFFF", 0.08)
        play_border = _mix_hex(sec, "#000000", 0.16)
        play_pressed = _mix_hex(sec, "#000000", 0.22)
        subtle_fill = "rgba(15, 23, 42, 10)"
        subtle_fill_hover = "rgba(15, 23, 42, 20)"
        subtle_border = "rgba(15, 23, 42, 22)"
        divider = "rgba(15, 23, 42, 18)"
        track_bg = "rgba(15, 23, 42, 26)"
        scroll_handle = "rgba(15, 23, 42, 34)"
        scroll_handle_hover = "rgba(15, 23, 42, 72)"
        success = "#15803D"
        success_bg = "#DCFCE7"
        success_border = "#86EFAC"
        danger = "#DC2626"
        danger_bg = "#FEE2E2"
        danger_border = "#FCA5A5"
    else:
        surface1 = _mix_hex(base, "#FFFFFF", 0.045)
        surface2 = _mix_hex(base, "#FFFFFF", 0.095)
        surface_hover = _mix_hex(base, "#FFFFFF", 0.14)
        row_hover = _mix_hex(base, "#FFFFFF", 0.12)
        border = _mix_hex(base, "#FFFFFF", 0.16)
        border_bright = _mix_hex(base, "#FFFFFF", 0.28)
        text = "#F3F5F8"
        text2 = _mix_hex(base, "#E2E8F0", 0.62)
        active_bg = _mix_hex(base, sec, 0.28)
        if active_bg in (base, surface1, surface2):
            active_bg = _mix_hex(base, sec, 0.36)
        active_hover = _mix_hex(base, sec, 0.38)
        active_text = _contrast_text(active_bg)
        accent_hover = _mix_hex(sec, "#FFFFFF", 0.22)
        accent_text = _contrast_text(sec)
        accent_grad_top = _mix_hex(base, sec, 0.36)
        accent_grad_bot = _mix_hex(base, sec, 0.24)
        accent_hover_top = _mix_hex(base, sec, 0.46)
        accent_hover_bot = _mix_hex(base, sec, 0.32)
        accent_pressed = _mix_hex(base, sec, 0.18)
        play_grad_top = _mix_hex(sec, "#FFFFFF", 0.35)
        play_grad_bot = sec
        play_hover_top = _mix_hex(sec, "#FFFFFF", 0.50)
        play_hover_bot = _mix_hex(sec, "#FFFFFF", 0.20)
        play_border = _mix_hex(sec, "#FFFFFF", 0.65)
        play_pressed = _mix_hex(sec, "#000000", 0.18)
        subtle_fill = "rgba(255, 255, 255, 10)"
        subtle_fill_hover = "rgba(255, 255, 255, 20)"
        subtle_border = "rgba(255, 255, 255, 18)"
        divider = "rgba(255, 255, 255, 14)"
        track_bg = "rgba(255, 255, 255, 26)"
        scroll_handle = "rgba(255, 255, 255, 28)"
        scroll_handle_hover = "rgba(255, 255, 255, 62)"
        success = "#34D399"
        success_bg = "#13261E"
        success_border = "#2F6F52"
        danger = "#F87171"
        danger_bg = "#2B181C"
        danger_border = "#7F1D1D"

    tertiary_hover = _mix_hex(ter, "#000000" if is_light else "#FFFFFF", 0.18)
    tertiary_text = _contrast_text(ter)

    return ThemePalette(
        key=key,
        name=name,
        base=base,
        surface1=surface1,
        surface2=surface2,
        border=border,
        border_bright=border_bright,
        text=text,
        text2=text2,
        accent=sec,
        accent_hover=accent_hover,
        accent_text=accent_text,
        surface_hover=surface_hover,
        active_bg=active_bg,
        active_hover=active_hover,
        accent_grad_top=accent_grad_top,
        accent_grad_bot=accent_grad_bot,
        accent_hover_top=accent_hover_top,
        accent_hover_bot=accent_hover_bot,
        accent_pressed=accent_pressed,
        play_grad_top=play_grad_top,
        play_grad_bot=play_grad_bot,
        play_hover_top=play_hover_top,
        play_hover_bot=play_hover_bot,
        play_border=play_border,
        play_pressed=play_pressed,
        row_hover=row_hover,
        tertiary=ter,
        tertiary_hover=tertiary_hover,
        tertiary_text=tertiary_text,
        is_light=is_light,
        active_text=active_text,
        subtle_fill=subtle_fill,
        subtle_fill_hover=subtle_fill_hover,
        subtle_border=subtle_border,
        divider=divider,
        track_bg=track_bg,
        scroll_handle=scroll_handle,
        scroll_handle_hover=scroll_handle_hover,
        success=success,
        success_bg=success_bg,
        success_border=success_border,
        danger=danger,
        danger_bg=danger_bg,
        danger_border=danger_border,
    )


THEMES: dict[str, ThemePalette] = {
    # Clásica predeterminada (mantiene tokens exactos Grafito + Plateado Mate + Acento Violeta)
    "matte_silver": ThemePalette(
        key="matte_silver",
        name="Grafito Plata",
        base="#0B0C0E",
        surface1="#121418",
        surface2="#1A1E26",
        border="#262B36",
        border_bright="#3B4252",
        text="#F1F3F6",
        text2="#9299A8",
        accent="#CFD5DF",
        accent_hover="#E4E8EE",
        accent_text="#0B0C0E",
        surface_hover="#212630",
        active_bg="#2D3647",
        active_hover="#384358",
        accent_grad_top="#323B4D",
        accent_grad_bot="#252C3A",
        accent_hover_top="#3E4A60",
        accent_hover_bot="#2E3749",
        accent_pressed="#1F2531",
        play_grad_top="#EAEEF4",
        play_grad_bot="#C2C9D4",
        play_hover_top="#F6F8FB",
        play_hover_bot="#D3D9E3",
        play_border="#F2F4F8",
        play_pressed="#AEB7C4",
        row_hover="#24272F",
        tertiary="#8B5CF6",
        tertiary_hover="#A78BFA",
        tertiary_text="#FFFFFF",
        is_light=False,
        active_text="#F1F3F6",
    ),
    # Oscuras combinadas (3 tonos distintos que armonizan entre sí)
    "obsidian_amber": build_custom_palette(
        "#0D0F14", "#6366F1", "#F59E0B", key="obsidian_amber", name="Obsidiana Ámbar"
    ),
    "nordic_aurora": build_custom_palette(
        "#0E1525", "#38BDF8", "#FB7185", key="nordic_aurora", name="Aurora Nórdica"
    ),
    "espresso_mint": build_custom_palette(
        "#14110F", "#F59E0B", "#34D399", key="espresso_mint", name="Expreso Menta"
    ),
    "midnight_coral": build_custom_palette(
        "#0B1020", "#FB7185", "#2DD4BF", key="midnight_coral", name="Medianoche Coral"
    ),
    "carbon_emerald": build_custom_palette(
        "#0E1212", "#34D399", "#A78BFA", key="carbon_emerald", name="Carbón Esmeralda"
    ),
    "velvet_sunset": build_custom_palette(
        "#130F1A", "#A78BFA", "#FB923C", key="velvet_sunset", name="Terciopelo Solar"
    ),
    "rose_sakura": build_custom_palette(
        "#120E14", "#F472B6", "#FBBF24", key="rose_sakura", name="Sakura & Oro"
    ),
    # Claras combinadas (3 tonos distintos pensados para lectura limpia)
    "paper_cobalt": build_custom_palette(
        "#F5F2EB", "#2563EB", "#EA580C", key="paper_cobalt", name="Papel Cobalto"
    ),
    "snow_emerald": build_custom_palette(
        "#F8FAFC", "#0F766E", "#D97706", key="snow_emerald", name="Nieve Esmeralda"
    ),
    "sand_forest": build_custom_palette(
        "#F3EDE2", "#15803D", "#E11D48", key="sand_forest", name="Arena Bosque"
    ),
    "cloud_indigo": build_custom_palette(
        "#F2F4F8", "#4F46E5", "#DB2777", key="cloud_indigo", name="Nube Índigo"
    ),
    "mist_ocean": build_custom_palette(
        "#EEF4F8", "#0284C7", "#059669", key="mist_ocean", name="Bruma Océano"
    ),
    "latte_plum": build_custom_palette(
        "#F9F4EE", "#7C3AED", "#0D9488", key="latte_plum", name="Latte Ciruela"
    ),
}

LEGACY_THEME_MAP: dict[str, str] = {
    "amethyst_velvet": "velvet_sunset",
    "sapphire_ocean": "nordic_aurora",
    "emerald_forest": "carbon_emerald",
    "crimson_ruby": "midnight_coral",
    "amber_gold": "espresso_mint",
    "arctic_cyan": "nordic_aurora",
    "sunset_coral": "velvet_sunset",
    "indigo_nebula": "obsidian_amber",
    "matcha_sage": "carbon_emerald",
    "magenta_orchid": "rose_sakura",
}

NOTIFICATION_COLORS: dict[str, NotifyColorSpec] = {
    "purple": NotifyColorSpec(
        key="purple",
        name="Morado",
        badge_bg="#8B5CF6",
        border="#A78BFA",
        hover_border="#C4B5FD",
        tint_rgba="rgba(139, 92, 246, 40)",
        hover_tint_rgba="rgba(139, 92, 246, 62)",
        badge_text="#FFFFFF",
    ),
    "indigo": NotifyColorSpec(
        key="indigo",
        name="Índigo",
        badge_bg="#6366F1",
        border="#818CF8",
        hover_border="#A5B4FC",
        tint_rgba="rgba(99, 102, 241, 40)",
        hover_tint_rgba="rgba(99, 102, 241, 62)",
        badge_text="#FFFFFF",
    ),
    "blue": NotifyColorSpec(
        key="blue",
        name="Azul",
        badge_bg="#3B82F6",
        border="#60A5FA",
        hover_border="#93C5FD",
        tint_rgba="rgba(59, 130, 246, 36)",
        hover_tint_rgba="rgba(59, 130, 246, 56)",
        badge_text="#FFFFFF",
    ),
    "pink": NotifyColorSpec(
        key="pink",
        name="Rosa",
        badge_bg="#EC4899",
        border="#F472B6",
        hover_border="#F9A8D4",
        tint_rgba="rgba(236, 72, 153, 38)",
        hover_tint_rgba="rgba(236, 72, 153, 58)",
        badge_text="#FFFFFF",
    ),
    "emerald": NotifyColorSpec(
        key="emerald",
        name="Esmeralda",
        badge_bg="#10B981",
        border="#34D399",
        hover_border="#6EE7B7",
        tint_rgba="rgba(16, 185, 129, 36)",
        hover_tint_rgba="rgba(16, 185, 129, 56)",
        badge_text="#0B0C0E",
    ),
    "amber": NotifyColorSpec(
        key="amber",
        name="Ámbar",
        badge_bg="#F59E0B",
        border="#FBBF24",
        hover_border="#FDE68A",
        tint_rgba="rgba(245, 158, 11, 36)",
        hover_tint_rgba="rgba(245, 158, 11, 56)",
        badge_text="#0B0C0E",
    ),
    "silver": NotifyColorSpec(
        key="silver",
        name="Plateado",
        badge_bg="#CFD5DF",
        border="#E4E8EE",
        hover_border="#FFFFFF",
        tint_rgba="rgba(207, 213, 223, 32)",
        hover_tint_rgba="rgba(207, 213, 223, 50)",
        badge_text="#0B0C0E",
    ),
}


def get_notification_color(
    color_key: str = "purple", palette: ThemePalette | None = None
) -> NotifyColorSpec:
    key = str(color_key or "").strip().lower()
    if key == "theme" and palette is not None:
        return NotifyColorSpec(
            key="theme",
            name="Color 3 (Paleta)",
            badge_bg=palette.tertiary,
            border=palette.tertiary,
            hover_border=palette.tertiary_hover,
            tint_rgba=_hex_to_rgba(palette.tertiary, 38),
            hover_tint_rgba=_hex_to_rgba(palette.tertiary, 60),
            badge_text=palette.tertiary_text,
        )
    return NOTIFICATION_COLORS.get(key, NOTIFICATION_COLORS["purple"])


def get_theme(
    theme_key: str = "matte_silver",
    *,
    custom_base: str = "",
    custom_secondary: str = "",
    custom_tertiary: str = "",
) -> ThemePalette:
    key = str(theme_key or "").strip().lower()
    if key == "custom":
        return build_custom_palette(
            custom_base or "#111318",
            custom_secondary or "#6366F1",
            custom_tertiary or "#F59E0B",
            key="custom",
            name="Personalizado",
        )
    key = LEGACY_THEME_MAP.get(key, key)
    return THEMES.get(key, THEMES["matte_silver"])


def build_stylesheet(
    theme_key: str = "matte_silver",
    notify_color: str = "purple",
    *,
    custom_base: str = "",
    custom_secondary: str = "",
    custom_tertiary: str = "",
) -> str:
    p = get_theme(
        theme_key,
        custom_base=custom_base,
        custom_secondary=custom_secondary,
        custom_tertiary=custom_tertiary,
    )
    nc = get_notification_color(notify_color, palette=p)
    active_txt = p.active_text or p.text
    accent_btn_txt = p.accent_text if p.is_light else p.text
    fs_bg_rgba = _hex_to_rgba(p.surface1, 224)
    hud_bg_rgba = _hex_to_rgba(p.surface1, 228)
    fs_border_rgba = _hex_to_rgba(p.accent, 68)
    hud_border_rgba = _hex_to_rgba(p.accent, 76)
    menu_sel_border = _hex_to_rgba(p.accent, 120)
    tag_bg_rgba = _hex_to_rgba(p.tertiary, 34 if not p.is_light else 26)
    live_bg_rgba = _hex_to_rgba(p.danger, 30)
    live_hover_rgba = _hex_to_rgba(p.danger, 54)
    live_border_rgba = _hex_to_rgba(p.danger, 95)
    unread_txt = p.text if p.is_light else "#FFFFFF"
    return f"""
    QWidget {{
        background-color: {p.base};
        color: {p.text};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
        selection-background-color: {p.active_bg};
        selection-color: {active_txt};
    }}

    QLabel {{
        background-color: transparent;
    }}

    QTextBrowser {{
        selection-background-color: {p.active_hover};
        selection-color: {active_txt};
    }}

    QSlider {{
        background-color: transparent;
    }}

    QMainWindow, QDialog {{
        background-color: {p.base};
    }}

    QFrame#Sidebar {{
        background-color: {p.surface1};
        border-right: 1px solid {p.divider};
    }}

    QScrollArea#SidebarScroll,
    QScrollArea#TransparentScroll,
    QWidget#SidebarViewport,
    QWidget#SidebarNavContainer,
    QWidget#TransparentBox {{
        background-color: transparent;
        border: none;
    }}

    QLabel#BrandTitle {{
        font-size: 16px;
        font-weight: 700;
        color: {p.text};
        letter-spacing: 0.4px;
    }}

    QLabel#SectionHeader {{
        color: {p.text2};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1.3px;
        padding: 8px 10px 2px 10px;
    }}

    QLabel#ViewTitle, QLabel#PageTitle {{
        font-size: 21px;
        font-weight: 700;
        letter-spacing: -0.2px;
        color: {p.text};
    }}

    QLabel#MutedLabel {{
        color: {p.text2};
        font-size: 12px;
    }}

    QLabel#DeckTag {{
        background-color: {tag_bg_rgba};
        color: {p.tertiary};
        border: none;
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 9px;
        font-weight: 700;
        letter-spacing: 0.7px;
    }}

    QPushButton#NavBtn {{
        background-color: transparent;
        color: {p.text2};
        border: 1px solid transparent;
        border-radius: 10px;
        text-align: left;
        padding: 6px 12px;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#NavBtn:hover {{
        background-color: {p.subtle_fill};
        color: {p.text};
        border: 1px solid transparent;
    }}

    QPushButton#NavBtn[unread="true"] {{
        background-color: {nc.tint_rgba};
        color: {unread_txt};
        border: 1px solid {nc.border};
        border-radius: 10px;
        font-weight: 700;
    }}

    QPushButton#NavBtn[unread="true"]:hover {{
        background-color: {nc.hover_tint_rgba};
        border-color: {nc.hover_border};
    }}

    QPushButton#NavBtn[active="true"] {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {p.accent};
        border-radius: 10px;
        font-weight: 700;
    }}

    QPushButton#NavBtn[active="true"]:hover {{
        background-color: {p.active_hover};
        border-color: {p.accent_hover};
    }}

    QLabel#UnreadBadge {{
        background-color: {nc.badge_bg};
        color: {nc.badge_text};
        border: none;
        border-radius: 8px;
        padding: 1px 6px;
        min-width: 14px;
        font-size: 10px;
        font-weight: 700;
    }}

    QFrame#ResourceMonitorCard {{
        background-color: {p.subtle_fill};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QFrame#TopBar {{
        background-color: {p.base};
        border-bottom: 1px solid {p.divider};
    }}

    QLineEdit, QPlainTextEdit {{
        background-color: {p.surface1};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 10px;
        padding: 7px 12px;
    }}

    QLineEdit:focus, QPlainTextEdit:focus {{
        border: 1px solid {p.accent};
        background-color: {p.surface2};
    }}

    QLineEdit#SearchInput {{
        background-color: {p.surface1};
        border: 1px solid {p.subtle_border};
        border-radius: 15px;
        padding: 7px 16px;
        min-height: 22px;
        font-size: 13px;
    }}

    QLineEdit#SearchInput:focus {{
        border: 1px solid {p.accent};
        background-color: {p.surface2};
    }}

    QPushButton#SearchSubmitBtn {{
        background-color: {p.subtle_fill};
        color: {p.text};
        border: 1px solid {p.subtle_border};
        border-radius: 16px;
        padding: 0px;
    }}

    QPushButton#SearchSubmitBtn:hover {{
        background-color: {p.subtle_fill_hover};
        border-color: {p.border_bright};
    }}

    QPushButton#SearchSubmitBtn:pressed {{
        background-color: {p.surface1};
    }}

    QPushButton {{
        background-color: {p.surface2};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 10px;
        padding: 6px 12px;
        font-weight: 500;
    }}

    QPushButton:hover {{
        border-color: {p.border_bright};
        background-color: {p.surface_hover};
    }}

    QPushButton:pressed {{
        background-color: {p.surface1};
    }}

    QPushButton:checked {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {p.accent};
        font-weight: 700;
    }}

    QPushButton:checked:hover {{
        background-color: {p.active_hover};
        border-color: {p.accent_hover};
    }}

    QPushButton:disabled {{
        color: {p.text2};
        opacity: 0.55;
    }}

    QPushButton#AccentBtn {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.accent_grad_top}, stop:1 {p.accent_grad_bot});
        color: {accent_btn_txt};
        border: 1px solid {p.accent};
        border-radius: 10px;
        padding: 7px 16px;
        font-weight: 700;
    }}

    QPushButton#AccentBtn:hover {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.accent_hover_top}, stop:1 {p.accent_hover_bot});
        border-color: {p.accent_hover};
    }}

    QPushButton#AccentBtn:pressed {{
        background-color: {p.accent_pressed};
        border-color: {p.accent};
    }}

    QPushButton#PlayAccentBtn {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.play_grad_top}, stop:1 {p.play_grad_bot});
        color: {p.accent_text};
        border: 1px solid {p.play_border};
        border-radius: 16px;
        padding: 0px;
        font-weight: 700;
    }}

    QPushButton#PlayAccentBtn:hover {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.play_hover_top}, stop:1 {p.play_hover_bot});
        border-color: {p.accent_hover};
    }}

    QPushButton#PlayAccentBtn:pressed {{
        background-color: {p.play_pressed};
        border-color: {p.accent};
    }}

    QPushButton#DangerBtn {{
        background-color: transparent;
        color: {p.danger};
        border: 1px solid {p.danger_border};
        border-radius: 10px;
        padding: 7px 14px;
        font-weight: 600;
    }}

    QPushButton#DangerBtn:hover {{
        background-color: {p.danger_bg};
        border-color: {p.danger};
    }}

    QPushButton#IconBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 5px;
    }}

    QPushButton#IconBtn:hover {{
        background-color: {p.subtle_fill_hover};
        border: 1px solid {p.border};
    }}

    QPushButton#IconBtn[active="true"] {{
        background-color: {p.active_bg};
        border: 1px solid {p.accent};
        color: {active_txt};
    }}

    QPushButton#IconBtn[active="true"]:hover {{
        background-color: {p.active_hover};
        border-color: {p.accent_hover};
    }}

    QPushButton#PillBtn {{
        background-color: {p.surface1};
        color: {p.text2};
        border: 1px solid {p.border};
        border-radius: 10px;
        min-height: 18px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 500;
    }}

    QPushButton#PillBtn:hover {{
        color: {p.text};
        background-color: {p.surface2};
        border-color: {p.border_bright};
    }}

    QPushButton#PillBtn[active="true"] {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {p.accent};
        font-weight: 700;
    }}

    QPushButton#PillBtn[active="true"]:hover {{
        background-color: {p.active_hover};
        border-color: {p.accent_hover};
    }}

    QFrame#YtVideoTile, QFrame#YtMusicTile {{
        background-color: transparent;
        border: none;
    }}

    QFrame#MediaCard {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
    }}

    QFrame#MediaCard:hover {{
        background-color: {p.subtle_fill};
        border-color: {p.border};
    }}

    QFrame#MusicRow {{
        background-color: transparent;
        border: none;
        border-radius: 8px;
    }}

    QPushButton#TileMoreBtn {{
        background-color: transparent;
        border: none;
        border-radius: 11px;
        padding: 2px;
    }}

    QPushButton#TileMoreBtn:hover {{
        background-color: {p.subtle_fill_hover};
    }}

    QPushButton#ShelfNavBtn {{
        background-color: {p.subtle_fill};
        border: 1px solid {p.border};
        border-radius: 14px;
        padding: 0px;
    }}

    QPushButton#ShelfNavBtn:hover {{
        background-color: {p.surface2};
        border-color: {p.border_bright};
    }}

    QLabel#QueueTabActive {{
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 1.1px;
        padding: 6px 2px 8px 2px;
        border-bottom: 2px solid {p.accent};
        color: {p.text};
    }}

    QFrame#PlayerBar, QFrame#VideoControlsBar {{
        background-color: {p.surface1};
        border-top: 1px solid {p.divider};
    }}

    QFrame#ContinueBanner {{
        background-color: {p.subtle_fill};
        border: 1px solid {p.subtle_border};
        border-radius: 12px;
    }}

    QFrame#ContinueBanner:hover {{
        background-color: {p.subtle_fill_hover};
        border-color: {p.border_bright};
    }}

    QFrame#MiniClickArea {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 2px 6px;
    }}

    QFrame#MiniClickArea:hover {{
        background-color: {p.surface2};
        border: 1px solid {p.border};
    }}

    QFrame#MiniBarFrame {{
        background-color: {p.surface1};
        border: 1px solid {p.border_bright};
        border-radius: 12px;
    }}

    QFrame#FsOverlayFrame {{
        background-color: {fs_bg_rgba};
        border: 1px solid {fs_border_rgba};
        border-radius: 14px;
    }}

    QFrame#VolumeHudFrame {{
        background-color: {hud_bg_rgba};
        border: 1px solid {hud_border_rgba};
        border-radius: 12px;
    }}

    QProgressBar#HudProgress {{
        background-color: {p.track_bg};
        border: none;
        border-radius: 3px;
    }}

    QProgressBar#HudProgress::chunk {{
        background-color: {p.accent};
        border-radius: 3px;
    }}

    QProgressBar#HistoryProgress {{
        background-color: {p.track_bg};
        border: none;
        border-radius: 1px;
    }}

    QProgressBar#HistoryProgress::chunk {{
        background-color: {p.accent};
        border-radius: 1px;
    }}

    QFrame#ShortcutDialogFrame {{
        background-color: {p.surface2};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QLabel#ShortcutKey {{
        background-color: {p.surface1};
        color: {p.tertiary};
        border: 1px solid {p.border_bright};
        border-radius: 6px;
        padding: 3px 9px;
        font-family: "Consolas", "Segoe UI", monospace;
        font-size: 12px;
        font-weight: 700;
    }}

    QFrame#AudioOnlyBanner {{
        background-color: {p.surface1};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QComboBox {{
        background-color: {p.surface2};
        color: {p.text};
        border: 1px solid {p.subtle_border};
        border-radius: 10px;
        padding: 3px 10px;
        min-height: 22px;
    }}

    QComboBox:hover {{
        border-color: {p.border_bright};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 18px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p.surface1};
        color: {p.text};
        border: 1px solid {p.border_bright};
        border-radius: 10px;
        padding: 4px;
        selection-background-color: {p.active_bg};
        selection-color: {active_txt};
        outline: none;
    }}

    QCheckBox {{
        spacing: 8px;
        color: {p.text};
        background-color: transparent;
    }}

    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1px solid {p.border_bright};
        background-color: {p.surface1};
    }}

    QCheckBox::indicator:hover {{
        border-color: {p.accent};
    }}

    QCheckBox::indicator:checked {{
        background-color: {p.accent};
        border-color: {p.accent_hover};
    }}

    QSlider::groove:horizontal {{
        height: 3px;
        background: {p.track_bg};
        border-radius: 1px;
    }}

    QSlider::sub-page:horizontal {{
        background: {p.accent};
        border-radius: 1px;
    }}

    QSlider::handle:horizontal {{
        background: {p.accent};
        border: 1px solid {p.base};
        width: 9px;
        height: 9px;
        margin: -3px 0;
        border-radius: 5px;
    }}

    QSlider::handle:horizontal:hover {{
        background: {p.text};
        border: 1px solid {p.accent};
        width: 13px;
        height: 13px;
        margin: -5px 0;
        border-radius: 7px;
    }}

    QScrollArea {{
        border: none;
        background-color: {p.base};
    }}

    QScrollArea#SidebarScroll,
    QScrollArea#SidebarScroll > QWidget > QWidget,
    QWidget#SidebarNavContainer {{
        background-color: transparent;
        border: none;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 2px 1px;
    }}

    QScrollBar::handle:vertical {{
        background: {p.scroll_handle};
        border-radius: 3px;
        min-height: 28px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {p.scroll_handle_hover};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        height: 0px;
        background: transparent;
    }}

    QTabWidget::pane {{
        border: 1px solid {p.divider};
        border-radius: 10px;
        background-color: {p.base};
        padding: 8px;
    }}

    QTabBar::tab {{
        background-color: {p.surface1};
        color: {p.text2};
        border: 1px solid {p.border};
        border-radius: 10px;
        padding: 7px 14px;
        margin-right: 6px;
        margin-bottom: 4px;
    }}

    QTabBar::tab:hover {{
        color: {p.text};
        border-color: {p.border_bright};
    }}

    QTabBar::tab:selected {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {p.accent};
        font-weight: 700;
    }}

    QListWidget::item:selected {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {p.accent};
        border-radius: 7px;
        font-weight: 700;
    }}

    QMenu {{
        background-color: {p.surface1};
        color: {p.text};
        border: 1px solid {p.border_bright};
        border-radius: 10px;
        padding: 5px;
    }}

    QMenu::item {{
        padding: 6px 18px;
        border-radius: 7px;
    }}

    QMenu::item:selected {{
        background-color: {p.active_bg};
        color: {active_txt};
        border: 1px solid {menu_sel_border};
        font-weight: 600;
    }}

    QToolTip {{
        background-color: {p.surface2};
        color: {p.text};
        border: 1px solid {p.border_bright};
        border-radius: 8px;
        padding: 4px 8px;
    }}

    QLabel#ToastLabel {{
        background-color: {p.surface2};
        color: {p.text};
        border: 1px solid {p.tertiary};
        border-radius: 10px;
        padding: 8px 14px;
        font-weight: 500;
    }}

    QLabel#LiveBadge, QPushButton#LiveBadge {{
        background-color: {live_bg_rgba};
        color: {p.danger};
        border: 1px solid {live_border_rgba};
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 10.5px;
        font-weight: 700;
    }}

    QPushButton#LiveBadge:hover {{
        background-color: {live_hover_rgba};
        border-color: {p.danger};
    }}

    QFrame#DiscordVoiceHeader {{
        background-color: {p.surface2};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QFrame#DiscordSidebarCard {{
        background-color: {p.surface1};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QFrame#DiscordHeaderBar {{
        background-color: transparent;
        border: none;
        border-bottom: 1px solid {p.divider};
        border-radius: 0px;
    }}

    QFrame#DiscordVoiceArea {{
        background-color: {p.base};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QFrame#DiscordParticipantCard {{
        background-color: {p.surface1};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#DiscordChatCard {{
        background-color: {p.surface1};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QFrame#DiscordChatHeader {{
        background-color: transparent;
        border: none;
        border-bottom: 1px solid {p.divider};
        border-radius: 0px;
    }}

    QLineEdit#DiscordChatInput {{
        background-color: {p.base};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 9px;
        padding: 7px 12px;
    }}

    QLineEdit#DiscordChatInput:focus {{
        border-color: {p.accent};
    }}

    QFrame#DiscordDeckCard {{
        background-color: {p.surface2};
        border: 1px solid {p.border_bright};
        border-radius: 12px;
    }}

    QFrame#DiscordDeckCard QLabel,
    QFrame#DiscordDeckCard QCheckBox,
    QFrame#DiscordDeckCard QSlider {{
        background-color: transparent;
    }}

    QFrame#DiscordSidebarMiniCard {{
        background-color: {p.surface2};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#DiscordChannelRow {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
    }}

    QFrame#DiscordChannelRow:hover {{
        background-color: {p.subtle_fill};
        border-color: {p.border};
    }}

    QFrame#DiscordChannelRow[clickable="true"]:hover {{
        background-color: {p.row_hover};
        border-color: {p.border_bright};
    }}

    QFrame#DiscordChannelRow[active="true"] {{
        background-color: {p.success_bg};
        border: 1px solid {p.success_border};
    }}

    QFrame#ScreenShareLiveStrip {{
        background-color: {p.danger_bg};
        border: 1px solid {p.danger_border};
        border-radius: 10px;
    }}

    QFrame#ScreenShareBanner {{
        background-color: {p.surface2};
        border: 1px solid {p.border_bright};
        border-radius: 10px;
    }}

    QFrame#ScreenShareViewerCard {{
        background-color: {p.surface1};
        border: 1px solid {p.divider};
        border-radius: 10px;
    }}

    QLabel#ScreenShareLiveBadge, QPushButton#ScreenShareLiveBadge {{
        background-color: #DC2626;
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        padding: 1px 6px;
        font-size: 10px;
        font-weight: 700;
    }}

    QPushButton#ScreenShareLiveBadge:hover {{
        background-color: #EF4444;
        color: #FFFFFF;
    }}

    QPushButton#ScreenShareCardWatchBtn {{
        background-color: {p.danger_bg};
        color: {p.text};
        border: 1px solid {p.danger_border};
        border-radius: 8px;
        padding: 3px 9px;
        font-size: 11px;
        font-weight: 600;
    }}

    QPushButton#ScreenShareCardWatchBtn:hover {{
        background-color: #DC2626;
        color: #FFFFFF;
        border-color: #EF4444;
    }}

    QFrame#WatchPartyFriendCard {{
        background-color: transparent;
        border: none;
        border-bottom: 1px solid {p.divider};
        border-radius: 0px;
    }}

    QFrame#WatchPartyFriendCard:hover {{
        background-color: transparent;
        border-bottom: 1px solid {p.border_bright};
    }}

    QFrame#WatchPartySubCard {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 12px;
    }}

    QFrame#WatchPartySubCard:hover {{
        background-color: {p.subtle_fill};
        border-color: {p.subtle_border};
    }}

    QFrame#WatchPartyActiveBar {{
        background-color: {p.surface2};
        border: 1px solid {p.tertiary};
        border-radius: 10px;
    }}

    QFrame#WatchPartyEyeBadge {{
        background-color: {p.surface2};
        border: 1px solid {p.tertiary};
        border-radius: 10px;
    }}

    QFrame#WatchPartySidebarMiniCard {{
        background-color: {p.surface2};
        border: 1px solid {p.tertiary};
        border-radius: 10px;
    }}

    QLabel#WatchPartyCodePill {{
        background-color: {p.surface2};
        color: {p.tertiary};
        border: 1px solid {p.border_bright};
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 700;
    }}

    QLabel#WatchPartyUnreadBadge {{
        background-color: {p.tertiary};
        color: {p.tertiary_text};
        border: none;
        border-radius: 9px;
        padding: 0px 5px;
        font-size: 10px;
        font-weight: 700;
    }}

    QFrame#WatchPartyMsgSelf {{
        background-color: {p.active_bg};
        border: 1px solid {p.accent};
        border-radius: 10px;
    }}

    QFrame#WatchPartyMsgPeer {{
        background-color: {p.surface2};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}

    QFrame#SettingsSectionLine {{
        background-color: {p.divider};
        border: none;
        max-height: 1px;
    }}
    """


def _hex_to_colorref(hex_color: str) -> int:
    r, g, b = _hex_to_rgb(hex_color)
    return (b << 16) | (g << 8) | r


def apply_windows_dark_titlebar(
    hwnd: int, bg_hex: str, is_light: bool | None = None
) -> None:
    """Aplica modo claro/oscuro y color de barra de título en Windows 10/11."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        light = (_relative_luminance(bg_hex) > 0.42) if is_light is None else bool(is_light)
        dwmapi = ctypes.windll.dwmapi
        dark_mode = ctypes.c_int(0 if light else 1)
        res = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            20,
            ctypes.byref(dark_mode),
            ctypes.sizeof(dark_mode),
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                19,
                ctypes.byref(dark_mode),
                ctypes.sizeof(dark_mode),
            )
        colorref = ctypes.c_uint32(_hex_to_colorref(bg_hex))
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            35,
            ctypes.byref(colorref),
            ctypes.sizeof(colorref),
        )
        text_colorref = ctypes.c_uint32(
            _hex_to_colorref("#111827" if light else "#F1F3F6")
        )
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            36,
            ctypes.byref(text_colorref),
            ctypes.sizeof(text_colorref),
        )
    except Exception:
        pass

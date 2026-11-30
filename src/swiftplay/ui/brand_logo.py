"""Logo vectorial dinámico de SwiftPlay (auriculares + onda sonora en colores del tema)."""

from __future__ import annotations

import hashlib
import struct
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from swiftplay.themes import ThemePalette, _mix_hex, get_theme, normalize_hex_color

_ICO_SIZES: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)


def theme_icon_signature(palette: ThemePalette) -> str:
    """Firma corta estable basada en Color 1 y Color 2 del tema para invalidar caché de Windows."""
    raw = (
        f"{normalize_hex_color(palette.base, '#0B0C0E')}|"
        f"{normalize_hex_color(palette.accent, '#CFD5DF')}|"
        f"{int(bool(palette.is_light))}|v2"
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def _logo_gradient_stops(palette: ThemePalette) -> tuple[QColor, QColor, QColor]:
    """Calcula gradiente vertical sutil de Color 2 (+10% claro arriba -> -10% oscuro abajo)."""
    c2 = normalize_hex_color(palette.accent, "#6366F1")
    top_hex = _mix_hex(c2, "#FFFFFF", 0.10)
    bot_hex = _mix_hex(c2, "#000000", 0.10)
    return QColor(top_hex), QColor(c2), QColor(bot_hex)


def _circle_dot(cx: float, cy: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), r, r)
    return path


def _build_logo_glyph_path(rect: QRectF) -> QPainterPath:
    """Construye la silueta vectorial normalizada [0..100]^2 mapeada al rectángulo destino."""
    ox = rect.x()
    oy = rect.y()
    sx = rect.width() / 100.0
    sy = rect.height() / 100.0

    def pt(x: float, y: float) -> QPointF:
        return QPointF(ox + x * sx, oy + y * sy)

    # 1. Contorno exterior completo de diadema + copas simétricas
    outer = QPainterPath()
    outer.moveTo(pt(50.0, 14.0))
    # Arco derecho superior -> copa derecha exterior
    outer.cubicTo(pt(69.5, 14.0), pt(81.5, 26.5), pt(83.8, 49.0))
    outer.cubicTo(pt(85.2, 52.0), pt(90.5, 55.0), pt(91.5, 63.5))
    outer.cubicTo(pt(92.6, 73.0), pt(88.5, 86.2), pt(78.2, 86.8))
    outer.cubicTo(pt(73.5, 87.0), pt(72.5, 82.0), pt(72.8, 74.5))
    outer.cubicTo(pt(73.2, 65.0), pt(74.8, 52.0), pt(76.2, 48.0))
    # Borde interior de la diadema hacia la izquierda
    outer.cubicTo(pt(75.5, 31.5), pt(65.0, 22.8), pt(50.0, 22.8))
    outer.cubicTo(pt(35.0, 22.8), pt(24.5, 31.5), pt(23.8, 48.0))
    # Copa izquierda interior -> exterior -> diadema izquierda
    outer.cubicTo(pt(25.2, 52.0), pt(26.8, 65.0), pt(27.2, 74.5))
    outer.cubicTo(pt(27.5, 82.0), pt(26.5, 87.0), pt(21.8, 86.8))
    outer.cubicTo(pt(11.5, 86.2), pt(7.4, 73.0), pt(8.5, 63.5))
    outer.cubicTo(pt(9.5, 55.0), pt(14.8, 52.0), pt(16.2, 49.0))
    outer.cubicTo(pt(18.5, 26.5), pt(30.5, 14.0), pt(50.0, 14.0))
    outer.closeSubpath()

    # Recorte orgánico interior de copa izquierda y derecha (efecto almohadilla/crescent)
    cut_left = QPainterPath()
    cut_left.moveTo(pt(16.2, 58.5))
    cut_left.cubicTo(pt(19.6, 56.8), pt(22.2, 62.5), pt(22.2, 70.2))
    cut_left.cubicTo(pt(22.2, 77.4), pt(19.4, 80.5), pt(16.8, 78.2))
    cut_left.cubicTo(pt(14.0, 75.6), pt(12.8, 61.2), pt(16.2, 58.5))
    cut_left.closeSubpath()

    cut_right = QPainterPath()
    cut_right.moveTo(pt(83.8, 58.5))
    cut_right.cubicTo(pt(87.2, 61.2), pt(86.0, 75.6), pt(83.2, 78.2))
    cut_right.cubicTo(pt(80.6, 80.5), pt(77.8, 77.4), pt(77.8, 70.2))
    cut_right.cubicTo(pt(77.8, 62.5), pt(80.4, 56.8), pt(83.8, 58.5))
    cut_right.closeSubpath()

    glyph = outer.subtracted(cut_left).subtracted(cut_right)

    # 2. Ecualizador central + puntos asimétricos + destello horizontal
    def norm_rect(x: float, y: float, w: float, h: float) -> QPainterPath:
        p = QPainterPath()
        r = (min(w, h) * 0.5) * min(sx, sy)
        p.addRoundedRect(QRectF(ox + x * sx, oy + y * sy, w * sx, h * sy), r, r)
        return p

    # Barra izquierda + punto inferior izquierdo
    glyph = glyph.united(norm_rect(36.3, 37.0, 6.4, 36.5))
    glyph = glyph.united(_circle_dot(ox + 39.5 * sx, oy + 82.8 * sy, 3.3 * min(sx, sy)))

    # Barra central alta
    glyph = glyph.united(norm_rect(46.6, 27.5, 6.8, 58.0))

    # Barra derecha + punto superior derecho
    glyph = glyph.united(norm_rect(57.3, 44.0, 6.4, 28.5))
    glyph = glyph.united(_circle_dot(ox + 60.5 * sx, oy + 34.8 * sy, 3.3 * min(sx, sy)))

    # Pulso horizontal afilado cruzando las 3 barras
    flare = QPainterPath()
    flare.moveTo(pt(26.5, 57.5))
    flare.cubicTo(pt(34.5, 56.5), pt(38.0, 53.0), pt(50.0, 52.8))
    flare.cubicTo(pt(62.0, 53.0), pt(65.5, 56.5), pt(73.5, 57.5))
    flare.cubicTo(pt(65.5, 58.5), pt(62.0, 62.0), pt(50.0, 62.2))
    flare.cubicTo(pt(38.0, 62.0), pt(34.5, 58.5), pt(26.5, 57.5))
    flare.closeSubpath()
    glyph = glyph.united(flare)
    return glyph


def render_brand_image(
    palette: ThemePalette,
    size: int = 256,
    *,
    circular_bg: bool = True,
) -> QImage:
    """Renderiza el logo vectorial como QImage nítido (circular con Color 1 o silueta limpia)."""
    px = max(16, int(size))
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    top_c, mid_c, bot_c = _logo_gradient_stops(palette)

    if circular_bg:
        margin = max(1.0, px * 0.02)
        diam = float(px) - 2.0 * margin
        circle_rect = QRectF(margin, margin, diam, diam)

        bg_base = QColor(normalize_hex_color(palette.base, "#0B0C0E"))
        bg_glow = QColor(normalize_hex_color(palette.surface1, palette.base))
        bg_grad = QRadialGradient(QPointF(px * 0.5, px * 0.34), diam * 0.65)
        bg_grad.setColorAt(0.0, bg_glow)
        bg_grad.setColorAt(1.0, bg_base)

        rim_grad = QLinearGradient(QPointF(px * 0.5, margin), QPointF(px * 0.5, px - margin))
        rim_top = QColor(top_c)
        rim_top.setAlpha(64)
        rim_bot = QColor(bot_c)
        rim_bot.setAlpha(54)
        rim_grad.setColorAt(0.0, rim_top)
        rim_grad.setColorAt(1.0, rim_bot)

        rim_w = max(1.0, px * 0.012)
        p.setBrush(bg_grad)
        p.setPen(QPen(rim_grad, rim_w))
        p.drawEllipse(circle_rect.adjusted(rim_w * 0.5, rim_w * 0.5, -rim_w * 0.5, -rim_w * 0.5))

        glyph_side = diam * 0.94
        gx = (float(px) - glyph_side) * 0.5
        gy = (float(px) - glyph_side) * 0.5 - px * 0.015
        glyph_rect = QRectF(gx, gy, glyph_side, glyph_side)
    else:
        glyph_side = float(px) * 1.14
        gx = (float(px) - glyph_side) * 0.5
        gy = (float(px) - glyph_side) * 0.5
        glyph_rect = QRectF(gx, gy, glyph_side, glyph_side)

    grad = QLinearGradient(
        QPointF(glyph_rect.center().x(), glyph_rect.top() + glyph_rect.height() * 0.14),
        QPointF(glyph_rect.center().x(), glyph_rect.bottom() - glyph_rect.height() * 0.12),
    )
    grad.setColorAt(0.0, top_c)
    grad.setColorAt(0.50, mid_c)
    grad.setColorAt(1.0, bot_c)

    glyph_path = _build_logo_glyph_path(glyph_rect)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawPath(glyph_path)
    p.end()
    return img


@lru_cache(maxsize=64)
def _cached_brand_pixmap(
    base_hex: str,
    accent_hex: str,
    tertiary_hex: str,
    is_light: bool,
    size: int,
    circular_bg: bool,
    dpr: float,
) -> QPixmap:
    pal = ThemePalette(
        key="_ico",
        name="_ico",
        base=base_hex,
        surface1=_mix_hex(base_hex, "#000000" if is_light else "#FFFFFF", 0.05),
        surface2=base_hex,
        border=base_hex,
        border_bright=base_hex,
        text="#111827" if is_light else "#F1F3F6",
        text2="#6B7280",
        accent=accent_hex,
        accent_hover=accent_hex,
        accent_text="#0B0C0E",
        tertiary=tertiary_hex,
        is_light=is_light,
    )
    px_size = max(16, int(round(size * dpr)))
    pm = QPixmap.fromImage(render_brand_image(pal, size=px_size, circular_bg=circular_bg))
    pm.setDevicePixelRatio(dpr)
    return pm


def render_brand_pixmap(
    palette: ThemePalette,
    size: int = 26,
    *,
    circular_bg: bool = False,
    dpr: float = 2.0,
) -> QPixmap:
    """Devuelve un QPixmap cacheado HiDPI del logo con los colores actuales del tema."""
    return _cached_brand_pixmap(
        normalize_hex_color(palette.base, "#0B0C0E"),
        normalize_hex_color(palette.accent, "#CFD5DF"),
        normalize_hex_color(palette.tertiary, "#8B5CF6"),
        bool(palette.is_light),
        int(size),
        bool(circular_bg),
        round(float(dpr), 2),
    )


@lru_cache(maxsize=32)
def _cached_brand_icon(
    base_hex: str,
    accent_hex: str,
    tertiary_hex: str,
    is_light: bool,
    circular_bg: bool,
) -> QIcon:
    pal = ThemePalette(
        key="_ico",
        name="_ico",
        base=base_hex,
        surface1=_mix_hex(base_hex, "#000000" if is_light else "#FFFFFF", 0.05),
        surface2=base_hex,
        border=base_hex,
        border_bright=base_hex,
        text="#111827" if is_light else "#F1F3F6",
        text2="#6B7280",
        accent=accent_hex,
        accent_hover=accent_hex,
        accent_text="#0B0C0E",
        tertiary=tertiary_hex,
        is_light=is_light,
    )
    icon = QIcon()
    for sz in _ICO_SIZES:
        pm = QPixmap.fromImage(render_brand_image(pal, size=sz, circular_bg=circular_bg))
        icon.addPixmap(pm)
    return icon


def render_brand_icon(palette: ThemePalette, *, circular_bg: bool = False) -> QIcon:
    """Devuelve un QIcon multi-resolución (16..256px) listo para ventana, taskbar y bandeja."""
    return _cached_brand_icon(
        normalize_hex_color(palette.base, "#0B0C0E"),
        normalize_hex_color(palette.accent, "#CFD5DF"),
        normalize_hex_color(palette.tertiary, "#8B5CF6"),
        bool(palette.is_light),
        bool(circular_bg),
    )


def build_ico_bytes(
    palette: ThemePalette,
    *,
    circular_bg: bool = True,
    sizes: tuple[int, ...] = _ICO_SIZES,
) -> bytes:
    """Empaqueta un archivo .ico PNG-comprimido multi-resolución válido para Windows."""
    png_frames: list[tuple[int, bytes]] = []
    for sz in sizes:
        img = render_brand_image(palette, size=sz, circular_bg=circular_bg)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        data = bytes(buf.data())
        buf.close()
        png_frames.append((sz, data))

    count = len(png_frames)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries: list[bytes] = []
    blobs: list[bytes] = []
    for sz, blob in png_frames:
        dim = 0 if sz >= 256 else int(sz)
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        blobs.append(blob)
        offset += len(blob)
    return header + b"".join(entries) + b"".join(blobs)


def write_theme_ico_pair(palette: ThemePalette, icons_dir: Path) -> tuple[Path, Path]:
    """Genera los .ico rotados por firma de color y limpia versiones previas."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    sig = theme_icon_signature(palette)
    desktop_ico = icons_dir / f"swiftplay_desktop_{sig}.ico"
    taskbar_ico = icons_dir / f"swiftplay_taskbar_{sig}.ico"

    if not desktop_ico.exists() or desktop_ico.stat().st_size == 0:
        tmp = desktop_ico.with_suffix(".ico.tmp")
        tmp.write_bytes(build_ico_bytes(palette, circular_bg=True))
        tmp.replace(desktop_ico)

    if not taskbar_ico.exists() or taskbar_ico.stat().st_size == 0:
        tmp = taskbar_ico.with_suffix(".ico.tmp")
        tmp.write_bytes(build_ico_bytes(palette, circular_bg=False))
        tmp.replace(taskbar_ico)

    for pattern, keep in (
        ("swiftplay_desktop_*.ico", desktop_ico.name),
        ("swiftplay_taskbar_*.ico", taskbar_ico.name),
    ):
        for old_file in icons_dir.glob(pattern):
            if old_file.name != keep:
                try:
                    old_file.unlink()
                except OSError:
                    pass

    return desktop_ico, taskbar_ico


def generate_default_repo_assets(assets_dir: Path) -> tuple[Path, Path]:
    """Regenera assets/swiftplay.ico y assets/swiftplay.png usando el tema base por defecto."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    pal = get_theme("matte_silver")
    ico_path = assets_dir / "swiftplay.ico"
    png_path = assets_dir / "swiftplay.png"
    ico_path.write_bytes(build_ico_bytes(pal, circular_bg=True))
    render_brand_image(pal, size=256, circular_bg=True).save(str(png_path), "PNG")
    return ico_path, png_path


class BrandBannerWidget(QWidget):
    """Banner SwiftPlay en barra lateral con borde 10px, fondo translúcido Color 2 y letras Color 1/2."""

    clicked = Signal()

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._hovered = False
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("SwiftPlay — Volver a Inicio")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def update_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def stop_animations(self) -> None:
        pass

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

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    @staticmethod
    def _build_text_path(rect: QRectF, text: str = "SwiftPlay") -> QPainterPath:
        font = QFont("Segoe UI")
        px = max(12.0, rect.height() * 0.62)
        max_w = rect.width() * 0.84
        font.setPixelSize(int(round(px)))
        font.setWeight(QFont.Weight.Black)
        font.setItalic(True)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.45)
        fm = QFontMetricsF(font)
        adv = fm.horizontalAdvance(text)
        if adv > max_w and adv > 0:
            px = max(11.0, px * (max_w / adv))
            font.setPixelSize(int(round(px)))
            fm = QFontMetricsF(font)
            adv = fm.horizontalAdvance(text)
        bx = rect.center().x() - adv * 0.5
        by = rect.center().y() + (fm.ascent() - fm.descent()) * 0.5 - 0.5
        tp = QPainterPath()
        tp.addText(QPointF(bx, by), font, text)
        return tp

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        w = float(self.width())
        h = float(self.height())
        if w <= 16.0 or h <= 16.0:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        pal = self._palette
        c1 = normalize_hex_color(pal.base, "#0B0C0E")
        c2 = normalize_hex_color(pal.accent, "#6366F1")
        hov = self._hovered

        pill_rect = QRectF(1.0, 2.0, max(20.0, w - 2.0), max(20.0, h - 4.0))
        radius = 10.0

        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill_rect, radius, radius)

        # Fondo degradado de Color 2 ~50% más transparente sobre el fondo del sidebar
        bg_left = QColor(c2)
        bg_left.setAlpha(34 if hov else 24)
        bg_mid = QColor(c2)
        bg_mid.setAlpha(68 if hov else 56)
        bg_right = QColor(c2)
        bg_right.setAlpha(112 if hov else 96)

        bg_grad = QLinearGradient(pill_rect.topLeft(), pill_rect.topRight())
        bg_grad.setColorAt(0.0, bg_left)
        bg_grad.setColorAt(0.55, bg_mid)
        bg_grad.setColorAt(1.0, bg_right)

        p.save()
        p.setClipPath(pill_path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg_grad)
        p.drawRect(pill_rect)

        # Logo gigante detrás (230% de altura) con gradiente ±10% Color 2 translúcido
        logo_side = pill_rect.height() * 2.30
        logo_rect = QRectF(
            pill_rect.center().x() - logo_side * 0.5,
            pill_rect.center().y() - logo_side * 0.5 - pill_rect.height() * 0.04,
            logo_side,
            logo_side,
        )
        logo_path = _build_logo_glyph_path(logo_rect)
        top_c, mid_c, bot_c = _logo_gradient_stops(pal)
        top_c.setAlpha(150)
        mid_c.setAlpha(145)
        bot_c.setAlpha(135)
        logo_grad = QLinearGradient(
            QPointF(pill_rect.center().x(), pill_rect.top()),
            QPointF(pill_rect.center().x(), pill_rect.bottom()),
        )
        logo_grad.setColorAt(0.0, top_c)
        logo_grad.setColorAt(0.5, mid_c)
        logo_grad.setColorAt(1.0, bot_c)
        p.setBrush(logo_grad)
        p.drawPath(logo_path)

        # Texto uniforme "SwiftPlay": relleno Color 1 + borde nítido Color 2 (efecto "a través")
        tp = self._build_text_path(pill_rect, "SwiftPlay")
        c1_col = QColor(c1)
        c2_edge = QColor(_mix_hex(c2, "#FFFFFF", 0.14))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(
            QPen(
                c2_edge,
                2.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        p.drawPath(tp)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c1_col)
        p.drawPath(tp)
        p.restore()

        border_col = QColor(c2)
        border_col.setAlpha(210 if hov else 165)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(border_col, 1.25))
        p.drawPath(pill_path)
        p.end()

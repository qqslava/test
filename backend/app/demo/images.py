"""Procedurally drawn product illustrations, so the demo shop has pictures without
shipping (or downloading) anyone's product photos.

Everything is drawn at 2x and downscaled for smooth, anti-aliased edges.
"""

import colorsys
import io
from collections.abc import Callable

from PIL import Image, ImageDraw, ImageFilter

SIZE = 800
S = SIZE * 2  # supersampling canvas

DARK = (34, 38, 46)
DARKER = (22, 25, 31)
METAL = (196, 201, 209)
METAL_DARK = (150, 156, 166)


def _hex(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))


def _shift(rgb: tuple[int, int, int], hue: float = 0, light: float = 0, sat: float = 0):
    h, li, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    h = (h + hue) % 1
    li = min(1, max(0, li + light))
    s = min(1, max(0, s + sat))
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, li, s))


def _gradient(size: tuple[int, int], a, b, angle: int = 90) -> Image.Image:
    mask = Image.linear_gradient("L").rotate(angle, expand=False).resize(size)
    return Image.composite(Image.new("RGB", size, b), Image.new("RGB", size, a), mask)


def _screen(draw_on: Image.Image, box, accent, radius=18, angle=45):
    """Paste a glowing gradient 'wallpaper' into a rounded screen area."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    wall = _gradient((w, h), _shift(accent, 0.08, 0.15), _shift(accent, -0.12, -0.12), angle)
    # A soft diagonal light band makes it read as a lit display
    band = Image.new("L", (w, h), 0)
    ImageDraw.Draw(band).polygon(
        [(w * 0.15, h), (w * 0.55, 0), (w * 0.75, 0), (w * 0.35, h)], fill=70
    )
    band = band.filter(ImageFilter.GaussianBlur(w * 0.04))
    wall = Image.composite(Image.new("RGB", (w, h), (255, 255, 255)), wall, band)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
    draw_on.paste(wall, (x0, y0), mask)


def _shadow(img: Image.Image, box, blur=60, opacity=90):
    layer = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer).ellipse(box, fill=opacity)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(Image.new("RGB", img.size, (0, 0, 0)), (0, 0), layer)


# --- devices (coordinates on the 1600x1600 canvas) ---


def laptop(img, d, accent):
    _shadow(img, (220, 1180, 1380, 1300))
    d.rounded_rectangle((330, 330, 1270, 960), 36, fill=DARKER)
    _screen(img, (370, 370, 1230, 920), accent, 10)
    d.polygon([(240, 1000), (1360, 1000), (1300, 1170), (300, 1170)], fill=METAL)
    d.rectangle((300, 960, 1300, 1000), fill=METAL_DARK)
    d.rounded_rectangle((690, 1130, 910, 1150), 8, fill=METAL_DARK)
    for row in range(4):
        y = 1015 + row * 30
        inset = row * 12
        d.rounded_rectangle((330 + inset, y, 1270 - inset, y + 18), 5, fill=(170, 175, 184))


def monitor(img, d, accent):
    _shadow(img, (420, 1270, 1180, 1370))
    d.rounded_rectangle((200, 300, 1400, 1010), 30, fill=DARKER)
    _screen(img, (230, 330, 1370, 960), accent, 8, angle=30)
    d.polygon([(740, 1010), (860, 1010), (900, 1250), (700, 1250)], fill=METAL_DARK)
    d.rounded_rectangle((520, 1240, 1080, 1300), 30, fill=METAL)


def phone(img, d, accent):
    _shadow(img, (560, 1330, 1040, 1420))
    d.rounded_rectangle((540, 200, 1060, 1350), 90, fill=DARKER)
    _screen(img, (570, 230, 1030, 1320), accent, 70, angle=70)
    d.rounded_rectangle((740, 260, 860, 296), 18, fill=DARKER)


def tablet(img, d, accent):
    _shadow(img, (320, 1260, 1280, 1370))
    d.rounded_rectangle((300, 260, 1300, 1290), 70, fill=DARKER)
    _screen(img, (340, 300, 1260, 1250), accent, 44, angle=60)


def watch(img, d, accent):
    d.rounded_rectangle((640, 120, 960, 520), 60, fill=_shift(accent, 0, -0.25))
    d.rounded_rectangle((640, 1080, 960, 1480), 60, fill=_shift(accent, 0, -0.25))
    _shadow(img, (560, 1220, 1040, 1330), blur=50)
    d.rounded_rectangle((520, 440, 1080, 1160), 150, fill=METAL)
    d.rounded_rectangle((550, 470, 1050, 1130), 130, fill=DARKER)
    _screen(img, (590, 510, 1010, 1090), accent, 110, angle=80)
    d.rounded_rectangle((1075, 700, 1115, 820), 14, fill=METAL_DARK)


def headphones(img, d, accent):
    _shadow(img, (380, 1260, 1220, 1380))
    d.arc((380, 220, 1220, 1060), 180, 360, fill=DARK, width=70)
    for x0 in (300, 1040):
        d.rounded_rectangle((x0, 640, x0 + 260, 1220), 110, fill=DARK)
        d.rounded_rectangle((x0 + 40, 690, x0 + 220, 1170), 90, fill=_shift(accent, 0, -0.1))
        d.rounded_rectangle((x0 + 80, 740, x0 + 180, 1120), 50, fill=DARKER)


def speaker(img, d, accent):
    _shadow(img, (480, 1300, 1120, 1400))
    d.rounded_rectangle((500, 260, 1100, 1330), 260, fill=_shift(accent, 0, -0.2))
    for row in range(12):
        for col in range(7):
            cx, cy = 600 + col * 67, 420 + row * 72
            d.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=_shift(accent, 0, -0.32))
    d.rounded_rectangle((700, 1220, 900, 1250), 14, fill=_shift(accent, 0, 0.2))


def keyboard(img, d, accent):
    _shadow(img, (180, 1060, 1420, 1170))
    d.rounded_rectangle((160, 560, 1440, 1080), 50, fill=DARK)
    for row in range(5):
        cols = 13 if row < 4 else 6
        for col in range(cols):
            if row == 4:
                widths = [110, 110, 110, 500, 110, 110]
                x = 210 + sum(widths[:col]) + col * 14
                w = widths[col]
            else:
                x, w = 210 + col * 90, 76
            y = 610 + row * 90
            fill = accent if (row, col) in {(0, 0), (2, 12)} else (64, 69, 80)
            d.rounded_rectangle((x, y, x + w, y + 76), 14, fill=fill)


def mouse(img, d, accent):
    _shadow(img, (560, 1250, 1040, 1360))
    d.ellipse((540, 300, 1060, 1300), fill=DARK)
    d.line((800, 320, 800, 700), fill=DARKER, width=10)
    d.rounded_rectangle((770, 430, 830, 560), 30, fill=accent)
    d.ellipse((640, 1000, 960, 1200), fill=_shift(accent, 0, -0.15))


def console(img, d, accent):
    _shadow(img, (420, 1300, 1180, 1400))
    d.rounded_rectangle((560, 180, 1040, 1320), 60, fill=(236, 238, 242))
    d.rounded_rectangle((760, 180, 840, 1320), 0, fill=DARK)
    d.rounded_rectangle((560, 1180, 1040, 1320), 40, fill=(214, 218, 224))
    d.rounded_rectangle((790, 300, 810, 1100), 10, fill=accent)


def gamepad(img, d, accent):
    _shadow(img, (300, 1110, 1300, 1230))
    body = _shift(accent, 0, -0.18)
    d.ellipse((220, 560, 700, 1180), fill=body)
    d.ellipse((900, 560, 1380, 1180), fill=body)
    d.rounded_rectangle((420, 520, 1180, 960), 200, fill=body)
    d.rounded_rectangle((360, 720, 560, 780), 12, fill=DARKER)
    d.rounded_rectangle((430, 650, 490, 850), 12, fill=DARKER)
    for dx, dy in ((0, -70), (70, 0), (0, 70), (-70, 0)):
        cx, cy = 1140 + dx, 750 + dy
        d.ellipse((cx - 32, cy - 32, cx + 32, cy + 32), fill=_shift(accent, 0.3, 0.2))
    d.ellipse((590, 860, 730, 1000), fill=DARKER)
    d.ellipse((870, 860, 1010, 1000), fill=DARKER)


def ssd(img, d, accent):
    _shadow(img, (260, 1000, 1340, 1110))
    d.rounded_rectangle((220, 640, 1380, 980), 16, fill=(18, 64, 46))
    d.rectangle((1300, 680, 1380, 940), fill=(196, 160, 72))
    d.rounded_rectangle((1240, 790, 1290, 830), 20, fill=(30, 32, 36))
    d.rounded_rectangle((260, 670, 1180, 950), 14, fill=DARKER)
    d.rectangle((260, 670, 1180, 740), fill=accent)
    for i in range(3):
        d.rounded_rectangle((320 + i * 280, 790, 540 + i * 280, 910), 10, fill=(48, 52, 60))


def ram(img, d, accent):
    _shadow(img, (220, 1020, 1380, 1120))
    d.rectangle((200, 560, 1400, 980), fill=(20, 80, 56))
    d.rectangle((200, 560, 1400, 860), fill=_shift(accent, 0, -0.2))
    d.rectangle((200, 940, 1400, 980), fill=(196, 160, 72))
    d.rectangle((760, 940, 790, 980), fill=(20, 80, 56))
    for i in range(8):
        d.rounded_rectangle((250 + i * 142, 620, 360 + i * 142, 800), 8, fill=DARKER)


def minipc(img, d, accent):
    _shadow(img, (380, 1180, 1220, 1290))
    d.rounded_rectangle((400, 520, 1200, 1200), 90, fill=(52, 57, 66))
    d.rounded_rectangle((400, 520, 1200, 640), 60, fill=(66, 71, 82))
    d.ellipse((520, 1040, 580, 1100), fill=accent)
    for i in range(6):
        d.rounded_rectangle((700 + i * 70, 1060, 740 + i * 70, 1080), 8, fill=DARKER)


DEVICES: dict[str, Callable] = {
    "laptop": laptop,
    "monitor": monitor,
    "phone": phone,
    "tablet": tablet,
    "watch": watch,
    "headphones": headphones,
    "speaker": speaker,
    "keyboard": keyboard,
    "mouse": mouse,
    "console": console,
    "gamepad": gamepad,
    "ssd": ssd,
    "ram": ram,
    "minipc": minipc,
}


def render(kind: str, accent_hex: str, variant: int = 0) -> bytes:
    """JPEG bytes of a `kind` device in `accent_hex` colors. Variant 1 = alternate backdrop."""
    accent = _hex(accent_hex)
    if variant == 0:
        top, bottom = _shift(accent, 0, 0.38, -0.25), _shift(accent, 0.04, 0.24, -0.3)
    else:
        top, bottom = (238, 241, 245), _shift(accent, -0.05, 0.3, -0.35)
    img = _gradient((S, S), top, bottom, 90)
    draw = ImageDraw.Draw(img)
    DEVICES[kind](img, draw, accent)
    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()

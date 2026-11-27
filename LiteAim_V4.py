import pygame
import random
import math
import time
import json
import os
import colorsys
import numpy as np

VERSION = "4"
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCORE_FILE = os.path.join(_SCRIPT_DIR, "highscores.json")
SETTINGS_FILE = os.path.join(_SCRIPT_DIR, "liteaim_settings.json")

pygame.init()
pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=512)
INFO = pygame.display.Info()
WIDTH, HEIGHT = INFO.current_w, INFO.current_h
SCREEN = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
pygame.display.set_caption(f"LiteAim V{VERSION}")
CLOCK = pygame.time.Clock()
FPS = 120
pygame.event.set_allowed([pygame.QUIT, pygame.KEYDOWN, pygame.MOUSEMOTION,
                          pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP])

COLOR_BG = (20, 20, 30)
COLOR_ACCENT = (0, 255, 200)
COLOR_TEXT = (240, 240, 240)
COLOR_DIM = (130, 136, 158)
COLOR_RED = (235, 60, 60)
COLOR_GREEN = (60, 235, 100)
COLOR_ORANGE = (255, 165, 0)
COLOR_BLUE = (50, 150, 255)
COLOR_UI_BG = (40, 40, 50)
COLOR_SHIELD = (150, 150, 255)
COLOR_HEART = (255, 105, 180)
COLOR_PURPLE = (180, 60, 255)
COLOR_LIGHTNING = (255, 240, 80)
COLOR_FLASH = (255, 80, 80)
COLOR_GOLD = (255, 215, 0)
COLOR_MENU_PANEL = (26, 28, 38)
COLOR_MENU_PANEL_BORDER = (55, 62, 82)
COLOR_MENU_HEADER_BG = (14, 16, 24)

_FONT_NAMES = "segoeui,helveticaneue,arial,dejavusans"
FONT_XL = pygame.font.SysFont(_FONT_NAMES, 92, bold=True)
FONT_LG = pygame.font.SysFont(_FONT_NAMES, 60, bold=True)
FONT_MD = pygame.font.SysFont(_FONT_NAMES, 40)
FONT_SM = pygame.font.SysFont(_FONT_NAMES, 24)
FONT_XSM = pygame.font.SysFont(_FONT_NAMES, 18)
FONT_XXS = pygame.font.SysFont(_FONT_NAMES, 14, bold=True)

HEART_SPAWN_COOLDOWN = 12


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_col(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (int(c1[0] + (c2[0] - c1[0]) * t),
            int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t))


# ── Cached text rendering (avoids re-rasterising the same string every frame)
_TEXT_CACHE = {}


def txt(font, text, color):
    key = (font, text, color)
    s = _TEXT_CACHE.get(key)
    if s is None:
        if len(_TEXT_CACHE) > 700:
            _TEXT_CACHE.clear()
        s = font.render(text, True, color)
        _TEXT_CACHE[key] = s
    return s


def blit_center(surface, s, cx, cy):
    surface.blit(s, (cx - s.get_width() // 2, cy - s.get_height() // 2))


# ── Sounds (vectorised with numpy: near-instant start-up) ───────────────────
_SR = 22050


def _tone(duration, freq, decay=0.0, gain=1.0, freq_end=None):
    n = int(duration * _SR)
    t = np.arange(n, dtype=np.float64) / _SR
    if freq_end is None:
        phase = 2 * np.pi * freq * t
    else:  # linear chirp
        phase = 2 * np.pi * (freq * t + (freq_end - freq) * t * t / (2 * duration))
    wave = np.sin(phase) * gain
    if decay:
        wave *= np.exp(-decay * t)
    s = np.clip(np.rint(wave * 32767), -32767, 32767).astype(np.int16)
    return s


def _sound(*segments):
    mono = np.concatenate(segments) if len(segments) > 1 else segments[0]
    return pygame.sndarray.make_sound(np.ascontiguousarray(np.column_stack((mono, mono))))


def generate_pop_sound():
    return _sound(_tone(0.1, 200, decay=35))


def generate_shield_break_sound():
    return _sound(_tone(0.15, 700, decay=25))


def generate_tracking_sound():
    return _sound(_tone(0.05, 400, gain=0.3))


def generate_miss_sound():
    return _sound(_tone(0.18, 120, decay=12, gain=0.6))


def generate_flash_sound():
    return _sound(_tone(0.06, 900, decay=40, gain=0.4))


def generate_stage_clear_sound():
    return _sound(_tone(0.09, 660, decay=8, gain=0.7), _tone(0.16, 990, decay=9, gain=0.7))


def generate_stage_start_sound():
    return _sound(_tone(0.12, 1200, decay=14, gain=0.55))


def generate_tick_sound():
    return _sound(_tone(0.05, 1500, decay=60, gain=0.45))


POP_SOUND = generate_pop_sound()
SHIELD_BREAK_SOUND = generate_shield_break_sound()
TRACKING_SOUND = generate_tracking_sound()
MISS_SOUND = generate_miss_sound()
FLASH_SOUND = generate_flash_sound()
STAGE_CLEAR_SOUND = generate_stage_clear_sound()
STAGE_START_SOUND = generate_stage_start_sound()
TICK_SOUND = generate_tick_sound()
ALL_SOUNDS = (POP_SOUND, SHIELD_BREAK_SOUND, TRACKING_SOUND, MISS_SOUND,
              FLASH_SOUND, STAGE_CLEAR_SOUND, STAGE_START_SOUND, TICK_SOUND)


# ── Alpha-safe supersample downscale (premultiplied box filter) ─────────────
def downsample(big, S):
    """Shrink a per-pixel-alpha surface by an integer factor, keeping transparency.
    (pygame's smoothscale can drop the alpha channel on some builds.)"""
    w, h = big.get_size()
    ow, oh = w // S, h // S
    rgb = pygame.surfarray.array3d(big).astype(np.float32)
    a = pygame.surfarray.array_alpha(big).astype(np.float32)
    pm = rgb * (a[..., None] / 255.0)
    pm = pm.reshape(ow, S, oh, S, 3).mean(axis=(1, 3))
    a2 = a.reshape(ow, S, oh, S).mean(axis=(1, 3))
    out_rgb = np.where(a2[..., None] > 0, pm / np.maximum(a2[..., None] / 255.0, 1e-6), 0)
    out = pygame.Surface((ow, oh), pygame.SRCALPHA)
    dst = pygame.surfarray.pixels3d(out)
    dst[:] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    del dst
    dsta = pygame.surfarray.pixels_alpha(out)
    dsta[:] = np.clip(a2, 0, 255).astype(np.uint8)
    del dsta
    return out


# ── Anti-aliased target sprites (supersampled once, then cached) ────────────
_SPRITES = {}
_SS = 4


def target_sprite(r, color, glow=False):
    key = (r, color, glow)
    spr = _SPRITES.get(key)
    if spr is not None:
        return spr
    if len(_SPRITES) > 700:
        _SPRITES.clear()
    pad = 8 if glow else 2
    size = (r + pad) * 2
    big = pygame.Surface((size * _SS, size * _SS), pygame.SRCALPHA)
    c = size * _SS // 2
    if glow:
        for i in range(8):
            rad = int((r + pad - i * pad / 8.0) * _SS)
            pygame.draw.circle(big, (*color, 16), (c, c), rad)
    pygame.draw.circle(big, (*color, 255), (c, c), r * _SS)
    pygame.draw.circle(big, (*lerp_col(color, (255, 255, 255), 0.3), 255), (c, c), max(1, int(r * _SS * 0.45)))
    pygame.draw.circle(big, (*color, 255), (c, c), max(1, int(r * _SS * 0.22)))
    pygame.draw.circle(big, (255, 255, 255, 255), (c, c), r * _SS, 2 * _SS)
    spr = downsample(big, _SS)
    _SPRITES[key] = spr
    return spr


def draw_target(surface, pos, r, color, glow=False):
    spr = target_sprite(r, color, glow)
    surface.blit(spr, (int(pos[0]) - spr.get_width() // 2, int(pos[1]) - spr.get_height() // 2))


_HEART_CACHE = {}


def heart_sprite(size, color):
    key = (size, color)
    s = _HEART_CACHE.get(key)
    if s is None:
        s = pygame.Surface((size * 2, size * 2 + 2), pygame.SRCALPHA)
        pts = []
        k = size / 16.0
        for i in range(41):
            a = (i / 40) * 2 * math.pi
            pts.append((size + k * 16 * math.sin(a) ** 3,
                        size * 0.95 - k * (13 * math.cos(a) - 5 * math.cos(2 * a)
                                           - 2 * math.cos(3 * a) - math.cos(4 * a))))
        pygame.draw.polygon(s, color, pts)
        _HEART_CACHE[key] = s
    return s


# ── Particles / effects ─────────────────────────────────────────────────────
class Particle:
    def __init__(self, x, y, color):
        self.x = x
        self.y = y
        self.vx = random.uniform(-5, 5)
        self.vy = random.uniform(-5, 5)
        self.color = color
        self.life = 1.0
        self.decay = random.uniform(0.02, 0.05)

    def update(self, dt=1 / 120.0):
        f = dt * 120.0  # frame-rate independent (identical at 120 FPS)
        self.x += self.vx * f
        self.y += self.vy * f
        self.life -= self.decay * f
        d = 0.98 ** f
        self.vx *= d
        self.vy *= d

    def draw(self, surface):
        if self.life > 0:
            size = max(1, int(3.5 * self.life))
            col = lerp_col(COLOR_BG, self.color[:3], min(1.0, self.life * 1.4))
            pygame.draw.circle(surface, col, (int(self.x), int(self.y)), size)


class RingFX:
    """Expanding shock-ring on hits."""
    def __init__(self, x, y, color, r0=6, grow=170.0):
        self.x, self.y, self.color = x, y, color
        self.r0, self.grow = r0, grow
        self.life = 1.0
        self.age = 0.0

    def update(self, dt=1 / 120.0):
        self.age += dt
        self.life -= dt * 4.0

    def draw(self, surface):
        if self.life > 0:
            col = lerp_col(COLOR_BG, self.color[:3], self.life)
            pygame.draw.circle(surface, col, (int(self.x), int(self.y)),
                               int(self.r0 + self.age * self.grow), 2)


class DataManager:
    _cache = None

    @staticmethod
    def load_scores(force=False):
        if DataManager._cache is not None and not force:
            return DataManager._cache
        data = {}
        if os.path.exists(SCORE_FILE):
            try:
                with open(SCORE_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    data = {}
            except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                data = {}
        DataManager._cache = data
        return data

    @staticmethod
    def save_score(mode, score):
        data = DataManager.load_scores()
        if score > data.get(mode, 0):
            data[mode] = score
            try:
                with open(SCORE_FILE, 'w', encoding='utf-8') as f:
                    json.dump(data, f)
            except OSError:
                return False
            return True
        return False

    @staticmethod
    def load_settings():
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return {}

    @staticmethod
    def save_settings(d):
        try:
            with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(d, f)
        except OSError:
            pass


class Button:
    def __init__(self, x, y, w, h, text, action_code, subtitle=None, accent=COLOR_ACCENT, index=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.text = text
        self.action = action_code
        self.subtitle = subtitle
        self.accent = accent
        self.index = index
        self.best = None
        self.hovered = False
        self.hover_t = 0.0

    def tick(self, dt):
        target = 1.0 if self.hovered else 0.0
        self.hover_t += (target - self.hover_t) * min(1.0, dt * 16)
        if abs(target - self.hover_t) < 0.01:
            self.hover_t = target

    def draw(self, surface):
        h = self.hover_t
        rect = self.rect.move(0, -int(2 * h))
        if self.subtitle is not None:
            bg = lerp_col((36, 40, 54), self.accent, h)
            border = lerp_col((78, 84, 108), lerp_col(self.accent, (255, 255, 255), 0.5), h)
            title_col = lerp_col(COLOR_TEXT, (10, 16, 14), h)
            sub_col = lerp_col((140, 146, 168), (25, 45, 40), h)
            pygame.draw.rect(surface, bg, rect, border_radius=10)
            pygame.draw.rect(surface, border, rect, 2, border_radius=10)
            if h < 0.99:  # coloured stripe on the left edge
                stripe = pygame.Rect(rect.x + 8, rect.y + 14, 3, rect.h - 28)
                pygame.draw.rect(surface, self.accent, stripe, border_radius=2)
            t1 = txt(FONT_SM, self.text, title_col)
            t2 = txt(FONT_XSM, self.subtitle, sub_col)
            gap = 3
            stack_h = t1.get_height() + gap + t2.get_height()
            ty = rect.centery - stack_h // 2
            surface.blit(t1, (rect.centerx - t1.get_width() // 2, ty))
            surface.blit(t2, (rect.centerx - t2.get_width() // 2, ty + t1.get_height() + gap))
            if self.index is not None:
                nb = txt(FONT_XXS, str(self.index), lerp_col((110, 116, 140), (10, 16, 14), h))
                surface.blit(nb, (rect.x + 18, rect.y + 8))
            if self.best is not None:
                bt = txt(FONT_XXS, f"BEST {self.best}", lerp_col((150, 156, 120), (10, 16, 14), h)
                         if self.best else lerp_col((80, 84, 100), (10, 16, 14), h))
                surface.blit(bt, (rect.right - bt.get_width() - 10, rect.y + 8))
            return
        bg = lerp_col(COLOR_UI_BG, self.accent, h)
        text_color = lerp_col(COLOR_TEXT, (0, 0, 0), h)
        border = lerp_col((120, 124, 140), (255, 255, 255), h)
        pygame.draw.rect(surface, bg, rect, border_radius=8)
        pygame.draw.rect(surface, border, rect, 2, border_radius=8)
        blit_center(surface, txt(FONT_SM, self.text, text_color), rect.centerx, rect.centery)

    def check_hover(self, mouse_pos):
        self.hovered = self.rect.collidepoint(mouse_pos)


class Slider:
    def __init__(self, x, y, w, min_val, max_val, current, label, decimals=1):
        self.rect = pygame.Rect(x, y, w, 20)
        self.min = min_val
        self.max = max_val
        self.val = current
        self.label = label
        self.decimals = decimals
        self.dragging = False
        self.handle_rect = pygame.Rect(0, y - 5, 12, 30)
        self.update_handle()

    def set_value(self, v):
        self.val = max(self.min, min(self.max, v))
        self.update_handle()

    def update_handle(self):
        ratio = (self.val - self.min) / (self.max - self.min)
        self.handle_rect.centerx = self.rect.x + (self.rect.width * ratio)

    def update(self, mouse_pos, click_held):
        if (self.handle_rect.collidepoint(mouse_pos) or self.rect.collidepoint(mouse_pos)) and click_held:
            self.dragging = True
        if not click_held:
            self.dragging = False
        if self.dragging:
            rel_x = mouse_pos[0] - self.rect.x
            ratio = max(0, min(1, rel_x / self.rect.width))
            self.val = self.min + (self.max - self.min) * ratio
            if self.decimals is not None:
                self.val = round(self.val, int(self.decimals))
            self.update_handle()
        return self.val

    def draw(self, surface):
        if self.decimals is None:
            val_text = f"{self.val}"
        else:
            val_text = f"{self.val:.{int(self.decimals)}f}"
        surface.blit(txt(FONT_SM, self.label, COLOR_TEXT), (self.rect.x, self.rect.y - 30))
        vs = txt(FONT_SM, val_text, COLOR_ACCENT)
        surface.blit(vs, (self.rect.right - vs.get_width(), self.rect.y - 30))
        track = pygame.Rect(self.rect.x, self.rect.centery - 4, self.rect.width, 8)
        pygame.draw.rect(surface, (70, 74, 92), track, border_radius=4)
        fill = pygame.Rect(track.x, track.y, max(0, self.handle_rect.centerx - track.x), track.h)
        pygame.draw.rect(surface, COLOR_ACCENT, fill, border_radius=4)
        hc = (self.handle_rect.centerx, self.rect.centery)
        pygame.draw.circle(surface, (255, 255, 255) if self.dragging else COLOR_ACCENT, hc, 11)
        pygame.draw.circle(surface, (14, 16, 24), hc, 11, 2)


# ── Crosshair rendering ─────────────────────────────────────────────────────
CH_STYLES = [
    ("dot", "Dot"), ("classic", "Classic"), ("cross", "Cross"), ("gap", "Gap Cross"),
    ("ring", "Ring"), ("bullseye", "Bullseye"), ("t_shape", "T-Shape"), ("x_cross", "X Cross"),
    ("chevron", "Chevron"), ("diamond", "Diamond"), ("square", "Square"), ("brackets", "Brackets"),
    ("triangle", "Triangle"), ("reticle", "Reticle"), ("burst", "Burst"), ("quad_dots", "Quad Dots"),
]
CH_COLORS = [
    (COLOR_ACCENT, "Cyan"), (COLOR_RED, "Red"), (COLOR_GREEN, "Green"), (COLOR_ORANGE, "Orange"),
    ((255, 255, 255), "White"), ((255, 255, 0), "Yellow"), (COLOR_BLUE, "Blue"),
    (COLOR_PURPLE, "Purple"), (COLOR_HEART, "Pink"), ((255, 80, 20), "Vermilion"),
    ((170, 255, 0), "Lime"), ((20, 20, 20), "Black"), ("RAINBOW", "Rainbow"),
]
CH_DEFAULTS = dict(style="dot", color=COLOR_ACCENT, size=12, width=2, gap=4,
                   outline=False, dot=False, opacity=100)

_CH_CACHE = {}
_CH_SS = 4


def rainbow_color(now=None):
    now = time.time() if now is None else now
    hue = int((now * 0.35 % 1.0) * 48) / 48.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def crosshair_surface(style, color, size, width, gap, outline, dot, opacity):
    key = (style, color, size, width, gap, outline, dot, opacity)
    hit = _CH_CACHE.get(key)
    if hit is not None:
        return hit
    if len(_CH_CACHE) > 220:
        _CH_CACHE.clear()
    S = _CH_SS
    half = int(math.ceil(size * 1.5 + width + 6))
    dim = half * 2
    big = pygame.Surface((dim * S, dim * S), pygame.SRCALPHA)
    c = half * S
    g = max(0, min(gap, size - 1))

    def paint(col, e):
        w = max(1, int(round((width + 2 * e) * S)))

        def L(x1, y1, x2, y2):
            dx, dy = x2 - x1, y2 - y1
            ln = math.hypot(dx, dy) or 1.0
            ux, uy = dx / ln, dy / ln
            pygame.draw.line(big, col, (c + (x1 - ux * e) * S, c + (y1 - uy * e) * S),
                             (c + (x2 + ux * e) * S, c + (y2 + uy * e) * S), w)

        def C(rad, filled=False):
            R = max(1, int((rad + e) * S))
            pygame.draw.circle(big, col, (c, c), R, 0 if filled else min(w, R))

        def P(pts, rad):
            k = (rad + e) / rad if rad else 1.0
            pygame.draw.polygon(big, col, [(c + px * k * S, c + py * k * S) for px, py in pts], w)

        def D(x, y, rad):
            pygame.draw.circle(big, col, (c + x * S, c + y * S), max(1, int((rad + e) * S)))

        def arms(a, b):
            L(-b, 0, -a, 0); L(a, 0, b, 0); L(0, -b, 0, -a); L(0, a, 0, b)

        if style == "dot":
            C(max(2, width + 1), True)
        elif style == "classic":
            L(-size, 0, size, 0); L(0, -size, 0, size)
            C(max(1, width // 2), True)
        elif style == "cross":
            arms(g, size)
        elif style == "gap":
            arms(g, size)
            C(max(1, width // 2 + 1), True)
        elif style == "ring":
            C(max(3, size * 0.6))
        elif style == "bullseye":
            C(max(4, size * 0.85)); C(max(2, size * 0.42))
            C(max(1, width // 2 + 1), True)
        elif style == "t_shape":
            L(-size, 0, -g, 0); L(g, 0, size, 0); L(0, g, 0, size)
        elif style == "x_cross":
            a, b = g * 0.7, size * 0.75
            for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                L(sx * a, sy * a, sx * b, sy * b)
        elif style == "chevron":
            a = size * 0.75
            top = g / 2.0
            L(0, top, -a, top + a); L(0, top, a, top + a)
        elif style == "diamond":
            r = max(3, size * 0.7)
            P([(0, -r), (r, 0), (0, r), (-r, 0)], r)
        elif style == "square":
            h = max(3, size * 0.55)
            P([(-h, -h), (h, -h), (h, h), (-h, h)], h)
        elif style == "brackets":
            h, arm = max(4, size * 0.75), max(2, size * 0.45)
            for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                L(sx * h, sy * h, sx * (h - arm), sy * h)
                L(sx * h, sy * h, sx * h, sy * (h - arm))
        elif style == "triangle":
            r = max(4, size * 0.75)
            P([(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in (-90, 30, 150)], r)
        elif style == "reticle":
            r = max(4, size * 0.65)
            C(r)
            arms(r, size * 1.3)
            C(max(1, width // 2), True)
        elif style == "burst":
            arms(g, size)
            a, b = g * 0.7, size * 0.7
            for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                L(sx * a, sy * a, sx * b, sy * b)
        elif style == "quad_dots":
            d = max(3, size * 0.8)
            rad = max(1.5, width * 0.9)
            D(-d, 0, rad); D(d, 0, rad); D(0, -d, rad); D(0, d, rad)
        if dot and style not in ("dot", "gap", "quad_dots"):
            C(max(1.5, width * 0.8), True)

    if outline:
        paint((0, 0, 0, 235), 1.0)
    paint((*color[:3], 255), 0)
    surf = downsample(big, S)
    if opacity < 100:
        surf.set_alpha(int(255 * opacity / 100))
    _CH_CACHE[key] = (surf, half)
    return _CH_CACHE[key]


def draw_crosshair(surface, cx, cy, style, color, size, width, gap, outline=False, dot=False, opacity=100):
    if color == "RAINBOW":
        color = rainbow_color()
    surf, half = crosshair_surface(style, color, size, width, gap, outline, dot, opacity)
    surface.blit(surf, (cx - half, cy - half))


# ── Pre-rendered backgrounds ────────────────────────────────────────────────
def make_menu_bg():
    bg = pygame.Surface((WIDTH, HEIGHT)).convert()
    top, bot = (24, 26, 40), (13, 14, 22)
    for y in range(HEIGHT):
        pygame.draw.line(bg, lerp_col(top, bot, y / max(1, HEIGHT - 1)), (0, y), (WIDTH, y))
    grid = (30, 33, 48)
    for x in range(0, WIDTH, 64):
        pygame.draw.line(bg, grid, (x, 0), (x, HEIGHT))
    for y in range(0, HEIGHT, 64):
        pygame.draw.line(bg, grid, (0, y), (WIDTH, y))
    glow = pygame.Surface((WIDTH, 260), pygame.SRCALPHA)
    for i in range(14):
        rad = int(WIDTH * (0.5 - i * 0.03))
        pygame.draw.ellipse(glow, (*COLOR_ACCENT, 3), (WIDTH // 2 - rad, -130, rad * 2, 260 - i * 6))
    bg.blit(glow, (0, 0))
    return bg


MODE_SPECS = [
    ("Reflex", "Single target click", "START_1", (0, 255, 200)),
    ("Tracking", "Stay on the ball", "START_2", (80, 200, 255)),
    ("Gridshot", "Many static dots", "START_3", (255, 120, 120)),
    ("Micro-flick", "Hub then flick", "START_4", (255, 165, 0)),
    ("Target switch", "Drain moving HP", "START_5", (110, 235, 130)),
    ("Pressure", "Lanes & lives", "START_6", (255, 105, 180)),
    ("Angle holder", "Boxed track", "START_7", (180, 130, 255)),
    ("Flash flick", "Reach safe zones", "START_8", (255, 90, 90)),
    ("Vertex flick", "Track the triangle", "START_9", (255, 240, 80)),
    ("Stage rush", "Beat the clock", "START_10", (255, 150, 60)),
]
DIFF_LABELS = {1: "Difficulty: Easy", 2: "Difficulty: Medium", 3: "Difficulty: Hard"}
DIFF_COLORS = {1: COLOR_GREEN, 2: COLOR_ORANGE, 3: COLOR_RED}


class Game:
    def __init__(self):
        self.state = "MENU"
        self.running = True
        self.virtual_mouse = [WIDTH // 2, HEIGHT // 2]
        st = DataManager.load_settings()
        self.sensitivity = float(st.get("sensitivity", 1.0)) if isinstance(st.get("sensitivity"), (int, float)) else 1.0
        self.sensitivity = max(0.1, min(5.0, self.sensitivity))
        self.difficulty = st.get("difficulty", 2) if st.get("difficulty") in (1, 2, 3) else 2
        self.volume = float(st.get("volume", 0.5)) if isinstance(st.get("volume"), (int, float)) else 0.5
        self.volume = max(0.0, min(1.0, self.volume))
        self.particles = []

        d = CH_DEFAULTS
        valid_styles = [s for s, _ in CH_STYLES]
        self.crosshair_style = st.get("ch_style") if st.get("ch_style") in valid_styles else d["style"]
        col = st.get("ch_color")
        if col == "RAINBOW":
            self.crosshair_color = "RAINBOW"
        elif isinstance(col, list) and len(col) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in col):
            self.crosshair_color = tuple(col)
        else:
            self.crosshair_color = d["color"]

        def _num(key, lo, hi, default):
            v = st.get(key, default)
            return int(max(lo, min(hi, v))) if isinstance(v, (int, float)) else default
        self.crosshair_size = _num("ch_size", 4, 30, d["size"])
        self.crosshair_width = _num("ch_width", 1, 8, d["width"])
        self.crosshair_gap = _num("ch_gap", 0, 20, d["gap"])
        self.crosshair_opacity = _num("ch_opacity", 20, 100, d["opacity"])
        self.crosshair_outline = bool(st.get("ch_outline", d["outline"]))
        self.crosshair_dot = bool(st.get("ch_dot", d["dot"]))

        self.slider = Slider(WIDTH // 2 - 150, HEIGHT - 200, 300, 0.1, 5.0, self.sensitivity, "Sensitivity", decimals=2)
        self.volume_slider = Slider(WIDTH // 2 - 150, HEIGHT - 152, 300, 0.0, 1.0, self.volume, "Volume", decimals=2)

        # ── Menu layout: 10 modes in 5 columns x 2 rows ─────────────────
        cols = 5
        gx, gy = 12, 12
        cw = min(224, (WIDTH - 160 - gx * (cols - 1)) // cols)
        ch = 92
        grid_w = cols * cw + (cols - 1) * gx
        ox = WIDTH // 2 - grid_w // 2
        self.menu_hdr_h = 100
        oy = self.menu_hdr_h + 52
        self.buttons = []
        self.mode_buttons = []
        for i, (title, sub, act, acc) in enumerate(MODE_SPECS):
            c, r = i % cols, i // cols
            b = Button(ox + c * (cw + gx), oy + r * (ch + gy), cw, ch, title, act,
                       subtitle=sub, accent=acc, index=i + 1)
            self.mode_buttons.append(b)
            self.buttons.append(b)
        self.refresh_best_labels()

        diff_y = HEIGHT - 286
        foot_y = HEIGHT - 84
        self.diff_button = Button(WIDTH // 2 - 118, diff_y, 236, 38, DIFF_LABELS[self.difficulty],
                                  "TOGGLE_DIFF", accent=DIFF_COLORS[self.difficulty])
        self.buttons.extend([
            self.diff_button,
            Button(WIDTH // 2 - 218, foot_y, 196, 46, "Crosshair", "CROSSHAIR"),
            Button(WIDTH // 2 + 22, foot_y, 196, 46, "Exit", "EXIT", accent=COLOR_RED),
        ])
        self.menu_bg = make_menu_bg()
        self._build_crosshair_layout()

        self.targets = []
        self.score = 0
        self.start_time = 0
        self.is_high_score = False
        self.hits = 0
        self.total_clicks = 0
        self.micro_state = 0
        self.m4_hover_start = None
        self.lives = 3
        self.last_spawn = 0
        self.last_dir_change = 0
        self.base_fall_speed = 200
        self.speed_multiplier = 1.0
        self.last_life_count = 3
        self.last_heart_spawn = 0
        self.last_reverser_spawn = 0
        self.last_angle = 0
        self.last_tracking_sound = 0
        self.mouse_held = False
        self._hud_cache = None
        self._hud_cache_key = None
        self._last_mode = "MODE1"
        self.state_enter_time = time.time()

        # Mode 7 – Angle Holder
        self.m7_box_x = WIDTH // 2 - 80
        self.m7_box_y = HEIGHT // 2 - 150
        self.m7_box_w = 160
        self.m7_box_h = 300
        self.m7_bg = self._build_m7_bg()

        # Mode 8 – Flash Flick
        self.m8_flash_active = False
        self.m8_flash_pos = (WIDTH // 2, HEIGHT // 2)
        self.m8_flash_born = 0.0
        self.m8_next_flash = 0.0
        self.m8_reaction_times = []
        self.m8_false_flicks = 0
        self.m8_timeouts = 0
        self.m8_avg_rt = 0.0
        self.m8_need_center_reset = False
        self.m8_flash_side = None
        self.m8_target_side = None
        self.m8_bg = None
        self.m8_bg_diff = None
        self._m8_hl = None

        # Mode 9 – Vertex Flick
        self.m9_tri_A = []
        self.m9_tri_B = []
        self.m9_circle_vertex = 0
        self.m9_active_tri = 0
        self.m9_hover_accum = 0.0
        self.m9_hover_target = 1.0
        self.m9_anim_active = False
        self.m9_anim_start = 0.0
        self.m9_anim_duration = 0.0
        self.m9_anim_from = (0.0, 0.0)
        self.m9_anim_to = (0.0, 0.0)
        self.m9_anim_cross = False
        self.m9_jitter_x = 0.0
        self.m9_jitter_y = 0.0
        self.m9_jitter_timer = 0.0
        self.m9_twitch_return = None
        self.m9_twitch_origin = 0
        self.m9_twitch_streak = 0
        self.m9_tracking_time = 0.0
        self.m9_total_stationary_time = 0.0
        self.m9_cross_next = 0.0

        # Mode 10 – Stage Rush
        self.m10_stage = 1
        self.m10_phase = "BREAK"        # BREAK | PLAY
        self.m10_break_left = 0.0
        self.m10_time_limit = 1.0
        self.m10_time_left = 1.0
        self.m10_total = 0
        self.m10_last_tick = -1
        self.m10_bonus = 0
        self.m10_cleared_stage = 0
        self.m10_best_stage = 0

        pygame.mouse.set_visible(False)
        pygame.event.set_grab(True)
        self.update_volume()

    # ── settings / layout helpers ───────────────────────────────────────────
    def refresh_best_labels(self):
        scores = DataManager.load_scores()
        for i, b in enumerate(self.mode_buttons):
            b.best = int(scores.get(f"mode{i + 1}", 0))

    def save_settings(self):
        col = self.crosshair_color
        DataManager.save_settings({
            "sensitivity": self.sensitivity, "volume": self.volume, "difficulty": self.difficulty,
            "ch_style": self.crosshair_style,
            "ch_color": col if col == "RAINBOW" else list(col),
            "ch_size": self.crosshair_size, "ch_width": self.crosshair_width,
            "ch_gap": self.crosshair_gap, "ch_opacity": self.crosshair_opacity,
            "ch_outline": self.crosshair_outline, "ch_dot": self.crosshair_dot,
        })

    def _build_crosshair_layout(self):
        tile = max(56, min(88, (WIDTH - 360 - 70) // 8))
        tg = 10
        grid_w = 8 * tile + 7 * tg
        prev_w = 260
        left = WIDTH // 2 - (grid_w + 40 + prev_w) // 2
        self.ch_left, self.ch_grid_w, self.ch_tile = left, grid_w, tile
        top = 150
        self.ch_style_rects = [
            pygame.Rect(left + (i % 8) * (tile + tg), top + (i // 8) * (tile + tg), tile, tile)
            for i in range(len(CH_STYLES))]
        styles_end = top + 2 * tile + tg
        self.ch_color_label_y = styles_end + 18
        sw_gap = 8
        sw_w = (grid_w - sw_gap * (len(CH_COLORS) - 1)) // len(CH_COLORS)
        sw_y = self.ch_color_label_y + 34
        self.ch_color_rects = [pygame.Rect(left + i * (sw_w + sw_gap), sw_y, sw_w, 34)
                               for i in range(len(CH_COLORS))]
        self.ch_opt_label_y = sw_y + 34 + 18
        oy = self.ch_opt_label_y + 34
        self.ch_btn_outline = pygame.Rect(left, oy, 170, 40)
        self.ch_btn_dot = pygame.Rect(left + 184, oy, 170, 40)
        self.ch_btn_reset = pygame.Rect(left + grid_w - 170, oy, 170, 40)
        sl_w = (grid_w - 40) // 2
        sy = oy + 40 + 56
        self.ch_size_slider = Slider(left, sy, sl_w, 4, 30, self.crosshair_size, "Size", decimals=0)
        self.ch_width_slider = Slider(left + sl_w + 40, sy, sl_w, 1, 8, self.crosshair_width, "Thickness", decimals=0)
        self.ch_gap_slider = Slider(left, sy + 62, sl_w, 0, 20, self.crosshair_gap, "Gap", decimals=0)
        self.ch_opacity_slider = Slider(left + sl_w + 40, sy + 62, sl_w, 20, 100, self.crosshair_opacity,
                                        "Opacity %", decimals=0)
        px = left + grid_w + 40
        self.ch_prev_rect_a = pygame.Rect(px, top, prev_w, 150)
        self.ch_prev_rect_b = pygame.Rect(px, top + 164, prev_w, 150)

    def _build_m7_bg(self):
        bx, by, bw, bh = self.m7_box_x, self.m7_box_y, self.m7_box_w, self.m7_box_h
        s = pygame.Surface((bw + 8, bh + 8), pygame.SRCALPHA)
        r = pygame.Rect(4, 4, bw, bh)
        pygame.draw.rect(s, (*COLOR_ACCENT, 18), r.inflate(8, 8), border_radius=8)
        pygame.draw.rect(s, (46, 48, 68), r, border_radius=4)
        band_h = bh // 3
        for i in range(1, 3):
            pygame.draw.line(s, (80, 80, 104), (4, 4 + band_h * i), (4 + bw, 4 + band_h * i), 1)
        for i, lbl in enumerate(["Top", "Mid", "Bot"]):
            ls = FONT_XSM.render(lbl, True, (100, 100, 135))
            s.blit(ls, (4 + bw // 2 - ls.get_width() // 2, 4 + band_h * i + band_h // 2 - ls.get_height() // 2))
        pygame.draw.rect(s, COLOR_ACCENT, r, 2, border_radius=4)
        return s

    def _build_m8_bg(self):
        _, _, safe_w, center_w = self.get_mode8_params()
        s = pygame.Surface((WIDTH, HEIGHT)).convert()
        s.fill(COLOR_BG)
        zone_col = (28, 58, 34)
        pygame.draw.rect(s, zone_col, (0, 0, safe_w, HEIGHT))
        pygame.draw.rect(s, zone_col, (WIDTH - safe_w, 0, safe_w, HEIGHT))
        for x in (safe_w, WIDTH - safe_w):
            pygame.draw.line(s, (60, 130, 66), (x, 0), (x, HEIGHT), 2)
        for lbl, cx in (("LEFT", safe_w // 2), ("RIGHT", WIDTH - safe_w // 2)):
            t = FONT_SM.render(lbl, True, (70, 190, 80))
            s.blit(t, (cx - t.get_width() // 2, HEIGHT // 2 - t.get_height() // 2))
        center_l = WIDTH // 2 - center_w // 2
        pygame.draw.rect(s, (25, 25, 41), (center_l, 0, center_w, HEIGHT))
        pygame.draw.rect(s, (50, 50, 90), (center_l, 0, center_w, HEIGHT), 1)
        c_lbl = FONT_XSM.render("RESET ZONE", True, (130, 130, 180))
        s.blit(c_lbl, (WIDTH // 2 - c_lbl.get_width() // 2, HEIGHT - 40))
        return s

    def update_volume(self):
        pygame.mixer.music.set_volume(self.volume)
        for snd in ALL_SOUNDS:
            snd.set_volume(self.volume)

    # ── MODE 9 helpers ──────────────────────────────────────────────────────

    def get_mode9_params(self):
        """Returns (circle_r, hover_range, twitch_chance, two_triangles)
        hover_range is (min, max) seconds — a random value is drawn each move.
        Easy   diff=1: r=28, hover=0.8-1.0s,  twitch=0.0,   two_tri=False
        Medium diff=2: r=18, hover=0.33-0.5s, twitch=0.25,  two_tri=False
        Hard   diff=3: r=13, hover=0.25-0.33s,twitch=0.333, two_tri=True
        """
        if self.difficulty == 1:
            return 28, (0.8, 1.0),       0.0,   False
        if self.difficulty == 2:
            return 18, (1/3.0, 0.5),     0.25,  False
        return      13, (0.25, 1/3.0),   1/3.0, True

    def _build_triangle(self, cx, cy, size=160):
        verts = []
        for i in range(3):
            angle = math.radians(-90 + 120 * i)
            verts.append((cx + size * math.cos(angle),
                          cy + size * math.sin(angle)))
        return verts

    def _m9_roll_hover_target(self):
        """Draw a fresh randomised hover threshold."""
        _, hover_range, _, _ = self.get_mode9_params()
        self.m9_hover_target = random.uniform(*hover_range)

    def reset_mode9(self):
        self.common_reset("MODE9")
        _, _, _, two_tri = self.get_mode9_params()
        tri_size = 160
        if two_tri:
            cx_A, cx_B = WIDTH // 4, 3 * WIDTH // 4
        else:
            cx_A = cx_B = WIDTH // 2
        cy = HEIGHT // 2
        self.m9_tri_A = self._build_triangle(cx_A, cy, tri_size)
        self.m9_tri_B = self._build_triangle(cx_B, cy, tri_size)

        self.m9_circle_vertex   = 0
        self.m9_active_tri      = 0
        self.m9_hover_accum     = 0.0
        self.m9_anim_active     = False
        self.m9_anim_start      = 0.0
        self.m9_anim_duration   = 0.0
        self.m9_anim_from       = self.m9_tri_A[0]
        self.m9_anim_to         = self.m9_tri_A[0]
        self.m9_anim_cross      = False
        self.m9_jitter_x        = 0.0
        self.m9_jitter_y        = 0.0
        self.m9_jitter_timer    = 0.0
        self.m9_twitch_return   = None
        self.m9_twitch_origin   = 0
        self.m9_twitch_streak   = 0
        self.m9_tracking_time   = 0.0
        self.m9_total_stationary_time = 0.0
        self.m9_cross_next      = time.time() + random.uniform(5, 10)
        self._m9_roll_hover_target()

    def _m9_dest_pos(self):
        """Pixel position of the current destination vertex."""
        tri = self.m9_tri_A if self.m9_active_tri == 0 else self.m9_tri_B
        return tri[self.m9_circle_vertex]

    def _m9_visual_pos(self, now):
        """Interpolated visual position of the circle (used for draw + hit-test)."""
        if self.m9_anim_active:
            elapsed = now - self.m9_anim_start
            t = min(1.0, elapsed / max(self.m9_anim_duration, 1e-6))
            # Ease-out quad: fast start, gentle arrival
            t_ease = 1.0 - (1.0 - t) ** 2
            fx, fy = self.m9_anim_from
            tx, ty = self.m9_anim_to
            return (fx + (tx - fx) * t_ease,
                    fy + (ty - fy) * t_ease)
        return self._m9_dest_pos()

    def _m9_start_anim(self, from_pos, to_pos, is_cross, now):
        """Begin a dash animation between two pixel positions."""
        dist = math.hypot(to_pos[0] - from_pos[0], to_pos[1] - from_pos[1])
        # Speed: ~2200 px/s normal, ~3500 px/s cross-triangle
        speed = 3500.0 if is_cross else 2200.0
        self.m9_anim_duration = max(0.04, dist / speed)
        self.m9_anim_from     = from_pos
        self.m9_anim_to       = to_pos
        self.m9_anim_start    = now
        self.m9_anim_active   = True
        self.m9_anim_cross    = is_cross

    def _m9_do_move(self, now):
        """Trigger a vertex-to-vertex move (normal or twitch)."""
        _, _, twitch_chance, _ = self.get_mode9_params()
        from_pos = self._m9_visual_pos(now)
        other_verts = [v for v in range(3) if v != self.m9_circle_vertex]
        dest = random.choice(other_verts)

        # Each successive twitch halves the chance of the next one being a twitch
        # (streak=0 → full chance, streak=1 → half, streak=2 → quarter, etc.)
        adjusted_chance = twitch_chance * (0.5 ** self.m9_twitch_streak)
        is_twitch = (adjusted_chance > 0 and random.random() < adjusted_chance)

        if is_twitch:
            self.m9_twitch_streak += 1
            self.m9_twitch_origin = self.m9_circle_vertex
            self.m9_circle_vertex = dest
            tri = self.m9_tri_A if self.m9_active_tri == 0 else self.m9_tri_B
            self._m9_start_anim(from_pos, tri[dest], False, now)
            self.m9_twitch_return = now + self.m9_anim_duration + 0.07
        else:
            self.m9_twitch_streak = 0
            self.m9_circle_vertex = dest
            tri = self.m9_tri_A if self.m9_active_tri == 0 else self.m9_tri_B
            self._m9_start_anim(from_pos, tri[dest], False, now)
            self.m9_twitch_return = None

        self.m9_hover_accum = 0.0
        self._m9_roll_hover_target()

    def update_mode9(self, dt):
        now = time.time()
        r, _, _, two_tri = self.get_mode9_params()
        mx, my = self.virtual_mouse

        # ── Cross-triangle jump (hard, highest priority) ──────────────────────
        if two_tri and now >= self.m9_cross_next:
            from_pos = self._m9_visual_pos(now)
            self.m9_active_tri    = 1 - self.m9_active_tri
            self.m9_circle_vertex = random.randint(0, 2)
            tri = self.m9_tri_A if self.m9_active_tri == 0 else self.m9_tri_B
            self._m9_start_anim(from_pos, tri[self.m9_circle_vertex], True, now)
            self.m9_hover_accum   = 0.0
            self.m9_twitch_return = None
            self.m9_cross_next    = now + random.uniform(5, 10)
            self._m9_roll_hover_target()

        # ── Finish animation ──────────────────────────────────────────────────
        if self.m9_anim_active:
            elapsed = now - self.m9_anim_start
            if elapsed >= self.m9_anim_duration:
                self.m9_anim_active = False

        # ── Resolve pending twitch-return ─────────────────────────────────────
        if self.m9_twitch_return is not None and now >= self.m9_twitch_return:
            from_pos = self._m9_visual_pos(now)
            self.m9_circle_vertex = self.m9_twitch_origin
            tri = self.m9_tri_A if self.m9_active_tri == 0 else self.m9_tri_B
            self._m9_start_anim(from_pos, tri[self.m9_twitch_origin], False, now)
            self.m9_twitch_return = None
            self.m9_hover_accum   = 0.0

        # ── Visual position for hit-testing ──────────────────────────────────
        vx, vy = self._m9_visual_pos(now)
        dist = math.hypot(mx - vx, my - vy)
        on_circle = dist <= r

        # ── Jitter update (only when mouse is on circle and not animating) ────
        if on_circle and not self.m9_anim_active:
            self.m9_jitter_timer -= dt
            if self.m9_jitter_timer <= 0:
                amp = 1.8   # max pixel jitter
                self.m9_jitter_x = random.uniform(-amp, amp)
                self.m9_jitter_y = random.uniform(-amp, amp)
                self.m9_jitter_timer = 0.04  # resample every ~40ms
        else:
            # Smoothly decay jitter back to zero when not hovering
            decay = 1.0 - min(1.0, dt * 20)
            self.m9_jitter_x *= decay
            self.m9_jitter_y *= decay

        # ── Scoring ───────────────────────────────────────────────────────────
        # Count stationary time as: not animating OR past the SNAP_GRACE window.
        # Scoring is always allowed — pre-aiming during the dash scores too.
        SNAP_GRACE = 0.04
        past_grace = (not self.m9_anim_active) or \
                     (now - self.m9_anim_start >= SNAP_GRACE)

        if not self.m9_anim_active:
            self.m9_total_stationary_time += dt

        if on_circle and past_grace:
            self.m9_tracking_time += dt
            self.score += 10 * dt
            if now - self.last_tracking_sound > 0.1:
                TRACKING_SOUND.play()
                self.last_tracking_sound = now

        # ── Hover accumulation (only when fully stationary at dest) ──────────
        if on_circle and not self.m9_anim_active and self.m9_twitch_return is None:
            self.m9_hover_accum += dt
            if self.m9_hover_accum >= self.m9_hover_target:
                self._m9_do_move(now)

    # ── END MODE 9 helpers ──────────────────────────────────────────────────


    def create_particles(self, x, y, color, count=5):
        if len(self.particles) < 320:
            for _ in range(count):
                self.particles.append(Particle(x, y, color))
        self.particles.append(RingFX(x, y, color))

    def common_reset(self, mode_name):
        self.state = mode_name
        self.state_enter_time = time.time()
        self.targets = []
        self.score = 0
        self.start_time = time.time()
        self.hits = 0
        self.total_clicks = 0
        self.is_high_score = False
        self.particles = []
        self._hud_cache = None
        self._hud_cache_key = None

    def reset_mode1(self):
        self.common_reset("MODE1")
        self.spawn_target_mode1()

    def reset_mode2(self):
        self.common_reset("MODE2")
        r, _, speed, _, _ = self.get_diff_params_mode2()
        angle = random.uniform(0, math.pi * 2)
        self.last_angle = angle
        self.targets = [{
            'pos': [WIDTH / 2, HEIGHT / 2],
            'vel': [math.cos(angle) * speed, math.sin(angle) * speed],
            'r': r
        }]
        self.last_dir_change = time.time()

    def reset_mode3(self):
        self.common_reset("MODE3")
        for _ in range(3):
            self.spawn_target_mode3()

    def reset_mode4(self):
        self.common_reset("MODE4")
        self.micro_state = 0
        self.m4_hover_start = None
        self.targets = [{'pos': (WIDTH // 2, HEIGHT // 2), 'r': 12, 'type': 'CENTER'}]

    def reset_mode5(self):
        self.common_reset("MODE5")
        for _ in range(3):
            self.spawn_target_mode5()

    def reset_mode6(self):
        self.common_reset("MODE6")
        self.lives = 3
        self.last_life_count = 3
        self.speed_multiplier = 1.0
        self.last_spawn = time.time()
        self.last_heart_spawn = time.time()
        self.last_reverser_spawn = time.time()
        self.spawn_target_mode6()

    def get_r_mode1(self):
        return [32, 20, 12][self.difficulty - 1]

    def get_diff_params_mode2(self):
        if self.difficulty == 1: return 36, 0, 150, 1500, math.pi / 2
        if self.difficulty == 2: return 24, 0, 250, 1000, math.pi / 2
        if self.difficulty == 3: return 20, 0, 300, 2000, math.pi / 3
        return 24, 0, 250, 1000, math.pi / 2

    def get_r_mode3(self):
        return [40, 32, 20][self.difficulty - 1]

    def get_mode4_params(self):
        if self.difficulty == 1: return 12, 55
        if self.difficulty == 2: return 8, 52
        if self.difficulty == 3: return 5, 70
        return 8, 52

    def get_mode5_params(self):
        if self.difficulty == 1: return 32, 80, 25
        if self.difficulty == 2: return 24, 140, 40
        if self.difficulty == 3: return 16, 220, 50
        return 24, 140, 40

    def reset_mode7(self):
        self.common_reset("MODE7")
        self.last_spawn = time.time() + 0.5  # short grace before first spawn

    def reset_mode8(self):
        self.common_reset("MODE8")
        self.lives = 3
        self.last_life_count = 3
        self.m8_flash_active = False
        self.m8_reaction_times = []
        self.m8_false_flicks = 0
        self.m8_timeouts = 0
        self.m8_need_center_reset = False
        self.m8_flash_side = None
        self.m8_target_side = None
        interval, _, _, _ = self.get_mode8_params()
        self.m8_next_flash = time.time() + random.uniform(*interval)

    def get_mode7_params(self):
        # returns: r, (speed_min, speed_max), stop_dist_ranges, ttl, band_weights([top,mid,bot])
        if self.difficulty == 1:
            return 16, (120, 190), {0: (35, 85), 1: (135, 235), 2: (35, 85)}, 4.5, [0, 100, 0]
        if self.difficulty == 2:
            return 13, (155, 250), {0: (30, 80), 1: (130, 220), 2: (30, 80)}, 3.5, [15, 70, 15]
        return 10, (190, 300), {0: (28, 75), 1: (120, 210), 2: (28, 75)}, 2.5, [25, 50, 25]

    def get_mode8_params(self):
        # returns: flash_interval_range, window, side_zone_width, center_reset_width
        if self.difficulty == 1: return (2.5, 4.5), 1.4, max(1, int(WIDTH * 0.17)), max(1, int(WIDTH * 0.18))
        if self.difficulty == 2: return (2.0, 3.5), 1.1, max(1, int(WIDTH * 0.13)), max(1, int(WIDTH * 0.15))
        return (1.5, 2.8), 0.85, max(1, int(WIDTH * 0.09)), max(1, int(WIDTH * 0.12))

    def spawn_target_mode7(self):
        r, (spd_min, spd_max), stop_dist_ranges, ttl, band_weights = self.get_mode7_params()
        box_x, box_y, box_w, box_h = self.m7_box_x, self.m7_box_y, self.m7_box_w, self.m7_box_h

        # Choose side: easy=right only, hard=both
        if self.difficulty == 3:
            side = random.choice([-1, 1])   # -1=left exit, 1=right exit
        else:
            side = 1

        # Height band: weighted choice of top/mid/bot third
        band = random.choices([0, 1, 2], weights=band_weights)[0]
        band_h = box_h // 3
        if self.difficulty == 1:
            y = box_y + band_h + band_h // 2
        else:
            y = box_y + band * band_h + random.randint(r + 2, band_h - r - 2)
            y = max(box_y + r, min(box_y + box_h - r, y))

        # Spawn position: edge of box on chosen side
        if side == 1:
            spawn_x = box_x + box_w
        else:
            spawn_x = box_x

        band_speed_mul = {0: 1.0, 1: 1.2, 2: 0.7}
        speed = random.uniform(spd_min, spd_max) * band_speed_mul[band]
        stop_dist = random.uniform(*stop_dist_ranges[band])
        stop_x = spawn_x + side * stop_dist

        self.targets.append({
            'pos': [float(spawn_x), float(y)],
            'r': r,
            'side': side,
            'speed': speed,
            'stop_x': stop_x,
            'moving': True,
            'born': time.time(),
            'ttl': ttl,
            'spawn_time': time.time(),
            'band': band,
        })

    def update_mode7(self, dt):
        now = time.time()
        # Spawn rate: one target at a time up to 2 max
        max_t = 2
        if len(self.targets) < max_t and now - self.last_spawn > 1.9:
            self.spawn_target_mode7()
            self.last_spawn = now

        for t in self.targets[:]:
            if t['moving']:
                t['pos'][0] += t['side'] * t['speed'] * dt
                if t['side'] == 1 and t['pos'][0] >= t['stop_x']:
                    t['pos'][0] = t['stop_x']
                    t['moving'] = False
                elif t['side'] == -1 and t['pos'][0] <= t['stop_x']:
                    t['pos'][0] = t['stop_x']
                    t['moving'] = False
            # Expire if TTL exceeded
            if now - t['born'] > t['ttl']:
                self.targets.remove(t)

    def update_mode8(self, dt):
        now = time.time()
        interval, window, safe_w, center_w = self.get_mode8_params()
        mx = self.virtual_mouse[0]
        center_l = WIDTH // 2 - center_w // 2
        center_r = WIDTH // 2 + center_w // 2
        in_center = center_l <= mx <= center_r
        in_left = mx < safe_w
        in_right = mx > WIDTH - safe_w
        in_target = (self.m8_target_side == "left" and in_left) or (self.m8_target_side == "right" and in_right)
        in_wrong = (self.m8_flash_side == "left" and in_left) or (self.m8_flash_side == "right" and in_right)

        if self.m8_need_center_reset:
            if in_center:
                self.m8_need_center_reset = False
                self.m8_next_flash = now + random.uniform(*interval)
            return

        if self.m8_flash_active:
            elapsed = now - self.m8_flash_born
            if elapsed > window:
                self.m8_flash_active = False
                self.m8_timeouts += 1
                self.lives -= 1
                MISS_SOUND.play()
                self.last_life_count = self.lives
                if self.lives <= 0:
                    self.m8_avg_rt = (sum(self.m8_reaction_times) / len(self.m8_reaction_times)) if self.m8_reaction_times else 0
                    self.finish_game()
                    return
                self.m8_need_center_reset = True
            else:
                if in_target:
                    rt = now - self.m8_flash_born
                    self.m8_reaction_times.append(rt)
                    pts = max(100, int(1000 * (1.0 - rt / window) ** 1.5))
                    self.score += pts
                    self.hits += 1
                    FLASH_SOUND.play()
                    self.m8_flash_active = False
                    self.m8_need_center_reset = True
                elif in_wrong:
                    self.m8_false_flicks += 1
                    self.lives -= 1
                    MISS_SOUND.play()
                    self.last_life_count = self.lives
                    self.m8_flash_active = False
                    self.m8_need_center_reset = True
                    if self.lives <= 0:
                        self.m8_avg_rt = (sum(self.m8_reaction_times) / len(self.m8_reaction_times)) if self.m8_reaction_times else 0
                        self.finish_game()
                        return
        else:
            if now >= self.m8_next_flash and in_center:
                self.m8_flash_side = random.choice(["left", "right"])
                self.m8_target_side = "right" if self.m8_flash_side == "left" else "left"
                if self.m8_flash_side == "left":
                    # Between right edge of centre zone and left edge of safe zone
                    band_left  = center_l - 14
                    band_right = safe_w + 14
                    fx = random.randint(min(band_right, band_left), max(band_right, band_left))
                else:
                    # Between right edge of safe zone and left edge of centre zone
                    band_left  = WIDTH - safe_w - 14
                    band_right = center_r + 14
                    fx = random.randint(min(band_left, band_right), max(band_left, band_right))
                fy = HEIGHT // 2 + random.randint(-int(HEIGHT * 0.1), int(HEIGHT * 0.1))
                self.m8_flash_pos = (fx, fy)
                self.m8_flash_born = now
                self.m8_flash_active = True

    def get_mode6_params(self):
        if self.difficulty == 1: return 34, 200, 1.2, 5
        if self.difficulty == 2: return 26, 250, 0.8, 6
        if self.difficulty == 3: return 22, 250, 0.5, 7
        return 26, 250, 0.8, 6

    def spawn_target_mode1(self):
        r = self.get_r_mode1()
        sigma = HEIGHT / (4 + self.difficulty * 2)
        x = random.randint(100, WIDTH - 100)
        y = max(100, min(HEIGHT - 100, int(random.gauss(HEIGHT // 2, sigma))))
        self.targets = [{'pos': (x, y), 'r': r}]

    def spawn_target_mode3(self):
        r = self.get_r_mode3()
        padding = 10
        for _ in range(10):
            x = random.randint(r + padding + 50, WIDTH - r - padding - 50)
            y = random.randint(r + padding + 50, HEIGHT - r - padding - 50)
            valid_spawn = True
            for t in self.targets:
                dist = math.hypot(x - t['pos'][0], y - t['pos'][1])
                if dist < r + t['r'] + padding:
                    valid_spawn = False
                    break
            if valid_spawn:
                self.targets.append({'pos': (x, y), 'r': r})
                break

    def spawn_target_mode4(self):
        r, spread = self.get_mode4_params()
        angle = random.uniform(0, math.pi * 2)
        dist = random.uniform(spread * 0.35, spread * 0.75)
        cx, cy = WIDTH // 2, HEIGHT // 2
        x = cx + math.cos(angle) * dist
        y = cy + math.sin(angle) * dist
        self.targets = [{'pos': (x, y), 'r': r, 'type': 'FLICK'}]

    def spawn_target_mode5(self):
        r, speed, hp = self.get_mode5_params()
        x = random.randint(r, WIDTH - r)
        y = random.randint(r, HEIGHT - r)
        angle = random.uniform(0, math.pi * 2)
        vel = [math.cos(angle) * speed, math.sin(angle) * speed]
        self.targets.append({'pos': [x, y], 'vel': vel, 'r': r, 'hp': hp, 'max_hp': hp})

    def spawn_target_mode6(self):
        r, _, _, max_circles = self.get_mode6_params()
        if len(self.targets) >= max_circles:
            return
        now = time.time()
        y = random.randint(r, HEIGHT - r)
        is_heart = False
        heart_chance = 0.035 if self.difficulty == 3 else 0.05
        if now - self.last_heart_spawn > HEART_SPAWN_COOLDOWN and random.random() < heart_chance:
            is_heart = True
            self.last_heart_spawn = now
        has_shield = (self.difficulty == 3 and random.random() < 0.15)
        is_reverser = False
        is_lightning = False
        if self.difficulty == 3 and not is_heart and not has_shield:
            roll = random.random()
            if roll < 0.12:
                is_reverser = True
            elif roll < 0.19:
                is_lightning = True
        elif self.difficulty == 2 and not is_heart:
            if random.random() < 0.12:
                is_reverser = True
        # All targets spawn from the left edge and travel right
        x = -r
        _, base_spd, _, _ = self.get_mode6_params()
        # Reversers get a fixed speed unaffected by the time-based multiplier
        if is_lightning:
            spawn_speed = base_spd * 3.5   # starts very fast
        elif is_reverser:
            spawn_speed = base_spd
        else:
            spawn_speed = base_spd * self.speed_multiplier
        self.targets.append({
            'pos': [x, y],
            'r': r,
            'direction': 1,
            'speed': spawn_speed,
            'has_shield': has_shield and not is_heart,
            'shielded': has_shield and not is_heart,
            'is_heart': is_heart,
            'is_reverser': is_reverser,
            'is_lightning': is_lightning,
            'next_reverse': now + random.uniform(0.3, 0.8) if is_reverser else None,
        })


    # ── MODE 10: Stage Rush ("bleep test" style) ────────────────────────────
    def get_mode10_params(self, stage):
        """Returns (target_count, radius, time_limit_seconds) for a stage.
        Every stage: +2 targets, smaller targets, less time per target."""
        base_r, base_tpt, shrink = {1: (30, 1.9, 0.945), 2: (24, 1.6, 0.94), 3: (19, 1.35, 0.935)}[self.difficulty]
        count = min(40, 5 + 2 * (stage - 1))
        r = max(6, int(round(base_r * shrink ** (stage - 1))))
        tpt = max(0.5, base_tpt - 0.07 * (stage - 1))
        return count, r, round(1.5 + count * tpt, 1)

    def reset_mode10(self):
        self.common_reset("MODE10")
        self.m10_stage = 1
        self.m10_cleared_stage = 0
        self.m10_bonus = 0
        self._m10_begin_break(first=True)

    def _m10_begin_break(self, first=False):
        self.m10_phase = "BREAK"
        self.m10_break_left = 1.6 if first else 2.0
        self.targets = []
        count, _, limit = self.get_mode10_params(self.m10_stage)
        self.m10_total = count
        self.m10_time_limit = limit
        self.m10_time_left = limit

    def _m10_start_stage(self):
        count, r, limit = self.get_mode10_params(self.m10_stage)
        self.m10_phase = "PLAY"
        self.m10_total = count
        self.m10_time_limit = self.m10_time_left = limit
        self.m10_last_tick = -1
        now = time.time()
        top = 96
        pad = max(8, r // 2)
        placed = []
        for _ in range(count):
            for attempt in range(80):
                margin = r + 24
                x = random.randint(margin, WIDTH - margin)
                y = random.randint(top + r, HEIGHT - margin)
                sep = (r * 2 + pad) if attempt < 60 else (r * 2 + 2)
                if all(math.hypot(x - px, y - py) >= sep for px, py in placed):
                    break
            placed.append((x, y))
        self.targets = [{'pos': (x, y), 'r': r, 'born': now + i * 0.012} for i, (x, y) in enumerate(placed)]
        STAGE_START_SOUND.play()

    def update_mode10(self, dt):
        if self.m10_phase == "BREAK":
            self.m10_break_left -= dt
            if self.m10_break_left <= 0:
                self._m10_start_stage()
            return
        self.m10_time_left -= dt
        secs = int(math.ceil(max(0.0, self.m10_time_left)))
        if secs <= 3 and secs != self.m10_last_tick and self.m10_time_left > 0:
            self.m10_last_tick = secs
            TICK_SOUND.play()
        if self.m10_time_left <= 0:
            self.m10_time_left = 0.0
            MISS_SOUND.play()
            self.finish_game()

    def _m10_on_hit(self):
        if self.targets:
            return
        # Stage cleared
        bonus = int(self.m10_time_left * 50) + 250 * self.m10_stage
        self.score += bonus
        self.m10_bonus = bonus
        self.m10_cleared_stage = self.m10_stage
        STAGE_CLEAR_SOUND.play()
        self.create_particles(WIDTH // 2, HEIGHT // 2, COLOR_GOLD, 12)
        self.m10_stage += 1
        self._m10_begin_break()
        # Keep the cleared stage's remaining-time shown in banner via m10_bonus only

    def handle_input(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.save_settings()
                self.running = False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.state == "MENU":
                        self.save_settings()
                        self.running = False
                    else:
                        if self.state == "CROSSHAIR":
                            self.save_settings()
                        self.state = "MENU"
                        self.state_enter_time = time.time()
                elif self.state == "GAMEOVER" and event.key in (pygame.K_r, pygame.K_RETURN, pygame.K_SPACE):
                    fn = getattr(self, "reset_" + self._last_mode.lower(), None)
                    if fn:
                        fn()
            if event.type == pygame.MOUSEMOTION:
                self.virtual_mouse[0] += event.rel[0] * self.sensitivity
                self.virtual_mouse[1] += event.rel[1] * self.sensitivity
                self.virtual_mouse[0] = max(0, min(WIDTH, self.virtual_mouse[0]))
                self.virtual_mouse[1] = max(0, min(HEIGHT, self.virtual_mouse[1]))
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.mouse_held = True
                if self.state == "MENU":
                    self.handle_menu_click()
                elif self.state == "CROSSHAIR":
                    self.handle_crosshair_click()
                elif self.state in ["MODE1", "MODE3", "MODE4", "MODE6", "MODE7", "MODE10"]:
                    self.handle_click_modes()
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mouse_held = False

    def handle_menu_click(self):
        starters = {f"START_{i}": getattr(self, f"reset_mode{i}") for i in range(1, 11)}
        for btn in self.buttons:
            if btn.rect.collidepoint(self.virtual_mouse):
                if btn.action in starters:
                    starters[btn.action]()
                elif btn.action == "EXIT":
                    self.save_settings()
                    self.running = False
                elif btn.action == "TOGGLE_DIFF":
                    self.difficulty = (self.difficulty % 3) + 1
                    btn.text = DIFF_LABELS[self.difficulty]
                    btn.accent = DIFF_COLORS[self.difficulty]
                elif btn.action == "CROSSHAIR":
                    self.state = "CROSSHAIR"
                    self.state_enter_time = time.time()
                break

    def handle_crosshair_click(self):
        pos = self.virtual_mouse
        for rect, (sid, _) in zip(self.ch_style_rects, CH_STYLES):
            if rect.collidepoint(pos):
                self.crosshair_style = sid
        for rect, (clr, _) in zip(self.ch_color_rects, CH_COLORS):
            if rect.collidepoint(pos):
                self.crosshair_color = clr
        if self.ch_btn_outline.collidepoint(pos):
            self.crosshair_outline = not self.crosshair_outline
        elif self.ch_btn_dot.collidepoint(pos):
            self.crosshair_dot = not self.crosshair_dot
        elif self.ch_btn_reset.collidepoint(pos):
            d = CH_DEFAULTS
            self.crosshair_style, self.crosshair_color = d["style"], d["color"]
            self.crosshair_size, self.crosshair_width = d["size"], d["width"]
            self.crosshair_gap, self.crosshair_opacity = d["gap"], d["opacity"]
            self.crosshair_outline, self.crosshair_dot = d["outline"], d["dot"]
            self.ch_size_slider.set_value(d["size"])
            self.ch_width_slider.set_value(d["width"])
            self.ch_gap_slider.set_value(d["gap"])
            self.ch_opacity_slider.set_value(d["opacity"])

    def handle_click_modes(self):
        if self.state == "MODE10" and self.m10_phase != "PLAY":
            return
        self.total_clicks += 1
        mx, my = self.virtual_mouse
        hit = None

        if self.state == "MODE4":
            t = self.targets[0]
            dist = math.hypot(mx - t['pos'][0], my - t['pos'][1])
            if dist <= t['r']:
                self.hits += 1
                if t['type'] == 'CENTER':
                    POP_SOUND.play()
                    self.create_particles(t['pos'][0], t['pos'][1], COLOR_BLUE, 3)
                    self.spawn_target_mode4()
                else:
                    self.score += 1
                    self.targets = [{'pos': (WIDTH // 2, HEIGHT // 2), 'r': 12, 'type': 'CENTER'}]
                    SHIELD_BREAK_SOUND.play()
                    self.create_particles(t['pos'][0], t['pos'][1], COLOR_ORANGE, 5)
            return

        for t in self.targets:
            dist = math.hypot(mx - t['pos'][0], my - t['pos'][1])
            if dist <= t['r']:
                hit = t
                break

        if hit:
            self.hits += 1
            if hit.get('is_heart', False):
                if self.lives < 3: self.lives += 1
                self.score += 200
                self.targets.remove(hit)
                POP_SOUND.play()
                self.create_particles(hit['pos'][0], hit['pos'][1], COLOR_HEART, 7)
                return

            if self.state == "MODE6" and hit.get('shielded', False):
                hit['shielded'] = False
                self.score += 50
                SHIELD_BREAK_SOUND.play()
                self.create_particles(hit['pos'][0], hit['pos'][1], COLOR_SHIELD, 4)
                return

            self.score += 100
            self.targets.remove(hit)
            POP_SOUND.play()
            self.create_particles(hit['pos'][0], hit['pos'][1], COLOR_RED, 5)

            if self.state == "MODE1": self.spawn_target_mode1()
            if self.state == "MODE3": self.spawn_target_mode3()
            if self.state == "MODE10": self._m10_on_hit()
            if self.state == "MODE7":
                age = time.time() - hit['born']
                ttl = hit['ttl']
                bonus = max(0, int(300 * (1.0 - age / ttl) ** 1.5))
                self.score += bonus

    def update(self):
        dt = min(0.1, CLOCK.get_time() / 1000.0)

        if self.particles:
            alive = []
            for p in self.particles:
                p.update(dt)
                if p.life > 0:
                    alive.append(p)
            self.particles = alive

        if self.state == "MENU":
            self.sensitivity = self.slider.update(self.virtual_mouse, self.mouse_held)
            old_volume = self.volume
            self.volume = self.volume_slider.update(self.virtual_mouse, self.mouse_held)
            if old_volume != self.volume:
                self.update_volume()
            for btn in self.buttons:
                btn.check_hover(self.virtual_mouse)
                btn.tick(dt)

        elif self.state == "CROSSHAIR":
            vm, mh = self.virtual_mouse, self.mouse_held
            self.crosshair_size = int(self.ch_size_slider.update(vm, mh))
            self.crosshair_width = int(self.ch_width_slider.update(vm, mh))
            self.crosshair_gap = int(self.ch_gap_slider.update(vm, mh))
            self.crosshair_opacity = int(self.ch_opacity_slider.update(vm, mh))

        elif self.state == "MODE4":
            if self.targets:
                t = self.targets[0]
                if t.get('type') == 'CENTER':
                    mx, my = self.virtual_mouse
                    dist = math.hypot(mx - t['pos'][0], my - t['pos'][1])
                    if dist <= t['r']:
                        if self.m4_hover_start is None:
                            self.m4_hover_start = time.time()
                        elif time.time() - self.m4_hover_start >= 0.12:
                            self.total_clicks += 1
                            self.hits += 1
                            POP_SOUND.play()
                            self.create_particles(t['pos'][0], t['pos'][1], COLOR_BLUE, 3)
                            self.spawn_target_mode4()
                            self.m4_hover_start = None
                    else:
                        self.m4_hover_start = None

        elif self.state == "MODE2":
            self.update_mode2(dt)
        elif self.state == "MODE5":
            self.update_mode5(dt)
        elif self.state == "MODE6":
            self.update_mode6(dt)
        elif self.state == "MODE7":
            self.update_mode7(dt)
        elif self.state == "MODE8":
            self.update_mode8(dt)
        elif self.state == "MODE9":
            self.update_mode9(dt)
        elif self.state == "MODE10":
            self.update_mode10(dt)

        if self.state in ["MODE1", "MODE2", "MODE3", "MODE4", "MODE5", "MODE7"]:
            if time.time() - self.start_time > 30:
                self.finish_game()

        if self.state == "MODE9":
            if time.time() - self.start_time > 60:
                self.finish_game()

    def finish_game(self):
        self._last_mode = self.state
        if self.state == "MODE8":
            self.m8_avg_rt = (sum(self.m8_reaction_times) / len(self.m8_reaction_times)) if self.m8_reaction_times else 0
        prev_best = DataManager.load_scores().get(self.state.lower(), 0)
        self.is_high_score = DataManager.save_score(self.state.lower(), int(self.score))
        self.prev_best = prev_best
        self.refresh_best_labels()
        self.state = "GAMEOVER"
        self.state_enter_time = time.time()

    def update_mode2(self, dt):
        t = self.targets[0]
        r, _, speed, change_freq, max_angle_change = self.get_diff_params_mode2()

        t['pos'][0] += t['vel'][0] * dt
        t['pos'][1] += t['vel'][1] * dt

        if t['pos'][0] < r or t['pos'][0] > WIDTH - r:
            t['vel'][0] *= -1
            t['pos'][0] = max(r, min(WIDTH - r, t['pos'][0]))
        if t['pos'][1] < r or t['pos'][1] > HEIGHT - r:
            t['vel'][1] *= -1
            t['pos'][1] = max(r, min(HEIGHT - r, t['pos'][1]))

        if (time.time() - self.last_dir_change) * 1000 > change_freq:
            new_angle = random.uniform(0, math.pi * 2)
            angle_diff = (new_angle - self.last_angle) % (2 * math.pi)
            if angle_diff > math.pi: angle_diff -= 2 * math.pi
            if abs(angle_diff) > max_angle_change:
                if angle_diff > 0:
                    new_angle = self.last_angle + max_angle_change
                else:
                    new_angle = self.last_angle - max_angle_change
            t['vel'] = [math.cos(new_angle) * speed, math.sin(new_angle) * speed]
            self.last_angle = new_angle
            self.last_dir_change = time.time()

        dist = math.hypot(self.virtual_mouse[0] - t['pos'][0], self.virtual_mouse[1] - t['pos'][1])
        if dist <= r:
            self.score += (100 * dt)
            t['active'] = True
            if time.time() - self.last_tracking_sound > 0.1:
                TRACKING_SOUND.play()
                self.last_tracking_sound = time.time()
        else:
            t['active'] = False

    def update_mode5(self, dt):
        mx, my = self.virtual_mouse
        r, _, _ = self.get_mode5_params()
        dead_targets = []
        for t in self.targets:
            t['pos'][0] += t['vel'][0] * dt
            t['pos'][1] += t['vel'][1] * dt
            if t['pos'][0] < r or t['pos'][0] > WIDTH - r:
                t['vel'][0] *= -1
                t['pos'][0] = max(r, min(WIDTH - r, t['pos'][0]))
            if t['pos'][1] < r or t['pos'][1] > HEIGHT - r:
                t['vel'][1] *= -1
                t['pos'][1] = max(r, min(HEIGHT - r, t['pos'][1]))
            dist = math.hypot(mx - t['pos'][0], my - t['pos'][1])
            if dist <= r:
                t['hp'] -= dt * 30
                t['active'] = True
                self.score += 50 * dt
                if t['hp'] <= 0:
                    dead_targets.append(t)
            else:
                t['active'] = False
        for dt_target in dead_targets:
            self.targets.remove(dt_target)
            self.score += 500
            POP_SOUND.play()
            self.create_particles(dt_target['pos'][0], dt_target['pos'][1], COLOR_GREEN, 6)
            self.spawn_target_mode5()

    def update_mode6(self, dt):
        r, base_speed, spawn_rate, _ = self.get_mode6_params()
        if self.lives < self.last_life_count:
            self.speed_multiplier = 1.0
            self.last_life_count = self.lives
        self.speed_multiplier = min(2.0, self.speed_multiplier + 0.02 * dt)
        actual_speed = base_speed * self.speed_multiplier
        now = time.time()

        if now - self.last_spawn > spawn_rate:
            self.spawn_target_mode6()
            self.last_spawn = now

        for t in self.targets[:]:
            if t.get('is_reverser') and t['next_reverse'] and now >= t['next_reverse']:
                if t['direction'] == 1:
                    t['direction'] = -1
                    t['speed'] = base_speed * random.uniform(0.5, 0.9)
                    t['next_reverse'] = now + random.uniform(0.25, 0.5)
                else:
                    t['direction'] = 1
                    t['speed'] = base_speed * random.uniform(0.8, 1.2)
                    t['next_reverse'] = now + random.uniform(0.8, 1.8)

            move_speed = t['speed'] if (t.get('is_reverser') or t.get('is_lightning')) else actual_speed
            # Lightning: decelerates as it approaches the right side
            if t.get('is_lightning'):
                progress = max(0.0, min(1.0, t['pos'][0] / WIDTH))
                decel = 1.0 - progress * 0.82   # slows to ~18% speed at right edge
                t['pos'][0] += t['direction'] * move_speed * decel * dt
            else:
                t['pos'][0] += t['direction'] * move_speed * dt

            if t['pos'][0] < -r * 3:
                self.targets.remove(t)
                continue
            if t['pos'][0] > WIDTH + r:
                self.lives -= 1
                self.targets.remove(t)
                if self.lives <= 0:
                    self.finish_game()


    # ── Drawing ─────────────────────────────────────────────────────────────
    def _draw_crosshair(self, surface, cx, cy):
        draw_crosshair(surface, cx, cy, self.crosshair_style, self.crosshair_color, self.crosshair_size,
                       self.crosshair_width, self.crosshair_gap, self.crosshair_outline,
                       self.crosshair_dot, self.crosshair_opacity)

    def draw(self):
        if self.state in ("MENU", "CROSSHAIR", "GAMEOVER"):
            SCREEN.blit(self.menu_bg, (0, 0))
        elif self.state == "MODE8":
            if self.m8_bg is None or self.m8_bg_diff != self.difficulty:
                self.m8_bg, self.m8_bg_diff = self._build_m8_bg(), self.difficulty
            SCREEN.blit(self.m8_bg, (0, 0))
        else:
            SCREEN.fill(COLOR_BG)

        if self.state == "MENU":
            self.draw_menu()
        elif self.state == "CROSSHAIR":
            self.draw_crosshair_menu()
        elif self.state == "GAMEOVER":
            self.draw_gameover()
        else:
            self.draw_game()

        for particle in self.particles:
            particle.draw(SCREEN)

        cx, cy = int(self.virtual_mouse[0]), int(self.virtual_mouse[1])
        if self.state in ("MENU", "GAMEOVER", "CROSSHAIR"):
            pygame.draw.circle(SCREEN, (235, 235, 240), (cx, cy), 5)
            pygame.draw.circle(SCREEN, (0, 0, 0), (cx, cy), 5, 1)
            pygame.draw.circle(SCREEN, COLOR_ACCENT, (cx, cy), 9, 1)
        else:
            self._draw_crosshair(SCREEN, cx, cy)

        pygame.display.flip()

    def _panel(self, rect, fill=COLOR_MENU_PANEL, border=COLOR_MENU_PANEL_BORDER, radius=16):
        pygame.draw.rect(SCREEN, fill, rect, border_radius=radius)
        pygame.draw.rect(SCREEN, border, rect, 2, border_radius=radius)

    def draw_menu(self):
        hdr_h = self.menu_hdr_h
        pygame.draw.rect(SCREEN, COLOR_MENU_HEADER_BG, (0, 0, WIDTH, hdr_h))
        pygame.draw.line(SCREEN, COLOR_ACCENT, (WIDTH // 5, hdr_h - 2), (4 * WIDTH // 5, hdr_h - 2), 2)
        pygame.draw.line(SCREEN, (0, 110, 90), (WIDTH // 5, hdr_h), (4 * WIDTH // 5, hdr_h), 1)
        title = txt(FONT_LG, "LITEAIM", COLOR_TEXT)
        ver = txt(FONT_XSM, f"V{VERSION}", COLOR_ACCENT)
        tw = title.get_width() + 10 + ver.get_width()
        tx = WIDTH // 2 - tw // 2
        SCREEN.blit(title, (tx, 14))
        SCREEN.blit(ver, (tx + title.get_width() + 10, 14 + title.get_height() - ver.get_height() - 12))
        blit_center(SCREEN, txt(FONT_XSM, "Choose a drill — mouse to select", COLOR_DIM), WIDTH // 2, 82)

        first, last = self.mode_buttons[0].rect, self.mode_buttons[-1].rect
        self._panel(first.union(last).inflate(36, 32))
        for btn in self.buttons:
            btn.draw(SCREEN)

        bar = pygame.Rect(WIDTH // 2 - 340, HEIGHT - 238, 680, 118)
        self._panel(bar, (20, 22, 32), (48, 52, 68), 14)
        self.slider.draw(SCREEN)
        self.volume_slider.draw(SCREEN)

    def _toggle_button(self, rect, label, on):
        hov = rect.collidepoint(self.virtual_mouse)
        bg = COLOR_ACCENT if on else ((60, 64, 82) if hov else COLOR_UI_BG)
        pygame.draw.rect(SCREEN, bg, rect, border_radius=8)
        pygame.draw.rect(SCREEN, (255, 255, 255) if (on or hov) else (110, 114, 134), rect, 2, border_radius=8)
        blit_center(SCREEN, txt(FONT_SM, f"{label}: {'ON' if on else 'OFF'}" if label != "Reset" else label,
                                (0, 0, 0) if on else COLOR_TEXT), rect.centerx, rect.centery)

    def draw_crosshair_menu(self):
        blit_center(SCREEN, txt(FONT_LG, "CROSSHAIR CUSTOMISER", COLOR_ACCENT), WIDTH // 2, 70)
        left = self.ch_left
        cur = self.crosshair_color
        cur_rgb = rainbow_color() if cur == "RAINBOW" else cur
        SCREEN.blit(txt(FONT_SM, "Style", COLOR_TEXT), (left, 118))

        mouse = self.virtual_mouse
        for rect, (sid, name) in zip(self.ch_style_rects, CH_STYLES):
            sel = self.crosshair_style == sid
            hov = rect.collidepoint(mouse)
            pygame.draw.rect(SCREEN, (52, 58, 78) if (sel or hov) else (32, 35, 48), rect, border_radius=8)
            pygame.draw.rect(SCREEN, COLOR_ACCENT if sel else ((120, 126, 150) if hov else (64, 68, 88)),
                             rect, 3 if sel else 2, border_radius=8)
            draw_crosshair(SCREEN, rect.centerx, rect.y + rect.h // 2 - 8, sid, cur, 12, 2, 4,
                           self.crosshair_outline, self.crosshair_dot, 100)
            blit_center(SCREEN, txt(FONT_XXS, name, COLOR_ACCENT if sel else COLOR_DIM),
                        rect.centerx, rect.bottom - 12)

        names = {c: n for c, n in CH_COLORS}
        SCREEN.blit(txt(FONT_SM, f"Colour — {names.get(cur, 'Custom')}", COLOR_TEXT), (left, self.ch_color_label_y))
        for rect, (clr, name) in zip(self.ch_color_rects, CH_COLORS):
            sel = (cur == clr)
            if clr == "RAINBOW":
                n = 6
                for k in range(n):
                    seg = pygame.Rect(rect.x + k * rect.w // n, rect.y, rect.w // n + 1, rect.h)
                    r_, g_, b_ = colorsys.hsv_to_rgb(k / n, 0.85, 1.0)
                    pygame.draw.rect(SCREEN, (int(r_ * 255), int(g_ * 255), int(b_ * 255)), seg)
            else:
                pygame.draw.rect(SCREEN, clr, rect, border_radius=6)
            hov = rect.collidepoint(mouse)
            pygame.draw.rect(SCREEN, (255, 255, 255) if sel else ((200, 200, 210) if hov else (80, 84, 100)),
                             rect, 3 if sel else 1, border_radius=6)

        SCREEN.blit(txt(FONT_SM, "Options", COLOR_TEXT), (left, self.ch_opt_label_y))
        self._toggle_button(self.ch_btn_outline, "Outline", self.crosshair_outline)
        self._toggle_button(self.ch_btn_dot, "Centre dot", self.crosshair_dot)
        self._toggle_button(self.ch_btn_reset, "Reset", False)
        for s in (self.ch_size_slider, self.ch_width_slider, self.ch_gap_slider, self.ch_opacity_slider):
            s.draw(SCREEN)

        # Live preview: on a dark field and over a target
        a, b = self.ch_prev_rect_a, self.ch_prev_rect_b
        SCREEN.blit(txt(FONT_SM, "Preview", COLOR_TEXT), (a.x, 118))
        pygame.draw.rect(SCREEN, (22, 24, 34), a, border_radius=10)
        pygame.draw.rect(SCREEN, (22, 24, 34), b, border_radius=10)
        for rr in (a, b):
            pygame.draw.rect(SCREEN, (64, 68, 88), rr, 2, border_radius=10)
        draw_target(SCREEN, (b.centerx - 50, b.centery), 24, COLOR_RED)
        draw_target(SCREEN, (b.centerx + 56, b.centery - 20), 12, COLOR_RED)
        draw_target(SCREEN, (b.centerx + 50, b.centery + 34), 8, COLOR_RED)
        for rr in (a, b):
            xx = rr.centerx - 50 if rr is b else rr.centerx
            self._draw_crosshair(SCREEN, xx, rr.centery)
        blit_center(SCREEN, txt(FONT_XXS, "ON TARGET", COLOR_DIM), b.centerx, b.bottom - 10)
        blit_center(SCREEN, txt(FONT_XXS, "ON DARK", COLOR_DIM), a.centerx, a.bottom - 10)

        blit_center(SCREEN, txt(FONT_SM, "Press ESC to save and return", (150, 150, 165)), WIDTH // 2, HEIGHT - 40)

    def _hud_pill(self, text, font=FONT_MD):
        s = font.render(text, True, COLOR_TEXT)
        pill = pygame.Surface((s.get_width() + 32, s.get_height() + 14), pygame.SRCALPHA)
        pygame.draw.rect(pill, (10, 12, 20, 170), pill.get_rect(), border_radius=pill.get_height() // 2)
        pygame.draw.rect(pill, (*COLOR_ACCENT, 90), pill.get_rect(), 1, border_radius=pill.get_height() // 2)
        pill.blit(s, (16, 7))
        return pill

    def _hud(self, key, text, font=FONT_MD):
        if key != self._hud_cache_key:
            self._hud_cache = self._hud_pill(text, font)
            self._hud_cache_key = key
        SCREEN.blit(self._hud_cache, (16, 14))
        return self._hud_cache.get_height()

    def _draw_lives(self, y, maxlives=3):
        for i in range(maxlives):
            col = COLOR_HEART if i < self.lives else (58, 58, 74)
            SCREEN.blit(heart_sprite(13, col), (18 + i * 32, y))

    def _time_bar(self, ratio, color=None):
        ratio = max(0.0, min(1.0, ratio))
        col = color or lerp_col(COLOR_RED, COLOR_ACCENT, min(1.0, ratio * 2.2))
        pygame.draw.rect(SCREEN, (34, 36, 50), (0, 0, WIDTH, 5))
        pygame.draw.rect(SCREEN, col, (0, 0, int(WIDTH * ratio), 5))

    def _draw_mode10(self):
        now = time.time()
        for t in self.targets:
            age = now - t['born']
            if age < 0:
                continue
            r = t['r']
            if age < 0.15:
                r = max(2, int(r * (0.3 + 0.7 * age / 0.15)))
            draw_target(SCREEN, t['pos'], r, (255, 120, 70))
        cx = WIDTH // 2
        if self.m10_phase == "PLAY":
            ratio = self.m10_time_left / self.m10_time_limit
            self._time_bar(ratio)
            tcol = COLOR_RED if self.m10_time_left < 3 else COLOR_TEXT
            blit_center(SCREEN, txt(FONT_LG, f"{self.m10_time_left:.1f}", tcol), cx, 48)
        else:
            self._time_bar(1.0, (60, 64, 84))
            nxt, r, limit = self.m10_stage, self.get_mode10_params(self.m10_stage)[1], self.m10_time_limit
            if self.m10_cleared_stage:
                blit_center(SCREEN, txt(FONT_XL, f"STAGE {self.m10_cleared_stage} CLEARED", COLOR_GREEN), cx, HEIGHT // 2 - 90)
                blit_center(SCREEN, txt(FONT_MD, f"+{self.m10_bonus} bonus", COLOR_GOLD), cx, HEIGHT // 2 - 20)
                head = f"NEXT: STAGE {nxt}"
            else:
                head = "STAGE 1"
                blit_center(SCREEN, txt(FONT_MD, "Get ready", COLOR_DIM), cx, HEIGHT // 2 - 40)
            blit_center(SCREEN, txt(FONT_LG, head, COLOR_ACCENT), cx, HEIGHT // 2 + 40)
            info = f"{self.m10_total} targets  ·  {limit:.1f}s  ·  size {r * 2}px"
            blit_center(SCREEN, txt(FONT_SM, info, COLOR_TEXT), cx, HEIGHT // 2 + 92)
            span = 2.0 if self.m10_cleared_stage else 1.6
            frac = max(0.0, min(1.0, self.m10_break_left / span))
            bar = pygame.Rect(cx - 160, HEIGHT // 2 + 124, 320, 6)
            pygame.draw.rect(SCREEN, (40, 44, 60), bar, border_radius=3)
            pygame.draw.rect(SCREEN, COLOR_ACCENT, (bar.x, bar.y, int(bar.w * (1 - frac)), bar.h), border_radius=3)
        left = len(self.targets) if self.m10_phase == "PLAY" else self.m10_total
        acc = min(100, (self.hits * 100 // self.total_clicks) if self.total_clicks > 0 else 0)
        self._hud((10, self.m10_stage, int(self.score), left, self.m10_total, acc),
                  f"Stage {self.m10_stage} | Score: {int(self.score)} | Left: {left}/{self.m10_total} | Acc: {acc}%",
                  FONT_SM)

    def draw_game(self):
        st = self.state
        accuracy = min(100, (self.hits * 100 // self.total_clicks) if self.total_clicks > 0 else 0)
        now = time.time()

        if st == "MODE7":
            bx, by = self.m7_box_x, self.m7_box_y
            SCREEN.blit(self.m7_bg, (bx - 4, by - 4))
            for t in self.targets:
                pos = (int(t['pos'][0]), int(t['pos'][1]))
                age_ratio = min(1.0, (now - t['born']) / t['ttl'])
                g = int(60 * (1.0 - age_ratio)) // 6 * 6
                draw_target(SCREEN, pos, t['r'], (235, g, g))
                angle_span = (1.0 - age_ratio) * 2 * math.pi
                if angle_span > 0.1:
                    arc_r = pygame.Rect(pos[0] - t['r'] - 5, pos[1] - t['r'] - 5, (t['r'] + 5) * 2, (t['r'] + 5) * 2)
                    pygame.draw.arc(SCREEN, COLOR_ACCENT, arc_r, math.pi / 2, math.pi / 2 + angle_span, 2)

        elif st == "MODE8":
            _, window, safe_w, center_w = self.get_mode8_params()
            if self.m8_flash_active:
                elapsed = now - self.m8_flash_born
                fade = max(0.2, 1.0 - elapsed / window)
                # Highlight the zone to flick to
                if self._m8_hl is None or self._m8_hl.get_width() != safe_w:
                    self._m8_hl = pygame.Surface((safe_w, HEIGHT)).convert()
                    self._m8_hl.fill((60, 235, 100))
                self._m8_hl.set_alpha(int(40 + 25 * math.sin(now * 14)))
                SCREEN.blit(self._m8_hl, (0, 0) if self.m8_target_side == "left" else (WIDTH - safe_w, 0))
                radius = max(6, int(18 * fade))
                draw_target(SCREEN, self.m8_flash_pos, radius, COLOR_FLASH, glow=True)
                ring_r = int(radius * 2.5 * fade)
                if ring_r > radius:
                    pygame.draw.circle(SCREEN, (180, 40, 40), self.m8_flash_pos, ring_r, 1)
                msg = f"Flash {self.m8_flash_side.upper()} -> Flick {self.m8_target_side.upper()}"
            elif self.m8_need_center_reset:
                msg = "Return crosshair to centre to arm next flash"
            else:
                msg = "Hold centre, wait for side flash"
            blit_center(SCREEN, txt(FONT_SM, msg, COLOR_TEXT), WIDTH // 2, 110)

        elif st == "MODE9":
            r, _, _, two_tri = self.get_mode9_params()
            tris = (self.m9_tri_A, self.m9_tri_B) if two_tri else (self.m9_tri_A,)
            for verts in tris:
                pygame.draw.polygon(SCREEN, (34, 37, 52), [(int(x), int(y)) for x, y in verts], 1)
                for vx, vy in verts:
                    pygame.draw.circle(SCREEN, (62, 66, 90), (int(vx), int(vy)), 5)
            if two_tri:
                pygame.draw.line(SCREEN, (40, 44, 60), (WIDTH // 2, 80), (WIDTH // 2, HEIGHT - 80), 1)
            vx, vy = self._m9_visual_pos(now)
            if self.m9_anim_active:
                dur = max(self.m9_anim_duration, 1e-6)
                t_now = min(1.0, (now - self.m9_anim_start) / dur)
                fx, fy = self.m9_anim_from
                tx, ty = self.m9_anim_to
                for gi in range(5):
                    lag = (gi + 1) / 6.0
                    gt = max(0.0, t_now - lag * 0.35)
                    ge = 1.0 - (1.0 - gt) ** 2
                    af = (1.0 - lag) * 0.45
                    gc = lerp_col(COLOR_BG, COLOR_ACCENT, af)
                    pygame.draw.circle(SCREEN, gc, (int(fx + (tx - fx) * ge), int(fy + (ty - fy) * ge)),
                                       max(2, int(r * (0.55 + 0.35 * (1.0 - lag)))))
            draw_target(SCREEN, (vx + self.m9_jitter_x, vy + self.m9_jitter_y), r, COLOR_ACCENT)

        elif st == "MODE10":
            self._draw_mode10()

        else:
            for t in self.targets:
                pos = (int(t['pos'][0]), int(t['pos'][1]))
                glow = False
                if st in ("MODE2", "MODE5"):
                    glow = bool(t.get('active'))
                    color = COLOR_GREEN if glow else COLOR_RED
                    if st == "MODE5":
                        hp_pct = max(0, t['hp'] / t['max_hp'])
                        bar = pygame.Rect(pos[0] - 22, pos[1] - t['r'] - 16, 44, 8)
                        pygame.draw.rect(SCREEN, (50, 52, 64), bar, border_radius=4)
                        if hp_pct > 0:
                            pygame.draw.rect(SCREEN, lerp_col(COLOR_RED, COLOR_GREEN, hp_pct),
                                             (bar.x, bar.y, int(bar.w * hp_pct), bar.h), border_radius=4)
                elif st == "MODE4":
                    color = COLOR_BLUE if t['type'] == 'CENTER' else COLOR_ORANGE
                elif st == "MODE6":
                    if t.get('is_heart'):       color = COLOR_HEART
                    elif t.get('is_lightning'): color = COLOR_LIGHTNING
                    elif t.get('is_reverser'):  color = COLOR_PURPLE
                    elif t.get('shielded'):     color = COLOR_SHIELD
                    else:                       color = COLOR_RED
                else:
                    color = COLOR_RED
                draw_target(SCREEN, pos, t['r'], color, glow)

                if st == "MODE6":
                    if t.get('shielded'):
                        ss = t['r'] * 0.8
                        sp = [(pos[0], pos[1]-ss),(pos[0]-ss*.8,pos[1]-ss*.3),(pos[0]-ss*.8,pos[1]+ss*.3),
                              (pos[0], pos[1]+ss*.6),(pos[0]+ss*.8,pos[1]+ss*.3),(pos[0]+ss*.8,pos[1]-ss*.3)]
                        pygame.draw.polygon(SCREEN, (255, 255, 255), sp, 2)
                    elif t.get('is_heart'):
                        if t.get('_heart_r') != t['r']:
                            s = t['r'] * 0.55
                            pts = []
                            for i in range(33):
                                a = (i / 32) * 2 * math.pi
                                pts.append((s*16*(math.sin(a)**3)/16,
                                            s * 0.1 - s*(13*math.cos(a)-5*math.cos(2*a)-2*math.cos(3*a)-math.cos(4*a))/16))
                            t['_heart_pts'] = pts; t['_heart_r'] = t['r']
                        pygame.draw.polygon(SCREEN, (255, 255, 255),
                                            [(pos[0]+px, pos[1]+py) for px, py in t['_heart_pts']], 2)
                    elif t.get('is_reverser'):
                        d = t['direction']; ar = t['r'] * 0.55
                        pygame.draw.polygon(SCREEN, (255,255,255), [
                            (pos[0]+d*ar, pos[1]),
                            (pos[0]-d*ar*0.3, pos[1]-ar*0.45),
                            (pos[0]-d*ar*0.3, pos[1]+ar*0.45)], 2)
                    elif t.get('is_lightning'):
                        lx, ly, ls = pos[0], pos[1], int(t['r'] * 0.65)
                        bolt = [(lx+ls*0.2, ly-ls),(lx-ls*0.3, ly),(lx+ls*0.1, ly),
                                (lx-ls*0.2, ly+ls),(lx+ls*0.3, ly),(lx-ls*0.1, ly),(lx+ls*0.2, ly-ls)]
                        pygame.draw.polygon(SCREEN, (255, 255, 255), bolt, 2)

        # ── HUD ─────────────────────────────────────────────────────────
        if st == "MODE10":
            return
        if st == "MODE9":
            time_left = max(0, 60 - int(now - self.start_time))
            track_pct = int(self.m9_tracking_time * 100 / self.m9_total_stationary_time) \
                if self.m9_total_stationary_time > 0 else 0
            track_pct = min(100, track_pct)
            self._hud((9, time_left, int(self.score), track_pct),
                      f"Time: {time_left} | Score: {int(self.score)} | Tracking: {track_pct}%")
            self._time_bar((60 - (now - self.start_time)) / 60.0)
        elif st == "MODE6":
            h = self._hud((6, int(self.score), accuracy), f"Score: {int(self.score)} | Accuracy: {accuracy}%")
            self._draw_lives(14 + h + 8)
        elif st == "MODE8":
            avg_rt = (sum(self.m8_reaction_times) / len(self.m8_reaction_times)) if self.m8_reaction_times else 0
            errs = self.m8_false_flicks + self.m8_timeouts
            h = self._hud((8, int(self.score), int(avg_rt * 1000), self.hits, errs),
                          f"Score: {int(self.score)} | Good: {self.hits} | Errors: {errs} | Avg RT: {avg_rt * 1000:.0f}ms",
                          FONT_SM)
            self._draw_lives(14 + h + 8)
        else:
            time_left = max(0, 30 - int(now - self.start_time))
            self._hud((time_left, int(self.score), accuracy),
                      f"Time: {time_left} | Score: {int(self.score)} | Accuracy: {accuracy}%")
            self._time_bar((30 - (now - self.start_time)) / 30.0)

    def draw_gameover(self):
        cx = WIDTH // 2
        card = pygame.Rect(0, 0, 820, 420)
        card.center = (cx, HEIGHT // 2 - 10)
        self._panel(card, (22, 24, 34), (60, 66, 90), 20)
        pygame.draw.line(SCREEN, COLOR_ACCENT, (card.x + 40, card.y + 96), (card.right - 40, card.y + 96), 2)
        blit_center(SCREEN, txt(FONT_LG, "SESSION FINISHED", COLOR_TEXT), cx, card.y + 52)

        mode = getattr(self, '_last_mode', "MODE1")
        accuracy = min(100, (self.hits * 100 // self.total_clicks) if self.total_clicks > 0 else 0)
        line2 = None
        if mode == "MODE8":
            avg_ms = int(self.m8_avg_rt * 1000)
            errs = self.m8_false_flicks + self.m8_timeouts
            line1 = f"Score: {int(self.score)} | Avg Reaction: {avg_ms}ms"
            line2 = f"Good reactions: {self.hits} | Errors (false safe / too slow): {errs}"
        elif mode == "MODE9":
            track_pct = int(self.m9_tracking_time * 100 / self.m9_total_stationary_time) \
                if self.m9_total_stationary_time > 0 else 0
            line1 = f"Final Score: {int(self.score)} | Tracking Accuracy: {min(100, track_pct)}%"
        elif mode == "MODE10":
            line1 = f"Final Score: {int(self.score)} | Reached Stage {self.m10_stage}"
            line2 = f"Stages cleared: {self.m10_stage - 1} | Targets hit: {self.hits} | Accuracy: {accuracy}%"
        else:
            line1 = f"Final Score: {int(self.score)} | Accuracy: {accuracy}%"

        blit_center(SCREEN, txt(FONT_MD, line1, COLOR_ACCENT), cx, card.y + 150)
        if line2:
            blit_center(SCREEN, txt(FONT_SM if mode == "MODE8" else FONT_MD, line2, COLOR_ACCENT), cx, card.y + 205)
        y = card.y + 270
        if self.is_high_score:
            pulse = 0.5 + 0.5 * math.sin((time.time() - self.state_enter_time) * 6)
            blit_center(SCREEN, txt(FONT_MD, "NEW HIGH SCORE!", lerp_col((255, 170, 0), COLOR_GOLD, pulse)), cx, y)
        else:
            best = DataManager.load_scores().get(mode.lower(), 0)
            blit_center(SCREEN, txt(FONT_SM, f"Personal best: {best}", COLOR_DIM), cx, y)
        blit_center(SCREEN, txt(FONT_SM, "R / Space: retry     ·     ESC: menu", (150, 154, 175)), cx, card.bottom - 40)


if __name__ == "__main__":
    game = Game()
    while game.running:
        game.handle_input()
        game.update()
        game.draw()
        CLOCK.tick(FPS)
    pygame.quit()

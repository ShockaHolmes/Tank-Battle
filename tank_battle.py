#!/usr/bin/env python3
"""
Tank Battle – Turn-Based Artillery Game
========================================
Controls
--------
MOVE PHASE  : ← → to move tank | ENTER to switch to aim
AIM  PHASE  : ↑ ↓ to adjust angle | ← → to adjust power
              TAB / Q  to cycle ammo type forward / backward
              ENTER    to fire
GLOBAL      : F11 toggle fullscreen
"""

import pygame
import math
import random
import sys
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Dict

# ── Bootstrap ─────────────────────────────────────────────────────────────────
pygame.init()

# ── Constants ─────────────────────────────────────────────────────────────────
SCREEN_W, SCREEN_H = 1280, 720
FPS          = 60
GRAVITY      = 0.25          # pixels / frame²
WIND_MAX     = 2.5
MIN_POWER    = 5
MAX_POWER    = 100
MOVES_PER_TURN = 180         # pixels of movement per turn
MOVE_SPEED   = 3             # pixels / frame while key held
WINS_TO_WIN  = 3             # rounds to win the match
HUD_H        = 170           # HUD panel height at bottom

# AI tuning
AI_ENGAGE_DIST = 420   # pixels; Hard AI repositions if further than this from the target
AI_WIND_FACTOR = 1.5   # angle correction degrees per unit of wind (Hard difficulty only)
# Aiming noise spread (degrees/power) per difficulty – higher = less accurate
AI_NOISE = {"EASY": 22, "MEDIUM": 8, "HARD": 2}

# ── Colour palette ────────────────────────────────────────────────────────────
BLACK      = (  0,   0,   0)
WHITE      = (255, 255, 255)
RED        = (220,  50,  50)
GREEN      = ( 50, 200,  50)
BLUE       = ( 50, 100, 255)
YELLOW     = (255, 220,   0)
ORANGE     = (255, 140,   0)
DARK_GRAY  = ( 30,  30,  30)
GRAY       = (110, 110, 110)
SKY_TOP    = ( 10,  16,  42)
SKY_BOT    = ( 68,  86, 142)
DIRT_COL   = ( 78,  50,  22)
GRASS_COL  = ( 42,  96,  28)
PANEL_COL  = (  0,   0,   0, 180)

PLAYER_COLORS = [
    ( 40, 180, 255),   # cyan-blue
    (255,  90,  50),   # orange-red
    ( 80, 240,  80),   # green
    (230, 180,  30),   # gold
]


def _clamp_channel(value: float) -> int:
    return max(0, min(255, int(value)))


def mix_color(a: Tuple[int, int, int], b: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    return (
        _clamp_channel(a[0] + (b[0] - a[0]) * t),
        _clamp_channel(a[1] + (b[1] - a[1]) * t),
        _clamp_channel(a[2] + (b[2] - a[2]) * t),
    )


def scale_color(color: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return (
        _clamp_channel(color[0] * factor),
        _clamp_channel(color[1] * factor),
        _clamp_channel(color[2] * factor),
    )

# ── Enums ─────────────────────────────────────────────────────────────────────
class GameState(Enum):
    MENU        = auto()
    DIFF_SELECT = auto()
    PLAYING     = auto()
    ROUND_OVER  = auto()
    GAME_OVER   = auto()

class TurnPhase(Enum):
    MOVE    = auto()
    AIM     = auto()
    FIRING  = auto()
    RESULT  = auto()

class AmmoType(Enum):
    STANDARD = "Standard Shell"
    HEAVY    = "Heavy Shell"
    CLUSTER  = "Cluster Bomb"
    BOUNCER  = "Bouncing Ball"
    NAPALM   = "Napalm"
    NUKE     = "Nuclear Warhead"
    SHIELD   = "Deploy Shield"

AMMO_COLOR = {
    AmmoType.STANDARD: YELLOW,
    AmmoType.HEAVY:    ORANGE,
    AmmoType.CLUSTER:  (210, 100, 255),
    AmmoType.BOUNCER:  (  0, 220, 220),
    AmmoType.NAPALM:   (255,  70,   0),
    AmmoType.NUKE:     (255,   0, 200),
    AmmoType.SHIELD:   (100, 200, 255),
}
AMMO_RADIUS = {
    AmmoType.STANDARD: 18,
    AmmoType.HEAVY:    30,
    AmmoType.CLUSTER:  14,
    AmmoType.BOUNCER:  12,
    AmmoType.NAPALM:   26,
    AmmoType.NUKE:     70,
    AmmoType.SHIELD:    0,
}
AMMO_DAMAGE = {
    AmmoType.STANDARD: 25,
    AmmoType.HEAVY:    48,
    AmmoType.CLUSTER:  18,
    AmmoType.BOUNCER:  22,
    AmmoType.NAPALM:   38,
    AmmoType.NUKE:    100,
    AmmoType.SHIELD:    0,
}
AMMO_START = {
    AmmoType.STANDARD: 9999,
    AmmoType.HEAVY:       5,
    AmmoType.CLUSTER:     4,
    AmmoType.BOUNCER:     5,
    AmmoType.NAPALM:      3,
    AmmoType.NUKE:        1,
    AmmoType.SHIELD:      2,
}
AMMO_DESC = {
    AmmoType.STANDARD: "Reliable – unlimited supply",
    AmmoType.HEAVY:    "Big blast, x5",
    AmmoType.CLUSTER:  "Splits into 4 on impact, x4",
    AmmoType.BOUNCER:  "Bounces off terrain, x5",
    AmmoType.NAPALM:   "Wide burn area, x3",
    AmmoType.NUKE:     "Massive devastation, x1",
    AmmoType.SHIELD:   "Absorbs next hit, x2",
}

AMMO_ICON = {
    AmmoType.STANDARD: "◆",
    AmmoType.HEAVY:    "◈",
    AmmoType.CLUSTER:  "✦",
    AmmoType.BOUNCER:  "◣",
    AmmoType.NAPALM:   "✹",
    AmmoType.NUKE:     "☢",
    AmmoType.SHIELD:   "✚",
}

class AIDiff(Enum):
    EASY   = "Easy"
    MEDIUM = "Medium"
    HARD   = "Hard"

# ── Terrain ───────────────────────────────────────────────────────────────────
class Terrain:
    """Deformable heightmap terrain generated with midpoint displacement."""

    def __init__(self, width: int, height: int):
        self.width  = width
        self.height = height
        self.heights: List[int] = []
        self.props: List[Tuple[int, str, int, Tuple[int, int, int]]] = []
        self.generate()

    def generate(self):
        """Generate terrain using layered sine waves + Gaussian noise + smoothing."""
        n   = self.width
        mid = self.height * 0.50
        raw = []
        for x in range(n):
            h = (mid
                 + math.sin(x * 0.006) * self.height * 0.12
                 + math.sin(x * 0.018) * self.height * 0.08
                 + math.sin(x * 0.055) * self.height * 0.05
                 + random.gauss(0, self.height * 0.04))
            raw.append(h)
        # Smooth multiple passes
        for _ in range(8):
            for x in range(1, n - 1):
                raw[x] = (raw[x - 1] + raw[x] + raw[x + 1]) / 3
        lo, hi = self.height * 0.15, self.height * 0.85
        self.heights = [int(max(lo, min(hi, h))) for h in raw]
        self._build_props()

    def _build_props(self):
        """Place lightweight decorative props along walkable slopes."""
        self.props.clear()
        for x in range(24, self.width - 24, 10):
            slope = abs(self.heights[x + 1] - self.heights[x - 1])
            if slope > 9:
                continue
            roll = random.random()
            if roll < 0.11:
                tone = random.randint(88, 125)
                self.props.append((x, "rock", random.randint(2, 4), (tone, tone - 8, tone - 16)))
            elif roll < 0.19:
                g = random.randint(96, 138)
                self.props.append((x, "tuft", random.randint(5, 10), (52, g, 42)))
            elif roll < 0.22:
                self.props.append((x, "stalk", random.randint(8, 14), (90, 118, 72)))

    def get_y(self, x: int) -> int:
        """Return surface Y at pixel column x."""
        return self.heights[max(0, min(self.width - 1, int(x)))]

    def create_crater(self, cx: int, cy: int, radius: int):
        rim: List[Tuple[int, int]] = []   # (x, original_h) before digging
        for x in range(max(0, cx - radius), min(self.width, cx + radius + 1)):
            d = abs(x - cx)
            if d <= radius:
                orig = self.heights[x]
                depth = int(math.sqrt(max(0, radius ** 2 - d ** 2)) * 0.85)
                self.heights[x] = min(self.height - 8, orig + depth)
                rim.append((x, orig))
        # Smooth the crater walls (2 passes)
        for _ in range(3):
            for x in range(max(1, cx - radius - 3), min(self.width - 1, cx + radius + 4)):
                self.heights[x] = (self.heights[x - 1] + self.heights[x] + self.heights[x + 1]) // 3
        # Clamp floor
        lo = int(self.height * 0.15)
        for x in range(max(0, cx - radius - 4), min(self.width, cx + radius + 5)):
            self.heights[x] = max(lo, min(self.height - 8, self.heights[x]))

    def draw(self, surface: pygame.Surface):
        play_h = self.height
        top_pts: List[Tuple[int, int]] = []
        shadow_pts: List[Tuple[int, int]] = [(0, self.height)]
        rock_pts: List[Tuple[int, int]] = [(0, self.height)]
        pts: List[Tuple[int, int]] = [(0, self.height)]
        for x, h in enumerate(self.heights):
            pts.append((x, h))
            top_pts.append((x, max(0, h - 18)))
            shadow_pts.append((x, min(play_h, h + 20)))
            rock_pts.append((x, min(play_h, h + 44)))
        pts.append((self.width, self.height))
        shadow_pts.append((self.width, self.height))
        rock_pts.append((self.width, self.height))
        top_band = [(0, self.height)] + top_pts + [(self.width, self.height)]

        # Deep rock layer – only visible in craters
        rock_col = mix_color(DIRT_COL, (58, 50, 40), 0.55)
        pygame.draw.polygon(surface, rock_col, rock_pts)

        pygame.draw.polygon(surface, scale_color(DIRT_COL, 0.60), shadow_pts)
        pygame.draw.polygon(surface, DIRT_COL, pts)
        pygame.draw.polygon(surface, mix_color(DIRT_COL, (172, 118, 70), 0.36), top_band)

        # Scattered rocks / pebbles
        for x in range(0, self.width, 14):
            h = self.heights[x]
            pebble = mix_color(DIRT_COL, (130, 115, 98), 0.40)
            pygame.draw.circle(surface, pebble, (x, min(self.height - 6, h + 18 + (x // 14) % 10)), 2)

        # Crater edge highlight – steep slope detection
        for x in range(2, self.width - 2):
            drop = self.heights[x + 1] - self.heights[x - 1]
            if abs(drop) > 10:
                rim_y = self.heights[x]
                rim_col = mix_color(DIRT_COL, (220, 200, 168), 0.5 * min(1.0, abs(drop) / 24))
                pygame.draw.circle(surface, rim_col, (x, rim_y), 2)

        for x in range(1, self.width):
            prev_h = self.heights[x - 1]
            cur_h = self.heights[x]
            # Only draw grass on relatively flat areas (drop < 14px/px = steep crater wall)
            slope = abs(cur_h - prev_h)
            if slope < 14:
                pygame.draw.line(surface, scale_color(GRASS_COL, 0.6), (x - 1, prev_h + 3), (x, cur_h + 3), 6)
                pygame.draw.line(surface, GRASS_COL, (x - 1, prev_h), (x, cur_h), 4)
                pygame.draw.line(surface, mix_color(GRASS_COL, WHITE, 0.32), (x - 1, prev_h - 2), (x, cur_h - 2), 2)
            else:
                # Exposed bare soil on crater walls
                soil_col = mix_color(DIRT_COL, (160, 130, 90), 0.38)
                pygame.draw.line(surface, soil_col, (x - 1, prev_h), (x, cur_h), 3)

        # Small environment props: stones and grass clumps.
        for x, ptype, size, col in self.props:
            y = self.heights[x]
            if ptype == "rock":
                pygame.draw.ellipse(surface, scale_color(col, 0.72), (x - size - 1, y - size + 2, size * 2 + 2, size + 2))
                pygame.draw.ellipse(surface, col, (x - size, y - size, size * 2, size + 2))
                pygame.draw.circle(surface, mix_color(col, WHITE, 0.38), (x - 1, y - size + 1), 1)
            elif ptype == "tuft":
                for blade in range(-2, 3):
                    tip_x = x + blade * 2
                    tip_y = y - size + abs(blade)
                    pygame.draw.line(surface, scale_color(col, 0.62), (x + blade, y + 1), (tip_x, tip_y), 2)
                    pygame.draw.line(surface, col, (x + blade, y), (tip_x, tip_y), 1)
            else:  # stalk
                pygame.draw.line(surface, scale_color(col, 0.6), (x, y + 1), (x, y - size), 2)
                pygame.draw.line(surface, col, (x, y), (x, y - size), 1)
                pygame.draw.circle(surface, mix_color(col, (214, 188, 118), 0.42), (x, y - size), 2)

    def flat_x(self, center_x: int, band: int = 50) -> Tuple[int, int]:
        cx = max(band // 2, min(self.width - band // 2, center_x))
        avg = sum(self.heights[cx - band // 2: cx + band // 2]) // band
        return cx, avg


# ── Particles ─────────────────────────────────────────────────────────────────
@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: int
    max_life: int
    color: Tuple
    size: int = 3
    grav: float = 0.18

    def update(self):
        self.x  += self.vx
        self.y  += self.vy
        self.vy += self.grav
        self.vx *= 0.97
        self.life -= 1

    def draw(self, surf: pygame.Surface):
        alpha = self.life / self.max_life
        c = tuple(max(0, min(255, int(v * alpha))) for v in self.color)
        sz = max(1, int(self.size * alpha))
        pygame.draw.circle(surf, c, (int(self.x), int(self.y)), sz)


class Particles:
    def __init__(self):
        self.pool: List[Particle] = []

    def explode(self, x: int, y: int, count: int = 45, color=ORANGE):
        for _ in range(count):
            a  = random.uniform(0, math.tau)
            sp = random.uniform(1.5, 9)
            lf = random.randint(22, 65)
            c  = tuple(min(255, max(0, v + random.randint(-25, 25))) for v in color)
            self.pool.append(Particle(x, y, math.cos(a)*sp, math.sin(a)*sp, lf, lf, c, random.randint(2, 6)))

    def smoke(self, x: int, y: int, count: int = 12):
        for _ in range(count):
            lf = random.randint(35, 90)
            self.pool.append(Particle(
                x + random.randint(-6, 6), y,
                random.uniform(-0.4, 0.4), random.uniform(-2.5, -0.6),
                lf, lf, (160, 160, 160), random.randint(3, 9), grav=-0.03
            ))

    def muzzle_smoke(self, x: float, y: float, dir_x: float, dir_y: float, count: int = 10):
        for _ in range(count):
            lf = random.randint(18, 48)
            spread = random.uniform(-0.55, 0.55)
            vel_x = dir_x * random.uniform(0.8, 1.8) + spread
            vel_y = dir_y * random.uniform(0.8, 1.8) + random.uniform(-0.6, 0.2)
            shade = random.randint(140, 196)
            self.pool.append(Particle(
                x + random.uniform(-2.0, 2.0), y + random.uniform(-2.0, 2.0),
                vel_x, vel_y,
                lf, lf, (shade, shade, shade), random.randint(2, 5), grav=-0.02
            ))

    def update(self):
        self.pool = [p for p in self.pool if p.life > 0]
        for p in self.pool:
            p.update()

    def draw(self, surf: pygame.Surface):
        for p in self.pool:
            p.draw(surf)


# ── Tank ──────────────────────────────────────────────────────────────────────
class Tank:
    W, H = 42, 22

    def __init__(self, x: float, y: float, color: Tuple, name: str, is_ai: bool = False):
        self.x = x
        self.y = y
        self.color  = color
        self.name   = name
        self.is_ai  = is_ai
        self.hp = self.max_hp = 100
        self.angle  = 45     # degrees; 90 = straight up
        self.facing = 1      # +1 right, -1 left
        self.power  = 50
        self.ammo: Dict[AmmoType, int] = dict(AMMO_START)
        self.selected = AmmoType.STANDARD
        self.moves_left = MOVES_PER_TURN
        self.shield_hp  = 0
        self.wins = 0
        self.recoil = 0.0
        self.flash_timer = 0

    # ── geometry ──────────────────────────────────────────────────────────────
    @property
    def rect(self):
        return pygame.Rect(int(self.x) - self.W // 2, int(self.y) - self.H, self.W, self.H)

    def barrel_tip(self) -> Tuple[float, float]:
        rad = math.radians(self.angle if self.facing == 1 else 180 - self.angle)
        base_x, base_y = self.barrel_base()
        barrel_len = 33
        bx = base_x + math.cos(rad) * barrel_len
        by = base_y - math.sin(rad) * barrel_len
        return bx, by

    def barrel_base(self) -> Tuple[float, float]:
        # Anchor barrel at the front-center of the turret dome.
        return self.x, self.y - self.H + 1

    # ── status ────────────────────────────────────────────────────────────────
    @property
    def dead(self):
        return self.hp <= 0

    @property
    def shield_active(self):
        return self.shield_hp > 0

    def take_damage(self, dmg: int) -> int:
        if self.shield_hp > 0:
            absorbed = min(dmg, self.shield_hp)
            self.shield_hp -= absorbed
            dmg -= absorbed
        actual = min(dmg, self.hp)
        self.hp -= actual
        return actual

    # ── ammo cycling ──────────────────────────────────────────────────────────
    def _ammo_list(self) -> List[AmmoType]:
        return [a for a in AmmoType if self.ammo.get(a, 0) > 0]

    def cycle_ammo(self, forward: bool = True):
        lst = self._ammo_list()
        if not lst:
            return
        try:
            idx = lst.index(self.selected)
        except ValueError:
            idx = 0
        self.selected = lst[(idx + (1 if forward else -1)) % len(lst)]

    def fire_fx(self):
        self.recoil = 8.0
        self.flash_timer = 6

    def update_fx(self):
        self.recoil *= 0.72
        if self.recoil < 0.12:
            self.recoil = 0.0
        if self.flash_timer > 0:
            self.flash_timer -= 1

    # ── draw ──────────────────────────────────────────────────────────────────
    def draw(self, surf: pygame.Surface, active: bool, fonts):
        small_font = fonts["small"]
        hull_col = self.color
        hull_dark = scale_color(hull_col, 0.58)
        hull_mid = scale_color(hull_col, 0.82)
        hull_light = mix_color(hull_col, WHITE, 0.28)
        metal_dark = (46, 52, 58)
        metal_mid = (86, 94, 102)
        metal_light = (160, 170, 178)
        r = self.rect
        track_rect = pygame.Rect(int(self.x) - self.W // 2 - 4, int(self.y) - 8, self.W + 8, 12)

        # Shield
        if self.shield_active:
            shield_center = (int(self.x), int(self.y) - self.H // 2)
            pygame.draw.circle(surf, (110, 190, 255), shield_center, 40, 2)
            pygame.draw.circle(surf, (70, 140, 255), shield_center, 34, 3)
            pygame.draw.arc(surf, WHITE, (shield_center[0] - 28, shield_center[1] - 28, 56, 56), 0.5, 2.2, 2)

        # Ground shadow
        pygame.draw.ellipse(surf, (18, 18, 18), (track_rect.x - 2, track_rect.y + 9, track_rect.w + 4, 8))

        # Tracks
        pygame.draw.rect(surf, metal_dark, track_rect, border_radius=6)
        inner_track = track_rect.inflate(-6, -4)
        pygame.draw.rect(surf, metal_mid, inner_track, border_radius=5)
        for wheel_x in range(track_rect.left + 8, track_rect.right - 4, 10):
            center = (wheel_x, track_rect.centery + 1)
            pygame.draw.circle(surf, (34, 36, 40), center, 5)
            pygame.draw.circle(surf, metal_light, center, 3)

        # Hull
        hull_pts = [
            (r.left + 2, r.bottom - 1),
            (r.left + 7, r.top + 5),
            (r.right - 8, r.top + 3),
            (r.right - 2, r.bottom - 2),
        ]
        pygame.draw.polygon(surf, hull_dark, [(x, y + 4) for x, y in hull_pts])
        pygame.draw.polygon(surf, hull_mid, hull_pts)
        upper_hull = [
            (r.left + 8, r.top + 4),
            (r.left + 16, r.top + 1),
            (r.right - 12, r.top + 1),
            (r.right - 7, r.top + 8),
            (r.left + 9, r.top + 9),
        ]
        pygame.draw.polygon(surf, hull_light, upper_hull)
        pygame.draw.polygon(surf, BLACK, hull_pts, 2)

        # Camo strips to make each hull feel less flat.
        stripe_a = mix_color(hull_col, (30, 44, 56), 0.32)
        stripe_b = mix_color(hull_col, (216, 220, 204), 0.26)
        pygame.draw.line(surf, stripe_a, (r.left + 8, r.bottom - 8), (r.right - 10, r.top + 6), 3)
        pygame.draw.line(surf, stripe_b, (r.left + 11, r.bottom - 5), (r.right - 7, r.top + 9), 2)
        band = pygame.Rect(r.centerx - 8, r.top + 12, 16, 4)
        pygame.draw.rect(surf, mix_color(hull_col, (248, 232, 110), 0.25), band, border_radius=2)

        visor = pygame.Rect(r.centerx - 8, r.top + 6, 16, 5)
        pygame.draw.rect(surf, (210, 235, 255), visor, border_radius=2)
        pygame.draw.rect(surf, BLACK, visor, 1, border_radius=2)

        # Turret dome
        tc = (int(self.x), int(self.y) - self.H)
        pygame.draw.circle(surf, hull_dark, (tc[0], tc[1] + 2), 15)
        pygame.draw.circle(surf, hull_mid, tc, 14)
        pygame.draw.circle(surf, hull_light, (tc[0] - 3, tc[1] - 3), 9)
        pygame.draw.circle(surf, BLACK, tc, 14, 2)
        pygame.draw.circle(surf, (235, 240, 245), (tc[0] - 4, tc[1] - 5), 3)
        pygame.draw.line(surf, (52, 56, 62), (tc[0] + 9, tc[1] - 3), (tc[0] + 12, tc[1] - 15), 2)
        pygame.draw.circle(surf, (220, 226, 234), (tc[0] + 12, tc[1] - 16), 2)

        # Barrel
        tip  = self.barrel_tip()
        base = self.barrel_base()
        rad = math.radians(self.angle if self.facing == 1 else 180 - self.angle)
        recoil_off = (-math.cos(rad) * self.recoil, math.sin(rad) * self.recoil)
        base = (base[0] + recoil_off[0], base[1] + recoil_off[1])
        tip = (tip[0] + recoil_off[0], tip[1] + recoil_off[1])
        base_pt = (int(base[0]), int(base[1]))
        tip_pt = (int(tip[0]), int(tip[1]))
        pygame.draw.line(surf, metal_dark, base_pt, tip_pt, 8)
        pygame.draw.line(surf, metal_mid, base_pt, tip_pt, 5)
        muzzle_back = (
            int(tip[0] - math.cos(rad) * 5),
            int(tip[1] + math.sin(rad) * 5),
        )
        pygame.draw.line(surf, metal_light, base_pt, muzzle_back, 2)
        pygame.draw.circle(surf, (26, 28, 31), tip_pt, 4)
        pygame.draw.circle(surf, metal_light, muzzle_back, 3, 1)

        if self.flash_timer > 0:
            flash_t = self.flash_timer / 6
            flare_len = 14 + int(16 * flash_t)
            cone_w = 7 + int(6 * flash_t)
            lead = (int(tip[0] + math.cos(rad) * flare_len), int(tip[1] - math.sin(rad) * flare_len))
            left = (int(tip[0] + math.cos(rad + 0.65) * cone_w), int(tip[1] - math.sin(rad + 0.65) * cone_w))
            right = (int(tip[0] + math.cos(rad - 0.65) * cone_w), int(tip[1] - math.sin(rad - 0.65) * cone_w))
            pygame.draw.polygon(surf, (255, 205, 98), [tip_pt, left, lead, right])
            pygame.draw.polygon(surf, (255, 248, 206), [tip_pt, left, lead])
            pygame.draw.circle(surf, (255, 170, 58), tip_pt, 5 + int(2 * flash_t))

        for rivet_x in range(r.left + 8, r.right - 5, 10):
            pygame.draw.circle(surf, metal_light, (rivet_x, r.bottom - 5), 2)

        # HP bar (above tank)
        bw, bh = 52, 9
        bx = int(self.x) - bw // 2
        by = int(self.y) - self.H - 22
        pygame.draw.rect(surf, (40, 40, 40), (bx - 1, by - 1, bw + 2, bh + 2))
        ratio = max(0, self.hp / self.max_hp)
        hc = GREEN if ratio > 0.5 else YELLOW if ratio > 0.25 else RED
        pygame.draw.rect(surf, hc, (bx, by, int(bw * ratio), bh))

        # Name
        ns = small_font.render(self.name, True, WHITE)
        surf.blit(ns, (int(self.x) - ns.get_width() // 2, int(self.y) - self.H - 38))

        # Active indicator
        if active:
            pygame.draw.polygon(surf, WHITE, [
                (int(self.x), int(self.y) - self.H - 44),
                (int(self.x) - 6, int(self.y) - self.H - 54),
                (int(self.x) + 6, int(self.y) - self.H - 54),
            ])


# ── Projectile ────────────────────────────────────────────────────────────────
class Projectile:
    def __init__(self, x, y, vx, vy, atype: AmmoType, owner_idx: int, wind: float):
        self.x, self.y      = float(x), float(y)
        self.vx, self.vy    = float(vx), float(vy)
        self.atype          = atype
        self.owner_idx      = owner_idx
        self.wind           = wind
        self.alive          = True
        self.bounces_left   = 3 if atype == AmmoType.BOUNCER else 0
        self.trail: List[Tuple] = []
        self.spin           = random.uniform(0, math.tau)

    def update(self, terrain: Terrain) -> Optional[Tuple[int, int]]:
        self.trail.append((self.x, self.y))
        if len(self.trail) > 30:
            self.trail.pop(0)
        self.vy += GRAVITY
        self.vx += self.wind * 0.022
        self.x  += self.vx
        self.y  += self.vy
        self.spin += 0.24 + min(0.32, abs(self.vx) * 0.01)

        if self.x < 0 or self.x >= terrain.width:
            self.alive = False
            return None
        if self.y < -300:
            self.alive = False
            return None

        th = terrain.get_y(int(self.x))
        if self.y >= th:
            if self.bounces_left > 0:
                self.bounces_left -= 1
                self.vy = -abs(self.vy) * 0.55
                self.vx *= 0.8
                self.y = float(th) - 1
                return None
            self.alive = False
            return (int(self.x), th)
        return None

    def draw(self, surf: pygame.Surface):
        col = AMMO_COLOR[self.atype]
        for i, (tx, ty) in enumerate(self.trail):
            a  = i / len(self.trail)
            c  = tuple(int(v * a * 0.65) for v in col)
            sz = max(1, int(3 * a))
            pygame.draw.circle(surf, c, (int(tx), int(ty)), sz)

        cx, cy = int(self.x), int(self.y)
        glow = pygame.Surface((28, 28), pygame.SRCALPHA)
        pygame.draw.circle(glow, (col[0], col[1], col[2], 90), (14, 14), 10)
        surf.blit(glow, (cx - 14, cy - 14))

        if self.atype == AmmoType.HEAVY:
            pygame.draw.circle(surf, mix_color(col, (90, 64, 42), 0.4), (cx, cy), 7)
            pygame.draw.circle(surf, mix_color(col, WHITE, 0.25), (cx - 1, cy - 1), 4)
            pygame.draw.circle(surf, (44, 32, 28), (cx + 2, cy + 2), 2)
        elif self.atype == AmmoType.CLUSTER:
            pygame.draw.circle(surf, col, (cx, cy), 5)
            for k in range(4):
                ang = self.spin + k * (math.tau / 4)
                ox = int(math.cos(ang) * 7)
                oy = int(math.sin(ang) * 7)
                pygame.draw.circle(surf, mix_color(col, WHITE, 0.2), (cx + ox, cy + oy), 2)
        elif self.atype == AmmoType.BOUNCER:
            pygame.draw.circle(surf, mix_color(col, (220, 255, 255), 0.25), (cx, cy), 6)
            pygame.draw.circle(surf, (232, 246, 255), (cx - 2, cy - 2), 2)
        elif self.atype == AmmoType.NAPALM:
            pygame.draw.circle(surf, mix_color(col, (255, 220, 120), 0.24), (cx, cy), 6)
            pygame.draw.circle(surf, (255, 232, 142), (cx - 1, cy - 1), 3)
            pygame.draw.circle(surf, (180, 34, 12), (cx + 2, cy + 2), 2)
        elif self.atype == AmmoType.NUKE:
            pygame.draw.circle(surf, mix_color(col, (255, 190, 255), 0.3), (cx, cy), 8)
            pygame.draw.circle(surf, (255, 245, 255), (cx, cy), 3)
            pygame.draw.line(surf, (255, 210, 255), (cx - 5, cy), (cx + 5, cy), 1)
            pygame.draw.line(surf, (255, 210, 255), (cx, cy - 5), (cx, cy + 5), 1)
        else:
            pygame.draw.circle(surf, col, (cx, cy), 5)
            pygame.draw.circle(surf, WHITE, (cx, cy), 2)


# ── Explosion ─────────────────────────────────────────────────────────────────
class Explosion:
    def __init__(self, x, y, max_r, color=ORANGE):
        self.x, self.y = x, y
        self.max_r = max_r
        self.color = color
        self.life  = 30
        self.max_life = 30
        self.alive = True

    def update(self):
        self.life -= 1
        if self.life <= 0:
            self.alive = False

    def draw(self, surf: pygame.Surface):
        t = 1 - self.life / self.max_life
        r = int(self.max_r * t)
        alpha = self.life / self.max_life
        for ring in range(3):
            ra = max(0, alpha - ring * 0.25)
            c  = tuple(min(255, int(v * ra)) for v in self.color)
            rr = max(1, r - ring * 6)
            pygame.draw.circle(surf, c, (self.x, self.y), rr)


# ── AI Controller ─────────────────────────────────────────────────────────────
class AIController:
    def __init__(self, diff: AIDiff):
        self.diff = diff
        self.phase = "wait_move"   # wait_move → aim → fired
        self.timer = 80            # initial think delay

    def reset(self):
        self.phase = "wait_move"
        self.timer = 80

    def _noise(self):
        spread = AI_NOISE[self.diff.name]
        return random.uniform(-spread, spread)

    def compute_shot(self, me: Tank, target: Tank, wind: float) -> Tuple[float, float]:
        """Return (angle_deg, power) aiming at target."""
        dx = abs(target.x - me.x)
        dy = target.y - me.y       # positive → target is lower on screen

        best_a, best_p = 45.0, 50.0
        for a_deg in range(10, 86, 4):
            a    = math.radians(a_deg)
            cosa = math.cos(a)
            if cosa < 1e-4:
                continue
            denom = dy + dx * math.tan(a)
            if denom <= 0:
                continue
            sp2 = 0.5 * GRAVITY * dx * dx / (denom * cosa * cosa)
            if sp2 <= 0:
                continue
            power = math.sqrt(sp2) / 0.3
            if MIN_POWER <= power <= MAX_POWER:
                best_a, best_p = a_deg, power
                break

        # Wind correction for HARD
        if self.diff == AIDiff.HARD and abs(wind) > 0.2:
            wind_correction = -wind * AI_WIND_FACTOR
            best_a = max(10, min(85, best_a + wind_correction))

        return max(10.0, min(85.0, best_a + self._noise())), \
               max(MIN_POWER, min(MAX_POWER, best_p + self._noise()))

    def choose_ammo(self, me: Tank, target: Tank) -> AmmoType:
        if self.diff == AIDiff.HARD:
            if me.ammo.get(AmmoType.HEAVY, 0) > 0 and random.random() < 0.4:
                return AmmoType.HEAVY
            if me.ammo.get(AmmoType.CLUSTER, 0) > 0 and random.random() < 0.2:
                return AmmoType.CLUSTER
        if me.ammo.get(AmmoType.STANDARD, 0) > 0:
            return AmmoType.STANDARD
        for a in AmmoType:
            if me.ammo.get(a, 0) > 0 and a != AmmoType.SHIELD:
                return a
        return AmmoType.STANDARD


# ── HUD helpers ───────────────────────────────────────────────────────────────
def draw_panel_box(surf: pygame.Surface, rect: pygame.Rect,
                   fill=(11, 20, 42, 168), border=(63, 99, 156), glow=(90, 168, 255, 38)):
    glow_surf = pygame.Surface((rect.w + 18, rect.h + 18), pygame.SRCALPHA)
    pygame.draw.rect(glow_surf, glow, glow_surf.get_rect(), border_radius=12)
    surf.blit(glow_surf, (rect.x - 9, rect.y - 9))

    panel = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(panel, fill, panel.get_rect(), border_radius=10)
    pygame.draw.rect(panel, border, panel.get_rect(), 1, border_radius=10)
    surf.blit(panel, rect.topleft)


def draw_meter(surf: pygame.Surface, rect: pygame.Rect, value: float,
               left_color: Tuple[int, int, int], right_color: Tuple[int, int, int],
               back=(14, 22, 44), edge=(42, 63, 102)):
    pygame.draw.rect(surf, back, rect, border_radius=3)
    pygame.draw.rect(surf, edge, rect, 1, border_radius=3)
    filled = max(0, min(rect.w, int(rect.w * value)))
    if filled <= 0:
        return
    for dx in range(filled):
        t = dx / max(1, rect.w - 1)
        col = mix_color(left_color, right_color, t)
        pygame.draw.line(surf, col, (rect.x + dx, rect.y + 1), (rect.x + dx, rect.bottom - 2))


def draw_player_card(surf: pygame.Surface, rect: pygame.Rect, player: Tank,
                     align_right: bool, active: bool, fonts):
    title_font = fonts["med"]
    value_font = fonts["normal"]
    small_font = fonts["small"]
    accent = player.color
    muted = mix_color(accent, (160, 180, 220), 0.42)

    draw_panel_box(surf, rect, fill=(18, 28, 60, 128), border=(44, 78, 132), glow=(72, 145, 255, 18))

    label = player.name.upper()
    title = title_font.render(label, True, accent)
    title_x = rect.right - title.get_width() - 22 if align_right else rect.x + 22
    surf.blit(title, (title_x, rect.y + 18))

    marker = [(rect.x + 16, rect.y + 28), (rect.x + 22, rect.y + 22), (rect.x + 28, rect.y + 28), (rect.x + 22, rect.y + 34)]
    if align_right:
        marker = [(rect.right - 16, rect.y + 28), (rect.right - 22, rect.y + 22), (rect.right - 28, rect.y + 28), (rect.right - 22, rect.y + 34)]
    pygame.draw.polygon(surf, muted if active else scale_color(muted, 0.65), marker)

    line_x = rect.x + 22
    bar_x = rect.x + 22
    line_w = rect.w - 44
    if align_right:
        line_x = rect.right - 22
        bar_x = rect.x + 22

    hull_label = value_font.render(f"HULL {int(100 * max(0, player.hp / player.max_hp))}%", True, (172, 182, 210))
    fuel_pct = int(100 * max(0, player.moves_left / MOVES_PER_TURN))
    fuel_label = value_font.render(f"FUEL {fuel_pct}%", True, (132, 150, 190))
    angle = player.angle if player.facing == 1 else -player.angle
    stats = small_font.render(f"ANGLE {angle:+d}°  ·  PWR {player.power:02d}", True, (122, 136, 174))

    hx = line_x - hull_label.get_width() if align_right else line_x
    fx = line_x - fuel_label.get_width() if align_right else line_x
    sx = line_x - stats.get_width() if align_right else line_x
    surf.blit(hull_label, (hx, rect.y + 54))
    draw_meter(surf, pygame.Rect(bar_x, rect.y + 82, line_w, 18), max(0, player.hp / player.max_hp), (84, 203, 145), (177, 72, 105))
    surf.blit(fuel_label, (fx, rect.y + 114))
    draw_meter(surf, pygame.Rect(bar_x, rect.y + 142, line_w, 18), max(0, player.moves_left / MOVES_PER_TURN), (72, 160, 222), (90, 120, 190))
    surf.blit(stats, (sx, rect.y + 172))
    draw_meter(surf, pygame.Rect(bar_x, rect.y + 194, line_w, 14), max(0, player.power / MAX_POWER), (192, 180, 108), (181, 97, 66))


def draw_ammo_strip(surf: pygame.Surface, tank: Tank, fonts):
    ammo_font = fonts["normal"]
    small_font = fonts["small"]
    shown = [atype for atype in AmmoType if tank.ammo.get(atype, 0) > 0]
    if not shown:
        return

    slot_w = 120
    slot_h = 116
    gap = 10
    total_w = len(shown) * slot_w + (len(shown) - 1) * gap + 24
    origin_x = (SCREEN_W - total_w) // 2
    origin_y = SCREEN_H - HUD_H + 56
    frame = pygame.Rect(origin_x, origin_y - 16, total_w, slot_h + 28)
    draw_panel_box(surf, frame, fill=(9, 19, 40, 188), border=(62, 98, 160), glow=(90, 168, 255, 20))

    for idx, atype in enumerate(shown):
        x = origin_x + 12 + idx * (slot_w + gap)
        rect = pygame.Rect(x, origin_y, slot_w, slot_h)
        selected = atype == tank.selected
        border = (135, 214, 255) if selected else (48, 79, 128)
        fill = (25, 48, 90, 230) if selected else (11, 19, 39, 215)
        draw_panel_box(surf, rect, fill=fill, border=border, glow=(124, 212, 255, 48) if selected else (0, 0, 0, 0))

        num = ammo_font.render(str(idx + 1), True, (245, 218, 118) if selected else (210, 210, 210))
        icon = fonts["med"].render(AMMO_ICON.get(atype, "•"), True, AMMO_COLOR.get(atype, WHITE))
        label = small_font.render(atype.value.upper()[:12], True, (226, 234, 255) if selected else (170, 185, 214))
        cnt = tank.ammo.get(atype, 0)
        cnt_str = "∞" if cnt >= 9999 else str(cnt)
        count = ammo_font.render(cnt_str, True, (255, 210, 52))

        surf.blit(num, (rect.centerx - num.get_width() // 2, rect.y + 8))
        surf.blit(icon, (rect.centerx - icon.get_width() // 2, rect.y + 28))
        surf.blit(label, (rect.centerx - label.get_width() // 2, rect.y + 70))
        surf.blit(count, (rect.centerx - count.get_width() // 2, rect.y + 88))


def draw_control_help(surf: pygame.Surface, phase: TurnPhase, fonts):
    small_font = fonts["small"]
    rect = pygame.Rect(SCREEN_W - 456, SCREEN_H - HUD_H + 96, 438, 58)
    draw_panel_box(surf, rect, fill=(9, 18, 36, 188), border=(58, 92, 150), glow=(68, 120, 210, 20))

    if phase == TurnPhase.MOVE:
        line1 = "←  →   drive"
        line2 = "Enter   take aim"
    elif phase == TurnPhase.AIM:
        line1 = "↑  ↓   aim turret"
        line2 = "Tab / Q   ammo   ·   Enter   fire"
    elif phase == TurnPhase.FIRING:
        line1 = "Shell in flight"
        line2 = "Await impact"
    else:
        line1 = "Assess damage"
        line2 = "Turn change incoming"

    surf.blit(small_font.render(line1, True, (205, 220, 255)), (rect.x + 18, rect.y + 13))
    surf.blit(small_font.render(line2, True, (150, 170, 210)), (rect.x + 18, rect.y + 33))


def draw_hud(surf: pygame.Surface, tank: Tank, phase: TurnPhase,
             wind: float, round_num: int, players: List[Tank], fonts):
    fnt = fonts["normal"]
    sml = fonts["small"]

    draw_player_card(surf, pygame.Rect(18, 18, 398, 236), players[0], False, players[0] is tank, fonts)
    if len(players) > 1:
        draw_player_card(surf, pygame.Rect(SCREEN_W - 416, 18, 398, 236), players[1], True, players[1] is tank, fonts)

    wind_rect = pygame.Rect(SCREEN_W // 2 - 156, 14, 312, 50)
    draw_panel_box(surf, wind_rect, fill=(12, 25, 56, 176), border=(68, 109, 167), glow=(84, 166, 255, 20))
    arrow = "←" if wind >= 0 else "→"
    wind_title = fnt.render(f"WIND   {arrow}   {abs(wind):.2f}    ROUND {round_num}", True, (233, 214, 134))
    surf.blit(wind_title, (wind_rect.centerx - wind_title.get_width() // 2, wind_rect.y + 14))

    phase_text = {
        TurnPhase.MOVE:   f"{tank.name.upper()}  -  DRIVE INTO POSITION",
        TurnPhase.AIM:    f"{tank.name.upper()}  -  TAKE AIM",
        TurnPhase.FIRING: f"{tank.name.upper()}  -  SHOT AWAY",
        TurnPhase.RESULT: f"{tank.name.upper()}  -  DAMAGE REPORT",
    }
    banner_rect = pygame.Rect(SCREEN_W // 2 - 244, 100, 488, 38)
    draw_panel_box(surf, banner_rect, fill=(13, 28, 60, 162), border=(60, 101, 160), glow=(80, 160, 255, 18))
    banner_text = fnt.render(f"◆  {phase_text.get(phase, '')}", True, (88, 188, 255))
    surf.blit(banner_text, (banner_rect.centerx - banner_text.get_width() // 2, banner_rect.y + 10))

    if tank.shield_active:
        shield_text = sml.render(f"SHIELD ONLINE  {tank.shield_hp} HP", True, (111, 202, 255))
        surf.blit(shield_text, (banner_rect.centerx - shield_text.get_width() // 2, banner_rect.bottom + 8))

    draw_ammo_strip(surf, tank, fonts)
    draw_control_help(surf, phase, fonts)


def draw_trajectory(surf: pygame.Surface, tank: Tank, wind: float, terrain: Terrain):
    """Draw dotted preview trajectory."""
    bx, by = tank.barrel_tip()
    rad    = math.radians(tank.angle if tank.facing == 1 else 180 - tank.angle)
    sp     = tank.power * 0.3
    vx     = math.cos(rad) * sp
    vy     = -math.sin(rad) * sp
    px, py = bx, by
    for i in range(220):
        vy += GRAVITY
        vx += wind * 0.022
        px += vx
        py += vy
        if px < 0 or px >= terrain.width:
            break
        if py >= terrain.get_y(int(px)):
            break
        if i % 5 == 0:
            fade = max(0, 1 - i / 220)
            c    = int(200 * fade)
            pygame.draw.circle(surf, (c, c, 40), (int(px), int(py)), 2)


# ── Main Game Class ───────────────────────────────────────────────────────────
class TankBattle:
    def __init__(self):
        self.fullscreen = False
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        pygame.display.set_caption("Tank Battle")
        self.clock = pygame.time.Clock()

        self.fonts = {
            "title":  pygame.font.SysFont("monospace", 72, bold=True),
            "big":    pygame.font.SysFont("monospace", 48, bold=True),
            "med":    pygame.font.SysFont("monospace", 30, bold=True),
            "normal": pygame.font.SysFont("monospace", 18, bold=True),
            "small":  pygame.font.SysFont("monospace", 13),
        }

        # Game flow
        self.state:         GameState = GameState.MENU
        self.menu_sel:      int = 0
        self.diff_sel:      int = 1          # default = MEDIUM
        self.game_over_sel: int = 0
        self.vs_ai:         bool = False
        self.ai_diff:       AIDiff = AIDiff.MEDIUM
        self.show_instructions = False

        # Game objects
        self.terrain:    Optional[Terrain]      = None
        self.players:    List[Tank]             = []
        self.cur_idx:    int                    = 0
        self.phase:      TurnPhase              = TurnPhase.MOVE
        self.projs:      List[Projectile]       = []
        self.explosions: List[Explosion]        = []
        self.particles:  Particles              = Particles()
        self.damage_log: List[Tuple]            = []   # (timestamp, x, y, amount)
        self.wind:       float                  = 0.0
        self.round_num:  int                    = 1
        self.shake:      int                    = 0
        self.result_timer: int                  = 0
        self.round_winner: Optional[Tank]       = None
        self.game_winner:  Optional[Tank]       = None
        self.ai_ctrl:    Optional[AIController] = None

    def _require_terrain(self) -> Terrain:
        assert self.terrain is not None
        return self.terrain

    def _require_ai_ctrl(self) -> "AIController":
        assert self.ai_ctrl is not None
        return self.ai_ctrl

    # ── Accessors ─────────────────────────────────────────────────────────────
    @property
    def cur(self) -> Tank:
        return self.players[self.cur_idx]

    @property
    def alive_players(self) -> List[Tank]:
        return [p for p in self.players if not p.dead]

    # ── Game setup ────────────────────────────────────────────────────────────
    def _init_players(self, vs_ai: bool, diff: AIDiff):
        self.players = [
            Tank(0, 0, PLAYER_COLORS[0], "Player 1", is_ai=False),
            Tank(0, 0, PLAYER_COLORS[1],
                 f"AI [{diff.value}]" if vs_ai else "Player 2",
                 is_ai=vs_ai),
        ]

    def _place_players(self):
        terrain = self._require_terrain()
        n = len(self.players)
        for i, t in enumerate(self.players):
            cx = SCREEN_W * (i + 1) // (n + 1)
            x, y = terrain.flat_x(cx)
            t.x, t.y     = float(x), float(y)
            t.hp         = t.max_hp
            t.ammo       = dict(AMMO_START)
            t.selected   = AmmoType.STANDARD
            t.moves_left = MOVES_PER_TURN
            t.facing     = 1 if i == 0 else -1
            t.shield_hp  = 0

    def _new_round(self):
        self.terrain = Terrain(SCREEN_W, SCREEN_H - HUD_H)
        self._place_players()
        self.cur_idx  = 0
        self.phase    = TurnPhase.MOVE
        self.wind     = random.uniform(-WIND_MAX, WIND_MAX)
        self.projs.clear()
        self.explosions.clear()
        self.particles = Particles()
        self.damage_log.clear()
        self.shake = 0
        if self.ai_ctrl:
            self.ai_ctrl.reset()

    def _new_game(self):
        self.round_num    = 1
        self.round_winner = None
        self.game_winner  = None
        for p in self.players:
            p.wins = 0
        self._new_round()
        self.state = GameState.PLAYING

    # ── Combat ────────────────────────────────────────────────────────────────
    def _fire(self, tank: Tank):
        if tank.ammo.get(tank.selected, 0) <= 0:
            return
        if tank.selected != AmmoType.STANDARD:
            tank.ammo[tank.selected] -= 1

        # Shield is special
        if tank.selected == AmmoType.SHIELD:
            tank.shield_hp = 70
            self.phase = TurnPhase.RESULT
            self.result_timer = 60
            return

        bx, by = tank.barrel_tip()
        rad    = math.radians(tank.angle if tank.facing == 1 else 180 - tank.angle)
        sp     = tank.power * 0.3
        vx     = math.cos(rad) * sp
        vy     = -math.sin(rad) * sp
        self.projs.append(Projectile(bx, by, vx, vy, tank.selected, self.cur_idx, self.wind))
        tank.fire_fx()
        smoke_dir_x = math.cos(rad) * 0.65
        smoke_dir_y = -math.sin(rad) * 0.65
        self.particles.muzzle_smoke(bx, by, smoke_dir_x, smoke_dir_y, count=12)
        self.phase = TurnPhase.FIRING

    def _impact(self, proj: Projectile, ix: int, iy: int):
        terrain = self._require_terrain()
        atype  = proj.atype
        radius = AMMO_RADIUS[atype]
        damage = AMMO_DAMAGE[atype]

        terrain.create_crater(ix, iy, max(1, radius))
        self.explosions.append(Explosion(ix, iy, radius * 2, AMMO_COLOR[atype]))
        self.particles.explode(ix, iy, 55 + radius, AMMO_COLOR[atype])
        self.particles.smoke(ix, iy - 4, 14)
        self.shake = min(35, radius + 5)

        # Cluster spawns sub-shells
        if atype == AmmoType.CLUSTER:
            for _ in range(4):
                ang = random.uniform(25, 75)
                fd  = random.choice([-1, 1])
                r   = math.radians(ang)
                sp2 = 0.3 * 28
                self.projs.append(Projectile(
                    float(ix), float(iy),
                    math.cos(r) * sp2 * fd,
                    -math.sin(r) * sp2 * 0.5,
                    AmmoType.STANDARD, proj.owner_idx, self.wind
                ))

        # Damage tanks
        for t in self.players:
            if t.dead:
                continue
            dist = math.hypot(t.x - ix, t.y - iy)
            if dist <= radius * 1.6:
                falloff = max(0.0, 1.0 - dist / (radius * 1.6))
                dmg     = max(1, int(damage * falloff))
                taken   = t.take_damage(dmg)
                if taken > 0:
                    self.damage_log.append((pygame.time.get_ticks(), int(t.x), int(t.y) - 55, taken))

        # Settle tanks to terrain surface
        for t in self.players:
            if not t.dead:
                t.y = float(terrain.get_y(int(t.x)))

    def _next_player(self):
        alive = [i for i, p in enumerate(self.players) if not p.dead]
        if len(alive) <= 1:
            return
        idx = self.cur_idx
        for _ in range(len(self.players)):
            idx = (idx + 1) % len(self.players)
            if not self.players[idx].dead:
                break
        self.cur_idx = idx
        self.players[self.cur_idx].moves_left = MOVES_PER_TURN
        self.phase = TurnPhase.MOVE
        self.wind  = random.uniform(-WIND_MAX, WIND_MAX)
        if self.ai_ctrl:
            self.ai_ctrl.reset()

    # ── AI ────────────────────────────────────────────────────────────────────
    def _ai_update(self):
        ai    = self.cur
        tgts  = [p for p in self.players if not p.dead and p is not ai]
        if not tgts:
            self._next_player()
            return
        tgt = tgts[0]
        ac = self._require_ai_ctrl()
        terrain = self._require_terrain()
        ac.timer -= 1
        if ac.timer > 0:
            return

        if ac.phase == "wait_move":
            # Optionally move (Hard AI repositions if too far from target)
            if ac.diff == AIDiff.HARD:
                dx   = tgt.x - ai.x
                dist = abs(dx)
                if dist > AI_ENGAGE_DIST:
                    step     = min(MOVES_PER_TURN, 40)
                    ai.x    += step * (1 if dx > 0 else -1)
                    ai.x     = max(ai.W // 2, min(SCREEN_W - ai.W // 2, ai.x))
                    ai.y     = float(terrain.get_y(int(ai.x)))
                    ai.facing = 1 if dx > 0 else -1
            self.phase = TurnPhase.AIM
            ac.phase = "aim"
            ac.timer = 50

        elif ac.phase == "aim":
            ai.facing  = 1 if tgt.x > ai.x else -1
            ai.selected = ac.choose_ammo(ai, tgt)
            angle, power = ac.compute_shot(ai, tgt, self.wind)
            ai.angle = int(angle)
            ai.power = int(power)
            self._fire(ai)
            ac.phase = "fired"

    # ── Events ────────────────────────────────────────────────────────────────
    def _toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.screen = pygame.display.set_mode(
                (SCREEN_W, SCREEN_H), pygame.FULLSCREEN | pygame.SCALED)
        else:
            self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))

    def handle_events(self):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_F11:
                    self._toggle_fullscreen()
                    return
                self._keydown(ev.key)

    def _keydown(self, key):
        s = self.state

        # Instructions overlay
        if self.show_instructions:
            self.show_instructions = False
            return

        if s == GameState.MENU:
            opts = ["Player vs Player", "Player vs AI", "How to Play", "Quit"]
            if key == pygame.K_UP:
                self.menu_sel = (self.menu_sel - 1) % len(opts)
            elif key == pygame.K_DOWN:
                self.menu_sel = (self.menu_sel + 1) % len(opts)
            elif key == pygame.K_RETURN:
                sel = opts[self.menu_sel]
                if sel == "Player vs Player":
                    self.vs_ai = False
                    self._init_players(False, AIDiff.MEDIUM)
                    self._new_game()
                elif sel == "Player vs AI":
                    self.vs_ai = True
                    self.state    = GameState.DIFF_SELECT
                    self.diff_sel = 1  # default to MEDIUM
                elif sel == "How to Play":
                    self.show_instructions = True
                elif sel == "Quit":
                    pygame.quit(); sys.exit()

        elif s == GameState.DIFF_SELECT:
            diffs = list(AIDiff)
            if key == pygame.K_UP:
                self.diff_sel = (self.diff_sel - 1) % len(diffs)
            elif key == pygame.K_DOWN:
                self.diff_sel = (self.diff_sel + 1) % len(diffs)
            elif key == pygame.K_RETURN:
                self.ai_diff = diffs[self.diff_sel]
                self.ai_ctrl = AIController(self.ai_diff)
                self._init_players(True, self.ai_diff)
                self._new_game()
            elif key == pygame.K_ESCAPE:
                self.state    = GameState.MENU
                self.menu_sel = 0

        elif s == GameState.PLAYING:
            t = self.cur
            if t.is_ai:
                return
            if self.phase == TurnPhase.MOVE:
                if key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.phase = TurnPhase.AIM
            elif self.phase == TurnPhase.AIM:
                if key == pygame.K_RETURN:
                    self._fire(t)
                elif key == pygame.K_TAB:
                    t.cycle_ammo(True)
                elif key == pygame.K_q:
                    t.cycle_ammo(False)
            if key == pygame.K_ESCAPE:
                self.state    = GameState.MENU
                self.menu_sel = 0

        elif s == GameState.ROUND_OVER:
            if key == pygame.K_RETURN:
                self.round_num += 1
                self._new_round()
                self.state = GameState.PLAYING

        elif s == GameState.GAME_OVER:
            go_opts = ["Play Again", "Back to Menu", "Quit"]
            if key == pygame.K_UP:
                self.game_over_sel = (self.game_over_sel - 1) % len(go_opts)
            elif key == pygame.K_DOWN:
                self.game_over_sel = (self.game_over_sel + 1) % len(go_opts)
            elif key == pygame.K_RETURN:
                sel = go_opts[self.game_over_sel]
                if sel == "Play Again":
                    self._new_game()
                elif sel == "Back to Menu":
                    self.state    = GameState.MENU
                    self.menu_sel = 0
                elif sel == "Quit":
                    pygame.quit(); sys.exit()

    def update_held_keys(self):
        if self.state != GameState.PLAYING:
            return
        terrain = self._require_terrain()
        t = self.cur
        if t.is_ai:
            return
        keys = pygame.key.get_pressed()
        if self.phase == TurnPhase.MOVE:
            if keys[pygame.K_LEFT] and t.moves_left >= MOVE_SPEED:
                new_x = t.x - MOVE_SPEED
                if new_x > t.W // 2:
                    t.x          = new_x
                    t.y          = float(terrain.get_y(int(t.x)))
                    t.moves_left -= MOVE_SPEED
                    t.facing     = -1
            if keys[pygame.K_RIGHT] and t.moves_left >= MOVE_SPEED:
                new_x = t.x + MOVE_SPEED
                if new_x < SCREEN_W - t.W // 2:
                    t.x          = new_x
                    t.y          = float(terrain.get_y(int(t.x)))
                    t.moves_left -= MOVE_SPEED
                    t.facing     = 1
        elif self.phase == TurnPhase.AIM:
            if keys[pygame.K_UP]:
                t.angle = min(85, t.angle + 1)
            if keys[pygame.K_DOWN]:
                t.angle = max(5, t.angle - 1)
            if keys[pygame.K_LEFT]:
                t.power = max(MIN_POWER, t.power - 1)
            if keys[pygame.K_RIGHT]:
                t.power = min(MAX_POWER, t.power + 1)

    # ── Update ────────────────────────────────────────────────────────────────
    def update(self):
        if self.state != GameState.PLAYING:
            return
        terrain = self._require_terrain()

        for tank in self.players:
            tank.update_fx()

        # AI
        t = self.cur
        if t.is_ai and self.phase not in (TurnPhase.FIRING, TurnPhase.RESULT):
            self._ai_update()

        # Projectiles
        new_projs = []
        for p in self.projs:
            if not p.alive:
                continue
            hit = p.update(terrain)
            if hit:
                self._impact(p, hit[0], hit[1])
            elif p.alive:
                new_projs.append(p)
        self.projs = new_projs

        # Transition FIRING → RESULT
        if self.phase == TurnPhase.FIRING and not self.projs:
            self.phase        = TurnPhase.RESULT
            self.result_timer = 90

        # Result countdown
        if self.phase == TurnPhase.RESULT:
            self.result_timer -= 1
            if self.result_timer <= 0:
                alive = self.alive_players
                if len(alive) <= 1:
                    winner = alive[0] if alive else None
                    self.round_winner = winner
                    if winner:
                        winner.wins += 1
                    # Check match winner
                    for p in self.players:
                        if p.wins >= WINS_TO_WIN:
                            self.game_winner  = p
                            self.game_over_sel = 0
                            self.state        = GameState.GAME_OVER
                            return
                    self.state = GameState.ROUND_OVER
                else:
                    self._next_player()

        # Settle tanks to terrain (handles tanks over freshly blasted ground)
        for t in self.players:
            if not t.dead:
                ground_y = float(terrain.get_y(int(t.x)))
                if t.y < ground_y:
                    t.y = min(ground_y, t.y + 4.5)   # gravity fall
                elif t.y > ground_y + 1:
                    t.y = ground_y                    # snap flush

        # Effects
        self.explosions = [e for e in self.explosions if e.alive]
        for e in self.explosions:
            e.update()
        self.particles.update()
        if self.shake > 0:
            self.shake = max(0, self.shake - 2)

    # ── Drawing ───────────────────────────────────────────────────────────────
    def _draw_sky(self, surf):
        play_h = SCREEN_H - HUD_H
        tsec = pygame.time.get_ticks() / 1000.0
        for y in range(play_h):
            t = y / play_h
            horizon_tint = 0.18 + 0.22 * (1 - abs(t - 0.58))
            base = mix_color(SKY_TOP, SKY_BOT, t)
            tone = mix_color(base, (88, 102, 156), max(0.0, min(0.24, horizon_tint)))
            pygame.draw.line(surf, tone, (0, y), (SCREEN_W, y))

        # Nebula ribbons add depth to the upper atmosphere.
        for band in range(3):
            y0 = int(play_h * (0.20 + band * 0.11))
            wave = 42 + band * 18
            col = [(62, 94, 168), (96, 106, 186), (110, 132, 206)][band]
            for x in range(0, SCREEN_W + 10, 10):
                y = int(y0 + math.sin(x * 0.007 + tsec * (0.22 + band * 0.08)) * wave * 0.25)
                pygame.draw.line(surf, (*col, ), (x, y), (x, y + 1), 1)

        planet_center = (SCREEN_W - 260, 185)
        for radius, alpha in ((92, 34), (64, 70), (44, 176)):
            glow = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow, (186, 124, 102, alpha), (radius, radius), radius)
            surf.blit(glow, (planet_center[0] - radius, planet_center[1] - radius))
        core = pygame.Surface((92, 92), pygame.SRCALPHA)
        pygame.draw.circle(core, (241, 176, 88, 255), (46, 46), 46)
        surf.blit(core, (planet_center[0] - 46, planet_center[1] - 46))

        haze = pygame.Surface((SCREEN_W, play_h), pygame.SRCALPHA)
        for y in range(play_h):
            alpha = int(max(0, 76 - abs(y - play_h * 0.68) * 0.26))
            if alpha > 0:
                pygame.draw.line(haze, (84, 100, 156, alpha), (0, y), (SCREEN_W, y))
        surf.blit(haze, (0, 0))

        ridge_specs = [
            (play_h * 0.60, (42, 60, 96), 0.009, 46),
            (play_h * 0.69, (48, 63, 98), 0.013, 34),
            (play_h * 0.77, (50, 70, 92), 0.018, 20),
        ]
        for base_y, color, freq, amp in ridge_specs:
            ridge = [(0, play_h)]
            for x in range(0, SCREEN_W + 8, 8):
                height = base_y + math.sin(x * freq) * amp + math.sin(x * freq * 0.41 + 1.8) * (amp * 0.58)
                ridge.append((x, int(height)))
            ridge.append((SCREEN_W, play_h))
            pygame.draw.polygon(surf, color, ridge)

        cloud_defs = [
            (180, 122, 1.05),
            (510, 92, 0.92),
            (880, 146, 1.12),
            (1160, 104, 0.88),
        ]
        for idx, (cx, cy, scale) in enumerate(cloud_defs):
            drift = int((tsec * (8 + idx * 2.5)) % (SCREEN_W + 280))
            draw_x = (cx + drift) % (SCREEN_W + 280) - 140
            cloud = pygame.Surface((190, 90), pygame.SRCALPHA)
            puff_color = (255, 255, 255, 48)
            highlight = (255, 255, 255, 86)
            centers = [(34, 42, 24), (64, 28, 28), (98, 35, 30), (126, 44, 22)]
            for px, py, radius in centers:
                pygame.draw.circle(cloud, puff_color, (int(px * scale), int(py * scale)), int(radius * scale))
            for px, py, radius in ((50, 26, 18), (92, 29, 18)):
                pygame.draw.circle(cloud, highlight, (int(px * scale), int(py * scale)), int(radius * scale))
            surf.blit(cloud, (draw_x - int(95 * scale), cy - int(40 * scale)))

        # A subtle atmospheric dust layer near the horizon.
        dust = pygame.Surface((SCREEN_W, play_h), pygame.SRCALPHA)
        for y in range(int(play_h * 0.56), play_h, 3):
            alpha = int(14 + 10 * math.sin(y * 0.015 + tsec * 0.3))
            pygame.draw.line(dust, (126, 98, 86, max(0, min(34, alpha))), (0, y), (SCREEN_W, y))
        surf.blit(dust, (0, 0))

        rng = random.Random(42)
        for _ in range(64):
            sx = rng.randint(0, SCREEN_W)
            sy = rng.randint(0, play_h // 2)
            twinkle = 120 + (sx * 17 + sy * 9) % 90
            pygame.draw.circle(surf, (twinkle, twinkle, twinkle), (sx, sy), 1)

    def _draw_game(self):
        terrain = self._require_terrain()
        sx = random.randint(-self.shake, self.shake) if self.shake else 0
        sy = random.randint(-self.shake // 2, self.shake // 2) if self.shake else 0

        canvas = pygame.Surface((SCREEN_W, SCREEN_H))
        self._draw_sky(canvas)
        terrain.draw(canvas)

        ct = self.cur
        if self.phase == TurnPhase.AIM and not ct.is_ai:
            draw_trajectory(canvas, ct, self.wind, terrain)

        for i, t in enumerate(self.players):
            if not t.dead:
                t.draw(canvas, i == self.cur_idx, self.fonts)

        for p in self.projs:
            p.draw(canvas)
        for e in self.explosions:
            e.draw(canvas)
        self.particles.draw(canvas)

        vignette = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        pygame.draw.rect(vignette, (4, 7, 18, 64), (0, 0, SCREEN_W, 28))
        pygame.draw.rect(vignette, (4, 7, 18, 34), (0, 0, 26, SCREEN_H))
        pygame.draw.rect(vignette, (4, 7, 18, 34), (SCREEN_W - 26, 0, 26, SCREEN_H))
        canvas.blit(vignette, (0, 0))

        # Floating damage numbers
        now = pygame.time.get_ticks()
        for entry in list(self.damage_log):
            ts, x, y, dmg = entry
            age = now - ts
            if age > 1600:
                self.damage_log.remove(entry)
                continue
            alpha = max(0, 1 - age / 1600)
            off_y = int(-age * 0.04)
            c     = int(255 * alpha)
            ds    = self.fonts["normal"].render(f"-{dmg}", True, (255, int(c * 0.4), 30))
            canvas.blit(ds, (x - ds.get_width() // 2, y + off_y))

        draw_hud(canvas, ct, self.phase, self.wind, self.round_num,
                 self.players, self.fonts)

        self.screen.blit(canvas, (sx, sy))

    def _draw_menu(self):
        t = pygame.time.get_ticks() / 1000.0

        # Deep gradient backdrop
        top = (8, 16, 36)
        mid = (14, 28, 58)
        bot = (20, 16, 26)
        for y in range(SCREEN_H):
            p = y / SCREEN_H
            if p < 0.55:
                c = mix_color(top, mid, p / 0.55)
            else:
                c = mix_color(mid, bot, (p - 0.55) / 0.45)
            pygame.draw.line(self.screen, c, (0, y), (SCREEN_W, y))

        # Moving spotlights behind the title
        for i in range(3):
            phase = t * (0.34 + i * 0.11) + i * 1.9
            cx = int(SCREEN_W * 0.2 + (SCREEN_W * 0.62) * ((math.sin(phase) + 1) * 0.5))
            cy = 110 + i * 30
            radius = 170 - i * 26
            glow = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow, (98, 172, 255, 26 - i * 5), (radius, radius), radius)
            self.screen.blit(glow, (cx - radius, cy - radius))

        # Metallic skyline silhouettes
        horizon_y = SCREEN_H - 170
        ridge = [(0, SCREEN_H), (0, horizon_y)]
        for x in range(0, SCREEN_W + 20, 20):
            h = int(horizon_y + math.sin(x * 0.018 + t * 0.45) * 16 + math.sin(x * 0.007 + 1.5) * 26)
            ridge.append((x, h))
        ridge.append((SCREEN_W, SCREEN_H))
        pygame.draw.polygon(self.screen, (17, 28, 50), ridge)

        # Parallax embers/stars
        for i in range(68):
            sx = int((i * 157 + t * (11 + (i % 5))) % SCREEN_W)
            sy = int((i * 83 + t * (5 + (i % 3))) % (SCREEN_H - 150))
            b = 120 + ((i * 39) % 120)
            pygame.draw.circle(self.screen, (b, b, min(255, b + 35)), (sx, sy), 1)

        # Side tank silhouettes for theme framing
        left_tank = [(84, SCREEN_H - 112), (104, SCREEN_H - 154), (164, SCREEN_H - 158), (196, SCREEN_H - 112)]
        right_tank = [(SCREEN_W - 196, SCREEN_H - 112), (SCREEN_W - 164, SCREEN_H - 158), (SCREEN_W - 104, SCREEN_H - 154), (SCREEN_W - 84, SCREEN_H - 112)]
        pygame.draw.polygon(self.screen, (34, 44, 68), left_tank)
        pygame.draw.polygon(self.screen, (34, 44, 68), right_tank)
        pygame.draw.rect(self.screen, (26, 34, 54), (70, SCREEN_H - 108, 140, 20), border_radius=7)
        pygame.draw.rect(self.screen, (26, 34, 54), (SCREEN_W - 210, SCREEN_H - 108, 140, 20), border_radius=7)
        pygame.draw.line(self.screen, (62, 74, 100), (138, SCREEN_H - 146), (222, SCREEN_H - 188), 6)
        pygame.draw.line(self.screen, (62, 74, 100), (SCREEN_W - 138, SCREEN_H - 146), (SCREEN_W - 222, SCREEN_H - 188), 6)

        # Title plate
        plaque = pygame.Rect(SCREEN_W // 2 - 360, 52, 720, 158)
        plaque_shadow = pygame.Surface((plaque.w + 20, plaque.h + 20), pygame.SRCALPHA)
        pygame.draw.rect(plaque_shadow, (0, 0, 0, 85), plaque_shadow.get_rect(), border_radius=22)
        self.screen.blit(plaque_shadow, (plaque.x - 10, plaque.y + 8))

        plate = pygame.Surface((plaque.w, plaque.h), pygame.SRCALPHA)
        pygame.draw.rect(plate, (10, 22, 48, 214), plate.get_rect(), border_radius=18)
        pygame.draw.rect(plate, (70, 120, 194), plate.get_rect(), 2, border_radius=18)
        self.screen.blit(plate, plaque.topleft)

        title = self.fonts["title"].render("TANK BATTLE", True, (247, 205, 90))
        title_glow = self.fonts["title"].render("TANK BATTLE", True, (92, 170, 255))
        self.screen.blit(title_glow, (SCREEN_W // 2 - title_glow.get_width() // 2 + 2, 78))
        self.screen.blit(title, (SCREEN_W // 2 - title.get_width() // 2, 74))
        sub = self.fonts["med"].render("TACTICAL ARTILLERY COMMAND", True, (176, 205, 246))
        self.screen.blit(sub, (SCREEN_W // 2 - sub.get_width() // 2, 156))

        # Premium-styled menu options
        opts = ["Player vs Player", "Player vs AI", "How to Play", "Quit"]
        base_y = 262
        panel_w, panel_h = 520, 62
        for i, opt in enumerate(opts):
            y = base_y + i * 78
            rect = pygame.Rect(SCREEN_W // 2 - panel_w // 2, y, panel_w, panel_h)
            sel = i == self.menu_sel

            if sel:
                pulse = 0.5 + 0.5 * math.sin(t * 5.2)
                glow = pygame.Surface((rect.w + 36, rect.h + 30), pygame.SRCALPHA)
                pygame.draw.rect(glow, (90, 186, 255, int(42 + pulse * 40)), glow.get_rect(), border_radius=14)
                self.screen.blit(glow, (rect.x - 18, rect.y - 15))

            panel = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
            fill = (20, 44, 82, 232) if sel else (13, 25, 48, 212)
            edge = (126, 212, 255) if sel else (62, 94, 150)
            pygame.draw.rect(panel, fill, panel.get_rect(), border_radius=10)
            pygame.draw.rect(panel, edge, panel.get_rect(), 2 if sel else 1, border_radius=10)

            # Inner sheen
            sheen_alpha = 36 if sel else 18
            pygame.draw.rect(panel, (196, 220, 255, sheen_alpha), (2, 2, rect.w - 4, 16), border_radius=8)
            self.screen.blit(panel, rect.topleft)

            prefix = "COMMAND >" if sel else ""
            label = f"{prefix} {opt}".strip()
            text_col = (255, 232, 152) if sel else (218, 228, 248)
            text = self.fonts["med"].render(label, True, text_col)
            self.screen.blit(text, (rect.centerx - text.get_width() // 2, rect.y + 15))

        # Footer bar
        footer = pygame.Rect(SCREEN_W // 2 - 300, SCREEN_H - 52, 600, 30)
        pygame.draw.rect(self.screen, (10, 18, 34), footer, border_radius=6)
        pygame.draw.rect(self.screen, (56, 86, 134), footer, 1, border_radius=6)
        hint = self.fonts["small"].render("UP/DOWN Navigate   ENTER Confirm   F11 Fullscreen", True, (150, 176, 214))
        self.screen.blit(hint, (footer.centerx - hint.get_width() // 2, footer.y + 8))

    def _draw_diff_select(self):
        self.screen.fill(DARK_GRAY)
        title = self.fonts["big"].render("SELECT DIFFICULTY", True, YELLOW)
        self.screen.blit(title, (SCREEN_W // 2 - title.get_width() // 2, 80))

        diffs = list(AIDiff)
        descs = {
            AIDiff.EASY:   "Unpredictable, wide shots",
            AIDiff.MEDIUM: "Moderate accuracy",
            AIDiff.HARD:   "Deadly precise aim",
        }
        for i, d in enumerate(diffs):
            sel = i == self.diff_sel
            col = YELLOW if sel else WHITE
            pre = "► " if sel else "  "
            txt = f"{pre}{d.value} – {descs[d]}"
            s   = self.fonts["med"].render(txt, True, col)
            y   = 230 + i * 85
            if sel:
                pygame.draw.rect(self.screen, (40, 40, 80),
                                 (SCREEN_W // 2 - 360, y - 6, 720, 55), border_radius=8)
            self.screen.blit(s, (SCREEN_W // 2 - s.get_width() // 2, y))

        hint = self.fonts["small"].render("↑↓ Navigate   ENTER Select   ESC Back", True, GRAY)
        self.screen.blit(hint, (SCREEN_W // 2 - hint.get_width() // 2, SCREEN_H - 36))

    def _draw_instructions(self):
        self.screen.fill(DARK_GRAY)
        lines = [
            ("HOW TO PLAY",                                          YELLOW,  "big"),
            ("",                                                      WHITE,   "small"),
            ("── MOVE PHASE ─────────────────────────────────────",  ORANGE,  "normal"),
            ("  ← →          Move tank left / right",                WHITE,   "small"),
            ("  ENTER/SPACE  End movement, begin aiming",            WHITE,   "small"),
            ("",                                                      WHITE,   "small"),
            ("── AIM PHASE ──────────────────────────────────────",  ORANGE,  "normal"),
            ("  ↑ ↓          Raise / lower turret angle",            WHITE,   "small"),
            ("  ← →          Decrease / increase power",             WHITE,   "small"),
            ("  TAB          Cycle ammo forward",                    WHITE,   "small"),
            ("  Q            Cycle ammo backward",                   WHITE,   "small"),
            ("  ENTER        FIRE!",                                  WHITE,   "small"),
            ("",                                                      WHITE,   "small"),
            ("── AMMO TYPES ─────────────────────────────────────",  ORANGE,  "normal"),
            ("  Standard Shell  – Reliable, unlimited",              YELLOW,  "small"),
            ("  Heavy Shell     – More damage, ×5 supply",           ORANGE,  "small"),
            ("  Cluster Bomb    – Splits into 4 shells, ×4",         (210,100,255), "small"),
            ("  Bouncing Ball   – Bounces off terrain, ×5",          (0,220,220),   "small"),
            ("  Napalm          – Wide burn area, ×3",               (255,70,0),    "small"),
            ("  Nuclear Warhead – Massive blast, ×1",                (255,0,200),   "small"),
            ("  Deploy Shield   – Absorbs next hit, ×2",             (100,200,255), "small"),
            ("",                                                      WHITE,   "small"),
            ("  First to 3 round wins takes the match!",             GREEN,   "normal"),
            ("",                                                      WHITE,   "small"),
            ("  Press any key to return …",                          YELLOW,  "normal"),
        ]
        y = 28
        for text, color, fkey in lines:
            s = self.fonts[fkey].render(text, True, color)
            self.screen.blit(s, (50, y))
            y += s.get_height() + 3
            if y > SCREEN_H - 20:
                break

    def _draw_round_over(self):
        overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 155))
        self.screen.blit(overlay, (0, 0))

        if self.round_winner:
            t1 = self.fonts["big"].render(f"{self.round_winner.name} wins the round!", True, self.round_winner.color)
        else:
            t1 = self.fonts["big"].render("DRAW – nobody wins this round!", True, GRAY)
        t2 = self.fonts["med"].render("Press ENTER for the next round", True, WHITE)

        self.screen.blit(t1, (SCREEN_W // 2 - t1.get_width() // 2, SCREEN_H // 2 - 70))
        self.screen.blit(t2, (SCREEN_W // 2 - t2.get_width() // 2, SCREEN_H // 2 + 10))

        for i, p in enumerate(self.players):
            sc = self.fonts["med"].render(f"{p.name}: {p.wins}/{WINS_TO_WIN} wins", True, p.color)
            self.screen.blit(sc, (SCREEN_W // 2 - sc.get_width() // 2, SCREEN_H // 2 + 70 + i * 45))

    def _draw_game_over(self):
        self.screen.fill(DARK_GRAY)
        if self.game_winner:
            t1 = self.fonts["title"].render(self.game_winner.name, True, self.game_winner.color)
            t2 = self.fonts["big"].render("VICTORY!", True, YELLOW)
        else:
            t1 = self.fonts["title"].render("DRAW!", True, GRAY)
            t2 = self.fonts["big"].render("", True, WHITE)

        self.screen.blit(t1, (SCREEN_W // 2 - t1.get_width() // 2, 90))
        self.screen.blit(t2, (SCREEN_W // 2 - t2.get_width() // 2, 190))

        opts = ["Play Again", "Back to Menu", "Quit"]
        for i, opt in enumerate(opts):
            sel = i == self.game_over_sel
            col = YELLOW if sel else WHITE
            pre = "► " if sel else "  "
            s   = self.fonts["med"].render(pre + opt, True, col)
            y   = 320 + i * 75
            if sel:
                pygame.draw.rect(self.screen, (40, 40, 80),
                                 (SCREEN_W // 2 - 200, y - 6, 400, 52), border_radius=8)
            self.screen.blit(s, (SCREEN_W // 2 - s.get_width() // 2, y))

    # ── Main loop ─────────────────────────────────────────────────────────────
    def run(self):
        while True:
            self.handle_events()
            self.update_held_keys()
            self.update()

            s = self.state
            if s == GameState.MENU:
                if self.show_instructions:
                    self._draw_instructions()
                else:
                    self._draw_menu()
            elif s == GameState.DIFF_SELECT:
                self._draw_diff_select()
            elif s == GameState.PLAYING:
                self._draw_game()
            elif s == GameState.ROUND_OVER:
                self._draw_game()
                self._draw_round_over()
            elif s == GameState.GAME_OVER:
                self._draw_game_over()

            pygame.display.flip()
            self.clock.tick(FPS)


if __name__ == "__main__":
    TankBattle().run()

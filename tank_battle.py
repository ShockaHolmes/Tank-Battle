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
HUD_H        = 110           # HUD panel height at bottom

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
SKY_TOP    = ( 15,  20,  60)
SKY_BOT    = ( 60, 110, 190)
DIRT_COL   = ( 90,  55,  25)
GRASS_COL  = ( 30, 120,  30)
PANEL_COL  = (  0,   0,   0, 180)

PLAYER_COLORS = [
    ( 40, 180, 255),   # cyan-blue
    (255,  90,  50),   # orange-red
    ( 80, 240,  80),   # green
    (230, 180,  30),   # gold
]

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
        # Keep a copy of original heights so we can tell which columns are blasted
        self.orig_heights: List[int] = list(self.heights)

    def get_y(self, x: int) -> int:
        """Return surface Y at pixel column x."""
        return self.heights[max(0, min(self.width - 1, int(x)))]

    def create_crater(self, cx: int, cy: int, radius: int):
        for x in range(max(0, cx - radius), min(self.width, cx + radius + 1)):
            d = abs(x - cx)
            if d <= radius:
                # 1.5× multiplier gives clearly visible craters
                depth = int(math.sqrt(max(0, radius ** 2 - d ** 2)) * 1.5)
                self.heights[x] = min(self.height - 8, self.heights[x] + depth)

    def draw(self, surface: pygame.Surface):
        pts = [(0, self.height)]
        for x, h in enumerate(self.heights):
            pts.append((x, h))
        pts.append((self.width, self.height))
        pygame.draw.polygon(surface, DIRT_COL, pts)
        # Draw grass only on columns that haven't been significantly blasted
        BLAST_THRESHOLD = 6   # px deeper than original = considered blasted
        for x in range(1, self.width):
            # A column is blasted if either endpoint was deformed
            left_blasted  = (self.heights[x - 1] - self.orig_heights[x - 1]) > BLAST_THRESHOLD
            right_blasted = (self.heights[x]     - self.orig_heights[x])     > BLAST_THRESHOLD
            if left_blasted or right_blasted:
                # Draw exposed dark dirt edge instead of grass
                c = (60, 35, 10)
                pygame.draw.line(surface, c,
                                 (x - 1, self.heights[x - 1]), (x, self.heights[x]), 3)
            else:
                pygame.draw.line(surface, GRASS_COL,
                                 (x - 1, self.heights[x - 1]), (x, self.heights[x]), 3)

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

    def dirt_spray(self, x: int, y: int, count: int = 30):
        """Fling dirt-coloured chunks outward from a terrain impact."""
        DIRT_COLORS = [(90, 55, 25), (110, 70, 30), (70, 40, 15), (130, 90, 45)]
        for _ in range(count):
            angle = random.uniform(math.pi, math.tau)   # upward hemisphere
            sp    = random.uniform(2.5, 10)
            lf    = random.randint(25, 55)
            col   = random.choice(DIRT_COLORS)
            self.pool.append(Particle(
                x + random.randint(-8, 8), y,
                math.cos(angle) * sp, math.sin(angle) * sp,
                lf, lf, col, random.randint(3, 8), grav=0.30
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

    # ── geometry ──────────────────────────────────────────────────────────────
    @property
    def rect(self):
        return pygame.Rect(int(self.x) - self.W // 2, int(self.y) - self.H, self.W, self.H)

    def barrel_tip(self) -> Tuple[float, float]:
        rad = math.radians(self.angle if self.facing == 1 else 180 - self.angle)
        bx = self.x + math.cos(rad) * 30
        by = self.y - self.H // 2 - math.sin(rad) * 30
        return bx, by

    def barrel_base(self) -> Tuple[float, float]:
        return self.x, self.y - self.H // 2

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

    # ── draw ──────────────────────────────────────────────────────────────────
    def draw(self, surf: pygame.Surface, active: bool, fonts):
        small_font = fonts["small"]

        # Shield
        if self.shield_active:
            pygame.draw.circle(surf, (80, 160, 255), (int(self.x), int(self.y) - self.H // 2), 38, 3)

        # Body
        r = self.rect
        pygame.draw.rect(surf, self.color, r, border_radius=5)
        pygame.draw.rect(surf, BLACK, r, 2, border_radius=5)

        # Turret dome
        tc = (int(self.x), int(self.y) - self.H)
        pygame.draw.circle(surf, self.color, tc, 14)
        pygame.draw.circle(surf, BLACK, tc, 14, 2)

        # Barrel
        tip  = self.barrel_tip()
        base = self.barrel_base()
        pygame.draw.line(surf, (50, 50, 50), (int(base[0]), int(base[1])), (int(tip[0]), int(tip[1])), 6)
        pygame.draw.line(surf, GRAY,        (int(base[0]), int(base[1])), (int(tip[0]), int(tip[1])), 4)

        # Tracks
        pygame.draw.rect(surf, (50, 50, 50),
                         (int(self.x) - self.W // 2 - 3, int(self.y) - 7, self.W + 6, 9),
                         border_radius=4)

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

    def update(self, terrain: Terrain) -> Optional[Tuple[int, int]]:
        self.trail.append((self.x, self.y))
        if len(self.trail) > 30:
            self.trail.pop(0)
        self.vy += GRAVITY
        self.vx += self.wind * 0.022
        self.x  += self.vx
        self.y  += self.vy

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
        pygame.draw.circle(surf, col,   (int(self.x), int(self.y)), 5)
        pygame.draw.circle(surf, WHITE, (int(self.x), int(self.y)), 2)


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
def draw_hud(surf: pygame.Surface, tank: Tank, phase: TurnPhase,
             wind: float, round_num: int, players: List[Tank], fonts):
    fnt  = fonts["normal"]
    sml  = fonts["small"]
    medf = fonts["med"]

    panel = pygame.Surface((SCREEN_W, HUD_H), pygame.SRCALPHA)
    panel.fill((0, 0, 0, 170))
    surf.blit(panel, (0, SCREEN_H - HUD_H))

    y0 = SCREEN_H - HUD_H + 6

    # Player colour swatch + name + HP
    pygame.draw.rect(surf, tank.color, (10, y0 + 4, 18, 18))
    pygame.draw.rect(surf, WHITE,      (10, y0 + 4, 18, 18), 1)
    ns = fnt.render(f"{tank.name}   HP: {tank.hp}/{tank.max_hp}", True, WHITE)
    surf.blit(ns, (32, y0 + 4))

    # HP bar strip
    bar_w = 200
    bx, by = 32, y0 + 26
    pygame.draw.rect(surf, (50, 50, 50), (bx, by, bar_w, 8))
    ratio = max(0, tank.hp / tank.max_hp)
    hc    = GREEN if ratio > 0.5 else YELLOW if ratio > 0.25 else RED
    pygame.draw.rect(surf, hc, (bx, by, int(bar_w * ratio), 8))

    # Phase hint
    phase_text = {
        TurnPhase.MOVE:   f"MOVE PHASE  (moves left: {tank.moves_left}px)   ← → move   ENTER: aim",
        TurnPhase.AIM:    "AIM PHASE   ↑ ↓ angle   ← → power   TAB/Q ammo   ENTER: fire",
        TurnPhase.FIRING: "FIRING …",
        TurnPhase.RESULT: "",
    }
    phase_col = {
        TurnPhase.MOVE:   (100, 255, 100),
        TurnPhase.AIM:    YELLOW,
        TurnPhase.FIRING: (255, 100, 50),
        TurnPhase.RESULT: GRAY,
    }
    hs = fnt.render(phase_text.get(phase, ""), True, phase_col.get(phase, WHITE))
    surf.blit(hs, (10, y0 + 40))

    # Angle / power / ammo info
    if phase in (TurnPhase.AIM, TurnPhase.FIRING):
        cnt = tank.ammo.get(tank.selected, 0)
        cnt_str = "∞" if cnt >= 9999 else str(cnt)
        info = f"Angle: {tank.angle:3d}°   Power: {tank.power:3d}   [{tank.selected.value}] ×{cnt_str}"
        surf.blit(sml.render(info, True, YELLOW), (10, y0 + 62))

    # Power meter bar
    if phase in (TurnPhase.AIM, TurnPhase.FIRING):
        pmx, pmy = 10, y0 + 80
        pm_w = 200
        pygame.draw.rect(surf, (50, 50, 50), (pmx, pmy, pm_w, 8))
        pc = int(pm_w * tank.power / MAX_POWER)
        pc_col = GREEN if tank.power < 40 else YELLOW if tank.power < 70 else RED
        pygame.draw.rect(surf, pc_col, (pmx, pmy, pc, 8))
        surf.blit(sml.render("PWR", True, GRAY), (pmx + pm_w + 4, pmy - 2))

    # Shield indicator
    if tank.shield_active:
        ss = sml.render(f"SHIELD: {tank.shield_hp}HP", True, (100, 200, 255))
        surf.blit(ss, (10, y0 + 92))

    # Wind
    wind_str = f"{'→' if wind >= 0 else '←'} {abs(wind):.1f}"
    ws = fnt.render(f"Wind {wind_str}", True, (160, 200, 255))
    surf.blit(ws, (SCREEN_W - 170, y0 + 6))

    # Round
    rs = sml.render(f"Round {round_num}", True, GRAY)
    surf.blit(rs, (SCREEN_W - 170, y0 + 30))

    # Scores top-right
    for i, p in enumerate(players):
        sc = sml.render(f"{p.name}: {p.wins}W", True, p.color)
        surf.blit(sc, (SCREEN_W - 170, y0 + 46 + i * 16))

    # Ammo list (right side)
    ax = SCREEN_W - 260
    ay = y0 + 4
    for j, atype in enumerate(AmmoType):
        cnt = tank.ammo.get(atype, 0)
        if cnt == 0:
            continue
        sel = atype == tank.selected
        ac  = AMMO_COLOR.get(atype, WHITE)
        prefix = "▶ " if sel else "  "
        cnt_label = "∞" if cnt >= 9999 else str(cnt)
        line = f"{prefix}{atype.value[:12]:12} ×{cnt_label}"
        ls   = sml.render(line, True, ac if sel else tuple(v // 2 + 60 for v in ac))
        if ay + j * 14 < SCREEN_H - 4:
            surf.blit(ls, (ax, ay + j * 14))


def draw_trajectory(surf: pygame.Surface, tank: Tank, wind: float, terrain: Terrain):
    """Draw an enhanced preview trajectory with gradient dots and an impact marker."""
    bx, by  = tank.barrel_tip()
    rad     = math.radians(tank.angle if tank.facing == 1 else 180 - tank.angle)
    sp      = tank.power * 0.3
    vx      = math.cos(rad) * sp
    vy      = -math.sin(rad) * sp
    px, py  = bx, by
    MAX_STEPS = 320
    ammo_col  = AMMO_COLOR[tank.selected]   # tint trajectory to current ammo

    # Collect all visible points first so we know the total length
    points: List[Tuple[float, float]] = []
    impact: Optional[Tuple[int, int]] = None
    for _ in range(MAX_STEPS):
        vy += GRAVITY
        vx += wind * 0.022
        px += vx
        py += vy
        if px < 0 or px >= terrain.width:
            break
        if py < -400:
            break
        ty = terrain.get_y(int(px))
        if py >= ty:
            impact = (int(px), ty)
            break
        points.append((px, py))

    total = max(1, len(points))

    # Draw dots with size + colour fade: bright ammo colour near barrel → dim white near end
    for i, (dpx, dpy) in enumerate(points):
        if i % 4 != 0:          # every 4th step = spaced dashes
            continue
        t     = i / total       # 0 = near barrel, 1 = near impact
        fade  = 1.0 - t * 0.80  # 100 % → 20 %

        # Interpolate colour: ammo_col → white, then dim by fade
        r = int((ammo_col[0] + (255 - ammo_col[0]) * t * 0.4) * fade)
        g = int((ammo_col[1] + (255 - ammo_col[1]) * t * 0.4) * fade)
        b = int((ammo_col[2] + (255 - ammo_col[2]) * t * 0.4) * fade)
        r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))

        # Dot size shrinks from 5 → 2 along the arc
        sz = max(2, int(5 * (1.0 - t * 0.55)))
        pygame.draw.circle(surf, (r, g, b), (int(dpx), int(dpy)), sz)

        # Bright white core on the first half to give a "glowing" look
        if t < 0.5:
            core_sz = max(1, sz - 2)
            core_a  = int(180 * fade)
            pygame.draw.circle(surf, (core_a, core_a, core_a),
                               (int(dpx), int(dpy)), core_sz)

    # Impact marker — crosshair + pulsing ring
    if impact:
        ix, iy = impact
        pulse  = int(math.sin(pygame.time.get_ticks() * 0.008) * 4)  # ±4 px
        ring_r = 10 + pulse
        # Outer ring
        pygame.draw.circle(surf, ammo_col, (ix, iy), ring_r, 2)
        # Inner filled dot
        pygame.draw.circle(surf, WHITE, (ix, iy), 4)
        pygame.draw.circle(surf, ammo_col, (ix, iy), 3)
        # Crosshair lines
        cross = 8
        pygame.draw.line(surf, ammo_col, (ix - cross, iy), (ix - 5, iy), 2)
        pygame.draw.line(surf, ammo_col, (ix + 5, iy), (ix + cross, iy), 2)
        pygame.draw.line(surf, ammo_col, (ix, iy - cross), (ix, iy - 5), 2)
        pygame.draw.line(surf, ammo_col, (ix, iy + 5), (ix, iy + cross), 2)


# ── Main Game Class ───────────────────────────────────────────────────────────
class TankBattle:
    def __init__(self):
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
        self.particles.dirt_spray(ix, iy, 20 + radius // 2)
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
    def handle_events(self):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if ev.type == pygame.KEYDOWN:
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
        for y in range(play_h):
            t = y / play_h
            r = int(SKY_TOP[0] + (SKY_BOT[0] - SKY_TOP[0]) * t)
            g = int(SKY_TOP[1] + (SKY_BOT[1] - SKY_TOP[1]) * t)
            b = int(SKY_TOP[2] + (SKY_BOT[2] - SKY_TOP[2]) * t)
            pygame.draw.line(surf, (r, g, b), (0, y), (SCREEN_W, y))
        # Stars
        rng = random.Random(42)
        for _ in range(80):
            sx = rng.randint(0, SCREEN_W)
            sy = rng.randint(0, play_h // 2)
            pygame.draw.circle(surf, WHITE, (sx, sy), 1)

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
        self.screen.fill(DARK_GRAY)
        # Animated dots
        t = pygame.time.get_ticks() / 1000
        for i in range(35):
            bx = int((i * 139 + t * 18) % SCREEN_W)
            by = int((i * 79  + t * 9 ) % (SCREEN_H - 100))
            pygame.draw.circle(self.screen, (25, 45, 75), (bx, by), 2)

        title = self.fonts["title"].render("TANK  BATTLE", True, YELLOW)
        sub   = self.fonts["med"].render("Turn-Based Artillery Combat", True, ORANGE)
        self.screen.blit(title, (SCREEN_W // 2 - title.get_width() // 2, 70))
        self.screen.blit(sub,   (SCREEN_W // 2 - sub.get_width() // 2, 165))

        opts = ["Player vs Player", "Player vs AI", "How to Play", "Quit"]
        for i, opt in enumerate(opts):
            sel = i == self.menu_sel
            col = YELLOW if sel else WHITE
            pre = "► " if sel else "  "
            s   = self.fonts["med"].render(pre + opt, True, col)
            y   = 270 + i * 65
            if sel:
                pygame.draw.rect(self.screen, (40, 40, 80),
                                 (SCREEN_W // 2 - 220, y - 6, 440, 50), border_radius=8)
            self.screen.blit(s, (SCREEN_W // 2 - s.get_width() // 2, y))

        hint = self.fonts["small"].render("↑↓ Navigate   ENTER Select", True, GRAY)
        self.screen.blit(hint, (SCREEN_W // 2 - hint.get_width() // 2, SCREEN_H - 36))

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

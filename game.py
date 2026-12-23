"""Pygame interface, state machine and battle simulation."""

import json
import logging
import math
from time import monotonic
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path
from random import Random
from typing import Callable

import pygame as pg
from animation.controller import Animator
from animation.lab import Laboratory
from mine_visuals import Mines
from barracks_visuals import BarracksVisuals

from balance import LEVELS, KILL_XP, WAVE_XP
import upgrades as up
import passives
import runes
import progression_ui as progression
import sales
from achievements import Achievements
import achievements_ui as awards
import enemy_abilities as foes
import endless as mode
import endless_ui as arena
import perks as perks_data
import perk_ui as cards
import market as shop
import market_ui as trade
from dataclasses import replace
from logic import summon, ReserveCombat
from mining import Mine
from balance import MINE_TIERS
from balance import MINE_INTERVAL, MINE_YIELD, SPEEDS, TICK_HZ
from systems import Events, ABILITIES, snapshot


import balance as cfg
from balance import GUARD_RETURN
import maps as stages
import codex_ui as book
from recipes import Collection
from tutorial import Guide
import maps_ui as atlas_ui
from garrison import project, formation, chosen_point

import theme
from audio import AudioBus
from combat_vfx import CombatVfx
from enemy_visuals import EnemyVisuals
from environment import Scenery
from fighter_visuals import Anchor, FighterVisuals
from interface_ui import ButtonMotion, InterfaceMotion, SlotDrag, Tooltip, ease_out
from logic import (
    BARRACKS_PRICE, EFFECT_NAMES, ELEMENTS, MAX_WAVE, SUMMON_PRICE,
    MINE_PRICE, ROLE_NAMES, ROUTE, ULTIMATES, BoardManager, Cell, EconomyManager,
    ElementalInstance, EnemySpec, Inventory, Throne, combine_elementals, wave_roster,
)
from theme import BG, GOLD, LINE, MINT, PANEL, RED, TEXT
from theme import UI_CAPTION as MUTED
from theme import ELEMENT_COLORS as COLORS

WIDTH, HEIGHT = theme.UI_BASE_SIZE
TILE, ORIGIN = 58, (52, 145)
BATTLE_GRID = pg.Rect(ORIGIN, (stages.GRID[0]*TILE, stages.GRID[1]*TILE))
FIELD = pg.Rect(32, 111, 852, 522)
INSPECTOR = pg.Rect(905, 111, 343, 522)
CONTROLS = pg.Rect(32, 652, 1216, 116)
START = pg.Rect(theme.BUTTON_WAVE)
SUMMON, MINE = map(pg.Rect, theme.BUTTON_ROW)
RESUME_BUTTON = pg.Rect(420, 477, 215, 50)
MENU_BUTTON = pg.Rect(649, 477, 211, 50)
BARRACKS, UPGRADE = map(pg.Rect, theme.INSPECTOR_ACTIONS)
def platform_levels(stage):
    return {cell: next(i for i,row in enumerate(LEVELS,1) if n < row[2])
            for n,cell in enumerate(stage.slots)}


CELL_LEVEL = platform_levels(stages.MAPS[0])
SLOT_LEVEL = [next(i for i, row in enumerate(LEVELS, 1) if index < row[1])
              for index in range(LEVELS[-1][1])]

RALLY = pg.Rect(theme.RALLY_BUTTON)
TRAIN = tuple(map(pg.Rect, theme.TRAIN_BUTTONS))
REVIVE = tuple(map(pg.Rect, theme.REVIVE_BUTTONS))
BRANCH_RECTS = progression.BRANCHES
MINE_UP = pg.Rect(theme.MINE_UPGRADE_RECT)
SPEED = pg.Rect(theme.HUD_SPEED)
PAUSE = pg.Rect(theme.HUD_PAUSE)
MODAL = pg.Rect(388, 256, 504, 303)
DAMAGE_STAT, RANGE_STAT = map(pg.Rect, theme.INSPECTOR_STATS)
PLAY = pg.Rect(96, 516, 234, 58)
QUIT = pg.Rect(342, 516, 126, 58)
SOUND_MENU = pg.Rect(480, 516, 126, 58)
SOUND_PAUSE = pg.Rect(735, 419, 125, 39)
SOUND_PANEL = pg.Rect(theme.UI_SCALE_PANEL)
SOUND_DONE = pg.Rect(theme.UI_SETTINGS_DONE)
SOUND_SLIDERS = {
    "music": pg.Rect(412, 285, 456, 28),
    "effects": pg.Rect(412, 365, 456, 28),
    "scale": pg.Rect(theme.UI_SCALE_SLIDER),
}
SLOT_X, SLOT_Y, SLOT_STEP, SLOT_W, SLOT_H = theme.SLOT_LAYOUT
V = pg.Vector2


class State(Enum):
    """Screens and simulation phases."""

    MENU = auto()
    BUILD = auto()
    COMBAT = auto()
    PAUSE = auto()
    GAME_OVER = auto()


def tile_center(cell: Cell) -> V:
    """Convert a field tile into a screen-space vector."""
    return V(ORIGIN[0] + TILE * (cell[0] + .5), ORIGIN[1] + TILE * (cell[1] + .5))


def unit_color(unit: ElementalInstance) -> theme.Color:
    """Color hybrids with an even mix of their parents' elemental accents."""
    primary = COLORS[unit.element]
    return theme.blend(primary, COLORS[unit.partner[0]]) if unit.partner else primary


WAYPOINTS = tuple(map(tile_center, ROUTE))


@dataclass(eq=False)
class Enemy:
    """Combat state of an enemy following the route."""

    spec: EnemySpec
    pos: V = field(default_factory=lambda: WAYPOINTS[0].copy())
    next_point: int = 1
    progress: float = 0
    hp: float = field(init=False)
    slow: float = 0
    stun: float = 0
    burn: float = 0
    burn_power: float = 0
    taunted: bool = False
    route: tuple = field(default_factory=lambda: WAYPOINTS)
    hidden: bool = False
    airborne: bool = False
    immunity: int | None = None
    fire_ward: bool = False
    raid_cell: Cell | None = None
    loot: int = 0
    returning: bool = False
    used: bool = False
    heal_clock: float = 0.
    phase: int = 0
    cycle: int = 0
    casting: str = ""
    cast_left: float = 0.
    recovery: float = 0.
    ward_left: float = 0.
    wards: int = 0
    aura_left: float = 0.
    hasted: bool = False
    curse_speed: float = 0.

    def __post_init__(self) -> None:
        self.hp = self.spec.hp

    def step(self, dt: float, blocked: bool) -> bool:
        """Apply timed effects and return whether the enemy reached the throne."""
        self.hp -= min(dt, self.burn) * self.burn_power
        self.burn = max(0, self.burn - dt)
        if not self.burn:
            self.burn_power = 0.
        speed = 0 if blocked or self.stun > 0 else self.spec.speed*(1+self.curse_speed)
        if self.hasted:
            speed *= 1+mode.HASTE_GAIN
        if self.casting:
            speed = 0
        if self.taunted:
            speed *= cfg.GUARD_TAUNT_SPEED
        if self.slow > 0:
            speed *= .55
        self.slow = max(0, self.slow - dt)
        self.stun = max(0, self.stun - dt)
        if self.hp <= 0:
            return False
        distance = speed * dt
        self.progress += distance
        while self.next_point < len(self.route) and distance > 0:
            delta = self.route[self.next_point] - self.pos
            remaining = delta.length()
            if remaining > distance:
                self.pos += delta * (distance / remaining)
                return False
            self.pos = self.route[self.next_point].copy()
            self.next_point += 1
            distance -= remaining
        return self.next_point == len(self.route)


@dataclass
class GuardPost:
    soldier: "Soldier | None" = None
    cooldown: float = 0.


@dataclass
class Defense:
    """A tower, mine or barracks on a highland tile."""

    cell: Cell
    kind: str = "tower"
    unit: ElementalInstance | None = None
    cooldown: float = 0
    shots: int = 0
    soldier: "Soldier | None" = None

    reserve: GuardPost | None = None
    mine: Mine | None = None
    rally_point: V | None = None
    disabled: float = 0.
    training: set[str] = field(default_factory=set)

    @property
    def return_time(self):
        return cfg.GUARD_FAST if "return" in self.training else GUARD_RETURN

    @property
    def level(self):
        return self.mine.level if self.mine else (2 if self.reserve else 1)

    @property
    def posts(self):
        if self.kind != "barracks":
            return ()
        return (self, self.reserve) if self.reserve else (self,)

    @property
    def pos(self) -> V:
        """Return the center of the build tile."""
        return tile_center(self.cell)


@dataclass
class Soldier:
    """Barracks guard that intercepts enemies at a rally point."""

    rally: V
    pos: V
    hp: float = cfg.GUARD_HP
    target: Enemy | None = None
    barrier: float = 0.
    counter_clock: float = 0.
    engaged: bool = False


@dataclass
class Projectile:
    """Track a target until the projectile overlaps its hit radius."""

    pos: V
    target: Enemy
    unit: ElementalInstance
    ultimate: bool
    focus_strength: int
    healing_pulse: bool = False
    passive_ready: bool = False
    rune_origin: V | None = None

    def step(self, dt: float) -> bool:
        """Advance a homing projectile and signal collision."""
        delta = self.target.pos - self.pos
        travel = dt * 460
        if delta.length_squared() <= (travel + 10) ** 2:
            return True
        self.pos += delta.normalize() * travel
        return False


@dataclass
class Pulse:
    """Short visual feedback following a significant hit."""

    pos: V
    color: tuple[int, int, int]
    life: float = .36


class Art:
    """Cached atlas sprites and procedural fallback sprites."""

    def __init__(self, assets: Path) -> None:
        self.sprites: dict[tuple[int | str, int], pg.Surface] = {}
        try:
            manifest = json.loads((assets / "atlas.json").read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("atlas.json must contain an object")
        except (OSError, ValueError) as error:
            logging.info("Art manifest unavailable: %s", error)
            manifest = {}
        self.manifest = manifest
        legacy = {"image": "elementals.png", "columns": 4, "rows": 2}
        self.cells = self.load_grid(assets, manifest.get("elementals", legacy), 8)
        self.fighter_images: dict[tuple[int, int], pg.Surface] = {}
        self.hybrid_images: dict[tuple[tuple[int, int], tuple[int, int]], pg.Surface] = {}
        self.portraits: OrderedDict[tuple, pg.Surface] = OrderedDict()
        self.outlines: OrderedDict[tuple, pg.Surface] = OrderedDict()
        self.load_fighters(assets, manifest.get("fighters"))
        self.enemy_images: dict[str, pg.Surface] = {}
        enemies = manifest.get("enemies")
        if isinstance(enemies, dict):
            shard = Scenery.load_picture(assets, enemies.get("basic_shard"))
            if shard is not None:
                self.enemy_images["normal"] = shard
            names = enemies.get("names")
            if names == ["armored", "runner", "relic", "boss"]:
                self.enemy_images.update(zip(names, self.load_grid(assets, enemies, len(names))))
        leaders = manifest.get("leaders", {})
        if isinstance(leaders, dict) and leaders.get("names") == list(mode.ROTATIONS):
            self.enemy_images.update(zip(leaders["names"], self.load_grid(assets, leaders, len(mode.ROTATIONS))))
        special = manifest.get("specialists", {})
        if isinstance(special, dict) and isinstance(special.get("names"), list) and sorted(special["names"]) == sorted(cfg.SPECIALISTS):
            self.enemy_images.update(zip(special["names"], self.load_grid(assets, special, len(cfg.SPECIALISTS))))
        icons = manifest.get("glyphs")
        self.glyphs: dict[str, pg.Surface] = {}
        if isinstance(icons, dict):
            names = icons.get("names")
            expected = {*theme.ELEMENT_GLYPHS, theme.RANK_GLYPH}
            if (isinstance(names, list) and len(names) == len(expected)
                    and all(isinstance(name, str) for name in names) and set(names) == expected):
                self.glyphs = dict(zip(names, self.load_grid(assets, icons, len(names))))
        hud = manifest.get("hud_glyphs")
        if isinstance(hud, dict) and hud.get("names") == list(theme.HUD_GLYPHS):
            self.glyphs.update(zip(theme.HUD_GLYPHS, self.load_grid(assets, hud, 8)))

    @staticmethod
    def fighter_key(value: object) -> tuple[int, int] | None:
        """Validate an elemental/variant pair read from an optional manifest."""
        if (isinstance(value, list) and len(value) == 2
                and all(type(index) is int for index in value)
                and 0 <= value[0] < len(COLORS) and 0 <= value[1] < 3):
            return value[0], value[1]
        return None

    def load_fighters(self, assets: Path, spec: object) -> None:
        """Load the three painted portrait grids and optional exact overrides."""
        if not isinstance(spec, dict):
            return
        variants = spec.get("variants")
        if not isinstance(variants, list):
            return
        grids = [self.load_grid(assets, row, 8) for row in variants[:3]]
        for variant, grid in enumerate(grids):
            for element, image in enumerate(grid[:len(COLORS)]):
                self.fighter_images[element, variant] = image
        overrides = spec.get("overrides")
        if isinstance(overrides, list):
            for override in overrides:
                if not isinstance(override, dict):
                    continue
                key = self.fighter_key(override.get("unit"))
                image = Scenery.load_picture(assets, override.get("image"))
                if key is not None and image is not None:
                    self.fighter_images[key] = image
        hybrids = spec.get("hybrids")
        if isinstance(hybrids, list):
            for entry in hybrids:
                if not isinstance(entry, dict):
                    continue
                parents, row = entry.get("parents"), entry.get("row")
                if (not isinstance(parents, list) or len(parents) != 2
                        or type(row) is not int or not 0 <= row < len(grids) or not grids[row]):
                    continue
                first, second = map(self.fighter_key, parents)
                if first is not None and second is not None and first[0] < second[0]:
                    self.hybrid_images[first, second] = grids[row][-1]

    @staticmethod
    def load_grid(assets: Path, spec: object, count: int) -> list[pg.Surface]:
        """Crop a named grid from its source file, or use fallback art."""
        try:
            if not isinstance(spec, dict):
                raise ValueError("expected an atlas object")
            columns, rows = spec["columns"], spec["rows"]
            if (type(columns) is not int or type(rows) is not int or columns < 1 or rows < 1
                    or columns * rows != count):
                raise ValueError("atlas grid does not match its cell count")
            path = assets / spec["image"]
            atlas = pg.image.load(path).convert_alpha()
            width, height = atlas.get_size()
            custom = spec.get("rectangles")
            if custom is not None and (not isinstance(custom, list) or len(custom) != count):
                raise ValueError("atlas rectangle count does not match its cells")
            cells = []
            for index in range(count):
                if custom is not None:
                    region = pg.Rect(custom[index])
                    if region.width <= 0 or region.height <= 0 or not atlas.get_rect().contains(region):
                        raise ValueError(f"atlas rectangle {index + 1} exceeds its image")
                else:
                    row, column = divmod(index, columns)
                    left, top = width * column // columns, height * row // rows
                    right = width * (column + 1) // columns
                    bottom = height * (row + 1) // rows
                    region = pg.Rect(left, top, right - left, bottom - top)
                cell = atlas.subsurface(region)
                bounds = cell.get_bounding_rect(min_alpha=24)
                if not bounds:
                    raise ValueError(f"atlas cell {index + 1} is empty")
                cells.append(cell.subsurface(bounds).copy())
            return cells
        except (KeyError, TypeError, OSError, ValueError, pg.error) as error:
            logging.info("Atlas unavailable: %s", error)
            return []

    @staticmethod
    def fitted(cell: pg.Surface, size: int) -> pg.Surface:
        """Fit a cropped alpha image inside a centered square."""
        image = pg.Surface((size, size), pg.SRCALPHA)
        factor = size / max(cell.get_size())
        shape = pg.transform.smoothscale(
            cell, (max(1, round(cell.get_width() * factor)),
                   max(1, round(cell.get_height() * factor))),
        )
        image.blit(shape, shape.get_rect(center=(size // 2, size // 2)))
        return image

    def sprite(self, index: int, size: int) -> pg.Surface:
        """Return an alpha sprite fitted inside a square."""
        key = index, size
        if key in self.sprites:
            return self.sprites[key]
        if self.cells:
            sprite = self.fitted(self.cells[index], size)
        else:
            sprite = pg.Surface((size, size), pg.SRCALPHA)
            self.crystal(sprite, index)
        self.sprites[key] = sprite
        return sprite

    def portrait(self, unit: ElementalInstance, size: int) -> pg.Surface:
        """Return a cached static portrait at the current visual pose size."""
        primary = (unit.element, unit.variant)
        key = primary, unit.partner, unit.third, size
        if key in self.portraits:
            self.portraits.move_to_end(key)
            return self.portraits[key]
        image = self.hybrid_images.get((primary, unit.partner)) if unit.partner else None
        bespoke = image is not None
        if image is None:
            image = self.fighter_images.get(primary)
        portrait = self.fitted(image, size) if image is not None else self.sprite(unit.element, size)
        if unit.partner and not bespoke:
            portrait = portrait.copy()
            accent = COLORS[unit.partner[0]]
            secondary = pg.Surface(portrait.get_size(), pg.SRCALPHA)
            for x in range(size):
                amount = min(.48, max(0., (x / size - .31) * .82))
                color = theme.blend((255, 255, 255), accent, amount)
                pg.draw.line(secondary, (*color, 255), (x, 0), (x, size - 1))
            portrait.blit(secondary, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
            mark = self.glyph(theme.ELEMENT_GLYPHS[unit.partner[0]], max(7, size // 4))
            portrait.blit(mark, mark.get_rect(center=(round(size * .64), round(size * .57))))
        if unit.third:
            inset = round(size*.82)
            core = pg.transform.smoothscale(portrait,(inset,inset))
            portrait = pg.Surface((size,size),pg.SRCALPHA)
            for i,element in enumerate(unit.recipe):
                angle = math.tau*i/3
                pg.draw.arc(portrait,COLORS[element],portrait.get_rect().inflate(-2,-2),
                            angle,angle+math.tau/3-.09,max(2,size//32))
            portrait.blit(core,core.get_rect(center=(size//2,size//2)))
            mark = self.glyph(theme.ELEMENT_GLYPHS[unit.third[0]], max(7,size//3))
            portrait.blit(mark,mark.get_rect(center=(size//2,size//6)))
        self.portraits[key] = portrait
        if len(self.portraits) > theme.FIGHTER_PORTRAIT_CACHE:
            self.portraits.popitem(last=False)
        return portrait

    def portrait_outline(self, unit: ElementalInstance, size: int,
                         color: theme.Color) -> pg.Surface:
        """Cache a soft contrasting silhouette for hover or selection."""
        key = unit.element, unit.variant, unit.partner, unit.third, size, color
        if key in self.outlines:
            self.outlines.move_to_end(key)
            return self.outlines[key]
        mask = pg.mask.from_surface(self.portrait(unit, size), threshold=60)
        ink = pg.Surface((size, size), pg.SRCALPHA)
        mask.to_surface(ink, setcolor=(*color, 145), unsetcolor=(0, 0, 0, 0))
        halo = pg.Surface((size + 4, size + 4), pg.SRCALPHA)
        for offset in ((0, 2), (2, 0), (2, 4), (4, 2)):
            halo.blit(ink, offset)
        self.outlines[key] = halo
        if len(self.outlines) > theme.FIGHTER_OUTLINE_CACHE:
            self.outlines.popitem(last=False)
        return halo

    def glyph(self, name: str, size: int) -> pg.Surface:
        """Scale one inventory symbol once, with a procedural fallback."""
        key = name, size
        if key in self.sprites:
            return self.sprites[key]
        if name in self.glyphs:
            icon = self.fitted(self.glyphs[name], size)
        else:
            icon = pg.Surface((size, size), pg.SRCALPHA)
            if name == theme.RANK_GLYPH:
                center = V(size / 2, size / 2)
                points = [
                    center + V(0, -size * (.48 if i % 2 == 0 else .22)).rotate(i * 36)
                    for i in range(10)
                ]
                pg.draw.polygon(icon, GOLD, points)
            elif name == "tempo":
                c = size // 2
                pg.draw.circle(icon, GOLD, (c,c), c-1, 2)
                pg.draw.lines(icon, TEXT, False, [(c,3), (c,c), (c+4,c+2)], 2)
            elif name in theme.HUD_GLYPHS:
                self.hud_fallback(icon, name)
            else:
                self.crystal(icon, theme.ELEMENT_GLYPHS.index(name))
        self.sprites[key] = icon
        return icon

    @staticmethod
    def hud_fallback(icon: pg.Surface, name: str) -> None:
        """Use a simple vector symbol if the optional painted HUD atlas is absent."""
        size = icon.get_width()
        center = size // 2
        if name in ("gold", "score"):
            pg.draw.circle(icon, GOLD, (center, center), size * .38)
            pg.draw.circle(icon, theme.OUTLINE, (center, center), size * .23, 1)
        elif name == "range":
            pg.draw.circle(icon, MINT, (center, center), size * .38, 2)
            pg.draw.circle(icon, MINT, (center, center), size * .15, 1)
        elif name == "wave":
            pg.draw.line(icon, GOLD, (size * .29, size * .14), (size * .29, size * .86), 2)
            pg.draw.polygon(icon, GOLD, ((size * .29, size * .16), (size * .82, size * .23),
                                         (size * .67, size * .49), (size * .29, size * .44)))
        elif name == "damage":
            pg.draw.line(icon, GOLD, (size * .26, size * .75), (size * .78, size * .23), 3)
            pg.draw.line(icon, TEXT, (size * .22, size * .45), (size * .53, size * .76), 2)
        else:
            pg.draw.polygon(icon, MINT if name in ("throne", "shield") else GOLD,
                            ((center, size * .11), (size * .81, size * .44),
                             (center, size * .86), (size * .19, size * .44)))

    @staticmethod
    def crystal(surface: pg.Surface, index: int) -> None:
        """Draw a different colored silhouette for each fallback spirit."""
        size = surface.get_width()
        color = COLORS[index] if index < len(COLORS) else theme.BOSS_FALLBACK
        sides = (5, 3, 9, 4, 6, 8, 4, 6)[index]
        points = []
        for n in range(sides * 2):
            angle = math.tau * n / (sides * 2) - math.pi / 2
            radius = size * (.47 if n % 2 == 0 else .30)
            points.append((size / 2 + math.cos(angle) * radius,
                           size / 2 + math.sin(angle) * radius))
        pg.draw.polygon(surface, color, points)
        pg.draw.polygon(surface, theme.OUTLINE, points, max(1, size // 20))
        pg.draw.polygon(surface, theme.CRYSTAL_FALLBACK,
                        [(size * .5, size * .25), (size * .61, size * .52),
                         (size * .5, size * .68), (size * .39, size * .52)])


class Game:
    """Own the state of a run and translate Pygame actions into game rules."""

    def __init__(
        self, screen: pg.Surface, assets: Path, record: dict[str, int],
        save: Callable[[int, int], dict[str, int]], rng: Random | None = None,
        *, audio_settings_path: Path | None = None, codex_path: Path | None = None,
    ) -> None:
        self.screen = screen
        self.pointer_position = lambda: pg.mouse.get_pos()
        self.guide = Guide(codex_path.with_name("tutorial.json") if codex_path else None)
        self.collection = Collection(codex_path)
        self.achievements=Achievements(codex_path.with_name("achievements.json") if codex_path else None,
                                       self.collection.entries)
        self.album=awards.Album(self.achievements)
        self.record = record
        self.save_record = save
        self.rng = rng if rng is not None else Random()
        self.running = True
        self.state = State.MENU
        self.effect_quality = theme.VFX_DEFAULT_QUALITY
        self.font_dir = assets / "fonts"
        self.lab = None
        self.art = Art(assets)
        self.anim = Animator(assets,self.art)
        self.workshop = progression.Workshop(assets)
        self.garrison = BarracksVisuals(assets, self.art.manifest)
        self.mines = Mines(assets, self.art.manifest)
        self.menu_figures = tuple(ElementalInstance(index, 0) for index in range(len(COLORS)))
        self.scenery = Scenery(assets, self.art.manifest, self.art.load_grid)
        self.heal_aura = self.scenery.glow(MINT, cfg.HEAL_RANGE*2).copy()
        self.heal_aura.set_alpha(theme.AURA_ALPHA)
        self.fonts: dict[tuple[int, str], pg.font.Font] = {}
        self.min_type = theme.TYPE_XS
        self._caption = lru_cache(maxsize=256)(self._render_caption)
        self.select_map(0)
        self.backdrop = self.make_backdrop()
        self.audio = AudioBus(assets, audio_settings_path)
        self.sounds = self.audio.sounds
        self.run_stream = Random()
        self.run_stream.setstate(self.rng.getstate())
        self.reset()

    def select_map(self, index):
        self.map_index = index % len(stages.MAPS)
        self.stage = stages.MAPS[self.map_index]
        self.routes = tuple(tuple(map(tile_center, road)) for road in self.stage.roads)
        self.route = self.routes[0]
        self.cell_levels = platform_levels(self.stage)
        self.field_surface = self.make_field()
        self.thumbnail = atlas_ui.thumbnail(self, FIELD, tile_center)
        self.gate_button = pg.Rect(0,0,84,32)
        if self.stage.gate:
            self.gate_button.center = tile_center(self.stage.gate)

    def reset(self, stream=None) -> None:
        """Create independent state for a new single-player run."""
        self.rally_mode = False
        self.album.open=self.album.resetting=False
        self.anim.reset()
        self.workshop.reset()
        self.sales=sales.Sales()
        self.endless = False
        self.boss_intro = self.interrupt_cd = 0.
        self.reward_pending = False
        if stream is None:
            stream = Random()
            stream.setstate(self.rng.getstate())
        self.perks = perks_data.Perks(Random(stream.getrandbits(theme.PERK_SEED_BITS)))
        self.market = shop.Market(Random(stream.getrandbits(theme.PERK_SEED_BITS)))
        self.window = self.aim = None
        self.draft_click = None
        self.map_rng = Random(stream.getrandbits(theme.PERK_SEED_BITS))
        self.reading = False
        self.discovery = None
        self.guide.enter(None)
        self.gate = self.spawn_index = 0
        self.preview_open = False
        self.modifier = "plain"
        self.market_age = 0.
        self.stock = ()
        self.perk_list = False
        self.perk_page = 0
        self.perk_pick = None
        self.perk_age = self.pick_time = 0.
        self.perk_hover = [0.] * perks_data.CHOICES
        self.throne = Throne()
        self.speed = SPEEDS[0]
        self.events = Events()
        self.achievements.attach(self.events)
        self.combat_speed=None
        self.economy = EconomyManager(events=self.events)
        self.xp = 0
        self.level_time = 0.
        self.inventory = Inventory(capacity=LEVELS[0][1])
        self.events.subscribe("onEnemyDeath", lambda **_: self.gain_xp(KILL_XP))
        self.events.subscribe("onWaveEnd", lambda **_: self.gain_xp(WAVE_XP))
        self.board = BoardManager(platforms=self.stage.slots)
        self.defenses: dict[Cell, Defense] = {}
        self.enemies: list[Enemy] = []
        self.projectiles: list[Projectile] = []
        self.pulses: list[Pulse] = []
        self.queue: list[EnemySpec] = []
        self.wave, self.score, self.kills, self.escaped = 0, 0, 0, 0
        self.extra_spawns = 0
        self.wave_total = 0
        self.relics = 0
        self.spawn_in = 0.
        self.mines.reset()
        self.garrison.reset()
        self.selected_slot: int | None = None
        self.selected_cell: Cell | None = None
        self.building: str | None = None
        self.victory = False
        self.resume_state = State.BUILD
        self.notice = ""
        self.notice_color = MUTED
        self.notice_time = 0.
        self.scenery_clock = 0.
        self.fighter_visuals = FighterVisuals()
        self.enemy_visuals = EnemyVisuals(self.art.enemy_images)
        self.combat_vfx = CombatVfx(self.effect_quality)
        self.ui = InterfaceMotion(self.economy.gold)
        self.sync_hud(0.)
        self.volume_open = False
        self.volume_open_time = 0.
        self.volume_focus = "music"
        self.volume_drag: str | None = None
        self.throne_pulse = 0.
        self.throne_effect = "idle"

    def play(self, key: str) -> None:
        """Play an optional sound safely."""
        self.audio.play(key)

    def inform(self, message: str, error: bool = False) -> None:
        """Show a temporary status message."""
        self.notice = message
        self.notice_color = RED if error else MINT
        self.notice_time = theme.TOAST_DURATION

    def new_run(self, endless=False, *, seed=None) -> None:
        """Start a clean run and show the initial control hint."""
        if seed is not None:
            self.rng.seed(seed)
            self.run_stream.seed(seed)
        self.audio.transition()
        self.reset(self.run_stream)
        self.endless = endless
        self.state = State.BUILD
        self.inform("Призовите элементаля и выберите зелёную площадку.")
        logging.info("New game")

    def wave_plan(self, wave):
        roster = mode.roster(wave) if self.endless else wave_roster(wave,self.stage.late_health_step)
        for spec in roster:
            spec = stages.apply(spec, self.stage, self.modifier)
            if not self.endless and self.stage.late_pace is not None:
                spec = replace(spec,speed=spec.speed*self.stage.campaign_speed(wave))
            if self.market.contract:
                spec = replace(spec, hp=spec.hp*(1+shop.CONTRACT_HP), speed=spec.speed*(1+shop.CONTRACT_SPEED))
            yield spec

    def start_wave(self) -> None:
        """Prepare the next enemy roster and enter active combat."""
        if self.album.open or self.workshop.pending or self.sales.pending or self.state is not State.BUILD or self.reward_pending or self.window or self.perks.offers or self.perk_list or (not self.endless and self.wave >= MAX_WAVE):
            return
        self.rally_mode = False
        self.draft_click = None
        self.ui.drag = self.building = None
        self.guide.enter(None)
        self.wave += 1
        self.throne.shield += self.perks.values.get("wall",0)
        if "armor" in self.market.bought:
            self.throne.shield += shop.ARMOR
        self.market.offers.clear()
        self.market.rolls = 0
        self.perks.free = False
        self.mines.earned.clear()
        for defense in self.defenses.values():
            if defense.mine:
                defense.mine.earned = 0
        self.preview_open = False
        self.discovery = None
        self.spawn_index = 0
        self.queue = list(reversed(tuple(self.wave_plan(self.wave))))
        self.wave_total = len(self.queue)
        self.ui.start_wave(self.wave)
        self.spawn_in = .32
        self.state = State.COMBAT
        for defense in self.defenses.values():
            for post in defense.posts:
                post.soldier = None
                post.cooldown = 0.
        if self.endless:
            leader = mode.boss(self.wave)
            if leader:
                self.inform(f"{leader.name} · Q прерывает заклинание")
        elif self.wave == 5:
            self.inform("Хранитель несёт реликвию. Уничтожьте его до Трона.")
        elif self.wave == MAX_WAVE:
            self.inform("Финальная волна. Идёт Обсидиановый колосс.")
        self.combat_speed=None
        self.events.emit("onWaveStart", wave=self.wave, gold=self.economy.gold)
        self.play("wave")
        logging.info("Wave %s started", self.wave)

    def end_wave(self) -> None:
        """Grant wave rewards, then return to preparation or finish."""
        self.modifier = stages.roll(self.map_rng, self.wave+1)
        reward, interest = self.economy.settle_wave(self.wave, mode.bonus(self.wave) if self.endless else None)
        self.rally_mode = False
        bonus = self.perks.values.get("bonus",0)
        if self.market.contract:
            bonus += shop.bounty(self.wave)
        contract=self.market.contract
        self.market.meteor = None
        self.market.contract = False
        self.market.bought.clear()
        self.market.message = ""
        self.stock = ()
        self.aim = None
        self.economy.change(bonus)
        reward += bonus
        hp_before_heal=self.throne.hp
        self.throne.heal(self.perks.values.get("heal",0))
        self.events.emit("onWaveEnd",wave=self.wave,hp=hp_before_heal,contract=contract,
                         interest=interest,endless=self.endless)
        self.score += 30 * self.wave
        self.projectiles.clear()
        self.pulses.clear()
        self.throne.shield = 0
        if self.wave == MAX_WAVE and not self.endless:
            self.finish(True)
        else:
            self.state = State.BUILD
            self.perks.draw(self.endless, self.level == len(LEVELS))
            self.perk_age = 0.
            self.perk_hover = [0.] * perks_data.CHOICES
            self.ui.focus = self.ui.drag = None
            self.inform(f"Волна завершена · награда +{reward}G · проценты +{interest}G")
        logging.info("Wave %s completed. Reward %s, interest %s", self.wave, reward, interest)

    def power(self, unit):
        multiplier = 1+shop.BLESSING if "blessing" in self.market.bought else 1
        return round(unit.damage*self.perks.fighter(unit,"power")*multiplier)

    def shown_damage(self,unit):
        """Damage before target armour, focus and special attack multipliers."""
        return self.power(unit)+self.relics*mode.RELIC_DAMAGE

    def interval(self, unit):
        return unit.interval/self.perks.fighter(unit,"speed")

    @property
    def summon_price(self):
        return 0 if self.perks.free else SUMMON_PRICE

    def open_market(self, window):
        if window=="draft":
            if self.inventory.full or self.economy.gold<self.summon_price:
                self.flash_cost("summon")
                self.inform("Инвентарь заполнен" if self.inventory.full else "Не хватает золота",True)
                return
            if not self.market.offers:
                self.market.draft(summon(self.rng))
        else:
            self.stock = self.market.stock(self)
        self.window = window
        self.ui.focus = self.ui.tooltip = self.ui.drag = None
        self.market_age = 0.
        self.building = None
        self.rally_mode = False

    def market_click(self,pos, *, pointer=True):
        if trade.BACK.collidepoint(pos):
            self.window = self.ui.focus = None
            return
        if self.window=="shop":
            for key,rect in zip(self.stock,trade.GOODS):
                if trade.card_rect(self,rect).collidepoint(pos):
                    self.market.purchase(self,key)
            return
        if trade.ROLL.collidepoint(pos):
            if self.economy.gold >= self.market.price+self.summon_price:
                self.economy.try_spend(self.market.price)
                self.market.draft()
                self.market.rolls += 1
                self.market_age = 0.
                self.play("coin")
            return
        for i,rect in enumerate(trade.DRAFT):
            if trade.card_rect(self,rect).collidepoint(pos) and not self.inventory.full and self.economy.try_spend(self.summon_price):
                unit = replace(self.market.offers[i],paid=self.summon_price,
                               sale_after=self.fighter_visuals.clock+theme.FIGHTER_SUMMON_SECONDS)
                slot = self.inventory.slots.index(None)
                self.anim.towers.warm(unit)
                self.inventory.slots[slot] = unit
                self.events.emit("onSummon",unit=unit)
                self.selected_slot,self.selected_cell = slot,None
                self.fighter_visuals.arrive(slot,"summon",unit_color(unit))
                self.perks.free = False
                self.market.offers.clear()
                self.market.rolls = 0
                self.window = self.ui.focus = None
                if pointer:
                    self.draft_click = (tuple(pos), monotonic())
                self.play("summon")
                self.inform(f"Призван: {unit.name}")
                return

    def overdrive(self,mine):
        if self.state is not State.COMBAT or mine.disabled or mine.boost_cd:
            return
        mine.boost_cd = shop.BOOST_CD
        if self.market.rng.random()<shop.risk(self.enemies):
            mine.disabled = shop.FAIL_TIME
            self.inform("Перегрев · шахта остановлена", True)
            self.play("impact")
        else:
            mine.multiplier = shop.BOOST_FACTOR
            mine.boost_left = shop.BOOST_TIME
            self.events.emit("onMineBoost")
            self.play("coin")
            self.inform("Овердрайв · двойная добыча")

    def cancel_aim(self):
        if self.aim is not None:
            self.aim = None
            self.inform("Прицеливание отменено")

    def cast(self,index,point=None):
        name,_,level,cd,radius,value = shop.SPELLS[index]
        if self.state is not State.COMBAT or self.level<level or self.market.cooldowns[index]:
            return
        self.rally_mode = False
        if radius and point is None:
            self.aim = None if self.aim==index else index
            self.inform("Выберите область на карте · ПКМ отменяет выбор" if self.aim is not None else "Отменено")
            return
        self.aim = None
        self.market.cooldowns[index] = cd
        self.events.emit("onCast",spell=index)
        if index==0:
            self.market.meteor=tuple(point)
            self.market.fall=shop.METEOR_FALL
        else:
            self.spell_effect(index,point)
        self.inform(name)

    def spell_effect(self,index,point):
        _,_,_,_,radius,value = shop.SPELLS[index]
        color = shop.SPELL_COLORS[index]
        hits=0
        if radius:
            for foe in self.enemies[:]:
                if foe.hidden or foe.hp<=0 or foe.pos.distance_to(point)>radius or foe.immunity==color or (foe.fire_ward and color==stages.FIRE):
                    continue
                if index==0:
                    damage = round(value*(1+shop.METEOR_SCALE*self.wave))
                    foe.hp -= damage
                    self.enemy_visuals.hit(foe,damage,COLORS[color],point,heavy=True)
                    if foe.hp<=0:
                        hits+=1
                        self.defeat_enemy(foe)
                else:
                    factor = shop.FREEZE_BOSS if foe.spec.kind in cfg.BOSS_KINDS else 1
                    if foe.stun<value*factor: hits+=1
                    foe.stun = max(foe.stun,value*factor)
            self.events.emit("onSpellImpact",spell=index,hits=hits)
            self.combat_vfx.impact(ElementalInstance(color,0),point,strong=True,area=radius)
        else:
            self.throne.shield += value
            self.combat_vfx.ring(self.route[-1],color,theme.SHIELD_RING)
        self.play(f"fire_{color}")

    def drafting(self):
        return self.state is State.BUILD and bool(self.perks.offers) and not self.reward_pending

    def show_perks(self, visible):
        self.perk_list = visible
        self.perk_page = 0
        self.ui.drag = self.ui.focus = self.ui.tooltip = None
        if self.state is State.COMBAT:
            self.audio.transition(visible)

    def perk_click(self, pos):
        if self.perk_list:
            if PAUSE.collidepoint(pos):
                self.perk_list = False
                self.pause()
            elif cards.CLOSE.collidepoint(pos) or (not self.leader() and cards.LIST.collidepoint(pos)):
                self.show_perks(False)
            elif cards.LEFT.collidepoint(pos):
                self.perk_page = max(0,self.perk_page-1)
            elif cards.RIGHT.collidepoint(pos) and (self.perk_page+1)*theme.PERK_ROWS<len(self.perks.stacks):
                self.perk_page += 1
            return
        if self.perk_pick is not None:
            return
        if cards.ROLL.collidepoint(pos):
            if not self.economy.try_spend(self.perks.price):
                self.flash_cost("reroll")
                return
            self.perks.draw(self.endless,self.level==len(LEVELS),True)
            self.perk_age = 0.
            self.play("coin")
        for i,rect in enumerate(cards.CARDS):
            if cards.card_pose(self,i)[0].collidepoint(pos):
                self.perk_pick = i
                self.pick_time = theme.PERK_PICK
                self.play("merge")
                break

    def finish_perk(self):
        key = self.perks.offers[self.perk_pick]
        card = perks_data.ALL[key]
        if card.rule=="once":
            stat, amount = card.effects[0]
            if stat=="cash":
                self.economy.change(amount)
            else:
                self.throne.heal(amount)
        else:
            self.perks.add(key)
        self.perks.free = bool(self.perks.values.get("free"))
        self.perks.offers = ()
        self.perk_pick = self.ui.focus = None
        self.events.emit("onPerkChosen", key=key)
        self.inform(f"Получено · {card.name}")

    def leader(self):
        return next((e for e in self.enemies if e.spec.kind in mode.ROTATIONS), None)

    def interrupt(self):
        boss = self.leader()
        if self.state is State.COMBAT and boss and boss.casting and not self.interrupt_cd:
            self.events.emit("onInterrupt",remaining=boss.cast_left)
            boss.casting = ""
            boss.recovery = mode.RECOVERY[boss.phase]
            self.interrupt_cd = mode.INTERRUPT_CD*(1+self.perks.values.get("interrupt",0))
            self.combat_vfx.ring(boss.pos, theme.BOSS_COLOR, theme.BOSS_RING)
            self.play("merge")
            self.inform("Заклинание сорвано")

    def choose_reward(self, i):
        if not self.reward_pending or self.state is not State.BUILD:
            return
        if i == 0:
            self.relics += 1
        elif i == 1:
            self.throne.max_hp += mode.RELIC_HP
            self.throne.heal(mode.RELIC_HP)
        else:
            self.economy.change(mode.RELIC_GOLD)
        self.reward_pending = False
        self.ui.focus = None
        self.play("merge")
        self.inform("Получена награда · "+mode.RELICS[i][0])

    def finish(self, victory: bool) -> None:
        """Record the end of the run once, including best wave on defeat."""
        if self.state is State.GAME_OVER:
            return
        self.rally_mode = False
        self.state = State.GAME_OVER
        self.ui.modal_time = 0.
        self.victory = victory
        if victory and not self.endless:
            self.events.emit("onVictory",map=self.stage.key)
        self.events.emit("onRunEnd",victory=victory)
        self.record = self.save_record(self.score, self.wave)
        self.play("victory" if victory else "defeat")
        logging.info("Run ended: victory=%s wave=%s score=%s", victory, self.wave, self.score)

    def pause(self) -> None:
        """Suspend or resume the underlying game phase."""
        self.rally_mode = False
        if self.state is State.PAUSE:
            self.state = self.resume_state
        elif self.state in (State.BUILD, State.COMBAT):
            self.cancel_aim()
            self.ui.drag = None
            self.ui.modal_time = 0.
            self.resume_state = self.state
            self.state = State.PAUSE
        self.audio.transition(self.state is State.PAUSE)

    def focusable_buttons(self):
        if self.album.open: return self.album.controls()
        if self.volume_open:
            return (SOUND_DONE,)
        if self.state is State.MENU:
            if self.reading:
                return (book.CLOSE,*book.TILES)
            return PLAY, arena.ENDLESS, SOUND_MENU, QUIT, atlas_ui.LEFT, atlas_ui.RIGHT, book.OPEN, awards.MENU
        if self.state is State.PAUSE:
            return RESUME_BUTTON, SOUND_PAUSE, MENU_BUTTON, awards.PAUSE
        if self.state is State.GAME_OVER:
            return RESUME_BUTTON, MENU_BUTTON
        if self.preview_open:
            return atlas_ui.BACK, atlas_ui.LAUNCH
        if self.window:
            return (*trade.DRAFT,trade.ROLL,trade.BACK) if self.window=="draft" else (*trade.GOODS,trade.BACK)
        if self.perk_list:
            return cards.CLOSE,cards.LEFT,cards.RIGHT
        if self.drafting():
            return (*cards.CARDS,cards.ROLL)
        if self.state is State.BUILD and self.reward_pending:
            return arena.CHOICES
        if self.sales.pending:
            return sales.NO,sales.YES
        if self.workshop.pending:
            return (*progression.CHOICES,progression.CANCEL)
        if self.state is State.COMBAT:
            boss = self.leader()
            actions = (arena.BREAK,) if boss and boss.casting and not self.interrupt_cd else ()
            if not boss:
                actions += (cards.LIST,)
            return actions + tuple(r for r in (RALLY, *REVIVE, *BRANCH_RECTS, progression.BUY) if self.available(r)) + (SPEED, PAUSE)
        controls = (SUMMON, MINE, BARRACKS, UPGRADE, MINE_UP, RALLY, *TRAIN, START, SPEED, PAUSE,
                    *BRANCH_RECTS, progression.BUY, sales.SELL, trade.TRADE, trade.CONTRACT, cards.LIST, atlas_ui.PREVIEW)
        if self.stage.gate:
            controls += (self.gate_button,)
        return tuple(rect for rect in controls if self.available(rect))

    def inspected_house(self):
        d = self.inspection()[2]
        return d if d and d.kind == "barracks" else None

    def available(self, rect):
        if rect==sales.SELL:
            unit,anchor,_=self.inspection()
            return bool(unit and sales.open_for_sale(self) and not sales.busy(self,anchor,unit))
        if rect in BRANCH_RECTS or rect==progression.BUY:
            unit=self.inspection()[0]
            if not unit or self.state not in (State.BUILD, State.COMBAT):
                return False
            if rect==progression.BUY:
                cost=unit.price(self.workshop.current(unit))
                return cost is not None and cost<=self.economy.gold
            return BRANCH_RECTS.index(rect)<unit.branches
        if rect in (RALLY, *TRAIN, *REVIVE):
            d = self.inspected_house()
            if not d or self.state not in (State.COMBAT, State.BUILD):
                return False
            if rect == RALLY:
                return True
            if rect in REVIVE:
                i = REVIVE.index(rect)
                return (self.state is State.COMBAT and i < len(d.posts)
                        and self.fallen(d.posts[i]) and self.economy.gold >= cfg.GUARD_REVIVE)
            key = tuple(cfg.GUARD_TRAINING)[TRAIN.index(rect)]
            return (self.state is State.BUILD and key not in d.training
                    and self.economy.gold >= cfg.GUARD_TRAINING[key][1])
        if self.state is not State.BUILD:
            return False
        gold = self.economy.gold
        if rect == SUMMON:
            return gold >= self.summon_price and not self.inventory.full
        if rect == MINE_UP:
            mine = self.inspected_mine()
            return bool(mine and mine.upgrade_cost is not None and gold >= mine.upgrade_cost)
        if rect == MINE:
            return not self.mine_status()
        if rect == BARRACKS:
            return gold >= BARRACKS_PRICE and (self.platform_space() or self.can_upgrade_barracks())
        if rect == UPGRADE:
            return self.throne.level < 3 and gold >= self.throne.upgrade_cost
        return True

    def cycle_focus(self,event):
        choices = self.focusable_buttons()
        step = -1 if getattr(event,"mod",0) & pg.KMOD_SHIFT else 1
        current = choices.index(self.ui.focus) if self.ui.focus in choices else (-1 if step > 0 else 0)
        self.ui.focus = choices[(current+step) % len(choices)]

    def event(self, event: pg.event.Event) -> None:
        """Handle one OS or Pygame input event."""
        if self.lab is not None and event.type != pg.QUIT:
            self.lab.event(self,event)
            return
        if self.album.open and event.type!=pg.QUIT:
            self.album.event(self,event)
            return
        if self.sales.pending and event.type!=pg.QUIT:
            self.sales.event(self,event)
            return
        if self.workshop.pending and event.type!=pg.QUIT:
            if event.type==pg.WINDOWFOCUSLOST:
                self.workshop.dismiss(self)
                if self.state is State.COMBAT: self.pause()
            else:
                self.workshop.event(self,event)
            return
        if (event.type == pg.KEYDOWN and event.key == pg.K_F8 and self.state is State.MENU
                and not self.volume_open and not self.reading):
            self.lab = Laboratory(self.anim)
            return
        if event.type in (pg.MOUSEBUTTONDOWN, pg.WINDOWFOCUSLOST):
            self.ui.focus = None
        if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
            self.ui.pressed = next((r for r in self.focusable_buttons() if r.collidepoint(event.pos)), None)
            self.ui.pressed_until = self.ui.button_clock + theme.BUTTON_DURATION
        if event.type == pg.QUIT:
            self.achievements.flush()
            self.audio.save()
            self.running = False
        elif event.type == pg.WINDOWFOCUSLOST and self.state is State.COMBAT:
            self.perk_list = False
            self.pause()
        elif self.volume_open:
            self.audio_event(event)
        elif self.state is State.MENU and self.reading:
            book.handle(self,event)
        elif self.state in (State.MENU,State.PAUSE) and event.type==pg.KEYDOWN and event.key==pg.K_a:
            self.album.show(self)
        elif self.state is State.MENU and event.type == pg.KEYDOWN and event.key == pg.K_b:
            self.click(book.OPEN.center)
        elif self.preview_open:
            if event.type == pg.MOUSEBUTTONDOWN:
                if event.button == 1:
                    self.click(event.pos)
                elif event.button == 3:
                    self.preview_open = False
            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_ESCAPE:
                    self.preview_open = False
                elif event.key == pg.K_TAB:
                    self.cycle_focus(event)
                elif event.key == pg.K_RETURN and self.ui.focus == atlas_ui.BACK:
                    self.preview_open = False
                    self.ui.focus = None
                elif event.key in (pg.K_RETURN, pg.K_SPACE):
                    self.start_wave()
        elif self.state is State.MENU and event.type == pg.KEYDOWN and event.key in (pg.K_LEFT,pg.K_RIGHT):
            self.select_map(self.map_index + (1 if event.key == pg.K_RIGHT else -1))
        elif self.window:
            buttons = self.focusable_buttons()
            if event.type==pg.MOUSEBUTTONDOWN:
                if event.button in (1,3):
                    self.market_click(trade.BACK.center if event.button==3 else event.pos)
            elif event.type==pg.KEYDOWN:
                if event.key==pg.K_ESCAPE:
                    self.market_click(trade.BACK.center)
                elif event.key==pg.K_TAB:
                    self.cycle_focus(event)
                elif event.key==pg.K_RETURN:
                    self.market_click((self.ui.focus if self.ui.focus in buttons else buttons[0]).center, pointer=False)
                elif pg.K_1<=event.key<=(pg.K_3 if self.window=="draft" else pg.K_4):
                    self.market_click(buttons[event.key-pg.K_1].center, pointer=False)
        elif self.aim is not None and ((event.type==pg.MOUSEBUTTONDOWN and event.button==3) or (event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE)):
            self.cancel_aim()
        elif event.type == pg.KEYDOWN and event.key == pg.K_p and self.state in (State.BUILD,State.COMBAT) and not self.reward_pending and not self.drafting():
            self.cancel_aim()
            self.show_perks(not self.perk_list)
        elif self.drafting() or self.perk_list:
            if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                self.click(event.pos)
            elif event.type == pg.KEYDOWN:
                if self.perk_list and event.key == pg.K_ESCAPE:
                    self.show_perks(False)
                elif self.drafting() and event.key in (pg.K_1,pg.K_2,pg.K_3):
                    self.click(cards.CARDS[event.key-pg.K_1].center)
                elif event.key == pg.K_TAB:
                    self.cycle_focus(event)
                elif event.key == pg.K_RETURN and self.ui.focus in self.focusable_buttons():
                    self.click(self.ui.focus.center)
        elif self.state is State.BUILD and self.reward_pending and event.type in (pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP):
            if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                self.click(event.pos)
        elif event.type == pg.KEYDOWN:
            if (event.key==pg.K_DELETE and self.state in (State.BUILD,State.COMBAT)
                    and not self.ui.drag and not getattr(event,'repeat',False)):
                self.sales.request(self,self.inspection()[1])
            elif event.key in (pg.K_z,pg.K_x,pg.K_c):
                self.cast((pg.K_z,pg.K_x,pg.K_c).index(event.key))
            elif event.key == pg.K_q:
                self.interrupt()
            elif event.key == pg.K_TAB:
                self.cycle_focus(event)
            elif event.key == pg.K_RETURN and self.ui.focus in self.focusable_buttons():
                self.ui.pressed = self.ui.focus
                self.ui.pressed_until = self.ui.button_clock + theme.BUTTON_DURATION
                self.click(self.ui.focus.center)
                if self.ui.focus not in self.focusable_buttons():
                    self.ui.focus = None
            elif event.key == pg.K_ESCAPE and self.rally_mode:
                self.rally_mode = False
            elif event.key == pg.K_ESCAPE:
                self.ui.focus = None
                if self.state is State.GAME_OVER:
                    self.state = State.MENU
                else:
                    self.pause()
            elif event.key == pg.K_RETURN and self.state in (State.MENU, State.GAME_OVER):
                self.new_run(self.state is State.GAME_OVER and self.endless)
            elif event.key == pg.K_SPACE:
                self.start_wave()
            elif event.key == pg.K_f and self.state in (State.BUILD, State.COMBAT):
                self.click(SPEED.center)
            elif event.key == pg.K_F3:
                self.effect_quality = self.combat_vfx.cycle_quality()
                label = theme.VFX_QUALITY_LABELS[self.effect_quality].lower()
                self.inform(f"Качество эффектов: {label}")
        elif event.type == pg.MOUSEMOTION and self.ui.drag is not None:
            self.ui.drag.move(event.pos)
        elif event.type == pg.MOUSEBUTTONUP and event.button == 1:
            self.release_card(event.pos)
        elif event.type == pg.WINDOWFOCUSLOST:
            self.ui.drag = None
        elif event.type == pg.MOUSEBUTTONDOWN:
            if event.button == 3 and self.rally_mode:
                self.rally_mode = False
            elif event.button == 1:
                index = self.slot_at(event.pos)
                if index is not None:
                    self.rally_mode = False
                if (self.state is State.BUILD and index is not None
                        and self.inventory.slots[index] is not None):
                    self.ui.drag = SlotDrag(index, event.pos, event.pos)
                elif (FIELD.collidepoint(event.pos) and self.selected_slot is None
                      and sales.open_for_sale(self) and sales.at(self,self.cell_at(event.pos))):
                    self.click(event.pos)
                    if self.selected_cell==self.cell_at(event.pos):
                        self.ui.drag=SlotDrag(self.selected_cell,event.pos,event.pos)
                else:
                    self.click(event.pos)
            elif event.button == 3 and self.state is State.BUILD:
                if self.ui.drag is not None:
                    self.ui.drag = None
                else:
                    self.recall_or_cancel(event.pos)

    def release_card(self, pos: tuple[int, int]) -> None:
        """Resolve a drop through the existing deploy or merge paths."""
        drag = self.ui.drag
        self.ui.drag = None
        if drag is None or self.state is not State.BUILD:
            return
        drag.move(pos)
        if drag.active and sales.BIN.collidepoint(pos):
            self.sales.request(self,drag.index)
            return
        if isinstance(drag.index,tuple):
            return
        target = self.slot_at(pos)
        if not drag.active:
            if target == drag.index:
                self.click_slot(target)
            return
        unit = self.inventory.slots[drag.index]
        if unit is None:
            return
        if target is not None and target >= self.inventory.capacity:
            self.inform(f"Слот откроется на уровне {SLOT_LEVEL[target]}", True)
            return
        if target == drag.index:
            return
        self.selected_slot, self.selected_cell, self.building = drag.index, None, None
        if FIELD.collidepoint(pos):
            self.click_field(pos)
        elif target is None:
            self.inform("Перетащите бойца на платформу или в другой слот", True)
        elif self.inventory.slots[target] is not None:
            self.click_slot(target)
        else:
            self.inventory.move(drag.index,target)
            self.fighter_visuals.clear(drag.index)
            self.selected_slot = target

    def click(self, pos: tuple[int, int]) -> None:
        """Route a left click through the active screen's hit regions."""
        if self.album.open:
            self.album.click(self,pos)
            return
        if self.album.toast and awards.TOAST.collidepoint(pos) and self.album.can_notify(self):
            self.album.show(self,self.album.toast[0])
            return
        if self.sales.pending:
            self.sales.click(self,pos)
            return
        if self.workshop.pending:
            self.workshop.handle(self,pos)
            return
        if self.draft_click is not None:
            origin, when = self.draft_click
            self.draft_click = None
            if (self.state is State.BUILD and FIELD.collidepoint(pos)
                    and monotonic()-when <= theme.DRAFT_REPEAT_TIME
                    and math.dist(pos,origin) <= theme.DRAFT_REPEAT_RADIUS):
                return
        if self.state is State.MENU:
            if self.reading:
                book.click(self,pos)
                return
            if awards.MENU.collidepoint(pos):
                self.album.show(self)
                return
            if book.OPEN.collidepoint(pos):
                self.reading = True
                self.ui.focus = None
                return
            if atlas_ui.LEFT.collidepoint(pos) or atlas_ui.RIGHT.collidepoint(pos):
                self.select_map(self.map_index + (1 if atlas_ui.RIGHT.collidepoint(pos) else -1))
            elif arena.ENDLESS.collidepoint(pos):
                self.new_run(True)
            elif PLAY.collidepoint(pos):
                self.new_run()
            elif QUIT.collidepoint(pos):
                self.running = False
            elif SOUND_MENU.collidepoint(pos):
                self.open_volume()
            return
        if self.state in (State.PAUSE, State.GAME_OVER):
            if self.state is State.PAUSE and awards.PAUSE.collidepoint(pos):
                self.album.show(self)
            elif self.state is State.PAUSE and SOUND_PAUSE.collidepoint(pos):
                self.open_volume()
            elif RESUME_BUTTON.collidepoint(pos):
                self.pause() if self.state is State.PAUSE else self.new_run(self.endless)
            elif MENU_BUTTON.collidepoint(pos):
                self.achievements.flush()
                self.audio.transition()
                self.state = State.MENU
            return
        if self.state is State.BUILD and self.reward_pending:
            for i, rect in enumerate(arena.CHOICES):
                if rect.collidepoint(pos):
                    self.choose_reward(i)
            return
        if self.drafting() or self.perk_list:
            self.perk_click(pos)
            return
        if self.window:
            self.market_click(pos)
            return
        if self.state is State.BUILD:
            if self.preview_open:
                if atlas_ui.LAUNCH.collidepoint(pos):
                    self.start_wave()
                elif atlas_ui.BACK.collidepoint(pos):
                    self.preview_open = False
                return
            if atlas_ui.PREVIEW.collidepoint(pos):
                self.preview_open = True
                self.ui.tooltip = None
                return
            if self.stage.gate and self.gate_button.collidepoint(pos):
                self.gate ^= 1
                for cell in self.garrison.sites:
                    house = self.defenses[cell]
                    if house.rally_point is not None and chosen_point(
                            house.pos,house.rally_point,self.routes[self.gate]) is None:
                        house.rally_point = None
                return
            if trade.TRADE.collidepoint(pos):
                self.open_market("shop")
                return
            if trade.CONTRACT.collidepoint(pos):
                self.market.contract = not self.market.contract
                self.inform(f"Контракт: +{shop.CONTRACT_HP:.0%} здоровья, +{shop.CONTRACT_SPEED:.0%} скорости врагов" if self.market.contract else "Контракт отменён")
                return
        elif self.state is State.COMBAT:
            for i,rect in enumerate(trade.CAST):
                if rect.collidepoint(pos):
                    self.cast(i)
                    return
            if self.aim is not None and BATTLE_GRID.collidepoint(pos):
                self.cast(self.aim,V(pos))
                return
            if MINE_UP.collidepoint(pos) and self.inspected_mine():
                self.overdrive(self.inspected_mine())
                return
        if not self.leader() and cards.LIST.collidepoint(pos):
            self.cancel_aim()
            self.show_perks(True)
            return
        if self.leader() and arena.BREAK.collidepoint(pos):
            self.interrupt()
            return
        house = self.inspected_house()
        if house and self.guard_click(house, pos):
            return
        self.rally_mode = False
        if sales.BIN.collidepoint(pos) or (sales.SELL.collidepoint(pos) and self.inspection()[0]):
            self.sales.request(self,self.inspection()[1])
            return
        if self.workshop.handle(self,pos):
            return
        if SPEED.collidepoint(pos):
            self.speed = SPEEDS[(SPEEDS.index(self.speed) + 1) % len(SPEEDS)]
            return
        if PAUSE.collidepoint(pos):
            self.pause()
        elif START.collidepoint(pos):
            self.start_wave()
        elif FIELD.collidepoint(pos):
            self.click_field(pos)
        elif self.state is State.COMBAT:
            index = self.slot_at(pos)
            if index is not None and index < self.inventory.capacity:
                self.selected_slot, self.selected_cell = index, None
        elif SUMMON.collidepoint(pos):
            self.open_market("draft")
        elif MINE_UP.collidepoint(pos) and self.inspected_mine():
            mine = self.inspected_mine()
            if mine.upgrade(self.economy):
                self.events.emit("onMineUpgrade",level=mine.level)
                self.mines.build(self.selected_cell, tile_center(self.selected_cell))
                self.play("merge")
                self.inform(f"Шахта улучшена до уровня {mine.level}")
            elif mine.upgrade_cost is not None:
                self.flash_cost("mine_up")
                self.inform("Не хватает золота для улучшения шахты", True)
        elif MINE.collidepoint(pos) or BARRACKS.collidepoint(pos):
            kind = "mine" if MINE.collidepoint(pos) else "barracks"
            cost = MINE_PRICE if kind == "mine" else BARRACKS_PRICE
            if kind == "mine" and not self.mine_space():
                self.inform("Все рудные точки заняты", True)
                return
            if kind == "barracks" and not self.platform_space() and not self.can_upgrade_barracks():
                self.inform("Нет свободных площадок", True)
                self.flash_cost(kind)
                return
            if self.economy.gold < cost:
                self.flash_cost(kind)
                self.inform(f"Для постройки нужно {cost}G", True)
            else:
                self.building = kind
                self.selected_slot, self.selected_cell = None, None
                if kind == "barracks" and self.can_upgrade_barracks():
                    self.inform("Выберите площадку или казармы I уровня для улучшения. ПКМ отменяет выбор.")
                else:
                    self.inform("Выберите золотую жилу на карте" if kind == "mine" else "Укажите свободную зелёную площадку. ПКМ отменяет выбор.")
        elif UPGRADE.collidepoint(pos):
            previous_hp = self.throne.hp
            if self.throne.upgrade(self.economy):
                self.throne_feedback(previous_hp)
                self.inform(f"Трон улучшен до уровня {self.throne.level}")
            else:
                message = "Трон полностью улучшен" if self.throne.level == 3 else "Не хватает золота"
                if self.throne.level < 3:
                    self.flash_cost("upgrade")
                self.inform(message, True)
        else:
            index = self.slot_at(pos)
            if index is not None:
                self.click_slot(index)
            elif (self.selected_slot is not None or self.building) and not INSPECTOR.collidepoint(pos):
                self.inform("Строить можно только на зелёных площадках карты", True)

    def open_volume(self) -> None:
        """Open the sound panel without leaving the current screen."""
        self.volume_open = True
        self.album.reset_result=""
        self.album.resetting=False
        self.volume_open_time = 0.
        self.volume_drag = None
        self.volume_focus = "music"

    def close_volume(self) -> None:
        """Return to the menu or pause with the current mix saved."""
        self.volume_open = False
        self.volume_drag = None
        self.audio.save()

    def set_slider_from_pointer(self, name: str, x: int) -> None:
        """Map the visible slider track to its volume percentage."""
        track = SOUND_SLIDERS[name].inflate(-12, 0)
        if name == "scale":
            self.set_scale_index(round((x-track.left)*(len(theme.UI_SCALES)-1)/track.width))
            return
        self.audio.set_volume(name, round((x - track.left) * 100 / track.width))

    def set_scale_index(self, index):
        value = theme.UI_SCALES[max(0, min(index, len(theme.UI_SCALES)-1))]
        if self.audio.ui_scale != value:
            self.audio.ui_scale = value
            self.audio.dirty = True

    def audio_event(self, event: pg.event.Event) -> None:
        """Route mouse and keyboard input to sound settings only."""
        if self.album.resetting:
            self.album.reset_event(self,event)
            return
        if event.type == pg.KEYDOWN:
            if event.key in (pg.K_ESCAPE, pg.K_RETURN):
                self.close_volume()
            elif event.key in (pg.K_TAB, pg.K_UP, pg.K_DOWN):
                names = tuple(SOUND_SLIDERS)
                reverse = event.key == pg.K_UP or (event.key == pg.K_TAB and getattr(event, "mod", 0) & pg.KMOD_SHIFT)
                self.volume_focus = names[(names.index(self.volume_focus)+(-1 if reverse else 1)) % len(names)]
            elif event.key in (pg.K_LEFT, pg.K_RIGHT, pg.K_HOME, pg.K_END):
                if self.volume_focus == "scale":
                    idx = theme.UI_SCALES.index(self.audio.ui_scale)
                    self.set_scale_index({pg.K_LEFT:idx-1, pg.K_RIGHT:idx+1,
                                          pg.K_HOME:0, pg.K_END:len(theme.UI_SCALES)-1}[event.key])
                    return
                current = self.audio.volume[self.volume_focus]
                values = {pg.K_LEFT: current - 5, pg.K_RIGHT: current + 5,
                          pg.K_HOME: 0, pg.K_END: 100}
                self.audio.set_volume(self.volume_focus, values[event.key])
                if self.volume_focus == "effects":
                    self.audio.play("coin", preview=True)
        elif event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
            if awards.RESET.collidepoint(event.pos):
                self.album.resetting=True
                self.volume_drag=None
                return
            if sales.OPTION.collidepoint(event.pos):
                self.audio.skip_sale_confirmation=not self.audio.skip_sale_confirmation
                self.audio.dirty=True
                self.audio.save()
                return
            if SOUND_DONE.collidepoint(event.pos):
                self.close_volume()
                return
            for name, rect in SOUND_SLIDERS.items():
                if rect.collidepoint(event.pos):
                    self.volume_focus = self.volume_drag = name
                    self.set_slider_from_pointer(name, event.pos[0])
                    return
        elif event.type == pg.MOUSEMOTION and self.volume_drag:
            self.set_slider_from_pointer(self.volume_drag, event.pos[0])
        elif event.type == pg.MOUSEBUTTONUP and event.button == 1 and self.volume_drag:
            self.set_slider_from_pointer(self.volume_drag, event.pos[0])
            if self.volume_drag == "effects":
                self.audio.play("coin", preview=True)
            self.volume_drag = None
            self.audio.save()
        elif event.type == pg.WINDOWFOCUSLOST:
            self.volume_drag = None
            self.audio.save()

    def flash_cost(self, control: str) -> None:
        """Highlight both the rejected action and the current gold counter."""
        self.ui.flash(control)
        self.ui.flash("gold")

    @staticmethod
    def slot_rect(index: int) -> pg.Rect:
        """Return the clickable region of one inventory slot."""
        return pg.Rect(SLOT_X + index * SLOT_STEP, SLOT_Y, SLOT_W, SLOT_H)

    def slot_at(self, pos: tuple[int, int]) -> int | None:
        """Map the pointer to an inventory slot, excluding visible gaps."""
        index = (pos[0] - SLOT_X) // SLOT_STEP
        return index if 0 <= index < 8 and self.slot_rect(index).collidepoint(pos) else None

    def wave_resolved(self) -> int:
        """Count enemies already defeated or through to the throne this wave."""
        return max(0, self.wave_total - len(self.queue) - len(self.enemies))

    def wave_fraction(self) -> float:
        """Return progress based on resolved enemies, including those yet to spawn."""
        return self.wave_resolved() / self.wave_total if self.wave_total else 0.

    def inspection(self) -> tuple[ElementalInstance | None, Anchor | None, Defense | None]:
        """Resolve the currently inspected card, dragged unit, or placed defense."""
        drag = self.ui.drag
        if drag and drag.active and isinstance(drag.index,tuple):
            piece=self.defenses.get(drag.index)
            return (piece.unit,piece.cell,piece) if piece else (None,None,None)
        slot = drag.index if drag and drag.active else self.selected_slot
        if slot is not None:
            return self.inventory.slots[slot], slot, None
        defense = self.defenses.get(self.selected_cell)
        return (defense.unit, defense.cell, defense) if defense else (None, None, None)

    def tooltip_at(self, pos: tuple[int, int]) -> Tooltip | None:
        """Describe the hovered action or game object without changing selection."""
        if self.preview_open or self.window or self.drafting() or self.perk_list or (self.reward_pending and self.state is State.BUILD) or (self.ui.drag and self.ui.drag.active):
            return None
        if sales.BIN.collidepoint(pos) or (sales.SELL.collidepoint(pos) and self.inspection()[0]):
            return self.sales.tooltip(self)
        if self.state is State.BUILD:
            if trade.BANK.collidepoint(pos):
                return Tooltip("bank","Проценты",f"После волны: 1 G за каждые {cfg.INTEREST_DIVISOR} G до {cfg.INTEREST_CAP} G. Расчёт до бонуса за волну.")
            if trade.CONTRACT.collidepoint(pos):
                return Tooltip("contract","Контракт",f"Враги: +{shop.CONTRACT_HP:.0%} здоровья и +{shop.CONTRACT_SPEED:.0%} скорости. За прохождение +{shop.bounty(self.wave+1)} G.")
        if self.state is State.COMBAT:
            if MINE_UP.collidepoint(pos) and self.inspected_mine():
                return Tooltip("boost","Овердрайв",f"Двойная добыча на {shop.BOOST_TIME:g} с. Риск отключения на {shop.FAIL_TIME:g} с: {shop.risk(self.enemies):.0%}. Вор и диверсант повышают риск.")
            for i,r in enumerate(trade.CAST):
                if r.collidepoint(pos):
                    name,_,level,cd,radius,value = shop.SPELLS[i]
                    if i == 0:
                        effect = f"Урон {round(value*(1+shop.METEOR_SCALE*self.wave))}"
                    elif i == 1:
                        seconds = f"{value*shop.FREEZE_BOSS:g}".replace(".",",")
                        effect = f"Остановка на {value:g} с, боссы — {seconds} с. Задерживает чтение заклинаний"
                    else:
                        effect = f"+{value} щита Трону"
                    return Tooltip(("cast",i),name,f"{effect}. Уровень {level} · перезарядка {cd:g} с.")
        if self.leader() and arena.BREAK.collidepoint(pos):
            return Tooltip("interrupt", "Срыв заклинания", f"Нажмите Q во время подготовки. Перезарядка {mode.INTERRUPT_CD*(1+self.perks.values.get('interrupt',0)):g} с боя.")
        house = self.inspected_house()
        if house:
            if RALLY.collidepoint(pos):
                return Tooltip("rally", "Точка сбора", "Выберите дорогу внутри круга. ПКМ отменяет выбор.")
            for rect, (key, (name, price, detail)) in zip(TRAIN, cfg.GUARD_TRAINING.items()):
                if rect.collidepoint(pos):
                    state = "Куплено" if key in house.training else "Между волнами"
                    return Tooltip(key, name, f"{detail} {state}.")
            for i, post in enumerate(house.posts):
                if self.state is State.COMBAT and self.fallen(post) and REVIVE[i].collidepoint(pos):
                    return Tooltip(("revive", i), f"Рыцарь {i+1}", "Сразу выйдет из казарм с полным здоровьем.")
            if self.rally_mode and FIELD.collidepoint(pos):
                return None
        index = self.slot_at(pos)
        if index is not None:
            if index >= self.inventory.capacity:
                return Tooltip(("lock", index), "Слот закрыт", f"Откроется на уровне {SLOT_LEVEL[index]}")
            unit = self.inventory.slots[index]
            if unit is None:
                detail = ("Сюда можно переместить бойца." if self.state is State.BUILD
                          else "Доступен для перемещения между волнами.")
                return Tooltip(("slot", index), "Свободный слот", detail)
            detail = f"{self.card_type(unit)[0]} · {ELEMENTS[unit.element]} · ранг {unit.stars}."
            result = self.merge_preview(index)
            if result:
                parent = self.inventory.slots[self.selected_slot]
                refund = int((unit.spent+parent.spent)*up.REFUND)
                note = f" · сброс улучшений, возврат {refund} G" if refund else ""
                if parent.rune is not None or unit.rune is not None:
                    note+=" · руны исчезнут"
                if result.third and result.recipe not in self.collection.entries:
                    return Tooltip(("merge",self.selected_slot,index),"Неизвестное слияние","Результат скрыт до открытия"+note)
                return Tooltip(("merge", self.selected_slot, index), "Слияние",
                               f"{result.name} · ранг {result.stars}{note}")
            if self.state is State.BUILD:
                detail += " Перетащите на карту или в другой слот."
            return Tooltip(("slot", index), unit.name, detail)
        if FIELD.collidepoint(pos):
            cell = self.cell_at(pos)
            if self.locked_cell(cell):
                return Tooltip(("pad", cell), "Место для бойца", f"Откроется на уровне {self.cell_levels[cell]}. Здания доступны уже сейчас.")
            pointer = V(pos)
            enemy = min((e for e in self.enemies if not e.hidden), key=lambda foe: pointer.distance_squared_to(foe.pos),
                        default=None)
            if enemy and pointer.distance_squared_to(enemy.pos) <= (
                theme.ENEMY_SIZES.get(enemy.spec.kind, 34) * .56
            )**2:
                hp = max(0, math.ceil(enemy.hp))
                armor = f" · броня {enemy.spec.armor:g}" if enemy.spec.armor else ""
                return Tooltip(("enemy", id(enemy)), enemy.spec.name,
                               f"Здоровье {hp} / {round(enemy.spec.hp)}{armor} " + theme.ENEMY_NOTES.get(enemy.spec.kind, ""))
            cell = self.cell_at(pos)
            piece = self.defenses.get(cell)
            if piece and (piece.mine or piece).disabled:
                return Tooltip(("off",cell), "Отключено", f"Осталось {(piece.mine or piece).disabled:.1f} с")
            if piece and piece.mine:
                amount, period, capacity = piece.mine.tier
                return Tooltip(("mine", *cell), f"Шахта · ур. {piece.level}",
                               f"База {amount} G за {period} с. С бонусами в среднем {self.mine_income(piece.mine)}. Дробный остаток сохраняется. Вместимость {capacity} G.")
            if cell in self.stage.ore:
                return Tooltip(("ore", *cell), "Золотая жила", "Здесь можно построить шахту без расхода места для бойца.")
            if piece and piece.kind == "barracks":
                if self.building == "barracks" and piece.level == 1:
                    return Tooltip(("upgrade", *cell), "Казармы II", f"Второй рыцарь за {BARRACKS_PRICE}G")
                return Tooltip(("barracks", *cell), f"Казармы · ур. {piece.level}",
                               " / ".join(self.guard_status(post, piece.return_time)[0] for post in piece.posts))
            if piece and piece.unit:
                return Tooltip(("tower", *cell), piece.unit.name,
                               f"Ранг {piece.unit.stars} · {ROLE_NAMES[piece.unit.role]}. Возврат ПКМ между волнами.")
            return None
        if pg.Rect(theme.XP_HOVER).collidepoint(pos):
            return Tooltip("xp", f"Опыт: {self.xp}", f"За врага +{KILL_XP}, за волну +{WAVE_XP}. "
                           f"Площадок для бойцов: {LEVELS[self.level-1][2]}.")
        if START.collidepoint(pos):
            if self.state is State.COMBAT:
                return Tooltip("wave_progress", f"Прогресс волны {self.wave}",
                               "Учитывает побеждённых и прорвавшихся к Трону противников.")
            return Tooltip("start", "Начать волну", "Space запускает следующую группу врагов.")
        if MINE_UP.collidepoint(pos) and self.inspected_mine():
            mine = self.inspected_mine()
            if mine.upgrade_cost is None:
                return Tooltip("mine_max", "Шахта", "Достигнут максимальный уровень.")
            amount, period, capacity = MINE_TIERS[mine.level]
            return Tooltip("mine_up", f"Уровень {mine.level+1}", f"{amount} G за {period} с. Вместимость: {capacity} G. Улучшение между волнами.")
        controls = (
            (SUMMON, "summon", "Призыв", f"Случайный элементаль за {self.summon_price}G."),
            (MINE, "mine", f"Золотая шахта · {MINE_PRICE}G",
             f"+{MINE_YIELD}G каждые {MINE_INTERVAL} секунд боя. " + self.mine_status()),
            (BARRACKS, "barracks", "Казармы", f"Рыцарь задерживает врага на дороге. Постройте казармы повторно на той же клетке за {BARRACKS_PRICE}G для второго рыцаря."),
            (UPGRADE, "upgrade", "Улучшить Трон", "+6 к максимуму HP, лечение до 9 HP."),
            (SPEED, "speed", "Скорость", "F — переключить скорость игры 1× / 2×."),
            (PAUSE, "pause", "Пауза", "Esc останавливает или возобновляет партию."),
        )
        for rect, name, title, detail in controls:
            if rect.collidepoint(pos):
                return Tooltip(name, title, detail)
        unit, _, _ = self.inspection()
        if unit is not None:
            return self.workshop.tooltip(self,unit,pos)
        return None

    @staticmethod
    def cell_at(pos: tuple[int, int]) -> Cell:
        """Translate a screen position to grid coordinates."""
        return (pos[0] - ORIGIN[0]) // TILE, (pos[1] - ORIGIN[1]) // TILE

    def focused_fighter(self) -> Cell | None:
        """Resolve the visual focus with hover taking precedence over selection."""
        if self.ui.drag and self.ui.drag.active:
            return None
        mouse = self.pointer_position()
        if FIELD.collidepoint(mouse):
            cell = self.cell_at(mouse)
            piece = self.defenses.get(cell)
            if piece and piece.unit is not None:
                return cell
        selected = self.defenses.get(self.selected_cell)
        return selected.cell if selected and selected.unit is not None else None

    def buy_branch(self, unit, anchor, defense, branch, choice=None):
        current,where,piece=self.inspection()
        if current is not unit or where!=anchor or piece is not defense:
            return
        better = unit.improved(branch,choice)
        if not better or self.state not in (State.BUILD,State.COMBAT):
            return
        if not self.economy.try_spend(unit.price(branch)):
            self.flash_cost(f"branch{branch}")
            self.inform("Не хватает золота", True)
            return
        if defense:
            defense.cooldown *= better.interval / unit.interval
            defense.unit = better
        else:
            if anchor in self.inventory.combat:
                self.inventory.combat[anchor].cooldown *= better.interval / unit.interval
            self.inventory.slots[anchor] = better
        self.workshop.select(self,better,branch)
        self.fighter_visuals.arrive(anchor, "upgrade", GOLD)
        self.events.emit("onFighterUpgrade", branch=branch, level=better.ranks[branch], unit=better)
        self.play("merge")
        self.inform(f"{up.BRANCHES[branch][0]} · уровень {better.ranks[branch]}")

    def click_slot(self, index: int) -> None:
        """Select, deselect or merge a pair of occupied slots."""
        if index >= self.inventory.capacity:
            self.inform(f"Слот откроется на уровне {SLOT_LEVEL[index]}", True)
            return
        first = self.selected_slot
        self.selected_cell, self.building = None, None
        if first == index or self.inventory.slots[index] is None:
            self.selected_slot = None
        elif first is None or self.inventory.slots[first] is None:
            self.selected_slot = index
        else:
            spent = self.inventory.slots[first].spent + self.inventory.slots[index].spent
            result = self.inventory.try_merge_slots(first, index)
            if result is None:
                self.inform("Слияние недоступно. ПКМ снимает выбор.", True)
            else:
                result=replace(result,sale_after=self.fighter_visuals.clock+theme.FIGHTER_MERGE_SECONDS)
                self.inventory.slots[first]=result
                self.events.emit("onMerge",unit=result)
                self.fighter_visuals.clear(index)
                self.anim.towers.warm(result)
                self.anim.towers.load(result,theme.FIGHTER_INVENTORY_SIZE,True)
                self.fighter_visuals.arrive(first, "merge", unit_color(result))
                refund = int(spent*up.REFUND)
                if refund:
                    self.economy.change(refund)
                self.inform(f"Слияние · возвращено {refund} G" if refund else f"Слияние: {result.name} · ранг {result.stars}")
                self.play("merge")
                if result.partner:
                    fresh = self.collection.add(result)
                    if fresh or result.third:
                        self.discovery = (result,0.,fresh)
                    if self.collection.error:
                        self.inform("Не удалось сохранить Кодекс на диск",True)
                logging.info("Merge: %s %s stars", result.name, result.stars)

    def click_field(self, pos: tuple[int, int]) -> None:
        """Inspect or deploy a defense on the map."""
        cell = self.cell_at(pos)
        index = self.selected_slot
        unit = self.inventory.slots[index] if index is not None else None
        if self.locked_cell(cell) and self.state is State.BUILD:
            self.inform(f"Место для бойца откроется на уровне {self.cell_levels[cell]}", True)
            return
        deploying = self.state is State.BUILD and (self.building or unit is not None)
        if not deploying:
            self.selected_cell = cell if cell in self.defenses else None
            self.selected_slot = None
            return
        existing = self.defenses.get(cell)
        if self.building == "barracks" and existing and existing.kind == "barracks":
            if existing.level == 2:
                self.inform("Казармы уже на максимальном уровне", True)
                return
            if not self.economy.try_spend(BARRACKS_PRICE):
                self.flash_cost("barracks")
                self.inform("Не хватает золота для улучшения", True)
                return
            existing.reserve = GuardPost()
            self.garrison.build(cell, existing.pos)
            self.selected_cell, self.selected_slot, self.building = cell, None, None
            self.play("merge")
            self.inform("Казармы II уровня · теперь выходят два рыцаря")
            return
        if self.building == "mine":
            error = ("Выберите золотую жилу" if cell not in self.stage.ore else
                     "Жила уже занята" if existing else "")
        else:
            error = self.board.placement_error(cell)
        if error:
            self.inform(error, True)
            return
        kind = self.building or "tower"
        cost = {"mine": MINE_PRICE, "barracks": BARRACKS_PRICE, "tower": 0}[kind]
        if not self.economy.try_spend(cost):
            self.flash_cost(kind)
            self.inform("Не хватает золота для постройки", True)
            return
        if kind != "mine":
            self.board.place(cell)
        self.defenses[cell] = Defense(cell, kind, unit, mine=Mine() if kind == "mine" else None)
        if kind == "mine":
            self.mines.build(cell, tile_center(cell))
            self.play("coin")
        elif kind == "barracks":
            self.garrison.build(cell, tile_center(cell))
            self.play("impact")
        if index is not None:
            saved = self.inventory.combat.pop(index,None)
            if saved:
                tower = self.defenses[cell]
                tower.disabled, tower.cooldown, tower.shots = saved.disabled, saved.cooldown, saved.shots
            self.inventory.slots[index] = None
            self.fighter_visuals.clear(index)
        if unit is not None:
            self.anim.tower(self.defenses[cell],self.state is State.COMBAT)
            self.fighter_visuals.arrive(cell, "deploy", unit_color(unit))
        self.selected_cell, self.selected_slot, self.building = cell, None, None
        if unit is not None:
            self.events.emit("onFormation",defenses=self.defenses)
        else:
            self.events.emit("onBuild",kind=kind,mines=self.mine_count)
        self.inform({"mine": "Шахта построена", "barracks": "Казармы построены",
                     "tower": f"Размещён: {unit.name}" if unit else "Башня размещена"}[kind])
        logging.info("Deployed %s at %s", kind, cell)

    def recall_or_cancel(self, pos: tuple[int, int]) -> None:
        """Return a deployed elemental to the inventory or clear the selection."""
        if self.selected_slot is not None or self.building:
            self.selected_slot, self.building = None, None
            return
        cell = self.cell_at(pos)
        defense = self.defenses.get(cell)
        if defense is None or defense.unit is None:
            self.selected_cell = None
            return
        if self.inventory.full:
            self.inform("Нужен свободный слот, чтобы вернуть элементаля", True)
            return
        slot = self.inventory.slots.index(None)
        self.inventory.slots[slot] = defense.unit
        self.inventory.combat[slot] = ReserveCombat(defense.disabled, defense.cooldown, defense.shots)
        del self.defenses[cell]
        self.board.occupied.remove(cell)
        self.fighter_visuals.clear(cell)
        self.selected_cell = None
        self.inform(f"{defense.unit.name} возвращён в инвентарь")

    @property
    def level(self):
        return sum(self.xp >= threshold for threshold, _, _ in LEVELS)

    def gain_xp(self, amount):
        previous = self.level
        self.xp += self.perks.scaled("xp",amount)
        if previous != self.level:
            self.inventory.capacity = LEVELS[self.level-1][1]
            self.level_time = theme.LEVEL_SECONDS
            self.play("merge")
            self.events.emit("onLevelUp", level=self.level, xp=self.xp)

    def locked_cell(self, cell):
        if cell in self.defenses or self.building == "barracks" or cell not in self.cell_levels:
            return False
        return self.cell_levels[cell] > self.level

    def snapshot(self):
        return snapshot(self)

    def tick(self):
        """Run complete fixed steps, stopping at a phase boundary."""
        phase = self.state
        count = self.speed if phase in (State.BUILD, State.COMBAT) else 1
        for _ in range(count):
            self.update(1 / TICK_HZ)
            if self.state != phase or not self.running:
                break

    def update(self, dt: float) -> None:
        """Advance timers and active combat by one fixed simulation step."""
        if self.lab is not None:
            self.lab.advance(dt)
            return
        if self.album.open:
            self.ui.button_clock+=dt
            return
        self.album.advance(self,dt)
        if self.discovery and self.state is State.BUILD:
            unit,elapsed,fresh = self.discovery
            duration = theme.SECRET_TIME if unit.third else theme.RECIPE_TIME
            self.discovery = (unit,elapsed+dt,fresh) if elapsed+dt < duration else None
        self.ui.button_clock += dt
        if self.volume_open:
            self.volume_open_time += dt
        if self.state in (State.PAUSE, State.GAME_OVER):
            self.ui.modal_time += dt
        if self.workshop.pending or self.sales.pending:
            return
        if self.state is State.GAME_OVER:
            self.anim.advance_deaths(dt)
            self.enemy_visuals.advance(dt)
            self.combat_vfx.advance(dt)
            self.ui.advance(dt, self.economy.gold, self.wave_fraction(), None, None)
            self.sync_hud(dt)
            return
        if self.state not in (State.BUILD, State.COMBAT):
            return
        if self.perk_list:
            return
        if self.state is State.BUILD:
            lesson = ("shop" if self.window=="shop" else "perk" if self.drafting()
                      else "mine" if self.building=="mine" and not self.window else None)
            self.guide.enter(lesson)
        if self.drafting():
            self.perk_age += dt
            for i,rect in enumerate(cards.CARDS):
                target = float(cards.card_pose(self,i)[0].collidepoint(self.pointer_position()) or self.ui.focus==rect)
                self.perk_hover[i] += (target-self.perk_hover[i])*min(1.,dt/theme.PERK_HOVER)
            if self.perk_pick is not None:
                self.pick_time -= dt
                if self.pick_time <= 0:
                    self.finish_perk()
        self.market_age += dt
        self.anim.begin(dt)
        self.scenery_clock += dt
        if not self.drafting() and not self.reward_pending:
            self.level_time = max(0., self.level_time - dt)
        self.mines.advance(dt)
        self.garrison.advance(dt)
        self.enemy_visuals.advance(dt)
        self.combat_vfx.advance(dt)
        self.fighter_visuals.advance(dt, self.focused_fighter())
        self.throne_pulse = max(0., self.throne_pulse - dt)
        self.notice_time = max(0, self.notice_time - dt)
        if self.state is State.BUILD:
            for piece in self.defenses.values():
                self.anim.tower(piece,False)
            self.anim.finish()
            self.update_interface(dt)
            return
        if self.speed!=self.combat_speed:
            self.combat_speed=self.speed
            self.events.emit("onCombatSpeed",speed=self.speed)
        for saved in self.inventory.combat.values():
            saved.advance(dt)
        self.market.cooldowns = [max(0.,x-dt) for x in self.market.cooldowns]
        self.interrupt_cd = max(0., self.interrupt_cd-dt)
        self.boss_intro = max(0., self.boss_intro-dt)
        for defense in self.defenses.values():
            defense.disabled = max(0., defense.disabled-dt)
            self.anim.tower(defense,True)
            if not defense.mine:
                continue
            paid = defense.mine.advance(dt)
            if paid:
                adjusted = self.perks.scaled("mine",paid)
                defense.mine.earned += adjusted-paid
                paid = adjusted
                self.economy.change(paid)
                self.mines.payout(self.enemy_visuals, paid, defense.cell)
                self.enemy_visuals.add_reward(defense.pos, paid, mine=True)
                self.events.emit("onMinePayout", cell=defense.cell, amount=paid)
        self.spawn_in -= dt
        if self.queue and self.spawn_in <= 0:
            path = self.routes[self.stage.lane(self.spawn_index, self.gate)]
            self.spawn_index += 1
            enemy = Enemy(self.queue.pop(), path[0].copy(), route=path, fire_ward=self.modifier=="ward")
            foes.run("spawn", self, enemy, path)
            if enemy.spec.kind in stages.BOSS_KINDS:
                self.guide.enter("endless" if self.endless else "boss")
                if self.guide.active and (self.selected_cell is not None or self.selected_slot is not None):
                    self.inform("Во время заклинания босса нажмите Q для срыва." if self.endless
                                else "Босс на поле. Защитите Трон от прорыва!")
            self.enemies.append(enemy)
            self.enemy_visuals.track(enemy)
            self.anim.bind_enemy(enemy)
            self.spawn_in += max(.53, 1.02 - .045 * self.wave)
        for actor in self.enemies:
            actor.hasted = False
        for actor in self.enemies[:]:
            if actor.hp > 0:
                if self.modifier == "regen":
                    actor.hp = min(actor.spec.hp, actor.hp + actor.spec.hp*stages.REGEN*dt)
                actor.curse_speed = self.perks.values.get("enemy",0)
                foes.run("tick", self, actor, dt)
        if self.market.meteor:
            self.market.fall -= dt
            if self.market.fall<=0:
                self.spell_effect(0,V(self.market.meteor))
                self.market.meteor=None
        guards = self.move_guards(dt)
        for enemy in self.enemies[:]:
            if enemy.step(dt, enemy in guards):
                if enemy.returning:
                    self.enemies.remove(enemy)
                    self.escaped += 1
                    self.events.emit("onBreach")
                    self.enemy_visuals.leave(enemy)
                    continue
                foes.run("end", self, enemy)
                if enemy.returning:
                    continue
                previous_hp = self.throne.hp
                self.throne.hurt(enemy.spec.leak)
                self.events.emit("onBreach")
                if self.throne.hp<previous_hp:
                    self.events.emit("onThroneLoss",amount=previous_hp-self.throne.hp)
                self.throne_feedback(previous_hp)
                self.escaped += 1
                self.enemies.remove(enemy)
                self.enemy_visuals.leave(enemy)
                self.pulses.append(Pulse(self.route[-1], RED))
                if self.throne.hp == 0:
                    self.finish(False)
                    self.update_interface(dt)
                    return
        if self.guide.active in ("boss","endless") and not any(e.spec.kind in stages.BOSS_KINDS for e in self.enemies):
            self.guide.enter(None)
        self.fire_towers(dt)
        live = set(self.enemies)
        remaining = []
        for projectile in self.projectiles:
            if projectile.target not in live or projectile.target.hp <= 0 or not foes.can_hit(projectile.unit, projectile.target):
                continue
            if projectile.step(dt):
                self.resolve_hit(projectile)
            else:
                if self.combat_vfx.emit_trails:
                    self.combat_vfx.trail(projectile.unit, projectile.pos,
                                          projectile.target.pos - projectile.pos)
                remaining.append(projectile)
        self.projectiles = remaining
        for enemy in self.enemies[:]:
            self.enemy_visuals.observe(enemy, dt)
            self.anim.enemy(enemy,enemy in guards)
            if enemy.hp <= 0:
                self.defeat_enemy(enemy)
        self.anim.finish()
        for pulse in self.pulses:
            pulse.life -= dt
        self.pulses = [pulse for pulse in self.pulses if pulse.life > 0]
        if not self.enemies and not self.queue:
            self.end_wave()
        self.update_interface(dt)

    def update_interface(self, dt: float) -> None:
        """Present the latest committed balance and wave results."""
        mouse = self.pointer_position()
        tooltip = self.tooltip_at(mouse) if self.state is not State.GAME_OVER else None
        self.ui.advance(dt, self.economy.gold, self.wave_fraction(), self.slot_at(mouse), tooltip)
        self.sync_hud(dt)

    def sync_hud(self, dt):
        self.ui.update_hud(dt, self.throne.hp, self.throne.max_hp, self.economy.gold,
                           self.mine_count, self.wave, self.score)
        unit, anchor, defense = self.inspection()
        self.ui.inspect((unit, anchor, defense.cell if defense else None, defense.level if defense else 0))
        self.ui.track_health("throne", self.throne.hp/self.throne.max_hp, dt)
        for cell in self.garrison.sites:
            for index, post in enumerate(self.defenses[cell].posts):
                guard = post.soldier
                if self.guards_active() and guard and guard.hp > 0:
                    self.ui.track_health((cell, index), guard.hp/Soldier.hp, dt)
                else:
                    self.ui.health.pop((cell, index), None)

    @property
    def mine_time(self):
        """Compatibility view of the first site, never used for production."""
        return next((d.mine.elapsed for d in self.defenses.values() if d.mine), 0.)

    @property
    def mine_count(self) -> int:
        """Count active gold mines."""
        return sum(defense.kind == "mine" for defense in self.defenses.values())

    @staticmethod
    def fallen(post):
        return post.soldier is not None and post.soldier.hp <= 0 and post.cooldown > 0

    def guard_path(self, house, point=None):
        if self.stage.rule == "gate":
            return self.routes[self.gate]
        origin = point if point is not None else house.rally_point or house.pos
        return min(self.routes, key=lambda r: project(origin,r)[0].distance_squared_to(origin))

    def spawn_guard(self, house, index, *, paid=False):
        rally = formation(house.pos, house.rally_point, index, self.guard_path(house))
        post = house.posts[index]
        revived=post.soldier is not None and post.soldier.hp<=0
        post.soldier = Soldier(rally, house.pos, barrier=(cfg.GUARD_SHIELD if "shield" in house.training else 0)+self.perks.values.get("shield",0))
        post.cooldown = house.return_time*(1+self.perks.values.get("return",0))
        self.anim.track(post.soldier,"knight",post.soldier.pos)
        pair=house.reserve is not None and all(p.soldier and p.soldier.hp>0 for p in house.posts)
        self.events.emit("onGuardSpawn",revived=revived,paid=paid,pair=pair)
        return post.soldier

    def guard_click(self, house, pos):
        if RALLY.collidepoint(pos):
            self.rally_mode = not self.rally_mode
            self.inform("Укажите точку на дороге · ПКМ отменяет выбор" if self.rally_mode else "Выбор отменён")
            return True
        if self.rally_mode and FIELD.collidepoint(pos):
            point = chosen_point(house.pos, pos, self.guard_path(house,pos))
            if point is None:
                self.inform("Выберите дорогу в пределах круга", True)
                return True
            house.rally_point = point
            for i, post in enumerate(house.posts):
                if post.soldier:
                    post.soldier.rally = formation(house.pos, point, i, self.guard_path(house))
                    post.soldier.target = None
            self.rally_mode = False
            self.inform("Точка сбора установлена")
            return True
        for rect, (key, (name, cost, _)) in zip(TRAIN, cfg.GUARD_TRAINING.items()):
            if rect.collidepoint(pos):
                if self.state is State.BUILD and key not in house.training:
                    if self.economy.try_spend(cost):
                        house.training.add(key)
                        self.events.emit("onTraining",count=len(house.training))
                        self.garrison.build(house.cell, house.pos)
                        self.play("merge")
                        self.inform(f"Гарнизон обучен · {name}")
                    else:
                        self.flash_cost(key)
                        self.inform("Не хватает золота", True)
                return True
        for i, post in enumerate(house.posts):
            if self.state is State.COMBAT and self.fallen(post) and REVIVE[i].collidepoint(pos):
                if self.economy.try_spend(cfg.GUARD_REVIVE):
                    self.spawn_guard(house, i,paid=True)
                    self.play("merge")
                    self.garrison.build(house.cell, house.pos)
                    self.inform(f"Рыцарь {i+1} вернулся")
                else:
                    self.flash_cost("revive")
                    self.inform("Не хватает золота", True)
                return True
        return False

    def move_guards(self, dt: float) -> set[Enemy]:
        """Each knight claims one target, blocking only on contact."""
        blocked = set()
        for enemy in self.enemies:
            enemy.taunted = False
        for house in self.defenses.values():
            if not house.posts:
                continue
            claimed = set()
            taunt = "taunt" in house.training
            radius = cfg.GUARD_TAUNT if taunt else cfg.GUARD_RANGE
            for index, post in enumerate(house.posts):
                guard = post.soldier
                if guard is None or guard.hp <= 0:
                    post.cooldown -= dt
                    if post.cooldown > 0:
                        continue
                    guard = self.spawn_guard(house, index)
                candidates = [e for e in self.enemies if e.hp > 0 and not e.hidden and not e.airborne and e not in blocked
                              and e not in claimed and e.pos.distance_squared_to(guard.rally) <= radius**2]
                previous = guard.target
                guard.target = max(candidates, key=lambda e: e.progress, default=None)
                if previous is not guard.target:
                    guard.counter_clock = 0.
                enemy = guard.target
                if enemy:
                    claimed.add(enemy)
                destination = enemy.pos if enemy else guard.rally
                distance = destination.distance_to(guard.pos)
                if distance > 1:
                    guard.pos.move_towards_ip(destination, cfg.GUARD_SPEED*dt)
                if not enemy or distance > cfg.GUARD_REACH:
                    guard.counter_clock = 0.
                    if enemy and taunt:
                        enemy.taunted = True
                    self.anim.guard(guard,False)
                    continue
                if not guard.engaged:
                    guard.engaged=True
                    self.events.emit("onGuardContact")
                enemy.hp -= cfg.GUARD_DAMAGE * dt*(1+self.perks.values.get("melee",0))
                incoming = (cfg.GUARD_BOSS if enemy.spec.kind in ("boss", *mode.ROTATIONS) else cfg.GUARD_INCOMING)*dt
                absorbed = min(guard.barrier, incoming)
                guard.barrier -= absorbed
                guard.hp -= incoming-absorbed
                if guard.hp<=0: self.events.emit("onGuardDeath")
                self.anim.guard(guard,True)
                if guard.hp > 0:
                    blocked.add(enemy)
                    if "counter" in house.training:
                        guard.counter_clock += dt
                        while guard.counter_clock >= cfg.GUARD_PERIOD:
                            guard.counter_clock -= cfg.GUARD_PERIOD
                            self.events.emit("onCounter")
                            self.anim.counter(guard)
                            enemy.hp -= cfg.GUARD_COUNTER
                            self.enemy_visuals.hit(enemy, cfg.GUARD_COUNTER, GOLD, guard.pos)
                            self.combat_vfx.ring(enemy.pos, cfg.COUNTER_COLOR, theme.COUNTER_RADIUS)
            if house.reserve:
                self.anim.guard_pair(house.soldier,house.reserve.soldier)
        return blocked

    def fire_towers(self, dt: float) -> None:
        """Fire at the furthest advanced enemy in each tower's radius."""
        towers = [piece for piece in self.defenses.values() if piece.unit is not None and not piece.disabled]
        for tower in towers:
            unit = tower.unit
            tower.cooldown = max(0, tower.cooldown - dt)
            if tower.cooldown > 0:
                continue
            center = tower.pos
            enemies = (enemy for enemy in self.enemies if enemy.hp > 0
                       and foes.can_hit(unit, enemy) and center.distance_squared_to(enemy.pos) <= unit.radius**2)
            target = max(enemies, key=lambda enemy: enemy.progress, default=None)
            if target is None:
                continue
            tower.shots += 1
            tower.cooldown = self.interval(unit)
            self.anim.fire(tower,center,target.pos)
            self.fighter_visuals.attack(tower.cell, target.pos - center)
            self.play(f"fire_{unit.element}")
            focus_strength = max((
                other.unit.effects.count("focus") for other in towers
                if other is not tower and center.distance_squared_to(other.pos) <= 126**2
            ), default=0)
            self.projectiles.append(Projectile(
                center, target, unit, unit.stars == 3 and tower.shots % 5 == 0,
                focus_strength, tower.shots % 5 == 0,
                bool(unit.partner and tower.shots % up.TRIGGERS[unit.ranks[4]] == 0),
                center.copy() if unit.rune is not None and tower.shots%unit.rune_period==0 else None,
            ))

    def resolve_hit(self, projectile: Projectile) -> None:
        """Apply damage, inherited effects and the active star-three ability."""
        unit, enemy = projectile.unit, projectile.target
        if not foes.can_hit(unit, enemy):
            return
        previous_hp = self.throne.hp
        if projectile.rune_origin is not None:
            before_hp,before_burn=enemy.hp,enemy.burn
            prior=runes.wounded(self) if runes.RUNES[unit.recipe][unit.rune].target=='prior' else None
        effects = unit.effects
        multiplier = 1. + .23 * projectile.focus_strength
        if projectile.ultimate and unit.role == "damage":
            multiplier *= 2.35
        armor = enemy.spec.armor * (.16 if "pierce" in effects else 1.)
        damage = max(1., self.power(unit) * multiplier + self.relics * mode.RELIC_DAMAGE - armor)
        enemy.hp -= damage
        self.play("impact")
        color = unit_color(unit)
        self.enemy_visuals.hit(enemy, damage, color, projectile.pos,
                               heavy=projectile.ultimate and unit.role == "damage")
        for effect in dict.fromkeys(effects):
            if effect in ABILITIES:
                ABILITIES[effect](enemy, effects.count(effect))
        if projectile.passive_ready and unit.partner:
            passives.trigger(self, projectile, color, Soldier.hp)
        if "guard" in effects or unit.role == "tank":
            if self.throne.shield < 5:
                self.throne.shield += 1
        if "heal" in effects or unit.role == "healer":
            guards = [post.soldier for piece in self.defenses.values() for post in piece.posts
                      if post.soldier is not None and 0 < post.soldier.hp < cfg.GUARD_HP]
            if guards:
                guard = min(guards, key=lambda soldier: soldier.hp)
                self.heal_guard(guard,unit.guard_heal,projectile.pos)
            elif projectile.healing_pulse:
                self.throne.heal(1)
        splash_radius = 0.
        if "splash" in effects:
            splash_radius = unit.splash_radius
            for other in self.enemies:
                if (other is not enemy and foes.can_hit(unit, other)
                        and other.pos.distance_squared_to(enemy.pos) <= splash_radius**2):
                    splash = .48 * self.power(unit) * effects.count("splash")
                    other.hp -= splash
                    self.enemy_visuals.hit(other, splash, color, enemy.pos)
        if projectile.ultimate:
            if unit.role == "tank":
                self.throne.shield = max(9, self.throne.shield)
                enemy.stun = max(cfg.TANK_STUN * (cfg.BOSS_STUN if enemy.spec.kind in cfg.BOSS_KINDS else 1), enemy.stun)
            elif unit.role == "healer":
                self.throne.heal(3)
                for piece in (post for building in self.defenses.values() for post in building.posts):
                    if piece.soldier is not None and piece.soldier.hp > 0:
                        self.heal_guard(piece.soldier,18,projectile.pos,strong=True)
            elif unit.role == "support":
                slow_radius = 98.
                for other in self.enemies:
                    if foes.can_hit(unit, other) and other.pos.distance_squared_to(enemy.pos) <= slow_radius**2:
                        other.slow = max(other.slow, 3.)
                self.combat_vfx.ring(enemy.pos, unit.element, slow_radius, area=True)
            self.pulses.append(Pulse(enemy.pos.copy(), GOLD))
        if projectile.rune_origin is not None:
            runes.trigger(self,projectile,color,before_hp,before_burn,prior)
        if self.throne.hp > previous_hp:
            self.combat_vfx.heal(projectile.pos, self.route[-1],
                                 strong=projectile.ultimate and unit.role == "healer")
        self.combat_vfx.impact(unit, enemy.pos, strong=projectile.ultimate, area=splash_radius)
        self.throne_feedback(previous_hp)

    def heal_guard(self,guard,amount,origin,strong=False):
        gain=min(cfg.GUARD_HP-guard.hp,amount)
        if guard.hp>0 and gain>0:
            guard.hp+=gain
            self.combat_vfx.heal(origin,guard.pos,strong=strong)
            self.events.emit("onGuardHeal",amount=gain)

    def throne_feedback(self, previous_hp: int) -> None:
        """Record a visual pulse whenever existing combat rules change throne HP."""
        if self.throne.hp < previous_hp:
            self.throne_effect = "hurt"
            self.throne_pulse = theme.THRONE_HURT_SECONDS
            self.combat_vfx.shake(2.3)
            self.play("throne_hit")
        elif self.throne.hp > previous_hp:
            self.throne_effect = "heal"
            self.throne_pulse = theme.THRONE_HEAL_SECONDS

    def defeat_enemy(self, enemy: Enemy) -> None:
        """Resolve a kill once and award any special loot."""
        self.enemies.remove(enemy)
        foes.run("death", self, enemy)
        self.kills += 1
        self.score += enemy.spec.reward * 4
        reward = self.perks.scaled("gold",enemy.spec.reward)
        self.economy.change(reward)
        self.events.emit("onEnemyDeath", kind=enemy.spec.kind, wave=self.wave,loot=enemy.loot)
        self.enemy_visuals.defeat(enemy,reward)
        self.play("death")
        self.play("coin")
        self.pulses.append(Pulse(enemy.pos.copy(), GOLD if enemy.spec.kind == "relic" else MINT))
        if enemy.spec.kind in mode.ROTATIONS:
            self.reward_pending = True
            self.boss_intro = 0.
            self.combat_vfx.shake(theme.VFX_SHAKE_MAX)
        if enemy.spec.kind == "boss":
            self.combat_vfx.shake(theme.VFX_SHAKE_MAX)
        if enemy.spec.kind == "relic":
            self.relics += 1
            self.inform("Реликвия получена · +2 урона всем элементалям до конца партии")

    def font(self, size: int, face: str = "body") -> pg.font.Font:
        """Use bundled fonts offline, with a fallback for missing assets."""
        size = max(theme.TYPE_XS, size)
        key = size, face
        if key not in self.fonts:
            families = theme.TITLE_FONTS if face == "title" else theme.BODY_FONTS
            try:
                role = "numeric" if face == "metric" else face
                self.fonts[key] = pg.font.Font(str(self.font_dir / (theme.FONT_FILES[role]+".ttf")), size)
            except (OSError, pg.error):
                self.fonts[key] = pg.font.SysFont(families, size, bold=face == "bold")
        return self.fonts[key]

    def _render_caption(self, content, size, face, color):
        """Return a shared surface for blitting only, scoped to this game."""
        if size < self.min_type and content:
            # Increase the em height on compact displays, preserving measured
            # line widths so that wrapping and neighboring controls stay fixed.
            larger = self._render_caption(content, self.min_type, face, color)
            role = "bold" if face == "caps" else face
            width = self.font(size, role).size(content)[0]
            if face == "caps":
                width += (len(content)-1)*theme.TYPE_TRACKING["caps"]
            return pg.transform.smoothscale(larger, (max(1,width),larger.get_height()))
        if face == "metric":
            # SDL's synthetic bold adds a pixel to only some digits.
            ink = self.font(size, face).render(content, True, color)
            result = pg.Surface((ink.get_width()+1, ink.get_height()), pg.SRCALPHA)
            result.blit(ink, (0, 0))
            result.blit(ink, (1, 0))
            return result
        if face == "caps":
            spacing = theme.TYPE_TRACKING["caps"]
            letters = [self.font(size, "bold").render(char, True, color) for char in content]
            width = sum(g.get_width() for g in letters) + spacing*(len(letters)-1)
            label = pg.Surface((width, letters[0].get_height()), pg.SRCALPHA)
            x = 0
            for glyph in letters:
                label.blit(glyph, (x, 0))
                x += glyph.get_width() + spacing
            return label
        return self.font(size, face).render(content, True, color)

    def label(
        self, content: str, pos: tuple[int, int], size: int = theme.TYPE_ACTION,
        color: tuple[int, int, int] = TEXT, face: str = "body", *, outline: bool = False,
    ) -> None:
        """Draw a localized text label in the chosen type style."""
        if outline:
            edge = self._caption(content, size, face, theme.UI_TEXT_EDGE)
            self.screen.blits([(edge, (pos[0]+dx, pos[1]+dy)) for dx, dy in theme.UI_EDGE_OFFSETS], False)
        self.screen.blit(self._caption(content, size, face, tuple(color)), pos)

    def paragraph(self, content: str, x: int, y: int, width: int,
                  size: int = theme.TYPE_COPY, color: tuple[int, int, int] = theme.UI_DESCRIPTION,
                  face: str = "body") -> int:
        """Draw word-wrapped copy and return the next baseline."""
        for line in self.wrapped_lines(content, size, width, face):
            self.label(line, (x, y), size, color, face)
            y += round(size * theme.TYPE_LEADING)
        return y

    def wrapped_lines(self, content: str, size: int, width: int, face: str = "body") -> list[str]:
        """Wrap localized copy using the same font metrics as the renderer."""
        lines = []
        line = ""
        font = self.font(size, face)
        for word in content.split():
            candidate = f"{line} {word}".strip()
            if line and font.size(candidate)[0] > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        return lines

    def panel(self, rect: pg.Rect, color: tuple[int, int, int] = PANEL) -> None:
        """Draw one outlined surface."""
        pg.draw.rect(self.screen, theme.PANEL_SHADOW, rect.move(0, theme.PANEL_SHADOW_OFFSET),
                     border_radius=theme.PANEL_RADIUS)
        pg.draw.rect(self.screen, color, rect, border_radius=theme.PANEL_RADIUS)
        pg.draw.rect(self.screen, LINE, rect, 1, border_radius=theme.PANEL_RADIUS)

    def button_surface(self, rect, style, enabled, active=False, warning=""):
        """Paint one button and return its text color and vertical press offset."""
        live = enabled and (rect == SOUND_DONE if self.volume_open else
                            rect in (RESUME_BUTTON, MENU_BUTTON, SOUND_PAUSE)
                            if self.state in (State.PAUSE, State.GAME_OVER) else True)
        hover = live and rect.collidepoint(self.pointer_position()) and not self.ui.drag
        focused = live and self.ui.focus == rect
        pressed = live and ((self.ui.pressed == rect and self.ui.button_clock < self.ui.pressed_until)
                            or (hover and pg.mouse.get_pressed()[0]))
        if not enabled:
            fill, ink, line = theme.DISABLED_FILL, theme.DISABLED_INK, theme.DISABLED_BORDER
        elif style == "primary":
            fill = theme.UI_GOLD_DOWN if pressed else theme.PRIMARY_HOVER if hover else GOLD
            ink, line = BG, theme.PRIMARY_HOVER
        elif style == "danger":
            fill = theme.BUTTON_DANGER_DOWN if pressed else theme.BUTTON_DANGER_HOVER if hover else theme.BUTTON_DANGER
            ink, line = TEXT, theme.BUTTON_DANGER_LINE
        else:
            fill = theme.UI_BUTTON_DOWN if pressed else theme.BUTTON_HOVER if hover or active else theme.BUTTON_FILL
            ink, line = TEXT, MINT if active or hover else theme.UI_CARD_FOCUS
        target = fill, ink, line, float(pressed), float(focused)
        key = rect.topleft, style
        if key not in self.ui.buttons:
            self.ui.buttons[key] = ButtonMotion(target, self.ui.button_clock)
        fill, ink, line, press, focus = self.ui.buttons[key].sample(target, self.ui.button_clock)
        if warning:
            flash = self.ui.flash_amount(warning)
            fill = theme.blend(fill, theme.UI_WARNING_FILL, flash)
            line = theme.blend(line, RED, flash)
        r = theme.BUTTON_RADIUS
        pg.draw.rect(self.screen, fill, rect, border_radius=r)
        pg.draw.rect(self.screen, line, rect, 2 if active else 1, border_radius=r)
        if focus > .02:
            pg.draw.rect(self.screen, theme.blend(PANEL, theme.BUTTON_FOCUS, focus),
                         rect.inflate(6,6), 2, border_radius=r+3)
        return ink, round(press*theme.BUTTON_PRESS_OFFSET)

    def button(self, rect, text, primary=False, enabled=True, size=theme.TYPE_MD, active=False,
               *, warning="", detail="", danger=False):
        style = "danger" if danger else "primary" if primary else "secondary"
        ink, dy = self.button_surface(rect, style, enabled, active, warning)
        glyph = self._caption(text, size, "bold", ink)
        center = rect.centerx, rect.centery+dy-(9 if detail else 0)
        self.screen.blit(glyph, glyph.get_rect(center=center))
        if detail:
            hint = self._caption(detail, theme.TYPE_XS, "body", ink)
            self.screen.blit(hint, hint.get_rect(center=(rect.centerx, rect.centery+11+dy)))

    def purchase_button(self, rect, name, icon, cost, key, blocked=""):
        enabled = self.available(rect)
        active = enabled and self.building == key
        ink, dy = self.button_surface(rect, "secondary", enabled, active, key)
        y = rect.centery+dy
        art = icon if isinstance(icon, pg.Surface) else self.art.glyph(icon, theme.BUTTON_ICON)
        compact = rect in (BARRACKS, UPGRADE)
        self.screen.blit(art, art.get_rect(center=(rect.x+(15 if compact else 17), y)))
        price = pg.Rect(rect.right-theme.BUTTON_PRICE_WIDTH-5, y-13, theme.BUTTON_PRICE_WIDTH, 26)
        title = blocked or name
        size = theme.TYPE_SM
        label_x = rect.x+(29 if compact else 32)
        limit = (price.left if cost is not None else rect.right)-label_x-6
        while size > theme.TYPE_XS and self.font(size, "bold").size(title)[0] > limit:
            size -= 1
        label = self._caption(title, size, "bold", ink)
        self.screen.blit(label, label.get_rect(midleft=(label_x, y)))
        if cost is None:
            return
        short = self.economy.gold < cost
        tone = theme.BUTTON_SHORT if short else theme.BUTTON_PRICE
        pg.draw.rect(self.screen, theme.BUTTON_COST_BG, price, border_radius=theme.BUTTON_RADIUS)
        self.draw_glyph("gold", (price.left+11,y), theme.BUTTON_COIN)
        amount = self._caption(str(cost), theme.TYPE_SM, "metric", tone)
        self.screen.blit(amount, amount.get_rect(midright=(price.right-5,y)))

    def make_backdrop(self) -> pg.Surface:
        """Prepare the woodland backdrop or a fallback color wash."""
        woodland = self.scenery.backdrop((WIDTH, HEIGHT))
        if woodland is not None:
            return woodland
        surface = pg.Surface((WIDTH, HEIGHT)).convert()
        for y in range(HEIGHT):
            color = theme.blend(BG, theme.BACKDROP_END, y / (HEIGHT - 1))
            pg.draw.line(surface, color, (0, y), (WIDTH, y))
        return surface

    def make_field(self) -> pg.Surface:
        """Pre-render the battlefield art while leaving the route rules intact."""
        if self.scenery.terrain or self.scenery.road is not None:
            origin = V(ORIGIN) - V(FIELD.topleft)
            paths = [[point - V(FIELD.topleft) for point in road] for road in self.routes]
            return self.scenery.field(FIELD.size, origin, TILE, paths[0],
                                      self.stage.slots+self.stage.ore, paths[1:])

        surface = pg.Surface(FIELD.size).convert()
        surface.fill(theme.FIELD_EDGE)
        rng = Random(theme.MAP_SEED)
        ox, oy = ORIGIN[0] - FIELD.x, ORIGIN[1] - FIELD.y
        for y in range(8):
            for x in range(14):
                variation = rng.randrange(-7, 8)
                base = tuple(channel + variation for channel in theme.GRASS)
                cell = pg.Rect(ox + TILE * x, oy + TILE * y, TILE, TILE)
                pg.draw.rect(surface, base, cell)
                pg.draw.rect(surface, theme.GRASS_GRID, cell, 1)
                for _ in range(4):
                    px, py = rng.randrange(cell.left + 2, cell.right - 1), rng.randrange(
                        cell.top + 2, cell.bottom - 1,
                    )
                    pg.draw.ellipse(surface, theme.GRASS_DETAIL, (px, py, 5, 3))
        for road in self.routes:
            points = [pos - V(FIELD.topleft) for pos in road]
            for color, width in theme.ROAD_LAYERS:
                pg.draw.lines(surface, color, False, points, width)
                for point in points:
                    pg.draw.circle(surface, color, point, width // 2)
            for start, end in zip(points, points[1:]):
                delta = end - start
                direction = delta.normalize()
                normal = direction.rotate(90)
                for distance in range(26, int(delta.length()) - 15, 27):
                    center = start + direction * distance
                    pg.draw.line(surface, theme.ROAD_SEAM, center + normal * 12,
                                 center - normal * 12, 1)
                for distance in range(52, int(delta.length()) - 35, 130):
                    tip = start + direction * distance
                    base = tip - direction * 8
                    pg.draw.lines(surface, theme.ROAD_MARK, False,
                                  [base + normal * 5, tip, base - normal * 5], 2)
        return surface

    def draw(self) -> None:
        """Render the current screen without advancing simulation state."""
        self.screen.blit(self.backdrop, (0, 0))
        if self.album.open:
            self.album.draw(self)
            return
        if self.state is State.MENU:
            self.draw_menu()
        else:
            self.draw_battle()
            if self.state in (State.PAUSE, State.GAME_OVER):
                self.draw_overlay()
                self.album.notify(self)
            else:
                self.draw_drag_ghost()
                self.draw_tooltip()
        if self.volume_open:
            self.draw_volume_panel()

    def draw_menu(self) -> None:
        """Render the title, main actions, controls and current record."""
        if self.lab is not None:
            self.lab.draw(self)
            return
        if self.reading:
            book.show(self)
            return
        panel = pg.Rect(32, 32, 1216, 736)
        self.panel(panel, theme.MENU_PANEL)
        if self.scenery.woodland is not None:
            inset = panel.inflate(-8, -8)
            self.screen.blit(self.backdrop, inset, inset)
        atlas_ui.menu(self)
        self.button(awards.MENU,'')
        self.workshop.icons.draw(self,'cup',(126,122),40)
        self.label('Достижения',(157,109),theme.TYPE_ACTION,theme.UI_SECTION,'bold')
        self.inspector_value(f'{self.achievements.unlocked} / {len(awards.RULES)}',382,110,GOLD,theme.TYPE_MD)
        if stages.LOAD_ERRORS:
            warning = ("Доступна только встроенная карта" if self.stage.key == "builtin"
                       else f"Пропущено карт с ошибками — {len(stages.LOAD_ERRORS)}")
            self.label(warning, (410,100), theme.TYPE_XS, GOLD, "bold")
            self.label("Подробности в game.log", (410,125), theme.TYPE_XS, MUTED)
        self.button(book.OPEN, f"Кодекс гибридов   ·   {self.collection.progress}    [B]",size=theme.TYPE_MD)
        self.label("Elemental", (91, 180), theme.TYPE_LOGO, TEXT, "title")
        self.label("Citadel TD", (91, 269), theme.TYPE_LOGO, GOLD, "title")
        self.paragraph("Скрещивайте стихии и защитите Трон.", 98, 379, 505, theme.TYPE_METRIC, MUTED)
        self.button(arena.ENDLESS, "Бесконечные волны", size=theme.TYPE_LG)
        self.button(PLAY, "Кампания  ·  Enter", primary=True, size=theme.TYPE_ACTION)
        self.button(QUIT, "Выход", size=theme.TYPE_COPY, danger=True)
        self.button(SOUND_MENU, "Настройки", size=theme.TYPE_MD)
        pg.draw.line(self.screen, LINE, (98, 612), (566, 612))
        self.label(f"Рекорд  {self.record['score']:,}".replace(",", " "), (98, 629), theme.TYPE_ACTION, GOLD)
        self.label(f"Лучшая волна  {self.record['wave']}", (316, 629), theme.TYPE_ACTION, MUTED)
        self.label("Мышь — выбор и установка     Space — волна     Esc — пауза",
                   (98, 701), theme.TYPE_SM, MUTED)
        self.label("F8 — Анимационная лаборатория", (98, 666), theme.TYPE_MD, GOLD, "bold")
        quality = theme.VFX_QUALITY_LABELS[self.effect_quality].lower()
        self.label(f"F3 — качество эффектов: {quality}", (98, 727), theme.TYPE_SM, MUTED)

    def draw_throne(self, center: V, scale: float = 1.) -> None:
        """Draw the throne as a fortified, luminous crystal."""
        crystal_art = self.scenery.sprite("throne_crystal", round(48 * scale))
        if crystal_art is not None:
            self.draw_throne_art(center, scale, crystal_art)
            return

        def point(x: float, y: float) -> V:
            return center + V(x * scale, y * scale)

        pg.draw.ellipse(self.screen, theme.THRONE_SHADOW,
                        (center.x - 26 * scale, center.y + 8 * scale, 52 * scale, 13 * scale))
        pg.draw.polygon(self.screen, theme.THRONE_BASE, [
            point(-25, 14), point(-22, -4), point(-16, -6), point(-16, -16),
            point(-10, -12), point(10, -12), point(16, -16), point(16, -6),
            point(22, -4), point(25, 14),
        ])
        crystal = [point(0, -32), point(11, -11), point(0, 10), point(-11, -11)]
        pg.draw.polygon(self.screen, MINT, crystal)
        pg.draw.polygon(self.screen, theme.THRONE_REFLECTION, [crystal[0], crystal[1], crystal[2],
                                                       point(3, -12)])
        pg.draw.lines(self.screen, GOLD, True, crystal, max(1, int(scale)))
        pg.draw.line(self.screen, GOLD, point(-22, 14), point(22, 14), max(1, int(scale)))

    def draw_throne_art(self, center: V, scale: float, crystal: pg.Surface) -> None:
        """Animate an upright painted crystal with health-driven lighting."""
        moment = self.scenery_clock
        phase = math.tau * moment / theme.THRONE_BOB_SECONDS
        elevation = (12 + 3 * math.sin(phase)) * scale
        position = center - V(0, elevation)
        color = theme.THRONE_GLOW
        bright = False
        if self.state is not State.MENU and self.throne_pulse > 0:
            if self.throne_effect == "hurt":
                fraction = self.throne_pulse / theme.THRONE_HURT_SECONDS
                color = theme.THRONE_HURT_GLOW
                position.x += math.sin(fraction * math.tau * 3) * fraction * 4 * scale
                bright = fraction > .72
            else:
                color = theme.THRONE_HEAL_GLOW
        glow_size = round((84 if color != theme.THRONE_GLOW else 70) * scale)
        glow = self.scenery.glow(color, glow_size)
        self.screen.blit(glow, glow.get_rect(center=position))
        pedestal = self.scenery.sprite("platform", round(50 * scale))
        if pedestal is not None:
            base = center + V(0, 9 * scale)
            self.screen.blit(pedestal, pedestal.get_rect(center=base))
        for index in range(4):
            orbit = phase * .87 + index * math.pi / 2
            point = position + V(math.cos(orbit) * 25, math.sin(orbit) * 12) * scale
            pg.draw.circle(self.screen, color, point, max(1, round(scale * (1.2 + index * .24))))
        self.screen.blit(crystal, crystal.get_rect(center=position))
        if bright:
            pg.draw.circle(self.screen, color, position, round(23 * scale), max(1, round(scale)))

    def draw_hud(self):
        """Fixed columns share one text baseline, regardless of animated values."""
        self.panel(pg.Rect(theme.HUD_RECT), theme.HUD_FILL)
        self.label("ELEMENTAL CITADEL", (49, 29), theme.TYPE_XXL, theme.UI_SECTION, "title")
        preparing = self.state is State.BUILD or (
            self.state is State.PAUSE and self.resume_state is State.BUILD)
        phase = "ПОДГОТОВКА" if preparing else "БОЙ"
        if self.perk_list or self.state is State.PAUSE:
            phase = "ПАУЗА"
        pg.draw.circle(self.screen, MINT, (54, 71), 4)
        self.label(phase, (66, 62), theme.TYPE_XS, MINT, "caps")
        level = self.level
        if level < len(LEVELS):
            base, goal = LEVELS[level-1][0], LEVELS[level][0]
            progress = (self.xp-base)/(goal-base)
            value = f"{self.xp}/{goal}"
        else:
            progress, value = 1., "Макс."
        self.label(f"Ур. {level}", (182, 61), theme.TYPE_XS, GOLD, "bold")
        caption = self._caption(value, theme.TYPE_XS, "numeric", TEXT)
        self.screen.blit(caption, caption.get_rect(topright=(287,61)))
        track = pg.Rect(theme.XP_TRACK)
        pg.draw.rect(self.screen, theme.SLOT_ETCH, track, border_radius=2)
        track.width = round(track.width*progress)
        pg.draw.rect(self.screen, GOLD, track, border_radius=2)
        gold = theme.blend(GOLD, RED, self.ui.flash_amount("gold"))
        metrics = (
            ("throne", "ТРОН", f"{self.throne.hp}/{self.throne.max_hp}", MINT),
            ("gold", "ЗОЛОТО", f"{round(self.ui.gold)} G", gold),
            ("mine", "ШАХТЫ", str(self.mine_count), theme.UI_VALUE),
            ("wave", "ВОЛНА", str(self.wave) if self.endless else f"{self.wave}/{MAX_WAVE}", theme.UI_VALUE),
            ("score", "ОЧКИ", str(round(self.ui.score)), theme.UI_VALUE),
        )
        for index, (icon, name, value, color) in enumerate(metrics):
            left = theme.HUD_COLUMNS[index]
            x = left + theme.HUD_VALUE_OFFSET
            pg.draw.line(self.screen, theme.HUD_RULE, (left, 33), (left, 81))
            self.label(name, (x, theme.HUD_LABEL_Y), theme.TYPE_XS, MUTED, "caps")
            pulse = self.ui.hud_pulse(icon)
            if icon == "gold":
                pulse = max(pulse, self.mines.pulse())
            lift = round(theme.HUD_PULSE_LIFT * pulse)
            self.draw_glyph(icon, (left+theme.HUD_ICON_OFFSET, theme.HUD_ICON_Y-lift),
                            theme.HUD_ICON + lift)
            width = theme.HUD_COLUMNS[index+1]-x-8
            size = theme.TYPE_HUD
            while size > theme.TYPE_XS and self.font(size, "metric").size(value)[0]+1 > width:
                size -= 1
            y = theme.HUD_BASELINE-self.font(size, "metric").get_ascent()-lift
            self.label(value, (x, y), size, theme.blend(color, theme.UI_SECTION, .32*pulse), "metric")
        self.button(SPEED, f"{self.speed}×", active=self.speed != SPEEDS[0])
        ink, shift = self.button_surface(PAUSE, "secondary", True)
        for dx in (-7, 2):
            pg.draw.rect(self.screen, ink, (PAUSE.centerx+dx, PAUSE.centery-9+shift, 5, 18),
                         border_radius=theme.BUTTON_RADIUS)

    def draw_battle(self, *, coins=True) -> None:
        """Compose the HUD, large map, inspector and control strip."""
        self.draw_hud()
        self.draw_map()
        self.draw_entrance_panel(INSPECTOR, self.draw_inspector, (22, 0))
        self.draw_entrance_panel(CONTROLS, self.draw_controls, (0, 19))
        if coins:
            self.sales.flights(self,self.screen)
            self.enemy_visuals.draw_coins(self.screen)
        boss = self.leader()
        if self.discovery and self.state is State.BUILD and not (self.preview_open or self.window or self.perk_list or self.drafting() or self.reward_pending):
            book.reveal(self,*self.discovery)
        if self.preview_open:
            atlas_ui.dialog(self,FIELD)
        elif self.window:
            trade.show(self,FIELD)
        elif self.perk_list or self.drafting():
            cards.show(self,FIELD)
        elif self.reward_pending and self.state is State.BUILD:
            arena.rewards(self, FIELD)
        elif boss:
            arena.leader(self, boss, FIELD)
        elif self.level_time:
            self.draw_level_banner()
        elif self.state is State.COMBAT:
            self.draw_wave_banner()

    def draw_lock(self, center):
        x, y = map(int, center)
        pg.draw.rect(self.screen, MUTED, (x-6, y-10, 12, 15), 2, border_radius=6)
        pg.draw.rect(self.screen, MUTED, (x-9, y-3, 18, 13), border_radius=3)
        pg.draw.circle(self.screen, BG, (x, y+3), 2)

    def unlock_color(self):
        phase = self.level_time / theme.LEVEL_SECONDS
        return theme.blend(MINT, GOLD, math.sin(math.pi*theme.LEVEL_PULSES*phase)**2)

    def draw_level_banner(self):
        t = min(self.level_time, theme.LEVEL_SECONDS-self.level_time)
        opacity = ease_out(min(1., t/theme.LEVEL_FADE))
        layer = self.ui.layer(self.screen.get_size(), panel=False)
        box = pg.Rect(0, 0, 358, 68)
        box.midtop = (FIELD.centerx, BATTLE_GRID.top+round(theme.LEVEL_SLIDE*(1-opacity)))
        if box.collidepoint(self.pointer_position()):
            return
        layer.fill((0,0,0,0), box)
        pg.draw.rect(layer, theme.UI_BANNER_FILL, box, border_radius=theme.PANEL_RADIUS)
        pg.draw.rect(layer, GOLD, box, 1, border_radius=theme.PANEL_RADIUS)
        title = self._caption(f"Уровень {self.level}", theme.TYPE_XL, "bold", GOLD)
        detail = self._caption(f"Открыт слот {self.inventory.capacity}  ·  Площадок: {LEVELS[self.level-1][2]}",
                               theme.TYPE_SM, "body", TEXT)
        layer.blit(title, title.get_rect(center=(box.centerx, box.y+21)))
        layer.blit(detail, detail.get_rect(center=(box.centerx, box.y+46)))
        layer.set_alpha(round(255*opacity))
        self.screen.blit(layer, box, box)
        layer.set_alpha(255)

    def draw_glyph(self, name: str, point: tuple[int, int], size: int) -> None:
        """Draw a named HUD symbol anchored by its center."""
        glyph = self.art.glyph(name, size)
        self.screen.blit(glyph, glyph.get_rect(center=point))

    def draw_entrance_panel(self, area: pg.Rect, painter: Callable[[], None],
                            slide: tuple[int, int], clock: float | None = None) -> None:
        """Ease a HUD panel into its fixed input bounds at the start of a run."""
        progress = ease_out(self.ui.clock / theme.UI_ENTRANCE_SECONDS if clock is None else clock)
        if progress >= 1.:
            painter()
            return
        original = self.screen
        layer = self.ui.layer(original.get_size(), panel=True)
        crop = area.inflate(8, 12).clip(original.get_rect())
        layer.set_clip(None)
        layer.fill((0, 0, 0, 0), crop)
        self.screen = layer
        try:
            painter()
        finally:
            self.screen = original
        layer.set_alpha(round(255 * progress))
        offset = tuple(round(distance * (1 - progress)) for distance in slide)
        original.blit(layer, crop.move(offset), crop)

    def field_banner(self, text, right=False):
        """Pin both captions to the unused margin above the first tile row."""
        pad = theme.FIELD_BANNER_PADDING
        glyph = self._caption(text, theme.TYPE_SM if right else theme.TYPE_MD,
                              "bold", theme.UI_DESCRIPTION if right else theme.UI_SECTION)
        box = pg.Rect(0, FIELD.top+3, glyph.get_width()+2*pad+24, theme.FIELD_BANNER_HEIGHT)
        if right:
            box.right = FIELD.right-16
        else:
            box.left = FIELD.left+16
        pg.draw.rect(self.screen, theme.FIELD_BANNER_FILL, box, border_radius=theme.BUTTON_RADIUS)
        pg.draw.rect(self.screen, theme.FIELD_BANNER_LINE, box, 1, border_radius=theme.BUTTON_RADIUS)
        if right:
            self.draw_glyph("wave", (box.x+19, box.centery), 20)
        else:
            x,y = box.x+19, box.centery
            pg.draw.polygon(self.screen, MINT, [(x-10,y+5),(x-3,y-6),(x+1,y),(x+5,y-4),(x+10,y+5)])
            pg.draw.polygon(self.screen, theme.FIELD_BANNER_FILL, [(x-6,y+5),(x-3,y),(x,y+5)])
        self.screen.blit(glyph, glyph.get_rect(midleft=(box.x+pad+24, box.centery)))
        return box

    def draw_map(self) -> None:
        """Draw interactive placement pads, enemies, defenders and projectiles."""
        self.screen.blit(self.field_surface, FIELD)
        pg.draw.rect(self.screen, LINE, FIELD, 1)
        if not self.leader():
            self.button(cards.LIST,f"Перки · {sum(self.perks.stacks.values())}  [P]",size=theme.TYPE_XS)
            if self.state is State.BUILD:
                self.button(trade.TRADE,"Торговец",size=theme.TYPE_XS)
                self.button(trade.CONTRACT,f"Контракт +{shop.bounty(self.wave+1)} G",active=self.market.contract,primary=self.market.contract,size=theme.TYPE_XS)
                arena.center(self,f"Банк +{shop.interest(self.economy.gold)} G",trade.BANK.center,theme.TYPE_XS,GOLD)
            else:
                self.field_banner("Бесконечные волны" if self.endless else self.stage.name)
        if not self.leader():
            if self.state is State.BUILD:
                self.button(atlas_ui.PREVIEW, f"Состав волны {self.wave+1}", size=theme.TYPE_SM)
            else:
                self.field_banner(f"Противников на волне: {len(self.enemies)+len(self.queue)}", right=True)
        drag = self.ui.drag
        pointer = drag.position if drag and drag.active else self.pointer_position()
        cursor = self.cell_at(pointer)
        placing = self.state is State.BUILD and (
            bool(self.building) or self.selected_slot is not None or bool(drag and drag.active and isinstance(drag.index,int))
        )
        grid = BATTLE_GRID.copy()
        self.screen.set_clip(grid)
        self.scenery.ambient(self.screen, FIELD, self.scenery_clock)
        slot = drag.index if drag and drag.active else self.selected_slot
        preview = self.inventory.slots[slot] if placing and slot is not None else None
        if preview and not self.locked_cell(cursor) and not self.board.placement_error(cursor):
            self.fighter_visuals.draw_range(self.screen, tile_center(cursor), preview.radius, .85)
        else:
            focused = self.defenses.get(self.fighter_visuals.focus)
            if focused is not None and focused.unit is not None:
                self.fighter_visuals.draw_range(self.screen, focused.pos, focused.unit.radius)
                self.workshop.range_preview(self,focused)
        for cell in self.stage.slots:
            center = tile_center(cell)
            if self.locked_cell(cell):
                pg.draw.circle(self.screen, theme.PAD_SHADOW, center, 21)
                pg.draw.circle(self.screen, theme.SLOT_RECESS, center, 19)
                pg.draw.circle(self.screen, theme.SLOT_DASH, center, 19, 1)
                self.draw_lock(center)
                continue
            if self.level_time and self.cell_levels[cell] == self.level and cell not in self.defenses:
                pg.draw.circle(self.screen, self.unlock_color(), center, 27, 3)
            platform = self.scenery.sprite("platform", 50)
            if platform is not None:
                self.draw_platform(center, platform, cell, cursor, placing and self.building != "mine")
                continue
            pad = pg.Rect(center.x - 24, center.y - 20, 48, 41)
            shadow = pad.move(0, 4)
            pg.draw.rect(self.screen, theme.PAD_SHADOW, shadow, border_radius=theme.SLOT_RADIUS)
            occupied = cell in self.defenses
            fill = theme.PAD_AVAILABLE if placing and self.building != "mine" and not occupied else theme.PAD_FILL
            outline = MINT if placing and self.building != "mine" and cursor == cell and not occupied else theme.PAD_BORDER
            if self.selected_cell == cell:
                outline = GOLD
            pg.draw.rect(self.screen, fill, pad, border_radius=theme.SLOT_RADIUS)
            pg.draw.rect(self.screen, outline, pad, 2 if cursor == cell else 1,
                         border_radius=theme.SLOT_RADIUS)
            if not occupied:
                pg.draw.line(self.screen, theme.PAD_MARK, center - V(5, 0), center + V(5, 0))
                pg.draw.line(self.screen, theme.PAD_MARK, center - V(0, 5), center + V(0, 5))
        if preview and not self.locked_cell(cursor) and not self.board.placement_error(cursor):
            point = tile_center(cursor)
            sprite = self.art.portrait(preview, theme.FIGHTER_SIZE_BY_RANK[preview.stars-1]).copy()
            sprite.set_alpha(theme.CARD_GHOST_ALPHA)
            self.screen.blit(sprite, sprite.get_rect(center=point-V(0, 5)))
            self.draw_rank(point+V(0, 20), preview.stars, 3)
        if placing and self.building == "barracks" and self.garrison.house:
            for cell in self.stage.slots:
                if not self.board.placement_error(cell):
                    ghost = self.garrison.ghosts[int(cursor == cell)]
                    base = tile_center(cell)+V(0, theme.BARRACKS_BASE)
                    self.screen.blit(ghost, ghost.get_rect(midbottom=base))
        mining = placing and self.building == "mine"
        for cell in self.stage.ore:
            if cell in self.defenses:
                continue
            point = tile_center(cell)
            pg.draw.circle(self.screen, theme.PAD_SHADOW, point, theme.ORE_RADIUS)
            pg.draw.circle(self.screen, GOLD, point, theme.ORE_RADIUS, 2 if cursor == cell else 1)
            self.draw_glyph("gold", tuple(point), 26)
            if mining and self.mines.house:
                ghost = self.mines.ghosts[int(cursor == cell)]
                self.screen.blit(ghost, ghost.get_rect(midbottom=point+V(0, theme.MINE_BASE)))
        if placing and grid.collidepoint(pointer) and cursor not in (self.stage.ore if mining else self.stage.slots):
            invalid = pg.Rect(0, 0, TILE - 5, TILE - 5)
            invalid.center = tile_center(cursor)
            pg.draw.rect(self.screen, RED, invalid, 2, border_radius=theme.SLOT_RADIUS)
        if self.stage.gate:
            x,y = self.gate_button.center
            direction = 1 if self.gate else -1
            for offset in (30,42):
                tip = y + direction*offset
                pg.draw.lines(self.screen,GOLD,False,[(x-8,tip-direction*6),(x,tip),(x+8,tip-direction*6)],4)
            self.button(self.gate_button, "Вниз" if self.gate else "Вверх", primary=True,
                        enabled=self.state is State.BUILD, size=theme.TYPE_SM)
        self.draw_throne(self.route[-1] + V(0, -3))
        if self.throne.shield:
            pg.draw.circle(self.screen, MINT, self.route[-1], 24, 1)
        for defense in self.defenses.values():
            self.draw_defense(defense)
            disabled = (defense.mine or defense).disabled
            if defense.mine and defense.mine.boost_left and not disabled:
                radius=round(theme.MINE_WIDTH/2+math.sin(self.scenery_clock*theme.BOOST_RATE)*2)
                pg.draw.circle(self.screen,GOLD,defense.pos,radius,2)
                self.label("×2",tuple(defense.pos+V(-21,7)),theme.TYPE_SM,GOLD,"bold",outline=True)
            if disabled:
                x, y = defense.pos
                pg.draw.circle(self.screen, BG, (x,y-19), 15)
                pg.draw.circle(self.screen, RED, (x,y-19), 15, 2)
                pg.draw.line(self.screen, RED, (x-6,y-19), (x+6,y-19), 4)
                self.label(f"{math.ceil(disabled)} с", (int(x)-12,int(y)), theme.TYPE_XS, RED, "bold", outline=True)
        if placing and self.building == "barracks":
            for defense in self.defenses.values():
                if defense.kind == "barracks" and defense.level == 1:
                    x, y = defense.pos
                    pg.draw.circle(self.screen, BG, (x+19,y-15), 12)
                    pg.draw.circle(self.screen, GOLD, (x+19,y-15), 12, 2)
                    self.label("II", (x+15,y-24), theme.TYPE_XS, GOLD, "bold")
                    if cursor == defense.cell:
                        pg.draw.circle(self.screen, GOLD, defense.pos, 31, 2)
        self.mines.draw_dust(self.screen)
        self.garrison.particles(self.screen)
        house = self.inspected_house()
        if house:
            if self.rally_mode:
                pg.draw.circle(self.screen, MINT, house.pos, cfg.RALLY_RANGE, 2)
                point = chosen_point(house.pos, pointer, self.guard_path(house,pointer))
                if point is not None:
                    pg.draw.circle(self.screen, GOLD, point, 13, 2)
            self.draw_rally(formation(house.pos, house.rally_point, 0, self.guard_path(house)))
        for other in self.defenses.values():
            if other is not house and other.rally_point is not None:
                self.draw_rally(other.rally_point)
        self.anim.deaths(self.screen)
        for enemy in self.enemies:
            self.draw_enemy(enemy)
        if self.guards_active():
            for defense in self.defenses.values():
                for post in defense.posts:
                    guard = post.soldier
                    if guard and guard.hp > 0:
                        self.garrison.guard(self.screen, guard, Soldier.hp, self.route[-1],self.anim)
        for bolt in self.projectiles:
            self.combat_vfx.draw_bolt(self.screen, bolt.unit, bolt.pos,
                                      bolt.target.pos, strong=bolt.ultimate)
        self.combat_vfx.draw_world(self.screen)
        for pulse in self.pulses:
            pg.draw.circle(self.screen, pulse.color, pulse.pos, int(7 + (.36 - pulse.life) * 50), 1)
        self.enemy_visuals.draw_world(self.screen, self.font)
        self.combat_vfx.shake_map(self.screen, grid, self.field_surface, FIELD.topleft)
        if self.market.meteor:
            target=V(self.market.meteor)
            offset=V(theme.METEOR_OFFSET)
            head=target+offset*(self.market.fall/shop.METEOR_FALL)
            pg.draw.circle(self.screen,GOLD,target,shop.SPELLS[0][4],2)
            pg.draw.line(self.screen,RED,head,head+offset*.32,10)
            pg.draw.line(self.screen,GOLD,head,head+offset*.24,5)
            self.draw_glyph("fire",head,theme.METEOR_SIZE)
        if self.aim is not None and BATTLE_GRID.collidepoint(pointer):
            pg.draw.circle(self.screen,COLORS[shop.SPELL_COLORS[self.aim]],pointer,shop.SPELLS[self.aim][4],3)
        self.screen.set_clip(None)

    def draw_platform(self, center: V, platform: pg.Surface, cell: Cell,
                      cursor: Cell, placing: bool) -> None:
        """Distinguish selected, allowed and blocked platforms without changing hitboxes."""
        rect = platform.get_rect(center=center)
        self.screen.blit(platform, rect)
        occupied = cell in self.defenses
        if self.selected_cell == cell and not placing:
            outline = GOLD
        elif placing and cursor == cell and occupied:
            outline = RED
        elif placing and not occupied:
            phase = self.scenery_clock * math.tau / theme.PLATFORM_PULSE_SECONDS
            weight = (.5 + math.sin(phase) * .5) if cursor == cell else .25
            outline = theme.blend(theme.PLATFORM_VALID, theme.PLATFORM_HOVER, weight)
        elif cursor == cell:
            outline = theme.PLATFORM_IDLE
        else:
            return
        pg.draw.ellipse(self.screen, outline, rect.inflate(4, 4), 2 if cursor == cell else 1)

    def draw_defense(self, defense: Defense) -> None:
        """Draw a tower or economic building and its visible state."""
        center = defense.pos
        if defense.unit is not None:
            unit = defense.unit
            drag=self.ui.drag
            if drag and drag.active and drag.index==defense.cell:
                pg.draw.circle(self.screen,GOLD,center,26,2)
                portrait=self.art.portrait(unit,theme.FIGHTER_INVENTORY_SIZE)
                old_alpha=portrait.get_alpha()
                portrait.set_alpha(theme.SALE_ALPHA)
                self.screen.blit(portrait,portrait.get_rect(center=center))
                portrait.set_alpha(old_alpha)
                return
            pg.draw.ellipse(self.screen, theme.TOWER_SHADOW, (center.x - 21, center.y + 7, 42, 13))
            self.draw_fighter(unit, defense.cell, center - V(0, 5),
                              theme.FIGHTER_SIZE_BY_RANK[unit.stars - 1],
                              emphasis=self.fighter_visuals.focus_amount
                              if defense.cell == self.fighter_visuals.focus else 0.)
            self.draw_element_badge(unit.element, center + V(-17, 13), 9)
            if unit.partner is not None:
                self.draw_element_badge(unit.partner[0], center + V(17, 13), 9)
            self.draw_rank(center + V(0, 20), unit.stars, 3)
            self.workshop.badge(self,unit,center)
        elif defense.kind == "mine":
            if self.mines.house:
                clip = self.screen.get_clip()
                self.screen.set_clip(FIELD)
                self.mines.draw(self.screen, defense.cell, center, defense.level)
                badge = center + V(15, -20)
                pg.draw.circle(self.screen, BG, badge, 11)
                pg.draw.circle(self.screen, GOLD, badge, 11, 1)
                text = self._caption(str(defense.level), theme.TYPE_XS, "bold", GOLD)
                self.screen.blit(text, text.get_rect(center=badge))
                self.screen.set_clip(clip)
                return
            pg.draw.polygon(self.screen, theme.MINE_STONE, [
                center + V(-20, 13), center + V(-16, -7), center + V(-4, -15),
                center + V(15, -9), center + V(20, 13),
            ])
            pg.draw.rect(self.screen, theme.MINE_DOOR, (center.x - 9, center.y - 1, 18, 14))
            for delta in (V(-13, 12), V(-5, 15), V(10, 14)):
                pg.draw.circle(self.screen, GOLD, center + delta, 4)
        else:
            if self.garrison.house:
                self.garrison.draw(self.screen, defense)
                return
            pg.draw.rect(self.screen, theme.BARRACKS_STONE, (center.x - 17, center.y - 9, 34, 24))
            pg.draw.polygon(self.screen, theme.BARRACKS_ROOF, [
                center + V(-21, -7), center + V(0, -22), center + V(21, -7),
            ])
            pg.draw.rect(self.screen, theme.BARRACKS_DOOR, (center.x - 5, center.y, 10, 15))

    def draw_fighter(self, unit: ElementalInstance, anchor: Anchor, center: V,
                     base_size: int, *, emphasis: float = 0.) -> None:
        """Pose and render one painted fighter with rank and portal feedback."""
        size, offset = self.fighter_visuals.pose(anchor, base_size)
        pose = center + offset
        if unit.stars > 1:
            light = theme.FIGHTER_RANK_GLOW if unit.stars == 3 else unit_color(unit)
            halo = self.scenery.glow(light, base_size + 12)
            self.screen.blit(halo, halo.get_rect(center=pose))
        self.fighter_visuals.draw_arrival(self.screen, anchor, center, base_size)
        if emphasis > 0.:
            outline = self.art.portrait_outline(unit, size, unit_color(unit))
            outline.set_alpha(round(255 * emphasis))
            self.screen.blit(outline, outline.get_rect(center=pose))
        cue = self.fighter_visuals.arrivals.get(anchor)
        if (cue and cue.kind=="merge"
                and base_size==theme.FIGHTER_INVENTORY_SIZE
                and self.anim.merge(self.screen,pose.x,pose.y,self.fighter_visuals.progress(anchor),unit)):
            return
        if (base_size in theme.FIGHTER_SIZE_BY_RANK and isinstance(anchor,tuple)
                and (not cue or anchor in self.fighter_visuals.strikes)
                and self.anim.paint(self.screen,self.defenses.get(anchor),center.x,center.y+base_size/2,base_size)):
            self.fighter_visuals.rank_particles(self.screen, center, base_size, unit.stars)
            return
        portrait = self.fighter_visuals.stretch(anchor, self.art.portrait(unit, size))
        self.screen.blit(portrait, portrait.get_rect(center=pose))
        self.fighter_visuals.rank_particles(self.screen, pose, base_size, unit.stars)

    def draw_rank(self, center: V, stars: int, size: int) -> None:
        """Draw rank as a row of painted gold stars."""
        span = 2 * size + 2
        icon = self.art.glyph(theme.RANK_GLYPH, span)
        for index in range(stars):
            point = center + V((index - (stars - 1) / 2) * (span + 2), 0)
            self.screen.blit(icon, icon.get_rect(center=point))

    def draw_element_badge(self, element: int, center: V, size: int) -> None:
        """Draw one painted elemental symbol against a dark inset."""
        pg.draw.circle(self.screen, theme.GLYPH_INSET, center, size // 2 + 2)
        icon = self.art.glyph(theme.ELEMENT_GLYPHS[element], size)
        self.screen.blit(icon, icon.get_rect(center=center))

    def draw_enemy(self, enemy: Enemy) -> None:
        """Draw enemy silhouettes, health bars and status markers."""
        if enemy.hidden:
            return
        style = enemy.spec.kind
        if enemy.fire_ward:
            pg.draw.circle(self.screen, COLORS[stages.FIRE], enemy.pos, 22, 2)
        if enemy.casting == "silence" or enemy.aura_left:
            pg.draw.circle(self.screen, RED if enemy.casting == "silence" else GOLD, enemy.pos,
                           mode.LOCK_RANGE if enemy.casting == "silence" else mode.HASTE_RANGE, 2)
        if enemy.immunity is not None and style in mode.ROTATIONS:
            pg.draw.circle(self.screen, COLORS[enemy.immunity], enemy.pos, theme.ENEMY_SIZES[style]//2, 3)
        if "heal" in enemy.spec.abilities:
            aura = self.heal_aura
            self.screen.blit(aura, aura.get_rect(center=enemy.pos))
            pg.draw.circle(self.screen, MINT, enemy.pos, cfg.HEAL_RANGE, 1)
        size = theme.ENEMY_SIZES.get(style, 34)
        x, y = enemy.pos
        if enemy.taunted:
            self.label("!", (int(x)+size//2, int(y)-size), theme.TYPE_MD, GOLD, "bold", outline=True)
        shadow = self.enemy_visuals.shadow(size)
        self.screen.blit(shadow, shadow.get_rect(center=(x, y + size * .25)))
        motion=self.enemy_visuals.motion.get(enemy)
        base=y+(10 if style=="normal" else size*.25)
        if enemy.airborne:
            base-=theme.FLIGHT_HEIGHT
        animated=self.anim.paint(self.screen,enemy,x+(motion.recoil.x if motion else 0),
                                 base+(motion.recoil.y if motion else 0),size)
        if not animated:
            center, facing, lean, flash = self.enemy_visuals.pose(enemy)
        if enemy.airborne and not animated:
            center = center.copy()
            center.y -= theme.FLIGHT_HEIGHT + theme.FLIGHT_SWAY*math.sin(self.scenery_clock*theme.FLIGHT_RATE)
        if not animated:
            sprite = self.enemy_visuals.sprite(style, facing, lean, flash)
            if sprite is not None:
                self.screen.blit(sprite, sprite.get_rect(center=center))
            elif style in ("boss", "relic"):
                radius = size // 2
                sprite = self.art.sprite(7 if style == "boss" else 4, 2 * radius)
                self.screen.blit(sprite, sprite.get_rect(center=center))
            else:
                radius = size * .45
                cx, cy = center
                points = [(cx - radius, cy + 5), (cx - radius * .7, cy - radius * .55),
                          (cx, cy - radius), (cx + radius * .78, cy - radius * .55),
                          (cx + radius, cy + 5), (cx, cy + radius * .78)]
                color = theme.ENEMY_HIT_WHITE if flash == 2 else theme.ENEMY_FILL[style]
                pg.draw.polygon(self.screen, color, points)
                pg.draw.polygon(self.screen, theme.ENEMY_OUTLINE, points, 2)
                pg.draw.line(self.screen, theme.ENEMY_CORE, (cx - 4, cy - 1), (cx + 4, cy - 1), 2)
        ground = enemy.pos - V(0,theme.FLIGHT_HEIGHT) if enemy.airborne else enemy.pos
        self.enemy_visuals.hp_bar(self.screen, enemy, ground, size)
        if style in cfg.SPECIALISTS and style != "fragment":
            mark = ground + V(size//2+5, -size//2)
            pg.draw.circle(self.screen, BG, mark, 10)
            pg.draw.circle(self.screen, theme.ENEMY_FILL[style], mark, 10, 1)
            if enemy.immunity is not None:
                self.draw_glyph("shield", mark, 16)
                pg.draw.circle(self.screen, COLORS[enemy.immunity], mark, 5)
            elif style == "thief":
                self.draw_glyph("gold", mark, 15)
            else:
                symbol = {"saboteur":"!", "splitter":"2", "healer":"+", "flyer":"↑", "digger":"↓", "fragment":"·"}[style]
                label = self._caption(symbol, theme.TYPE_XS, "bold", TEXT)
                self.screen.blit(label,label.get_rect(center=mark))
        for offset, time, color in ((-7, enemy.slow, COLORS[2]), (0, enemy.burn, COLORS[1]),
                                    (7, enemy.stun, GOLD)):
            if time > 0:
                pg.draw.circle(self.screen, color, (x + offset, y + size * .41), 2)

    def can_upgrade_barracks(self):
        return any(d.kind == "barracks" and d.level == 1 for d in self.defenses.values())

    def platform_space(self):
        return any(not self.board.placement_error(cell) for cell in self.stage.slots)

    def inspected_mine(self):
        defense = self.inspection()[2]
        return defense.mine if defense else None

    def mine_space(self):
        return any(cell not in self.defenses for cell in self.stage.ore)

    def mine_status(self):
        if self.state is not State.BUILD:
            return "Стройка между волнами"
        if not self.mine_space():
            return "Все жилы заняты"
        if self.economy.gold < MINE_PRICE:
            return f"Не хватает {MINE_PRICE-self.economy.gold}G"
        return ""

    def inspector_bar(self, x, y, width, fraction, color):
        track = pg.Rect(x, y, width, theme.INSPECTOR_BAR_HEIGHT)
        pg.draw.rect(self.screen, theme.INSPECTOR_TRACK, track, border_radius=4)
        track.width = round(width*max(0., min(1., fraction)))
        if track.width:
            pg.draw.rect(self.screen, color, track, border_radius=4)

    def inspector_value(self, value, right, y, color=theme.UI_VALUE, size=theme.TYPE_MD):
        tag = self._caption(value, size, "numeric", color)
        self.screen.blit(tag, tag.get_rect(topright=(right, y)))

    def inspector_text(self, text, y, size=theme.TYPE_MD):
        """Wrap and highlight against the actual font advances, including punctuation."""
        x = 926
        gap = self.font(size).size(" ")[0]
        words = text.split()
        for i, word in enumerate(words):
            if not word:
                continue
            if i+1 < len(words):
                pair = word+" "+words[i+1]
                if word.isdigit() or pair.lower().strip(".,:;!") in theme.INSPECTOR_KEYWORDS:
                    word = pair
                    words[i+1] = ""
            key = word.strip(".,:;!")
            marked = key.lower() in theme.INSPECTOR_KEYWORDS or any(c.isdigit() for c in key)
            token = self._caption(word, size, "bold" if marked else "body",
                                  theme.INSPECTOR_EMPHASIS if marked else theme.UI_DESCRIPTION)
            if x+token.get_width() > 1228:
                x = 926
                y += round(size*theme.TYPE_LEADING)
            self.screen.blit(token, (x, y))
            x += token.get_width()+gap
        return y+round(size*theme.TYPE_LEADING)

    def mine_income(self, mine):
        """Expected output for a complete cycle at the current production rate."""
        amount,period,capacity = mine.tier
        if mine.boost_left and not mine.disabled:
            amount = min(capacity,amount*mine.multiplier)
        amount *= 1+self.perks.values.get("mine",0)
        return f"{amount:g} G за {period:g} с".replace(".",",")

    def draw_mine_panel(self, defense):
        if self.mines.portrait:
            self.screen.blit(self.mines.portrait, (922, 169))
        else:
            self.draw_glyph("mine", (966, 221), 48)
        mine = defense.mine
        _, period, capacity = mine.tier
        self.label(f"Шахта · ур. {mine.level}", (1030, 179), theme.TYPE_XL, GOLD, "title")
        self.label("В среднем " + self.mine_income(mine), (1030, 215), theme.TYPE_SM, TEXT)
        self.label(f"Вагонетка: {int(mine.stock)} / {capacity} G", (1030, 241), theme.TYPE_SM, MUTED)
        pg.draw.line(self.screen, LINE, (925, 279), (1228, 279))
        self.draw_glyph("gold", (939, 302), 24)
        self.label("За текущую волну" if self.guards_active() else "За прошлую волну", (960,292), theme.TYPE_MD, TEXT)
        self.inspector_value(f"+{mine.earned} G", 1226, 292, GOLD, theme.TYPE_LG)
        remaining = math.ceil((period-mine.elapsed)*10)/10
        self.label("До выплаты" if self.guards_active() else "Добыча на паузе", (926, 327), theme.TYPE_MD, TEXT, "bold")
        self.inspector_value(f"{remaining:.1f} с".replace(".", ","), 1226, 327, MINT)
        self.inspector_bar(926, 355, 300, mine.elapsed/period, GOLD)
        if self.guards_active():
            detail = f"Двойная добыча · риск сбоя {shop.risk(self.enemies):.0%}"
            if mine.boost_left:
                detail = f"Добыча ×2 · ещё {math.ceil(mine.boost_left)} с"
            self.label(detail,(926,379),theme.TYPE_SM,GOLD)
            wait = max(mine.boost_cd,mine.disabled)
            self.button(MINE_UP,f"Откат · {math.ceil(wait)} с" if wait else "Овердрайв",enabled=not wait)
            return
        cost = mine.upgrade_cost
        detail = "Достигнут максимальный уровень"
        if cost is not None:
            a, p, cap = MINE_TIERS[mine.level]
            output = f"{a*(1+self.perks.values.get('mine',0)):g}".replace(".",",")
            detail = f"Далее: {output} G за {p} с · вместимость {cap} G"
        self.label(detail, (926,379), theme.TYPE_SM, MUTED)
        caption = ("Максимум" if cost is None else "Между волнами" if self.state != State.BUILD
                   else "Не хватает золота" if self.economy.gold < cost else "Улучшить шахту")
        self.purchase_button(MINE_UP, caption, self.mines.icon or "mine", cost, "mine_up")

    def guards_active(self):
        return self.state is State.COMBAT or (
            self.state is State.PAUSE and self.resume_state is State.COMBAT)

    def draw_rally(self, point):
        x, y = map(int, point)
        sway = round(theme.FLAG_SWAY*math.sin(self.scenery_clock*theme.BARRACKS_FLAG_RATE))
        pg.draw.ellipse(self.screen, GOLD, (x-10,y-4,20,8), 2)
        pg.draw.line(self.screen, BG, (x,y), (x,y-34), 4)
        pg.draw.line(self.screen, GOLD, (x,y), (x,y-34), 2)
        flag = [(x,y-33),(x+21,y-30+sway),(x+15,y-25+sway),(x+21,y-19+sway),(x,y-21)]
        pg.draw.polygon(self.screen, theme.BARRACKS_BLUE, flag)
        pg.draw.polygon(self.screen, GOLD, flag, 1)

    def guard_status(self, defense, duration=GUARD_RETURN):
        if not self.guards_active():
            return "Готов к выходу", f"{Soldier.hp} HP", 1., MINT
        guard = defense.soldier
        if not guard or guard.hp <= 0:
            remaining = max(0., defense.cooldown)
            timer = f"{math.ceil(remaining*10)/10:.1f} с".replace(".", ",")
            return "Возвращение", timer, 1-remaining/(duration*(1+self.perks.values.get("return",0))), GOLD
        label = "На посту"
        if guard.target:
            label = "В бою" if guard.pos.distance_to(guard.target.pos) <= cfg.GUARD_REACH else "Перехват"
        if not guard.target and guard.pos.distance_to(guard.rally) > 1:
            label = "Идёт к дороге"
        return label, f"{math.ceil(guard.hp)} / {Soldier.hp} HP", guard.hp/Soldier.hp, MINT

    def draw_barracks_panel(self, defense):
        level = defense.level
        if self.garrison.portrait:
            self.screen.blit(self.garrison.portrait, (919, 171))
        self.label("Казармы · " + ("II" if level == 2 else "I"), (1043, 181), theme.TYPE_XL, GOLD, "title")
        self.label("Два рыцаря" if level == 2 else "Один рыцарь", (1044, 213), theme.TYPE_MD, TEXT, "bold")
        self.button(RALLY, "Выберите дорогу" if self.rally_mode else "Точка сбора", active=self.rally_mode, size=theme.TYPE_SM)
        for i, post in enumerate(defense.posts):
            y = REVIVE[i].top
            status, value, fraction, color = self.guard_status(post, defense.return_time)
            down = self.guards_active() and self.fallen(post)
            guard = post.soldier
            if self.garrison.knight_icon:
                self.screen.blit(self.garrison.knight_icon, (924, y))
            if down:
                self.label(f"{i+1}. Возврат · {value}", (966,y), theme.TYPE_XS, GOLD, "bold")
                rect = REVIVE[i]
                ink, dy = self.button_surface(rect, "secondary", self.available(rect), warning="revive")
                self.label(f"Вернуть {cfg.GUARD_REVIVE} G", (rect.x+9,y+7+dy), theme.TYPE_XS, ink, "bold")
            else:
                self.label(f"{i+1}. {status}", (966,y), theme.TYPE_XS, TEXT, "bold")
                if self.guards_active() and guard and guard.barrier > 0:
                    value += f" +{math.ceil(guard.barrier)}"
                self.inspector_value(value, 1227, y, color, theme.TYPE_XS)
            self.inspector_bar(966, y+23, 135 if down else 261, self.ui.health.get((defense.cell,i), fraction), color)
        if level == 1:
            self.label(f"Второй рыцарь: ещё казармы за {BARRACKS_PRICE} G", (926,334), theme.TYPE_XS, MUTED)
        for rect, (key, (name, cost, _)) in zip(TRAIN, cfg.GUARD_TRAINING.items()):
            owned = key in defense.training
            ink, dy = self.button_surface(rect, "secondary", self.available(rect), warning=key)
            tone = MINT if owned else GOLD if self.economy.gold >= cost else RED
            self.label(name, (rect.x+6, rect.y+11+dy), theme.TYPE_XS, MINT if owned else ink, "bold")
            if owned:
                self.draw_glyph("shield", (rect.right-16, rect.centery+dy), 19)
            else:
                self.inspector_value(f"{cost} G", rect.right-6, rect.y+11+dy, tone, theme.TYPE_XS)

    def draw_unit_panel(self, unit, anchor):
        rarity, accent = self.card_type(unit)
        box = pg.Rect(925, 175, 88, 96)
        pg.draw.rect(self.screen, theme.CARD_BACK, box, border_radius=theme.SLOT_RADIUS)
        halo = self.scenery.glow(accent, 106)
        self.screen.blit(halo, halo.get_rect(center=box.center))
        pg.draw.rect(self.screen, accent, box, 2, border_radius=theme.SLOT_RADIUS)
        clip = self.screen.get_clip()
        self.screen.set_clip(clip.clip(box.inflate(10, 16)))
        self.draw_fighter(unit, anchor, V(969, 214), theme.FIGHTER_INSPECTOR_SIZE)
        self.screen.set_clip(clip)
        self.draw_rank(V(969, 259), unit.stars, 4)
        self.draw_element_badge(unit.element, V(938, 256), 15)
        if unit.partner:
            self.draw_element_badge(unit.partner[0], V(1000, 256), 15)
        if unit.third:
            self.draw_element_badge(unit.third[0], V(938, 181), 15)
        size = theme.TYPE_XL
        while size > theme.TYPE_SM and len(self.wrapped_lines(unit.name, size, 201, "title")) > 2:
            size -= 1
        lines = self.wrapped_lines(unit.name, size, 201, "title")
        y = 173 if len(lines) > 1 else 183
        for line in lines:
            self.label(line, (1026, y), size, theme.UI_ENTITY, "title")
            y += round(size*theme.INSPECTOR_NAME_LEADING)
        kind = rarity if unit.partner else f"{rarity} · {ELEMENTS[unit.element]}"
        self.label(kind, (1027, y+3), theme.TYPE_SM, accent, "bold")
        role = "Атакующий" if unit.role == "damage" else ROLE_NAMES[unit.role]
        self.label(role, (1027, y+24), theme.TYPE_SM, MUTED)
        self.workshop.branches(self,unit,anchor)

    @staticmethod
    def passive_strength(unit):
        value = up.strength(unit)
        action = unit.passive.action
        if action == "hit":
            return f"{value:.0%} урона"
        suffix = {"stun": "с", "slow": "с", "mud": "с", "burn": "урона/с", "shield": "щита"}.get(action, "ОЗ")
        return f"{value:g} {suffix}".replace(".", ",")

    def branch_values(self, unit):
        return (str(self.shown_damage(unit)), str(unit.radius),
                f"{1/self.interval(unit):.2f}/с".replace(".", ","),
                self.passive_strength(unit) if unit.partner else "",
                f"Каждый {up.TRIGGERS[unit.ranks[4]]}-й выстрел")

    def draw_throne_card(self):
        rect = pg.Rect(theme.INSPECTOR_THRONE)
        pg.draw.rect(self.screen, theme.INSPECTOR_INSET, rect, border_radius=theme.SLOT_RADIUS)
        pg.draw.rect(self.screen, LINE, rect, 1, border_radius=theme.SLOT_RADIUS)
        self.draw_glyph("throne", (947, 501), 27)
        self.label(f"Трон · ур. {self.throne.level}", (967, 490), theme.TYPE_LG, TEXT, "bold")
        self.draw_glyph("shield", (1115, 501), 21)
        self.label(f"Щит {self.throne.shield} HP", (1132, 492), theme.TYPE_SM, MUTED)
        self.inspector_bar(940, 529, 179, self.ui.health["throne"], MINT)
        self.inspector_value(f"{self.throne.hp}/{self.throne.max_hp} HP", 1215, 522, MINT)

    def draw_inspector(self) -> None:
        """Render selected units and persistent build controls."""
        self.panel(INSPECTOR)
        if self.sales.pending:
            self.sales.dialog(self)
            return
        if self.workshop.pending:
            self.workshop.dialog(self)
            return
        unit, anchor, defense = self.inspection()
        cue = self.fighter_visuals.arrivals.get(anchor)
        title = {"summon": "Новый боец", "merge": "Слияние"}.get(cue.kind if cue else "", "Инспектор")
        self.label(title, (926, 126), theme.TYPE_SECTION, theme.UI_SECTION, "title")
        count = len(self.garrison.sites)
        status = (defense.mine or defense) if defense else self.inventory.combat.get(anchor)
        if status and status.disabled:
            timer = math.ceil(status.disabled)
            self.inspector_value(f"Отключено · {timer} с", 1227, 132, RED, theme.TYPE_XS)
        elif count:
            if self.garrison.icon:
                self.screen.blit(self.garrison.icon, (1108, 129))
            self.label(f"Казармы: {count}", (1140, 132), theme.TYPE_XS, MUTED, "bold")
        pg.draw.line(self.screen, LINE, (926, 163), (1228, 163))
        if self.state is not State.GAME_OVER: self.album.notify(self)
        if self.guide.active and (self.window=="shop" or self.drafting() or
                                  (unit is None and defense is None and not self.reward_pending)):
            self.guide.draw(self)
        elif unit is not None and anchor is not None:
            self.draw_unit_panel(unit, anchor)
        elif defense and defense.kind == "mine":
            self.draw_mine_panel(defense)
        elif defense:
            self.draw_barracks_panel(defense)
        elif self.state is State.BUILD:
            atlas_ui.compact(self)
        else:
            self.label(f"Волна {self.wave}  ·  {self.stage.name}",(926,181),theme.TYPE_LG,GOLD,"bold")
            self.label(f"На поле {len(self.enemies)}   ·   В пути {len(self.queue)}",(926,213),theme.TYPE_MD,TEXT)
            atlas_ui.modifier(self,926,250,300)
            self.label("Способности цитадели",(926,336),theme.TYPE_MD,MINT,"bold")
            for i,((name,icon,level,*_),wait) in enumerate(zip(shop.SPELLS,self.market.cooldowns)):
                y=369+i*31
                self.draw_glyph(icon,(939,y+9),21)
                self.label(f"{'ZXC'[i]}  ·  {name}",(960,y),theme.TYPE_SM,TEXT)
                status = f"Ур. {level}" if self.level<level else f"{math.ceil(wait)} с" if wait else "Готово"
                self.inspector_value(status,1227,y,MINT if status=="Готово" else MUTED,theme.TYPE_SM)
        alpha, offset = self.ui.inspector_pose()
        if alpha < 255:
            region = pg.Rect(theme.INSPECTOR_BODY)
            layer = self.ui.inspector_layer
            layer.blit(self.screen, (0, 0), region)
            layer.set_alpha(alpha)
            self.screen.fill(PANEL, region)
            self.screen.blit(layer, region.move(offset, 0), (0, 0, region.w-offset, region.h))
        self.draw_throne_card()
        full = self.state is State.BUILD and not self.platform_space() and not self.can_upgrade_barracks()
        self.purchase_button(BARRACKS, "Казармы", self.garrison.icon or "shield",
                             BARRACKS_PRICE, "barracks", "Нет мест" if full else "")
        maximum = self.throne.level >= 3
        self.purchase_button(UPGRADE, "Максимум" if maximum else "Улучшить", "throne",
                             None if maximum else self.throne.upgrade_cost, "upgrade")

    def draw_stat(self, rect: pg.Rect, glyph: str, value: int) -> None:
        """Show an icon and value with a discoverable hover state."""
        hovered = rect.collidepoint(self.pointer_position())
        pg.draw.rect(self.screen, theme.UI_PANEL_INSET, rect, border_radius=theme.BUTTON_RADIUS)
        pg.draw.rect(self.screen, theme.UI_CARD_FOCUS if hovered else LINE, rect, 1,
                     border_radius=theme.BUTTON_RADIUS)
        self.draw_glyph(glyph, (rect.x + 18, rect.centery), 23)
        self.label("Урон" if glyph == "damage" else "Радиус", (rect.x+35, rect.y+14), theme.TYPE_XS, MUTED, "bold")
        self.inspector_value(str(value), rect.right-10, rect.y+10, size=theme.TYPE_SUBHEAD)

    @staticmethod
    def card_type(unit):
        if unit.partner:
            return ("Тройной", GOLD) if unit.third else ("Гибрид", theme.CARD_HYBRID)
        return ("Редкий", theme.RARE) if unit.variant == 2 else ("Обычный", theme.CARD_COMMON)

    def merge_preview(self, index):
        drag = self.ui.drag
        origin = drag.index if drag and drag.active else self.selected_slot
        if self.state is not State.BUILD or not isinstance(origin,int) or origin == index:
            return None
        source, target = self.inventory.slots[origin], self.inventory.slots[index]
        return combine_elementals(source, target) if source and target else None

    def draw_summon(self, building):
        full = building and self.inventory.full
        self.purchase_button(SUMMON, "Бесплатно" if self.perks.free else "Призвать", "arcane", self.summon_price, "summon",
                             "Нет места" if full else "")

    def slot_badge(self, rect, index, selected, occupied):
        box = pg.Rect(rect.x+4, rect.y+4, 19, 19)
        fill = theme.SLOT_SELECTED_EDGE if selected else theme.SLOT_BADGE
        ink = BG if selected else TEXT if occupied else MUTED
        pg.draw.rect(self.screen, fill, box, border_radius=5)
        if not selected:
            pg.draw.rect(self.screen, theme.SLOT_BADGE_LINE, box, 1, border_radius=5)
        number = self._caption(str(index+1), theme.TYPE_XS, "bold", ink)
        self.screen.blit(number, number.get_rect(center=box.center))

    def empty_card(self, rect, border, hover, target):
        """Recessed arch with an engraved summoning star."""
        x, y = rect.centerx, rect.centery+2
        fill = theme.blend(theme.SLOT_RECESS, theme.CARD_BACK, hover)
        pg.draw.rect(self.screen, fill, rect, border_radius=theme.SLOT_RADIUS)
        line = theme.blend(theme.SLOT_ETCH, theme.CARD_COMMON, hover)
        star = MINT if target else theme.blend(theme.SLOT_CREST, MINT, hover)
        arch = pg.Rect(x-17, y-20, 34, 38)
        pg.draw.rect(self.screen, line, arch, 1, border_top_left_radius=17, border_top_right_radius=17)
        pg.draw.line(self.screen, line, (x-21, y+18), (x+21, y+18))
        pg.draw.line(self.screen, line, (x-13, y+21), (x+13, y+21))
        pg.draw.polygon(self.screen, star, [(x,y-13),(x+3,y-3),(x+11,y),(x+3,y+3),
                                          (x,y+11),(x-3,y+3),(x-11,y),(x-3,y-3)])
        pg.draw.circle(self.screen, fill, (x,y), 2)
        for dx in (-25,25):
            pg.draw.circle(self.screen, line, (x+dx,y), 2)
        pg.draw.rect(self.screen, border, rect, 2 if target else 1, border_radius=theme.SLOT_RADIUS)

    def draw_card(self, index, unit, drag_target):
        drag = self.ui.drag
        moving = drag and drag.active
        lifted = moving and drag.index == index
        selected = self.selected_slot == index and not moving and unit is not None
        target = drag_target == index and not lifted
        match = self.merge_preview(index)
        hover = self.ui.slot_hovers[index]
        rect = self.slot_rect(index)
        if index >= self.inventory.capacity:
            pg.draw.rect(self.screen, theme.SLOT_RECESS, rect, border_radius=theme.SLOT_RADIUS)
            pg.draw.rect(self.screen, theme.SLOT_DASH, rect, 1, border_radius=theme.SLOT_RADIUS)
            self.slot_badge(rect, index, False, False)
            self.draw_lock(V(rect.center)-V(0, 6))
            text = self._caption(f"Ур. {SLOT_LEVEL[index]}", theme.TYPE_XS, "bold", MUTED)
            self.screen.blit(text, text.get_rect(center=(rect.centerx,rect.bottom-14)))
            return
        accent = self.card_type(unit)[1] if unit else theme.SLOT_ETCH
        border = theme.blend(accent, theme.UI_SECTION, hover*.44)
        if target:
            border = MINT if match or not unit else RED
        radius = theme.SLOT_RADIUS
        pg.draw.rect(self.screen, theme.PANEL_SHADOW, rect.move(0, 3), border_radius=radius)
        if not unit or lifted:
            self.empty_card(rect, border, hover, target)
            self.slot_badge(rect, index, False, False)
            return
        reveal = min(1., self.fighter_visuals.progress(index)/theme.CARD_OPEN_FRACTION)
        face = rect.inflate(-round(rect.w*.94*(1-reveal)**3), 0)
        old_clip = self.screen.get_clip()
        self.screen.set_clip(face.clip(old_clip))
        tint = unit_color(unit)
        pg.draw.rect(self.screen, theme.blend(BG, tint, .18+.1*hover), rect, border_radius=radius)
        glow = self.scenery.glow(accent if unit.variant == 2 or unit.partner else tint, 100)
        self.screen.blit(glow, glow.get_rect(center=rect.center))
        self.draw_fighter(unit, index, V(rect.centerx, rect.centery-5-round(theme.SLOT_LIFT*hover)),
                          theme.FIGHTER_INVENTORY_SIZE, emphasis=float(selected))
        strip = pg.Rect(rect.left+2, rect.bottom-17, rect.w-4, 15)
        pg.draw.rect(self.screen, theme.SLOT_RANK_STRIP, strip,
                     border_bottom_left_radius=6, border_bottom_right_radius=6)
        self.draw_rank(V(rect.centerx, rect.bottom-10), unit.stars, 5)
        self.draw_element_badge(unit.element, V(rect.right-14, rect.y+14), 16)
        if unit.partner:
            self.draw_element_badge(unit.partner[0], V(rect.right-14, rect.y+35), 15)
        if unit.third:
            self.draw_element_badge(unit.third[0], V(rect.left+14, rect.y+35), 15)
        if match:
            phase = self.scenery_clock * math.tau / theme.CARD_MATCH_SECONDS
            signal = GOLD if match.stars > unit.stars else MINT
            signal = theme.blend(theme.SLOT_RANK_STRIP, signal, .83+.17*math.sin(phase))
            x, y = rect.left+12, rect.bottom-10
            if match.stars > unit.stars:
                for dy in (-3, 2):
                    pg.draw.lines(self.screen, signal, False, [(x-4,y+dy+2),(x,y+dy-2),(x+4,y+dy+2)], 2)
            else:
                for dx in (-3, 3):
                    pg.draw.circle(self.screen, signal, (x+dx,y), 4, 1)
        self.screen.set_clip(old_clip)
        pg.draw.rect(self.screen, border, face, 2 if target or unit.variant == 2 or unit.partner else 1,
                     border_radius=radius)
        self.slot_badge(rect, index, selected, True)
        if selected:
            pg.draw.rect(self.screen, theme.SLOT_SELECTED_EDGE, face.inflate(6,6), 2, border_radius=radius+2)

    def draw_inventory_header(self):
        count = sum(unit is not None for unit in self.inventory.slots)
        self.label("ИНВЕНТАРЬ", (SLOT_X, 660), theme.TYPE_XS, MUTED, "caps")
        self.label(f"{count}/{self.inventory.capacity}", (SLOT_X+99, 659), theme.TYPE_SM, theme.UI_VALUE, "numeric")
        area = pg.Rect(theme.TOAST_RECT)
        alpha, slide = self.ui.toast_pose(self.notice_time)
        if not alpha:
            pg.draw.line(self.screen, LINE, (area.left, area.centery), (area.right, area.centery))
            return
        layer = self.ui.toast_layer
        layer.fill((0,0,0,0))
        error = self.notice_color == RED
        size = theme.TYPE_SM
        if self.font(size, "body").size(self.notice)[0] > area.w-44:
            size = theme.TYPE_XS
        text = self._caption(self.notice, size, "body", self.notice_color)
        width = min(area.w, text.get_width()+44)
        box = pg.Rect(0,0,width,area.h)
        pg.draw.rect(layer, theme.TOAST_ERROR if error else theme.TOAST_BASE, box, border_radius=7)
        pg.draw.circle(layer, self.notice_color, (15,12), 8)
        if error:
            pg.draw.line(layer, BG, (15,7), (15,12), 2)
            pg.draw.circle(layer, BG, (15,15), 1)
        else:
            pg.draw.lines(layer, BG, False, [(11,12),(14,15),(19,9)], 2)
        layer.blit(text, text.get_rect(midleft=(30,12)))
        layer.set_alpha(alpha)
        self.screen.blit(layer, (area.left+slide, area.top), box)

    def draw_controls(self) -> None:
        """Render inventory slots, actions and the most recent feedback."""
        self.panel(CONTROLS)
        self.draw_inventory_header()
        building = self.state is State.BUILD
        leader = self.leader()
        if leader:
            arena.interrupt_button(self, leader)
        else:
            self.draw_summon(building)
        if self.guards_active():
            trade.spells(self)
        else:
            self.purchase_button(MINE, "Золотая шахта", self.mines.icon or "mine", MINE_PRICE, "mine",
                                 "Нет места" if building and not self.mine_space() else "")
        drag = self.ui.drag
        drag_target = self.slot_at(drag.position) if drag and drag.active else None
        for index, unit in enumerate(self.inventory.slots):
            self.draw_card(index, unit, drag_target)
            if self.level_time and SLOT_LEVEL[index] == self.level:
                pg.draw.rect(self.screen, self.unlock_color(), self.slot_rect(index).inflate(4,4),
                             3, border_radius=theme.SLOT_RADIUS)
        self.sales.draw_bin(self)
        self.draw_wave_control()

    def wave_button_state(self):
        if self.drafting() or (self.reward_pending and self.state is State.BUILD):
            return "reward"
        if self.guards_active():
            return "waiting" if self.queue and not self.enemies else "combat"
        return "ready" if self.state is State.BUILD else "waiting"

    def draw_wave_control(self):
        state = self.wave_button_state()
        ready = state == "ready"
        ink, dy = self.button_surface(START, "primary" if ready else "secondary", ready)
        title = {"reward": "Награда", "ready": "Начать волну", "waiting": "Ожидание", "combat": "Волна идёт"}[state]
        y = START.centery+dy
        label = self._caption(title, theme.TYPE_ACTION, "bold", ink if ready else theme.UI_VALUE)
        x = START.centerx-label.get_width()//2-15
        self.draw_glyph("wave", (x+11, y-14), 27)
        self.screen.blit(label, label.get_rect(midleft=(x+31, y-14)))
        if ready:
            detail = f"Space · волна {self.wave+1}"
        elif state == "reward":
            detail = "Выберите перк" if self.drafting() else "Выберите реликвию"
        else:
            detail = f"{self.wave_resolved()} / {self.wave_total} противников"
        hint = self._caption(detail, theme.TYPE_MD, "bold", ink if ready else theme.UI_DESCRIPTION)
        self.screen.blit(hint, hint.get_rect(center=(START.centerx, y+(15 if ready else 10))))
        if not ready:
            self.inspector_bar(START.left+14, START.bottom-18, START.w-28, self.ui.progress, MINT)

    def draw_wave_banner(self) -> None:
        """Ease a short wave announcement over the playing field."""
        opacity, shift = self.ui.banner_pose()
        if not opacity:
            return
        wave = self.ui.announced_wave
        subtitle = {5: "Хранитель реликвии", MAX_WAVE: "Обсидиановый колосс"}.get(wave)
        if self.endless:
            boss = mode.boss(wave)
            subtitle = boss.name if boss else None
        box = pg.Rect(0, 0, 350, 92 if subtitle else 69)
        box.center = (FIELD.centerx, FIELD.centery - 64 + shift)
        layer = self.ui.layer(self.screen.get_size(), panel=False)
        layer.fill((0, 0, 0, 0), box)
        pg.draw.rect(layer, theme.UI_BANNER_FILL, box, border_radius=theme.PANEL_RADIUS)
        pg.draw.rect(layer, GOLD, box, 1, border_radius=theme.PANEL_RADIUS)
        flag = self.art.glyph("wave", 31)
        layer.blit(flag, flag.get_rect(center=(box.x + 43, box.centery)))
        title = self.font(theme.TYPE_BANNER, "title").render(f"Волна {wave}", True, GOLD)
        title_y = box.y + 31 if subtitle else box.centery
        layer.blit(title, title.get_rect(center=(box.centerx + 12, title_y)))
        if subtitle:
            line = self.font(theme.TYPE_MD).render(subtitle, True, TEXT)
            layer.blit(line, line.get_rect(center=(box.centerx + 12, box.y + 63)))
        layer.set_alpha(opacity)
        self.screen.blit(layer, box.topleft, box)

    def drag_bounds(self, point):
        return pg.Rect(point[0]+15, point[1]+12, 79, 79).clamp(self.screen.get_rect().inflate(-14,-14))

    def draw_drag_ghost(self) -> None:
        """Keep the picked-up card visible without covering its hit point."""
        drag = self.ui.drag
        if drag is None or not drag.active:
            return
        unit = sales.at(self,drag.index)
        if unit is None:
            return
        x, y = drag.position
        if isinstance(drag.index,int) and FIELD.collidepoint(drag.position) and not self.board.placement_error(self.cell_at(drag.position)):
            return
        bounds = self.drag_bounds(drag.position)
        layer = self.ui.layer(self.screen.get_size(), panel=False)
        layer.fill((0, 0, 0, 0), bounds)
        pg.draw.rect(layer, theme.UI_GHOST_FILL, bounds, border_radius=theme.SLOT_RADIUS)
        pg.draw.rect(layer, GOLD, bounds, 2, border_radius=theme.SLOT_RADIUS)
        portrait = self.art.portrait(unit, 57)
        layer.blit(portrait, portrait.get_rect(center=(bounds.centerx, bounds.y + 34)))
        star = self.art.glyph(theme.RANK_GLYPH, 9)
        for i in range(unit.stars):
            star_x = bounds.centerx + (i - (unit.stars - 1) / 2) * 12
            layer.blit(star, star.get_rect(center=(star_x, bounds.bottom - 10)))
        layer.set_alpha(theme.SALE_ALPHA if sales.BIN.collidepoint(drag.position) or isinstance(drag.index,tuple) else 224)
        self.screen.blit(layer, bounds.topleft, bounds)

    def tooltip_lines(self, content, size, face, width):
        """Fit both headings and descriptions, even with unbroken names."""
        font = self.font(size, face)
        lines = []
        for line in self.wrapped_lines(content, size, width, face):
            while font.size(line)[0] > width:
                end = len(line)-1
                while end > 1 and font.size(line[:end])[0] > width:
                    end -= 1
                lines.append(line[:end])
                line = line[end:]
            lines.append(line)
        return lines

    def tooltip_layout(self, tooltip, pointer, alpha):
        pad = theme.TOOLTIP_PAD
        viewport = self.screen.get_rect().inflate(-2*theme.TOOLTIP_MARGIN, -2*theme.TOOLTIP_MARGIN)
        limit = min(theme.TOOLTIP_WIDTH, viewport.w)-2*pad
        title = self.tooltip_lines(tooltip.title, theme.TYPE_MD, "bold", limit)
        body = self.tooltip_lines(tooltip.detail, theme.TYPE_SM, "body", limit)
        rows = [self._caption(line, theme.TYPE_MD, "bold", theme.UI_SECTION) for line in title]
        rows.extend(self._caption(line, theme.TYPE_SM, "body", theme.UI_DESCRIPTION) for line in body)
        width = max(168, max(row.get_width() for row in rows)+2*pad)
        height = 2*pad+len(title)*theme.TOOLTIP_TITLE_LINE+len(body)*theme.TOOLTIP_LINE+5
        box = pg.Rect(0, 0, width, height)
        x, y = pointer
        gap = theme.TOOLTIP_GAP
        anchor = next((rect for rect in (START, SPEED, PAUSE, MINE, SUMMON, UPGRADE, BARRACKS,
                                         DAMAGE_STAT, RANGE_STAT) if rect.collidepoint(pointer)), None)
        slot = self.slot_at(pointer)
        if slot is not None:
            anchor = self.slot_rect(slot)
        box.left = x+gap if x+gap+width <= viewport.right else x-gap-width
        below = (anchor.bottom if anchor else y)+gap
        above = (anchor.top if anchor else y)-gap-height
        box.top = below if below+height <= viewport.bottom else above
        box.y += round(theme.TOOLTIP_SLIDE*(1-alpha/255))
        box.clamp_ip(viewport)
        return box, rows, len(title)

    def draw_tooltip(self, pointer=None) -> None:
        """Fade a single bounded panel beside the pointer."""
        tooltip = self.ui.tooltip
        alpha = self.ui.tooltip_alpha()
        if tooltip is None or not alpha:
            return
        box, rows, titles = self.tooltip_layout(tooltip, pointer or self.pointer_position(), alpha)
        layer = self.ui.layer(self.screen.get_size(), panel=False)
        layer.fill((0, 0, 0, 0), box)
        pg.draw.rect(layer, theme.UI_TOOLTIP_FILL, box, border_radius=theme.SLOT_RADIUS)
        pg.draw.rect(layer, theme.UI_CARD_FOCUS, box, 1, border_radius=theme.SLOT_RADIUS)
        x, y = box.x+theme.TOOLTIP_PAD, box.y+theme.TOOLTIP_PAD-2
        for i, row in enumerate(rows):
            if i == titles:
                pg.draw.line(layer, LINE, (x,y+1), (box.right-theme.TOOLTIP_PAD,y+1))
                y += 6
            layer.blit(row, (x,y))
            y += theme.TOOLTIP_TITLE_LINE if i < titles else theme.TOOLTIP_LINE
        layer.set_alpha(alpha)
        self.screen.blit(layer, box.topleft, box)

    def draw_overlay(self) -> None:
        """Draw the pause or results panel over the frozen game view."""
        progress = self.ui.modal_time / theme.UI_MODAL_SECONDS
        tint = self.ui.layer(self.screen.get_size(), panel=False)
        tint.fill((*theme.OVERLAY_TINT[:3], round(theme.OVERLAY_TINT[3] * ease_out(progress))))
        tint.set_alpha(255)
        self.screen.blit(tint, (0, 0))
        self.draw_entrance_panel(MODAL, self.draw_modal_contents, (0, 17), progress)

    def draw_modal_contents(self) -> None:
        """Draw the controls and labels inside the pause or results panel."""
        self.panel(MODAL, theme.OVERLAY_PANEL)
        if self.state is State.PAUSE:
            title = "Пауза"
            self.label(f"Волна {self.wave}" if self.endless else f"Волна {self.wave} / {MAX_WAVE}", (421, 365), theme.TYPE_XL, MUTED)
            self.label("Esc — продолжить игру", (421, 405), theme.TYPE_COPY, MUTED)
            quality = theme.VFX_QUALITY_LABELS[self.effect_quality].lower()
            self.label(f"F3 — качество эффектов: {quality}", (421, 433), theme.TYPE_SM, MUTED)
            self.button(awards.PAUSE,"Достижения · A",size=theme.TYPE_MD)
            self.button(SOUND_PAUSE, "Настройки", size=theme.TYPE_MD)
            action = "Продолжить"
        else:
            title = "Цитадель выстояла" if self.victory else "Трон пал"
            self.label(f"Волна {self.wave}    ·    Очки {self.score}", (421, 358), theme.TYPE_XL)
            self.label(f"Рекорд {self.record['score']}   ·   Побеждено врагов {self.kills}",
                       (421, 398), theme.TYPE_LG, MUTED)
            if self.victory and not self.endless:
                complete = self.throne.level == 3 and self.throne.hp == self.throne.max_hp
                result = "Цель выполнена" if complete else "Доп. цель не выполнена"
                self.label(f"{result} · Трон ур. {self.throne.level} · {self.throne.hp}/{self.throne.max_hp} HP",
                           (421,435),theme.TYPE_MD,MINT if complete else MUTED)
            action = "Сыграть снова"
        self.label(title, (419, 284), theme.TYPE_MODAL, theme.UI_SECTION, "title")
        self.button(RESUME_BUTTON, action, primary=True, size=theme.TYPE_LG)
        self.button(MENU_BUTTON, "В меню", size=theme.TYPE_LG, danger=self.state is State.PAUSE)

    def draw_volume_panel(self) -> None:
        """Draw accessible independent music and effect sliders."""
        progress = self.volume_open_time / theme.UI_MODAL_SECONDS
        layer = self.ui.layer(self.screen.get_size(), panel=False)
        layer.fill((*theme.OVERLAY_TINT[:3], round(theme.OVERLAY_TINT[3] * ease_out(progress))))
        layer.set_alpha(255)
        self.screen.blit(layer, (0, 0))
        self.draw_entrance_panel(SOUND_PANEL, self.draw_volume_controls, (0, 17), progress)

    def draw_volume_controls(self) -> None:
        """Render the sound controls inside their fixed pointer bounds."""
        if self.album.resetting:
            self.album.settings(self)
            return
        self.panel(SOUND_PANEL, theme.OVERLAY_PANEL)
        self.label("Настройки", (411, 193), theme.TYPE_MODAL, theme.UI_SECTION, "title")
        for name, title in (("music", "Музыка"), ("effects", "Эффекты")):
            rect = SOUND_SLIDERS[name]
            value = self.audio.volume[name]
            self.label(title, (rect.x, rect.y - 28), theme.TYPE_LG, TEXT, "bold")
            number = self.font(theme.TYPE_COPY, "numeric").render(f"{value}%", True, theme.UI_VALUE)
            self.screen.blit(number, number.get_rect(topright=(rect.right, rect.y - 27)))
            track = rect.inflate(-12, -21)
            pg.draw.rect(self.screen, theme.UI_BAR_TRACK, track, border_radius=3)
            knob = (track.left + round(track.w * value / 100), rect.centery)
            progress = pg.Rect(track.x, track.y, knob[0] - track.left, track.height)
            if progress.w:
                pg.draw.rect(self.screen, GOLD, progress, border_radius=3)
            if self.volume_focus == name:
                pg.draw.rect(self.screen, theme.UI_CARD_FOCUS, rect.inflate(0, 2), 1,
                             border_radius=theme.SLOT_RADIUS)
            pg.draw.circle(self.screen, theme.OUTLINE, knob, 9)
            pg.draw.circle(self.screen, theme.PRIMARY_HOVER, knob, 7)
        pg.draw.line(self.screen, LINE, (412,415), (868,415))
        self.label("Размер интерфейса", (412,432), theme.TYPE_LG, TEXT, "bold")
        rect = SOUND_SLIDERS["scale"]
        track = rect.inflate(-12,-21)
        pg.draw.rect(self.screen, theme.UI_BAR_TRACK, track, border_radius=3)
        selected = theme.UI_SCALES.index(self.audio.ui_scale)
        if self.volume_focus == "scale":
            pg.draw.rect(self.screen, theme.UI_CARD_FOCUS, rect, 1, border_radius=theme.SLOT_RADIUS)
        for i, value in enumerate(theme.UI_SCALES):
            x = track.left + round(track.w*i/(len(theme.UI_SCALES)-1))
            color = GOLD if i == selected else MUTED
            if i == selected:
                pg.draw.line(self.screen, GOLD, (track.left,rect.centery), (x,rect.centery), 5)
            pg.draw.circle(self.screen, color, (x,rect.centery), 8 if i == selected else 4)
            tag = self._caption(f"{value}%",theme.TYPE_MD,"numeric",color)
            label = tag.get_rect(midbottom=(x,rect.top-4))
            label.clamp_ip(pg.Rect(412,453,456,34))
            self.screen.blit(tag,label)
        self.button(awards.RESET,self.album.reset_result or 'Сбросить достижения',danger=not self.album.reset_result,
                    size=theme.TYPE_XS)
        self.button(sales.OPTION,('Продажа без запроса · да' if self.audio.skip_sale_confirmation else 'Продажа без запроса · нет'),active=self.audio.skip_sale_confirmation,
                    primary=self.audio.skip_sale_confirmation,size=theme.TYPE_XS)
        self.label("Tab — выбор    ← → — изменить", (412, 551), theme.TYPE_SM, MUTED)
        if self.audio.music is None:
            self.label("Звуковое устройство недоступно", (412, 578), theme.TYPE_XS, MUTED)
        else:
            self.label("Esc — назад    F11 — полный экран", (412, 578), theme.TYPE_SM, MUTED)
        self.button(SOUND_DONE, "Готово", primary=True, size=theme.TYPE_COPY)



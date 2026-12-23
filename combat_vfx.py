"""Code-drawn elemental shots, impact particles, healing and camera feedback."""

from __future__ import annotations

from dataclasses import dataclass
import math
from random import Random

import pygame as pg

from enemy_visuals import Pool
from logic import ElementalInstance
import theme

V = pg.Vector2


@dataclass(slots=True)
class Particle:
    """One pooled mote with an analytic path."""

    born: float = -math.inf
    duration: float = .4
    x: float = 0.
    y: float = 0.
    vx: float = 0.
    vy: float = 0.
    size: float = 1.
    style: int = 0
    color: theme.Color = theme.TEXT
    smoke: bool = False


@dataclass(slots=True)
class Ring:
    """Expanding elemental accent or an actual area-of-effect boundary."""

    born: float = -math.inf
    duration: float = .34
    x: float = 0.
    y: float = 0.
    radius: float = 0.
    color: theme.Color = theme.TEXT
    style: int = 0
    area: bool = False


@dataclass(slots=True)
class HealStream:
    """A short arc targeting the ally healed by the existing combat rules."""

    born: float = -math.inf
    x: float = 0.
    y: float = 0.
    target: V | None = None
    strength: bool = False


class CombatVfx:
    """Render pooled battle feedback without advancing any gameplay state."""

    def __init__(self, quality: str = theme.VFX_DEFAULT_QUALITY) -> None:
        self.quality = quality
        self.clock = 0.
        self.emit_trails = False
        self.rng = Random(theme.VFX_RANDOM_SEED)
        self.particles = Pool(Particle, theme.VFX_MOTES)
        self.rings = Pool(Ring, theme.VFX_RINGS)
        self.heals = Pool(HealStream, theme.VFX_HEAL_STREAMS)
        self.bolts: dict[tuple[int, int, bool, bool], pg.Surface] = {}
        self.glows: dict[tuple[theme.Color, int], pg.Surface] = {}
        self.layer: pg.Surface | None = None
        self.camera: pg.Surface | None = None
        self.shake_start = -math.inf
        self.shake_force = 0.

    def cycle_quality(self) -> str:
        """Cycle through the player-facing quality settings."""
        levels = tuple(theme.VFX_QUALITY_LABELS)
        self.quality = levels[(levels.index(self.quality) + 1) % len(levels)]
        return self.quality

    def advance(self, dt: float) -> None:
        """Advance particle time and gate trail emission to a fixed rate."""
        rate = theme.VFX_TRAIL_RATE[self.quality]
        before = math.floor(self.clock * rate)
        self.clock += dt
        self.emit_trails = math.floor(self.clock * rate) != before

    def spawn(self, element: int, center: V, vx: float, vy: float, *, smoke: bool = False) -> None:
        """Fill a reusable particle with the requested elemental motion."""
        mote = self.particles.take()
        mote.born = self.clock
        mote.style = element
        mote.smoke = smoke
        mote.x, mote.y = center
        mote.vx, mote.vy = vx, vy
        mote.duration = self.rng.uniform(.34, .56) if smoke else self.rng.uniform(.22, .42)
        mote.size = self.rng.uniform(3.1, 5.5) if smoke else self.rng.uniform(1.5, 3.35)
        color = theme.VFX_EMBER_SMOKE if smoke and element == 1 else theme.ELEMENT_COLORS[element]
        if element == 3 and not smoke:
            color = theme.blend(theme.VFX_STONE, color, .45)
        mote.color = theme.blend(color, theme.VFX_BOLT_CORE, self.rng.uniform(0., .22))

    def trail(self, unit: ElementalInstance, center: V, direction: V) -> None:
        """Sample one small wake from the projectile position, not its collision."""
        if not self.emit_trails or direction.length_squared() < .01:
            return
        axis = direction.normalize()
        kick = -axis * self.rng.uniform(35., 82.)
        kick += axis.rotate(90) * self.rng.uniform(-24., 24.)
        element = unit.element
        smoke = element in (1, 6) and self.rng.random() < .5
        self.spawn(element, center - axis * 5, kick.x, kick.y, smoke=smoke)
        if unit.partner is not None and self.quality != "low":
            partner = unit.partner[0]
            self.spawn(partner, center - axis * 11, kick.x * .7, kick.y * .82,
                       smoke=partner == 6)

    def ring(self, center: V, element: int, radius: float, *, area: bool = False,
             delay: float = 0.) -> None:
        """Schedule a short impact ring or a readable area boundary."""
        ring = self.rings.take()
        ring.born = self.clock + delay
        ring.duration = .52 if area else .30
        ring.x, ring.y = center
        ring.radius = radius
        ring.style = element
        ring.color = theme.ELEMENT_COLORS[element]
        ring.area = area

    def impact(self, unit: ElementalInstance, center: V, *, strong: bool = False,
               area: float = 0.) -> None:
        """Emit different particles for each inherited element."""
        elements = (unit.element, unit.partner[0]) if unit.partner else (unit.element,)
        count = theme.VFX_BURST_COUNT[self.quality]
        self.ring(center, unit.element, area or (30 if strong else 20), area=area > 0)
        if unit.partner and self.quality != "low":
            self.ring(center, unit.partner[0], min(32, (area or 22) * .78), delay=.045)
        for index, element in enumerate(elements):
            for i in range(count if index == 0 else (count + 1) // 2):
                angle = (i / count + self.rng.uniform(-.11, .11)) * math.tau
                speed = self.rng.uniform(37, 114) * (1.28 if strong else 1.)
                smoke = element in (1, 6) and i % 4 == 0
                self.spawn(element, center, math.cos(angle) * speed, math.sin(angle) * speed,
                           smoke=smoke)
        if strong:
            self.shake(3.8)

    def heal(self, source: V, target: V, *, strong: bool = False) -> None:
        """Show life energy traveling to an ally actually healed by the model."""
        for active in self.heals.items:
            if active.target is target and active.born == self.clock:
                active.strength |= strong
                return
        flight = self.heals.take()
        flight.born = self.clock
        flight.x, flight.y = source
        flight.target = target
        flight.strength = strong

    def shake(self, force: float) -> None:
        """Start a short impact shake, with a reduced amplitude in medium mode."""
        if self.quality == "low":
            return
        age = self.clock - self.shake_start
        remaining = max(0., 1 - age / theme.VFX_SHAKE_SECONDS)
        self.shake_force = min(theme.VFX_SHAKE_MAX, max(force, self.shake_force * remaining))
        self.shake_start = self.clock

    def camera_offset(self) -> tuple[int, int]:
        """Return a decaying map-only offset for significant events."""
        age = self.clock - self.shake_start
        if self.quality == "low" or not 0 <= age < theme.VFX_SHAKE_SECONDS:
            return 0, 0
        fade = (1 - age / theme.VFX_SHAKE_SECONDS) ** 2
        strength = self.shake_force * fade * (.62 if self.quality == "medium" else 1.)
        return round(strength * math.sin(age * 86 + 1.4)), round(strength * math.cos(age * 108))

    def shake_map(self, screen: pg.Surface, clip: pg.Rect, backdrop: pg.Surface,
                  backdrop_pos: tuple[int, int]) -> None:
        """Move the painted map during a shake without changing hitboxes or the HUD."""
        dx, dy = self.camera_offset()
        if dx == dy == 0:
            return
        if self.camera is None or self.camera.get_size() != clip.size:
            self.camera = pg.Surface(clip.size).convert()
        self.camera.blit(screen, (0, 0), clip)
        screen.blit(backdrop, backdrop_pos)
        screen.blit(self.camera, (clip.x + dx, clip.y + dy))

    def glow(self, color: theme.Color, size: int) -> pg.Surface:
        """Prepare a subdued additive bloom sprite for reuse."""
        key = color, size
        if key not in self.glows:
            glow = pg.Surface((size, size)).convert()
            mid = size // 2
            for radius in range(mid, 0, -1):
                intensity = .39 * (1 - radius / mid)**2
                rgb = tuple(round(channel * intensity) for channel in color)
                pg.draw.circle(glow, rgb, (mid, mid), radius)
            self.glows[key] = glow
        return self.glows[key]

    @staticmethod
    def make_bolt(element: int, strong: bool) -> pg.Surface:
        """Paint a distinct east-facing silhouette for one element."""
        s = pg.Surface((50, 34), pg.SRCALPHA)
        ink = theme.ELEMENT_COLORS[element]
        mid = (25, 17)
        core = theme.VFX_BOLT_CORE
        if element == 0:
            for i, (x, y) in enumerate(((9, 8), (5, 12), (10, 17))):
                rect = pg.Rect(x, y, 24 - i * 2, 8)
                pg.draw.arc(s, (*ink, 178 - i * 32), rect, .3, 3.1, 2)
            pg.draw.polygon(s, (*core, 224), ((16, 17), (28, 13), (32, 17), (26, 20)))
        elif element == 1:
            pg.draw.polygon(s, (*ink, 159), ((3, 16), (20, 11), (32, 14), (34, 17),
                                             (28, 22), (16, 21)))
            pg.draw.polygon(s, ink, ((11, 18), (24, 12), (34, 16), (30, 21), (23, 23)))
            pg.draw.polygon(s, core, ((19, 18), (30, 14), (34, 17), (29, 20)))
        elif element == 2:
            pg.draw.line(s, (*ink, 122), (8, 17), (20, 17), 3)
            pg.draw.circle(s, (*ink, 184), (17, 21), 2)
            pg.draw.polygon(s, ink, ((15, 17), (25, 11), (32, 12), (36, 17),
                                     (31, 22), (24, 22)))
            pg.draw.circle(s, core, (29, 15), 2)
        elif element == 3:
            pg.draw.circle(s, (*ink, 170), (13, 14), 2)
            pg.draw.polygon(s, theme.VFX_STONE, ((15, 18), (22, 10), (30, 11),
                                               (34, 18), (28, 24), (20, 23)))
            pg.draw.polygon(s, ink, ((22, 10), (30, 11), (31, 16), (24, 17), (19, 15)))
        elif element == 4:
            pg.draw.line(s, (*ink, 157), (4, 17), (26, 17), 2)
            pg.draw.polygon(s, ink, ((16, 17), (24, 8), (35, 17), (24, 26)))
            pg.draw.polygon(s, core, ((21, 17), (26, 13), (32, 17), (26, 20)))
        elif element == 5:
            pg.draw.line(s, (*ink, 149), (2, 17), (31, 17), 2)
            pg.draw.polygon(s, ink, ((12, 17), (24, 15), (28, 9), (30, 15),
                                     (36, 17), (30, 19), (28, 25), (24, 19)))
            pg.draw.line(s, core, (19, 17), (33, 17), 2)
        else:
            pg.draw.arc(s, (*ink, 146), (8, 10, 25, 15), -.3, 3.05, 2)
            pg.draw.circle(s, theme.VFX_SHADOW_CORE, mid, 7)
            pg.draw.arc(s, ink, (18, 10, 15, 15), -.95, 1.6, 3)
            pg.draw.circle(s, core, (30, 13), 1)
        if strong:
            pg.draw.circle(s, (*theme.GOLD, 190), mid, 11, 2)
        return s

    def bolt_sprite(self, element: int, turn: int, strong: bool, small: bool) -> pg.Surface:
        """Cache quantized projectile rotations instead of transforming each frame."""
        key = element, turn, strong, small
        if key not in self.bolts:
            if turn:
                original = self.bolt_sprite(element, 0, strong, small)
                degrees = turn * 360 / theme.VFX_ROTATIONS
                sprite = pg.transform.rotozoom(original, degrees, 1.)
            else:
                sprite = self.make_bolt(element, strong)
                if small:
                    sprite = pg.transform.smoothscale(sprite, (35, 24))
            self.bolts[key] = sprite
        return self.bolts[key]

    def draw_bolt(self, screen: pg.Surface, unit: ElementalInstance, center: V,
                  target: V, *, strong: bool) -> None:
        """Draw the element's bolt and a second colored wake for hybrids."""
        aim = target - center
        step = math.tau / theme.VFX_ROTATIONS
        turn = round(math.atan2(-aim.y, aim.x) / step) % theme.VFX_ROTATIONS
        if self.quality != "low":
            tint = theme.GOLD if strong else theme.ELEMENT_COLORS[unit.element]
            glow = self.glow(tint, 40 if strong else 28)
            screen.blit(glow, glow.get_rect(center=center), special_flags=pg.BLEND_RGB_ADD)
        if unit.partner and aim.length_squared():
            secondary = self.bolt_sprite(unit.partner[0], turn, False, True)
            behind = center - aim.normalize() * 8
            screen.blit(secondary, secondary.get_rect(center=behind))
        bolt = self.bolt_sprite(unit.element, turn, strong, False)
        screen.blit(bolt, bolt.get_rect(center=center))

    def draw_world(self, screen: pg.Surface) -> None:
        """Composite all effects through a reused per-field alpha layer."""
        clip = screen.get_clip()
        if self.layer is None or self.layer.get_size() != screen.get_size():
            self.layer = pg.Surface(screen.get_size(), pg.SRCALPHA)
        layer = self.layer
        layer.set_clip(clip)
        layer.fill((0, 0, 0, 0), clip)
        for ring in self.rings.items:
            age = self.clock - ring.born
            if not 0 <= age < ring.duration:
                continue
            t = age / ring.duration
            radius = max(2, round(ring.radius * (1 - (1 - t)**2.4)))
            alpha = round((226 if ring.area else 201) * (1 - t)**.95)
            color = (*ring.color, alpha)
            if self.quality == "high" and age < .16:
                size = (48 if ring.area else 32) - math.floor(age * 25) * 4
                glow = self.glow(ring.color, size)
                screen.blit(glow, glow.get_rect(center=(ring.x, ring.y)),
                            special_flags=pg.BLEND_RGB_ADD)
            if ring.area:
                pg.draw.circle(layer, (*ring.color, alpha // 11), (ring.x, ring.y), radius)
            if ring.area or ring.style in (2, 3, 4, 5):
                pg.draw.circle(layer, color, (ring.x, ring.y), radius, 2)
            else:
                for phase in (0., math.pi):
                    rect = pg.Rect(0, 0, radius * 2, radius * 2)
                    rect.center = ring.x, ring.y
                    angle = phase + t * 1.25
                    pg.draw.arc(layer, color, rect, angle, angle + 1.65, 2)
        for mote in self.particles.items:
            age = self.clock - mote.born
            if not 0 <= age < mote.duration:
                continue
            self.draw_particle(layer, mote, age)
        for flight in self.heals.items:
            age = self.clock - flight.born
            if flight.target is not None and 0 <= age < theme.VFX_HEAL_SECONDS:
                self.draw_heal(layer, flight, age)
        screen.blit(layer, clip, clip)

    @staticmethod
    def draw_particle(layer: pg.Surface, mote: Particle, age: float) -> None:
        """Draw splashes, drifting smoke, air streaks or stone shards."""
        progress = age / mote.duration
        fade = 1 - progress
        x = mote.x + mote.vx * age
        gravity = 126 if mote.style in (2, 3) else -33 if mote.smoke else 0
        y = mote.y + mote.vy * age + gravity * age**2
        radius = max(1, round(mote.size * (1 + progress if mote.smoke else .5 + fade * .5)))
        opacity = round((90 if mote.smoke else 224) * fade)
        color = (*mote.color, opacity)
        if mote.smoke:
            pg.draw.circle(layer, color, (x, y), radius)
        elif mote.style == 0:
            pg.draw.line(layer, color, (x, y), (x - mote.vx * .046, y - mote.vy * .046), 2)
        elif mote.style in (1, 3, 4):
            pg.draw.polygon(layer, color, ((x-radius, y+radius), (x, y-radius),
                                          (x+radius, y), (x+radius/2, y+radius)))
        elif mote.style == 5:
            pg.draw.line(layer, color, (x-radius, y), (x+radius, y))
            pg.draw.line(layer, color, (x, y-radius), (x, y+radius))
        else:
            pg.draw.circle(layer, color, (x, y), radius, int(mote.style == 2 and radius > 1))

    def draw_heal(self, layer: pg.Surface, flight: HealStream, age: float) -> None:
        """Draw green motes arcing into a healed ally and fading at the destination."""
        progress = age / theme.VFX_HEAL_SECONDS
        end_x, end_y = flight.target
        count = (7 if flight.strength else 5) if self.quality != "low" else 3
        for index in range(count):
            t = min(1., max(0., progress * 1.36 - index * .063))
            eased = 1 - (1 - t)**1.7
            bend = math.sin(math.pi * t)
            x = flight.x + (end_x - flight.x) * eased + (index % 3 - 1) * 10 * bend
            y = flight.y + (end_y - flight.y) * eased - (30 + index * 2.8) * bend
            alpha = round(220 * (1 - progress)**.85)
            color = (*theme.VFX_HEAL_COLOR, alpha)
            size = 3 if index == 0 or flight.strength else 2
            pg.draw.circle(layer, color, (x, y), size)
        if progress > .47:
            elapsed = (progress - .47) / .53
            pg.draw.circle(layer, (*theme.VFX_HEAL_COLOR, round(157 * (1 - elapsed))),
                           flight.target, round(8 + elapsed * 22), 2)

"""Delta-time portrait motion and fighter cues, independent of combat rules."""

from dataclasses import dataclass
import math

import pygame as pg

import theme

V = pg.Vector2
Anchor = int | tuple[int, int]


@dataclass(frozen=True)
class Cue:
    """Timed summoning, deployment, or merge effect at a slot or a map cell."""

    start: float
    duration: float
    color: theme.Color
    kind: str


@dataclass(frozen=True)
class Strike:
    """The painted sprite's recoil direction and visual start time."""

    start: float
    direction: V


class FighterVisuals:
    """Render short cues without touching positions, attacks, or balance."""

    def __init__(self) -> None:
        self.clock = 0.
        self.arrivals: dict[Anchor, Cue] = {}
        self.strikes: dict[Anchor, Strike] = {}
        self.focus: tuple[int, int] | None = None
        self.focus_amount = 0.
        self.ranges: dict[int, pg.Surface] = {}
        cue_span = theme.FIGHTER_INSPECTOR_SIZE * 2
        self.cue_layer = pg.Surface((cue_span, cue_span), pg.SRCALPHA)
        # Reused by each successive draw, including simultaneous card reveals.
        self.sparks = [V() for _ in range(max(theme.FIGHTER_MERGE_PARTICLES,
                                              theme.FIGHTER_SUMMON_PARTICLES))]

    def arrive(self, anchor: Anchor, kind: str, color: theme.Color) -> None:
        """Start one emergence cue on a visual anchor."""
        duration = {
            "summon": theme.FIGHTER_SUMMON_SECONDS,
            "deploy": theme.FIGHTER_DEPLOY_SECONDS,
            "merge": theme.FIGHTER_MERGE_SECONDS,
            "upgrade": theme.UPGRADE_SECONDS,
        }[kind]
        self.arrivals[anchor] = Cue(self.clock, duration, color, kind)

    def clear(self, anchor: Anchor) -> None:
        """Clear the previous occupant's animation at an empty anchor."""
        self.arrivals.pop(anchor, None)
        self.strikes.pop(anchor, None)

    def attack(self, anchor: Anchor, direction: V) -> None:
        """Trigger anticipation and recoil along the real aim direction."""
        axis = direction.normalize() if direction.length_squared() else V(0, -1)
        self.strikes[anchor] = Strike(self.clock, axis)

    def advance(self, dt: float, focus: tuple[int, int] | None) -> None:
        """Advance short effects and ease the active range in or out."""
        self.clock += dt
        if self.arrivals:
            for anchor, cue in tuple(self.arrivals.items()):
                if self.clock - cue.start >= cue.duration:
                    del self.arrivals[anchor]
        if self.strikes:
            for anchor, strike in tuple(self.strikes.items()):
                if self.clock - strike.start >= theme.FIGHTER_ATTACK_SECONDS:
                    del self.strikes[anchor]

        step = dt / theme.FIGHTER_RANGE_FADE_SECONDS
        if focus == self.focus and focus is not None:
            self.focus_amount = min(1., self.focus_amount + step)
        elif focus is None:
            self.focus_amount = max(0., self.focus_amount - step)
            if self.focus_amount == 0.:
                self.focus = None
        else:
            self.focus = focus
            self.focus_amount = min(step, 1.)

    @staticmethod
    def phase(anchor: Anchor) -> float:
        """Give each anchor a stable phase offset so units do not move in sync."""
        ordinal = anchor if isinstance(anchor, int) else 7 * anchor[0] + 13 * anchor[1]
        return ordinal * .83

    def pose(self, anchor: Anchor, base_size: int) -> tuple[int, V]:
        """Get a quantized sprite size and offset for idle, recoil and emergence."""
        offset = self.phase(anchor)
        rhythm = math.tau * self.clock / theme.FIGHTER_IDLE_SECONDS + offset
        scale = 1 + .035 * math.sin(rhythm)
        position = V(math.sin(rhythm * .83) * 1.2, math.cos(rhythm) * 1.55)
        strike = self.strikes.get(anchor)
        if strike is not None:
            age = (self.clock - strike.start) / theme.FIGHTER_ATTACK_SECONDS
            if age < .24:
                recoil = math.sin(math.pi * age / .24) * 3.4
            else:
                recoil = -math.sin(math.pi * (age - .24) / .76) * 4.6
            position += strike.direction * recoil
            scale *= 1 + .07 * math.sin(math.pi * age)
        cue = self.arrivals.get(anchor)
        if cue is not None:
            age = (self.clock - cue.start) / cue.duration
            eased = 1 - (1 - min(1., age * 1.8)) ** 3
            if cue.kind == "merge":
                scale *= .68 + .32 * eased + .21 * math.sin(math.pi * age)
            else:
                scale *= .42 + .58 * eased + .064 * math.sin(math.pi * age)
                position.y += (1 - eased) * min(9, base_size * .19)
                position.y -= base_size * theme.CARD_HOP * math.sin(math.pi * age)**2
        return max(8, 2 * round(base_size * scale / 2)), position

    def progress(self, anchor):
        cue = self.arrivals.get(anchor)
        return min(1., (self.clock-cue.start)/cue.duration) if cue else 1.

    def stretch(self, anchor, sprite):
        p = self.progress(anchor)
        if p >= 1:
            return sprite
        delta = theme.CARD_STRETCH * math.sin(math.tau*(p-.12)) * (1-p)
        w, h = sprite.get_size()
        return pg.transform.smoothscale(sprite, (round(w*(1-delta)), round(h*(1+delta))))

    def draw_arrival(self, target: pg.Surface, anchor: Anchor, center: V, size: int) -> None:
        """Paint a portal or expanding merge wave beneath a static portrait."""
        cue = self.arrivals.get(anchor)
        if cue is None:
            return
        layer = self.cue_layer
        layer.fill((0, 0, 0, 0))
        frame = layer.get_rect(center=center)
        center = V(layer.get_rect().center)
        progress = (self.clock - cue.start) / cue.duration
        fade = (1 - progress)**.8
        tone = (*cue.color, round(198 * fade))
        flash = (*theme.blend(cue.color, theme.FIGHTER_FLASH, .78), round(249 * fade))
        merged = cue.kind == "merge"
        radius = (.39 + progress * .65 if merged else .47 + progress * .14) * size
        if merged:
            pg.draw.circle(layer, flash, center, round(radius), 2)
            pg.draw.circle(layer, tone, center, round(radius * .77), 1)
            if progress < .19:
                pg.draw.circle(layer, flash, center, max(1, round(radius * .63)))
        else:
            portal = pg.Rect(0, 0, round(radius * 2), max(3, round(radius * 1.08)))
            portal.center = center + V(0, size * .33)
            for width, opacity in ((.86, 52), (.50, 86), (.16, 150)):
                beam = pg.Rect(0, 0, round(size*width), round(size*theme.CARD_BEAM))
                beam.midbottom = portal.center
                pg.draw.rect(layer, (*cue.color, round(opacity*fade)), beam, border_radius=4)
            pg.draw.ellipse(layer, tone, portal, 2)
            pg.draw.ellipse(layer, flash, portal.inflate(-5, -3), 1)
            for i in range(theme.CARD_RUNES):
                angle = i*math.tau/theme.CARD_RUNES + progress*theme.CARD_RUNE_SPEED
                dx, dy = math.cos(angle)*radius, math.sin(angle)*portal.h/2
                pg.draw.line(layer, flash, (portal.centerx+dx*.83, portal.centery+dy*.83),
                             (portal.centerx+dx*1.14, portal.centery+dy*1.14), 2)
        count = theme.FIGHTER_MERGE_PARTICLES if merged else theme.FIGHTER_SUMMON_PARTICLES
        phase = self.phase(anchor)
        for index in range(count):
            angle = math.tau * index / count + phase + progress * .83
            spread = radius * (.65 + .35 * ((index * 7) % count) / count)
            particle = self.sparks[index]
            particle.update(center.x + math.cos(angle)*spread,
                            center.y + math.sin(angle)*spread - (0 if merged else progress*size*.58))
            pg.draw.circle(layer, flash if index % 3 == 0 else tone, particle,
                           2 if index % 3 == 0 and progress < .65 else 1)
        target.blit(layer, frame)

    def draw_range(self, target: pg.Surface, center: V, radius: int,
                   strength: float | None = None) -> None:
        """Draw a softly feathered range overlay with an eased alpha."""
        amount = self.focus_amount if strength is None else strength
        if amount <= 0:
            return
        if radius not in self.ranges:
            edge = 10
            mid = radius + edge + 1
            surface = pg.Surface((mid * 2 + 1, mid * 2 + 1), pg.SRCALPHA)
            color = theme.FIGHTER_RANGE_COLOR
            for spread in range(edge, -edge, -1):
                alpha = round(110 * (1 - abs(spread) / edge)**1.8)
                pg.draw.circle(surface, (*color, alpha), (mid, mid), radius + spread)
            pg.draw.circle(surface, (*color, 15), (mid, mid), radius - edge)
            self.ranges[radius] = surface
        ring = self.ranges[radius]
        eased = amount * amount * (3 - 2 * amount)
        ring.set_alpha(round(255 * eased))
        target.blit(ring, ring.get_rect(center=center))

    def rank_particles(self, target: pg.Surface, center: V, size: int, stars: int) -> None:
        """Add a restrained orbit to the fully evolved fighter."""
        if stars < 3:
            return
        for index in range(3):
            angle = self.clock * 1.9 + math.tau * index / 3
            point = center + V(math.cos(angle) * .52, math.sin(angle) * .36) * size
            tint = theme.FIGHTER_FLASH if index == 0 else theme.FIGHTER_RANK_GLOW
            pg.draw.circle(target, tint, point, 1 + (index == 0))

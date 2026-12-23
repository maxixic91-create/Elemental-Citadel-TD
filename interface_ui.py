"""Transient interface state and lightweight overlay drawing for the HUD."""

from dataclasses import dataclass
import math

import pygame as pg

import theme

Point = tuple[int, int]
HoverKey = str | tuple[str, int] | tuple[str, int, int]


def ease_out(t: float) -> float:
    """Clamp an animation fraction and ease it to rest."""
    return 1 - (1 - max(0., min(1., t))) ** 3


@dataclass(frozen=True)
class Tooltip:
    """A stable hover identity and its current display text."""

    key: HoverKey
    title: str
    detail: str


@dataclass
class SlotDrag:
    """A pressed card with a bounded drag threshold."""

    index: int | tuple[int,int]
    origin: Point
    position: Point
    active: bool = False

    def move(self, point: Point) -> None:
        """Promote a click to a drag only after the pointer moves far enough."""
        self.position = point
        if not self.active:
            dx, dy = point[0] - self.origin[0], point[1] - self.origin[1]
            self.active = dx * dx + dy * dy >= theme.UI_DRAG_DISTANCE**2


class ButtonMotion:
    """Ease from the current paint, even if a pointer reverses midway."""
    def __init__(self, target, now):
        self.origin = self.target = target
        self.start = now

    def sample(self, target, now):
        t = ease_out((now-self.start)/theme.BUTTON_DURATION)
        if t == 1 or self.origin == self.target:
            current = self.target
        else:
            a, b = self.origin, self.target
            current = (theme.blend(a[0], b[0], t), theme.blend(a[1], b[1], t),
                       theme.blend(a[2], b[2], t), a[3]+(b[3]-a[3])*t,
                       a[4]+(b[4]-a[4])*t)
        if target != self.target:
            self.origin, self.target, self.start = current, target, now
        return current


class InterfaceMotion:
    """Hold transient input and animation data independently of the game model."""

    def __init__(self, gold: int) -> None:
        self.clock = 0.
        self.button_clock = 0.
        self.buttons = {}
        self.focus = None
        self.pressed = None
        self.pressed_until = 0.
        self.gold = float(gold)
        self.score = 0.
        self.hud_values = {}
        self.hud_changes = {}
        self.inspector_key = None
        self.inspector_since = -math.inf
        self.inspector_layer = pg.Surface(theme.INSPECTOR_BODY[2:])
        self.health = {}
        self.progress = 0.
        self.slot_hovers = [0.] * 8
        self.toast_layer = pg.Surface(theme.TOAST_RECT[2:], pg.SRCALPHA)
        self.drag: SlotDrag | None = None
        self.tooltip: Tooltip | None = None
        self.tooltip_since = 0.
        self.announced_wave = 0
        self.announced_at = -math.inf
        self.modal_time = 0.
        self.flashes: dict[str, float] = {}
        self.panel_layer: pg.Surface | None = None
        self.overlay_layer: pg.Surface | None = None

    def advance(self, dt: float, gold: int, progress: float, slot: int | None,
                tooltip: Tooltip | None) -> None:
        """Ease values using delta time independently of hitboxes and transactions."""
        self.clock += dt
        self.gold += (gold - self.gold) * -math.expm1(-theme.UI_GOLD_SPEED * dt)
        if abs(gold - self.gold) < .1:
            self.gold = float(gold)
        self.progress += (progress - self.progress) * -math.expm1(-theme.UI_WAVE_SPEED * dt)
        for i, value in enumerate(self.slot_hovers):
            target = float(i == slot)
            self.slot_hovers[i] = value + (target - value) * -math.expm1(-theme.UI_HOVER_SPEED * dt)
        if self.drag and self.drag.active:
            tooltip = None
        if tooltip is None or self.tooltip is None or self.tooltip.key != tooltip.key:
            self.tooltip_since = self.clock
        self.tooltip = tooltip

    def update_hud(self, dt, hp, max_hp, gold, mines, wave, score):
        """Track committed values so easing never restarts the pulse."""
        self.score += (score-self.score) * -math.expm1(-theme.HUD_SCORE_SPEED*dt)
        if abs(score-self.score) < .1:
            self.score = float(score)
        for key, value in (("throne", (hp, max_hp)), ("gold", gold), ("mine", mines),
                           ("wave", wave), ("score", score)):
            if self.hud_values.get(key, value) != value:
                self.hud_changes[key] = self.clock
            self.hud_values[key] = value

    def hud_pulse(self, key):
        age = (self.clock-self.hud_changes.get(key, -math.inf))/theme.HUD_PULSE_TIME
        return math.sin(math.pi * age)**2 if 0 < age < 1 else 0.

    def inspect(self, key):
        if key != self.inspector_key:
            if self.inspector_key is not None:
                self.inspector_since = self.clock
            self.inspector_key = key

    def inspector_pose(self):
        progress = ease_out((self.clock-self.inspector_since)/theme.INSPECTOR_SWAP_SECONDS)
        return round(255*progress), round(theme.INSPECTOR_SLIDE*(1-progress))

    def track_health(self, key, fraction, dt):
        previous = self.health.get(key, fraction)
        value = previous + (fraction-previous)*-math.expm1(-theme.INSPECTOR_BAR_SPEED*dt)
        self.health[key] = fraction if abs(value-fraction) < .001 else value

    def start_wave(self, wave: int) -> None:
        """Reset progress and start one wave announcement."""
        self.drag = None
        self.progress = 0.
        self.announced_wave = wave
        self.announced_at = self.clock

    def flash(self, key: str) -> None:
        """Mark a control after an unsuccessful funds check."""
        self.flashes[key] = self.clock

    def flash_amount(self, key: str) -> float:
        """Pulse the warning briefly and fade to normal."""
        age = self.clock - self.flashes.get(key, -math.inf)
        if not 0 <= age < theme.UI_GOLD_FLASH_SECONDS:
            return 0.
        t = age / theme.UI_GOLD_FLASH_SECONDS
        return (1 - t) * (.62 + .38 * math.cos(t * math.tau * 2))

    @staticmethod
    def toast_pose(remaining):
        age = theme.TOAST_DURATION - remaining
        enter = ease_out(age/theme.TOAST_IN)
        leave = ease_out(1-remaining/theme.TOAST_OUT)
        return round(255*enter*(1-leave)), round(theme.TOAST_SLIDE*(1-enter-leave))

    def tooltip_alpha(self) -> int:
        """Show a tooltip only after the pointer settles."""
        if self.tooltip is None:
            return 0
        age = self.clock - self.tooltip_since - theme.UI_HOVER_DELAY
        return round(255 * ease_out(age / theme.UI_TOOLTIP_FADE))

    def banner_pose(self) -> tuple[int, int]:
        """Return wave-banner alpha and vertical offset."""
        age = self.clock - self.announced_at
        if not 0 <= age < theme.UI_BANNER_SECONDS:
            return 0, 0
        enter = ease_out(age / .26)
        leave = ease_out((age - 1.04) / (theme.UI_BANNER_SECONDS - 1.04))
        return round(252 * enter * (1 - leave)), round(15 * (1 - enter) - 8 * leave)

    def layer(self, size: tuple[int, int], *, panel: bool) -> pg.Surface:
        """Reuse a compositing layer for sliding panels or floating UI."""
        image = self.panel_layer if panel else self.overlay_layer
        if image is None or image.get_size() != size:
            image = pg.Surface(size, pg.SRCALPHA)
            if panel:
                self.panel_layer = image
            else:
                self.overlay_layer = image
        return image

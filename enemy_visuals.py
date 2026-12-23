"""Painted enemy motion, impact feedback and pooled defeat effects."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import math
from random import Random
from typing import TYPE_CHECKING, Callable, Generic, TypeVar

import pygame as pg

import theme

if TYPE_CHECKING:
    from game import Enemy

V = pg.Vector2
T = TypeVar("T")


class Pool(Generic[T]):
    """Recycle preallocated short-lived visual events."""

    def __init__(self, factory: Callable[[], T], capacity: int) -> None:
        self.items = [factory() for _ in range(capacity)]
        self.cursor = 0

    def take(self) -> T:
        """Get the next slot, reusing the oldest slot when the pool wraps."""
        item = self.items[self.cursor]
        self.cursor = (self.cursor + 1) % len(self.items)
        return item


@dataclass(slots=True)
class Motion:
    """Visual state that does not feed back into enemy simulation."""

    previous_x: float
    previous_y: float
    last_hp: float
    trailing_hp: float
    phase: float = 0.
    facing_left: bool = False
    lean: float = 0.
    bob: float = 0.
    recoil: V = field(default_factory=V)
    flash_until: float = 0.
    hp_delay_until: float = 0.
    direct_damage: float = 0.
    pending_passive: float = 0.


@dataclass(slots=True)
class Number:
    """A damage amount moving up from its point of impact."""

    start: float = -math.inf
    x: float = 0.
    y: float = 0.
    damage: int = 0
    color: theme.Color = theme.TEXT
    heavy: bool = False
    reward: bool = False


@dataclass(slots=True)
class Fragment:
    """Small chip shed by a fallen enemy."""

    start: float = -math.inf
    x: float = 0.
    y: float = 0.
    vx: float = 0.
    vy: float = 0.
    size: int = 0
    color: theme.Color = theme.TEXT


@dataclass(slots=True)
class Coin:
    """An ornamental coin on its way to the already-updated gold counter."""

    start: float = -math.inf
    x: float = 0.
    y: float = 0.
    bend: float = 0.


class EnemyVisuals:
    """Keep rendered poses and effects separate from health and positions."""

    def __init__(self, pictures: dict[str, pg.Surface]) -> None:
        self.clock = 0.
        self.pictures = pictures
        self.motion: dict[Enemy, Motion] = {}
        self.poses: dict[tuple[str, bool, int, int], pg.Surface] = {}
        self.shadows: dict[int, pg.Surface] = {}
        self.labels: OrderedDict[tuple[int, theme.Color, bool, bool], pg.Surface] = OrderedDict()
        self.numbers = Pool(Number, theme.ENEMY_NUMBER_CAPACITY)
        self.debris = Pool(Fragment, theme.ENEMY_DEBRIS_CAPACITY)
        self.coins = Pool(Coin, theme.ENEMY_COIN_CAPACITY)
        self.rng = Random(theme.ENEMY_EFFECT_SEED)

    def advance(self, dt: float) -> None:
        """Advance only the clock used by short-lived effects."""
        self.clock += dt

    def track(self, enemy: Enemy) -> Motion:
        """Get or initialize a body's visual state."""
        state = self.motion.get(enemy)
        if state is None:
            state = Motion(enemy.pos.x, enemy.pos.y, enemy.spec.hp, enemy.spec.hp)
            self.motion[enemy] = state
        return state

    def observe(self, enemy: Enemy, dt: float) -> None:
        """Observe movement and passive damage without modifying the enemy."""
        state = self.track(enemy)
        dx, dy = enemy.pos.x - state.previous_x, enemy.pos.y - state.previous_y
        distance = math.hypot(dx, dy)
        if abs(dx) > .1:
            state.facing_left = dx < 0
        if distance > .03:
            state.phase += math.tau * distance / theme.ENEMY_STEP_PIXELS.get(enemy.spec.kind, 28)
        lean = max(-6., min(6., -dy / max(distance, .01) * 6.))
        if state.facing_left:
            lean *= -1
        state.lean += (lean - state.lean) * min(1., dt * 13)
        target_bob = (1 - math.cos(state.phase)) * 1.45 if distance > .03 else 0.
        state.bob += (target_bob - state.bob) * min(1., dt * 25)
        state.recoil *= math.exp(-theme.ENEMY_RECOIL_FALLOFF * dt)
        state.previous_x, state.previous_y = enemy.pos.x, enemy.pos.y
        hp = max(0., enemy.hp)
        if self.clock >= state.hp_delay_until:
            state.trailing_hp = hp + (state.trailing_hp - hp) * math.exp(
                -theme.ENEMY_HP_FOLLOW_RATE * dt,
            )
        state.pending_passive += max(0., state.last_hp - enemy.hp - state.direct_damage)
        if state.pending_passive >= 5:
            color = theme.ELEMENT_COLORS[1] if enemy.burn > 0 else theme.MUTED
            self.add_number(enemy, state.pending_passive, color, False)
            state.pending_passive = 0.
        state.direct_damage = 0.
        state.last_hp = enemy.hp

    def hit(self, enemy: Enemy, damage: float, color: theme.Color, source: V,
            *, heavy: bool = False) -> None:
        """Add a flash, displacement and number for a resolved hit."""
        state = self.track(enemy)
        state.flash_until = self.clock + theme.ENEMY_HIT_SECONDS * (1.3 if heavy else 1.)
        state.hp_delay_until = self.clock + theme.ENEMY_HP_DELAY_SECONDS
        state.direct_damage += damage
        axis = enemy.pos - source
        if axis.length_squared() > .01:
            force = 10. if heavy else 6.
            if enemy.spec.kind == "boss":
                force *= .55
            state.recoil += axis.normalize() * force
            if state.recoil.length_squared() > 11**2:
                state.recoil.scale_to_length(11.)
        self.add_number(enemy, damage, color, heavy)

    def add_number(self, enemy: Enemy, damage: float, color: theme.Color, heavy: bool) -> None:
        """Populate one pooled number at the enemy's rendered location."""
        origin_x = enemy.pos.x + self.rng.uniform(-4, 4)
        origin_y = enemy.pos.y - theme.ENEMY_SIZES.get(enemy.spec.kind, 34) * .57
        x, y = origin_x, origin_y - 17
        for offset in (0, 1, -1, 2, -2):
            candidate = origin_x + offset*theme.FIELD_NUMBER_GAP
            blocked = False
            for other in self.numbers.items:
                age = self.clock - other.start
                if not 0 <= age < .30 or abs(other.x - candidate) >= theme.FIELD_NUMBER_GAP:
                    continue
                previous_y = other.y - self.number_rise(age)
                if abs(previous_y - origin_y) < 18:
                    blocked = True
                    break
            if not blocked:
                x, y = candidate, origin_y
                break
        number = self.numbers.take()
        number.start = self.clock
        number.x, number.y = x, y
        number.damage = max(1, round(damage))
        number.color, number.heavy = color, heavy
        number.reward = False

    def add_reward(self, position, amount, *, mine=False):
        """Display an already committed reward without touching the economy."""
        if amount <= 0:
            return
        number = self.numbers.take()
        number.start = self.clock
        number.reward, number.heavy = True, False
        number.color, number.damage = theme.FIELD_REWARD, amount
        number.x = position.x
        number.y = position.y - (43 if mine else 4)
        if not mine or position.y < 200:
            number.x += theme.FIELD_REWARD_SHIFT
            if mine:
                number.y = position.y + 18

    @staticmethod
    def number_rise(age: float) -> float:
        """Use the same eased vertical motion for label layout and rendering."""
        progress = min(1., age / theme.ENEMY_DAMAGE_NUMBER_SECONDS)
        return theme.FIELD_NUMBER_RISE * (1 - (1 - progress)**1.5)

    def leave(self, enemy: Enemy) -> None:
        """Forget the pose of an enemy that left the battlefield."""
        self.motion.pop(enemy, None)

    def defeat(self, enemy: Enemy, reward=None) -> None:
        """Scatter painted-color chips and release decorative coin sprites."""
        position = enemy.pos
        self.add_reward(position, enemy.spec.reward if reward is None else reward)
        color = theme.ENEMY_REWARD_ACCENT.get(enemy.spec.kind, theme.TEXT)
        count = 16 if enemy.spec.kind == "boss" else 9
        for _ in range(count):
            piece = self.debris.take()
            piece.start = self.clock
            piece.x, piece.y = position.x, position.y
            piece.vx = self.rng.uniform(-88, 88)
            piece.vy = self.rng.uniform(-123, -27)
            piece.size = self.rng.randint(2, 5)
            piece.color = theme.blend(color, theme.ENEMY_HIT_WHITE, self.rng.uniform(0., .43))
        for index in range(3 if enemy.spec.kind in ("boss", "relic") else 1):
            coin = self.coins.take()
            coin.start = self.clock + index * .07
            coin.x = position.x + self.rng.uniform(-7, 7)
            coin.y = position.y - 7
            coin.bend = self.rng.uniform(-72, 72)
        self.leave(enemy)

    def pose(self, enemy: Enemy) -> tuple[V, bool, int, int]:
        """Return the drawn center, facing, lean bucket and flash level."""
        state = self.motion.get(enemy)
        if state is None:
            return enemy.pos, False, 0, 0
        center = enemy.pos + state.recoil - V(0, state.bob)
        rocking = min(2.5, state.bob) * math.sin(state.phase)
        tilt = round((state.lean + rocking) / 3) * 3
        left = state.flash_until - self.clock
        flash = 2 if left > .065 else 1 if left > 0. else 0
        return center, state.facing_left, tilt, flash

    def sprite(self, kind: str, facing: bool, angle: int, flash: int) -> pg.Surface | None:
        """Reuse quantized rotations and two white-flash masks."""
        key = kind, facing, angle, flash
        if key in self.poses:
            return self.poses[key]
        image = self.pictures.get(kind)
        if image is None:
            return None
        if flash:
            normal = self.sprite(kind, facing, angle, 0)
            if normal is None:
                return None
            pose = normal.copy()
            mask = pg.mask.from_surface(normal, threshold=36)
            white = pg.Surface(normal.get_size(), pg.SRCALPHA)
            strength = 208 if flash == 2 else 109
            mask.to_surface(white, setcolor=(*theme.ENEMY_HIT_WHITE, strength),
                            unsetcolor=(0, 0, 0, 0))
            pose.blit(white, (0, 0))
        else:
            factor = theme.ENEMY_SIZES.get(kind, 34) / max(image.get_size())
            dims = tuple(max(1, round(dim * factor)) for dim in image.get_size())
            pose = pg.transform.smoothscale(image, dims)
            if facing:
                pose = pg.transform.flip(pose, True, False)
            if angle:
                pose = pg.transform.rotozoom(pose, angle, 1.)
        self.poses[key] = pose
        return pose

    def shadow(self, size: int) -> pg.Surface:
        """Cache a soft contact shadow rather than tilting it with the sprite."""
        if size not in self.shadows:
            shadow = pg.Surface((size + 4, max(12, size // 2)), pg.SRCALPHA)
            rect = shadow.get_rect()
            for margin, alpha in ((0, 28), (2, 49), (4, 81), (6, 104)):
                pg.draw.ellipse(shadow, (*theme.ENEMY_SHADOW, alpha),
                                rect.inflate(-margin * 2, -margin))
            self.shadows[size] = shadow
        return self.shadows[size]

    def hp_bar(self, target: pg.Surface, enemy: Enemy, ground: V, width: int) -> None:
        """Draw immediate HP and a delayed ivory tail."""
        height = 5 if enemy.spec.kind == "boss" else 4
        bar = pg.Rect(ground.x - width / 2, ground.y - width * .57 - 8, width, height)
        pg.draw.rect(target, theme.ENEMY_BAR_BACK, bar, border_radius=2)
        state = self.motion.get(enemy)
        hp = max(0., enemy.hp)
        trailing = max(hp, state.trailing_hp if state is not None else hp)
        for value, color in ((trailing, theme.ENEMY_BAR_TAIL),
                             (hp, theme.GOLD if enemy.spec.kind in ("relic", "boss")
                              else theme.ENEMY_BAR_NORMAL)):
            fill = round((bar.width - 2) * min(1., value / enemy.spec.hp))
            if fill:
                pg.draw.rect(target, color, (bar.x + 1, bar.y + 1, fill, bar.height - 2),
                             border_radius=1)

    def draw_world(self, screen: pg.Surface, font: Callable[[int, str], pg.font.Font]) -> None:
        """Render fading stone chips and floating damage on the battlefield."""
        for fragment in self.debris.items:
            age = self.clock - fragment.start
            if not 0 <= age < theme.ENEMY_FRAGMENT_SECONDS:
                continue
            fade = 1 - age / theme.ENEMY_FRAGMENT_SECONDS
            x = fragment.x + fragment.vx * age
            y = fragment.y + fragment.vy * age + 130 * age * age
            size = max(1, round(fragment.size * fade))
            color = theme.blend(theme.ROAD_UNDERLAY, fragment.color, fade)
            pg.draw.polygon(screen, color, ((x-size, y), (x+size, y-size), (x+size/2, y+size)))
        clip = screen.get_clip()
        for number in self.numbers.items:
            age = self.clock - number.start
            if not 0 <= age < theme.ENEMY_DAMAGE_NUMBER_SECONDS:
                continue
            progress = age / theme.ENEMY_DAMAGE_NUMBER_SECONDS
            key = number.damage, number.color, number.heavy, number.reward
            image = self.labels.get(key)
            if image is None:
                face = font(theme.TYPE_XL if number.heavy else theme.TYPE_COPY, "numeric")
                text = f"+{number.damage} G" if number.reward else f"{number.damage}{'!' if number.heavy else ''}"
                outline = face.render(text, True, theme.UI_TEXT_EDGE)
                color = number.color if number.reward else theme.blend(number.color, theme.ENEMY_HIT_WHITE, .32)
                message = face.render(text, True, color)
                image = pg.Surface((message.get_width() + 5, message.get_height() + 4), pg.SRCALPHA)
                for dx, dy in theme.FIELD_NUMBER_EDGE:
                    image.blit(outline, (2+dx, 2+dy))
                    image.blit(outline, (3+dx, 2+dy))
                image.blit(message, (2, 2))
                image.blit(message, (3, 2))
                self.labels[key] = image
                if len(self.labels) > theme.ENEMY_TEXT_CACHE:
                    self.labels.popitem(last=False)
            else:
                self.labels.move_to_end(key)
            fade = min(1., (1-progress)/theme.FIELD_NUMBER_FADE)
            image.set_alpha(round(255*fade*fade*(3-2*fade)))
            center = (number.x, number.y-self.number_rise(age))
            screen.blit(image, image.get_rect(center=center).clamp(clip))

    def draw_coins(self, screen: pg.Surface, project=None) -> None:
        """Animate short hop-and-fly trails from the battlefield to the gold HUD."""
        gold_x, gold_y = theme.GOLD_HUD_TARGET
        if project:
            gold_x, gold_y = project((gold_x, gold_y))
        for coin in self.coins.items:
            age = self.clock - coin.start
            if not 0 <= age < theme.ENEMY_COIN_SECONDS:
                continue
            progress = age / theme.ENEMY_COIN_SECONDS
            sx, sy = project((coin.x, coin.y)) if project else (coin.x, coin.y)
            if progress < .30:
                x, y = sx, sy - math.sin(math.pi * progress / .60) * 18
            else:
                t = (progress - .30) / .70
                eased = t * t * (3 - 2 * t)
                x = sx + (gold_x - sx) * eased + math.sin(math.pi * t) * coin.bend
                y = sy - 18 + (gold_y - sy + 18) * eased - math.sin(math.pi * t) * 28
            width = max(3, round(8 * (.48 + abs(math.cos(progress * math.tau * 1.45)) * .52)))
            rect = pg.Rect(0, 0, width, 8)
            rect.center = (x, y)
            pg.draw.ellipse(screen, theme.OUTLINE, rect.inflate(2, 2))
            pg.draw.ellipse(screen, theme.GOLD, rect)
            pg.draw.ellipse(screen, theme.PRIMARY_HOVER, rect.inflate(-2, -2), 1)

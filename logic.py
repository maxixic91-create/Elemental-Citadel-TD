"""Rules and balance for Elemental Citadel TD, independent of Pygame."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from random import Random
import upgrades as up

from theme import ELEMENT_COLORS as COLORS


from balance import (LEVELS, SUMMON_PRICE, MINE_PRICE, BARRACKS_PRICE, INTEREST_CAP, MAX_WAVE,
                     EnemySpec, wave_roster, START_GOLD, INTEREST_DIVISOR, WAVE_BASE,
                     WAVE_GROWTH, THRONE_BASE, THRONE_GROWTH)

Cell = tuple[int, int]
from maps import MAPS
ROUTE = MAPS[0].roads[0]
HIGHLANDS = MAPS[0].slots

ELEMENTS = ("Воздух", "Огонь", "Вода", "Земля", "Магия", "Свет", "Тьма")
SYMBOLS = ("≈", "▲", "●", "■", "✦", "✚", "◆")
ROLE_NAMES = {
    "damage": "Урон", "tank": "Танк", "healer": "Целитель",
    "support": "Поддержка",
}
EFFECT_NAMES = {
    "rapid": "Скорострельность", "slow": "Замедление", "burn": "Поджог",
    "stun": "Оглушение", "splash": "Урон по площади", "guard": "Укрепление",
    "heal": "Лечение", "focus": "Усиление союзников", "pierce": "Пробой брони",
}
ULTIMATES = {
    "damage": "Импульс: мощный выстрел каждые 5 атак.",
    "tank": "Бастион: усиленный щит Трона и оглушение каждые 5 атак.",
    "healer": "Возрождение: лечит Трон и бойцов каждые 5 атак.",
    "support": "Резонанс: замедляет врагов вокруг цели каждые 5 атак.",
}


@dataclass(frozen=True)
class Species:
    """Base qualities of one summonable species."""

    name: str
    role: str
    damage: int
    radius: int
    interval: float
    effect: str


CATALOG: tuple[tuple[Species, ...], ...] = (
    (
        Species("Ветерок", "damage", 11, 137, .52, "rapid"),
        Species("Воздуходувка", "support", 13, 150, .8, "stun"),
        Species("Ураган", "damage", 21, 152, .61, "splash"),
    ),
    (
        Species("Искорка", "damage", 14, 134, .53, "rapid"),
        Species("Уголёк", "damage", 15, 144, .76, "burn"),
        Species("Феникс", "damage", 25, 151, .72, "burn"),
    ),
    (
        Species("Капля", "support", 11, 139, .65, "slow"),
        Species("Ручей", "healer", 11, 147, .72, "heal"),
        Species("Прилив", "support", 19, 163, .66, "slow"),
    ),
    (
        Species("Галька", "tank", 15, 119, .73, "guard"),
        Species("Кремень", "tank", 18, 127, .86, "stun"),
        Species("Монолит", "tank", 26, 142, .85, "guard"),
    ),
    (
        Species("Всполох", "damage", 17, 151, .82, "splash"),
        Species("Руна", "support", 12, 157, .72, "focus"),
        Species("Архимаг", "damage", 28, 160, .80, "splash"),
    ),
    (
        Species("Лучик", "healer", 12, 143, .65, "heal"),
        Species("Маяк", "support", 14, 156, .76, "focus"),
        Species("Серафим", "healer", 20, 155, .63, "heal"),
    ),
    (
        Species("Сумрак", "damage", 16, 145, .69, "pierce"),
        Species("Тень", "support", 14, 146, .67, "slow"),
        Species("Затмение", "damage", 24, 169, .67, "pierce"),
    ),
)


@dataclass(frozen=True)
class ElementalInstance:
    """An elemental or hybrid described by its star rank and parent IDs."""

    element: int
    variant: int
    stars: int = 1
    partner: tuple[int, int] | None = None

    ranks: tuple[int, ...] = up.BASE_RANKS
    spent: int = 0
    third: tuple[int,int] | None = None
    rune: int | None = None
    mastery: int | None = None
    # Acquisition history never affects matching, portraits or recipe discovery.
    paid: int = field(default=0,compare=False)
    sale_after: float = field(default=0.,compare=False,repr=False)

    @property
    def invested(self):
        return self.paid+self.spent

    @property
    def resale(self):
        return max(0,self.invested)*up.SALE_PERCENT//100

    @property
    def confirm_sale(self):
        return self.invested>=up.CONFIRM_AT or self.spent>0 or self.partner is not None or self.stars>1 or not self.resale

    @property
    def level(self):
        return sum(self.ranks)

    @property
    def ceiling(self):
        return sum(len(branch[2]) for branch in up.BRANCHES[:self.branches])

    @property
    def needs_choice(self):
        return self.level+1 in (up.RUNE_LEVEL,up.MASTERY_LEVEL)

    @property
    def rune_period(self):
        return up.RHYTHM_SHOTS if self.mastery==0 else up.RUNE_SHOTS

    @property
    def splash_radius(self):
        return up.SPLASH_RADIUS + up.SPLASH_STEP*self.ranks[1]

    @property
    def guard_heal(self):
        return up.HEAL_BASE*max(1,self.effects.count('heal'))+up.HEAL_STEPS[self.ranks[0]]

    @property
    def parents(self):
        return tuple(p for p in ((self.element,self.variant),self.partner,self.third) if p)

    @property
    def recipe(self):
        return tuple(e for e,_ in self.parents)

    @property
    def passive(self):
        if self.partner:
            return up.PASSIVES[tuple(sorted((self.element, self.partner[0])))]

    @property
    def branches(self):
        return len(up.BRANCHES) if self.partner else up.STAT_BRANCHES

    def price(self, branch):
        if 0 <= branch < self.branches:
            costs = up.BRANCHES[branch][2]
            if self.ranks[branch] < len(costs):
                return costs[self.ranks[branch]]

    def improved(self, branch, choice=None):
        if self.needs_choice != (choice in (0,1)) or choice not in (None,0,1):
            return None
        result = self.forecast(branch)
        if result is None or choice is None:
            return result
        if result.level == up.RUNE_LEVEL:
            return replace(result,rune=choice)
        return replace(result,mastery=choice)

    def forecast(self, branch):
        price = self.price(branch)
        if price is not None:
            ranks = list(self.ranks)
            ranks[branch] += 1
            return replace(self, ranks=tuple(ranks), spent=self.spent+price)

    @property
    def species(self) -> Species:
        """Return the primary species."""
        return CATALOG[self.element][self.variant]

    @property
    def name(self) -> str:
        """Return the unit's localized name."""
        if self.partner is None:
            return self.species.name
        if self.third:
            return up.TRIPLES[self.recipe]
        if (self.element, self.variant, *self.partner) == (1, 0, 2, 0):
            return "Паровой Алхимик"
        return f"{self.species.name} / {CATALOG[self.partner[0]][self.partner[1]].name}"

    @property
    def effects(self) -> tuple[str, ...]:
        """Return both inherited effect entries for hybrids."""
        if self.partner is None:
            return (self.species.effect,)
        return tuple(CATALOG[e][v].effect for e,v in self.parents)

    @property
    def role(self) -> str:
        """Return the main tactical role, including hybrid priorities."""
        if self.partner is None:
            return self.species.role
        roles = (self.species.role, CATALOG[self.partner[0]][self.partner[1]].role)
        return next(role for role in ("healer", "tank", "support", "damage")
                    if role in roles)

    @property
    def damage(self) -> int:
        """Scale the base damage by rarity, parents and star rank."""
        base = self.species.damage
        if self.partner is not None:
            base = (base + CATALOG[self.partner[0]][self.partner[1]].damage) / 2 + 9
        if self.third:
            base *= up.TRIPLE_POWER
        return round(base * (1, 1.54, 2.35)[self.stars - 1] * (1 + up.DAMAGE_STEP*self.ranks[0]))

    @property
    def radius(self) -> int:
        """Return the attack radius in map pixels."""
        base = self.species.radius
        if self.partner is not None:
            base = max(base, CATALOG[self.partner[0]][self.partner[1]].radius) + 6
        return base + 7 * (self.stars - 1) + up.RANGE_STEP*self.ranks[1]

    @property
    def interval(self) -> float:
        """Return the period between attacks, including rapid-fire bonuses."""
        base = self.species.interval
        if self.partner is not None:
            base = min(base, CATALOG[self.partner[0]][self.partner[1]].interval)
        return base * .83 ** self.effects.count("rapid") * .94 ** (self.stars - 1) / (1 + up.RATE_STEP*self.ranks[2])


def summon(rng: Random) -> ElementalInstance:
    """Choose a uniform element and independently apply the 45/45/10 split."""
    element = rng.randrange(len(CATALOG))
    roll = rng.randrange(100)
    variant = 0 if roll < 45 else 1 if roll < 90 else 2
    return ElementalInstance(element, variant)


def combine_elementals(
    first: ElementalInstance, second: ElementalInstance,
) -> ElementalInstance | None:
    """Carry paid inputs once. Refunded upgrades never become new capital."""
    result=_recipe(first,second)
    if result is not None:
        return replace(result,paid=first.paid+second.paid,sale_after=max(first.sale_after,second.sale_after))


def _recipe(first,second):
    if first.stars != second.stars:
        return None
    first, second = (replace(parent, ranks=up.BASE_RANKS, spent=0, rune=None, mastery=None) for parent in (first, second))
    if first == second:
        return replace(first, stars=first.stars + 1) if first.stars < 3 else None
    if first.partner or second.partner:
        pair, single = (first,second) if first.partner else (second,first)
        if not single.partner and not pair.third and (*pair.recipe,single.element) in up.TRIPLES:
            return replace(pair, third=(single.element,single.variant))
        return None
    if first.element == second.element:
        if {first.variant, second.variant} == {0, 1}:
            return ElementalInstance(first.element, 2, first.stars)
        return None
    primary, secondary = sorted((first, second), key=lambda unit: unit.element)
    return replace(primary, partner=(secondary.element, secondary.variant))


@dataclass
class ReserveCombat:
    """Combat state follows a recalled fighter while its recipe stays immutable."""
    disabled: float = 0.
    cooldown: float = 0.
    shots: int = 0

    def advance(self, dt):
        self.disabled = max(0., self.disabled-dt)
        if not self.disabled:
            self.cooldown = max(0., self.cooldown-dt)


@dataclass
class Inventory:
    """Eight slots shared by summoning, deployment and merging."""

    slots: list[ElementalInstance | None] = field(default_factory=lambda: [None] * LEVELS[-1][1])
    capacity: int = LEVELS[-1][1]
    combat: dict[int, ReserveCombat] = field(default_factory=dict)

    def move(self, source, target):
        self.slots[target], self.slots[source] = self.slots[source], None
        if source in self.combat:
            self.combat[target] = self.combat.pop(source)

    @property
    def full(self):
        return None not in self.slots[:self.capacity]

    def try_summon(
        self, economy: "EconomyManager", rng: Random, price=SUMMON_PRICE,
    ) -> tuple[int | None, str]:
        """Check for a free slot and funds, then complete the purchase."""
        if self.full:
            return None, "Инвентарь заполнен"
        if economy.gold < price:
            return None, "Для призыва нужно 20 золота"
        index = self.slots.index(None)
        unit = summon(rng)
        economy.try_spend(price)
        self.slots[index] = replace(unit,paid=price)
        return index, f"Призван: {unit.name}"

    def try_merge_slots(self, first: int, second: int) -> ElementalInstance | None:
        """Replace the source slot and clear the other on success."""
        if first == second or not all(0 <= i < self.capacity for i in (first, second)):
            return None
        source, target = self.slots[first], self.slots[second]
        if source is None or target is None:
            return None
        result = combine_elementals(source, target)
        if result is not None:
            # A new fighter starts its own attack sequence, but merging cannot cleanse a disable.
            remaining = max(self.combat.pop(i, ReserveCombat()).disabled for i in (first,second))
            if remaining:
                self.combat[first] = ReserveCombat(disabled=remaining)
            self.slots[first], self.slots[second] = result, None
        return result


@dataclass
class Throne:
    """Player stronghold and its short-lived combat protection."""

    hp: int = 24
    max_hp: int = 24
    level: int = 1
    shield: int = 0

    @property
    def upgrade_cost(self) -> int:
        """Return the next upgrade price."""
        return THRONE_BASE + THRONE_GROWTH * (self.level - 1)

    def upgrade(self, economy: "EconomyManager") -> bool:
        """Increase capacity and restore health if the purchase is valid."""
        if self.level >= 3 or not economy.try_spend(self.upgrade_cost):
            return False
        self.level += 1
        self.max_hp += 6
        self.heal(9)
        return True

    def hurt(self, damage: int) -> None:
        """Absorb damage through the shield, then deduct the remainder."""
        absorbed = min(max(0, damage), self.shield)
        self.shield -= absorbed
        self.hp = max(0, self.hp - max(0, damage - absorbed))

    def heal(self, amount: int) -> None:
        """Restore HP while the throne is still standing."""
        if self.hp > 0:
            self.hp = min(self.max_hp, self.hp + max(0, amount))


@dataclass
class EconomyManager:
    """Transactions, mine income and end-of-wave interest."""

    gold: int = START_GOLD
    events: object = field(default=None, repr=False, compare=False)

    def change(self, amount):
        self.gold += amount
        if amount and self.events is not None:
            self.events.emit("onGoldChange", gold=self.gold, delta=amount)

    def try_spend(self, amount: int) -> bool:
        """Debit a valid price only when it can be covered."""
        if not 0 <= amount <= self.gold:
            return False
        self.change(-amount)
        return True

    def settle_wave(self, wave: int, bonus=None) -> tuple[int, int]:
        """Calculate interest before granting the wave bonus."""
        interest = min(self.gold // INTEREST_DIVISOR, INTEREST_CAP)
        reward = WAVE_BASE + wave * WAVE_GROWTH if bonus is None else bonus
        self.change(interest + reward)
        return reward, interest


@dataclass
class BoardManager:
    """Maintain placement validity and occupancy."""

    occupied: set[Cell] = field(default_factory=set)
    platforms: tuple = HIGHLANDS

    def placement_error(self, cell: Cell) -> str:
        """Explain why a position is invalid, or return the empty string."""
        if cell not in self.platforms:
            return "Выберите свободную зелёную площадку"
        if cell in self.occupied:
            return "Площадка уже занята"
        return ""

    def place(self, cell: Cell) -> bool:
        """Reserve a valid empty highland tile."""
        if self.placement_error(cell):
            return False
        self.occupied.add(cell)
        return True



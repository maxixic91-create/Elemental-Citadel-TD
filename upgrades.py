"""Настройка улучшений и пассивных эффектов по парам стихий."""
from dataclasses import dataclass

# Колонки: название, значок, цены последовательных покупок в золоте.
BRANCHES = (
    ("Урон", "damage", (25, 45, 80)),
    ("Радиус", "range", (20, 35, 60)),
    ("Темп", "tempo", (30, 50, 85)),
    ("Сила", "arcane", (35, 65)),
    ("Частота", "tempo", (40, 75)),
)
DAMAGE_STEP = .15  # доля базового урона за уровень
RANGE_STEP = 10  # пикселей за уровень
RATE_STEP = .12  # доля базовой частоты выстрелов
SALE_PERCENT = 60  # целые проценты оплаченной стоимости действующего бойца
CONFIRM_AT = 40  # стоимость вложений для предупреждения
REFUND = .75  # доля вложений при слиянии, округление вниз
POWER_STEP = .5  # прирост силы пассивки за уровень
TRIGGERS = (5, 4, 3)  # каждый N-й выстрел по уровню частоты
AREA = 78  # радиус действия в пикселях
WOUNDED = .5  # порог доли здоровья для испепеления
SHIELD_CAP = 9  # потолок щита от пассивок
BURN_SECONDS = 2.  # длительность огня
MUD_DAMAGE = .25  # доля урона от трясины
BASE_RANKS = (0,) * len(BRANCHES)


@dataclass(frozen=True)
class Passive:
    name: str
    description: str
    action: str
    value: float
    target: str = "single"
    condition: str = ""


# Значения: доля урона, секунды контроля, урон огня в секунду или единицы лечения/щита.
PASSIVES = {
    (0,1): Passive("Огненный вихрь", "Поджигает группу", "burn", 9, "area"),
    (0,2): Passive("Шквал", "Замедляет группу", "slow", 2.4, "area"),
    (0,3): Passive("Обвал", "Оглушает группу", "stun", .55, "area"),
    (0,4): Passive("Разряд", "Бьёт ближайшего соседа цели", "hit", 1.3, "neighbor"),
    (0,5): Passive("Попутный ветер", "Лечит самого раненого рыцаря", "heal_one", 12),
    (0,6): Passive("Вакуум", "Бьёт цель без соседей", "hit", 1.6, condition="alone"),
    (1,2): Passive("Паровой взрыв", "Ранит группу", "hit", .75, "area"),
    (1,3): Passive("Расплав", "Поджигает цель с бронёй", "burn", 20, condition="armor"),
    (1,4): Passive("Детонация", "Взрывает горящую цель", "hit", 1.25, "area", "burning"),
    (1,5): Passive("Солнечная печать", "Лечит Трон", "heal", 1),
    (1,6): Passive("Испепеление", "Бьёт цель с малым запасом здоровья", "hit", 1.8, condition="wounded"),
    (2,3): Passive("Трясина", "Замедляет и ранит группу", "mud", 1.8, "area"),
    (2,4): Passive("Ледяная печать", "Оглушает замедленную цель", "stun", 1.4, condition="slow"),
    (2,5): Passive("Родник", "Лечит всех рыцарей", "heal_all", 8),
    (2,6): Passive("Омут", "Ранит замедленных врагов", "hit", 1.4, "area", "slow"),
    (3,4): Passive("Разлом", "Бьёт группу бронированных врагов", "hit", 1.5, "area", "armor"),
    (3,5): Passive("Бастион", "Укрепляет щит Трона", "shield", 2),
    (3,6): Passive("Оковы", "Оглушает цель с бронёй", "stun", 1.6, condition="armor"),
    (4,5): Passive("Сияние", "Лечит Трон и всех рыцарей", "radiance", 1),
    (4,6): Passive("Эхо", "Повторяет удар", "hit", 1.),
    (5,6): Passive("Равновесие", "Лечит Трон, при полном здоровье даёт щит", "balance", 1),
}
STAT_BRANCHES = 3  # общие ступени доступны с одной звезды
RUNE_LEVEL = 3
MASTERY_LEVEL = 6
RUNE_SHOTS = 6
RHYTHM_SHOTS = 5
RUNE_BONUS = .25
SPLASH_RADIUS = 42
SPLASH_STEP = 2
HEAL_BASE = 7
HEAL_STEPS = (0,0,1,2)
RUNE_RANGE = 78
RUNE_SHIELD_CAP = 28
FAR_FRACTION = 2/3
EXECUTE_HP = .30
AMBUSH_HP = .80
RUNE_BURN = 2.
LONG_BURN = 3.
RUNE_STRIKE_RADIUS = 22
RADIANCE_GUARD = 4  # лечение рыцарей относительно лечения Трона

POINT_STEP = 1  # целочисленные очки лечения Трона и щита за уровень


def strength(unit):
    spec = unit.passive
    if spec.action in ("heal", "balance", "radiance", "shield"):
        return spec.value + POINT_STEP*unit.ranks[3]
    return spec.value * (1 + unit.ranks[3]*POWER_STEP)
# Сначала пара, затем одиночный боец того же ранга. Вариант любой.
TRIPLES = {
    (1,2,0): "Владыка бурь",
    (0,3,5): "Страж рассвета",
    (4,6,1): "Пламя бездны",
}
TRIPLE_POWER = 1.18  # множитель урона исходной пары за третьего бойца

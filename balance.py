"""Параметры забега и состав кампании."""
from collections.abc import Iterable
from dataclasses import dataclass, replace

TICK_HZ = 60  # шагов за игровую секунду
SPEEDS = (1, 2)  # шагов за такт часов
FRAME_LIMIT = .5  # предел компенсации задержки кадра, с
MINE_INTERVAL, MINE_YIELD = 5, 3  # секунды и золото за выплату
START_GOLD = 160  # начальный запас
INTEREST_DIVISOR = 10  # одна монета за каждые десять
WAVE_BASE, WAVE_GROWTH = 24, 3  # базовая награда и прирост за волну
THRONE_BASE, THRONE_GROWTH = 45, 25  # стоимость и прирост цены
SLOW = (1.15, .35)  # секунды, база и прибавка за эффект
BURN = (1.85, 8.)  # секунды и урон за эффект
STUN = (.26, .05)  # секунды, база и прибавка за эффект
TANK_STUN = 1.1  # оглушение ультимейтом танка, с
BOSS_KINDS = frozenset(("boss","relic","warden","titan","dragon"))
BOSS_STUN = .48  # доля длительности оглушения
SUMMON_PRICE = 20
MINE_PRICE = 45
BARRACKS_PRICE = 55
INTEREST_CAP = 18
MAX_WAVE = 10

@dataclass(frozen=True)
class EnemySpec:
    """One enemy queued for a wave."""

    name: str
    hp: float
    speed: float
    armor: float
    reward: int
    leak: int
    kind: str = "normal"
    abilities: tuple[str, ...] = ()


# После реликвии запас здоровья растёт плавно, награда за рядовых снижается.
LATE_AFTER = 5  # последняя волна без коррекции
LATE_HEALTH_STEP = .22  # доля базового здоровья за волну
LATE_REWARD_STEP = .08  # доля базового золота за волну
MIN_KILL_GOLD = 1  # минимум для оплачиваемых убийств


def wave_roster(wave: int, health_step=LATE_HEALTH_STEP) -> Iterable[EnemySpec]:
    late = max(0, min(wave, MAX_WAVE) - LATE_AFTER)
    for spec in base_roster(wave):
        if late and spec.kind != "boss":
            reward = max(MIN_KILL_GOLD, round(spec.reward*(1-late*LATE_REWARD_STEP))) if spec.reward else 0
            yield replace(spec,hp=round(spec.hp*(1+late*health_step),2),reward=reward)
        else:
            yield spec


def base_roster(wave: int) -> Iterable[EnemySpec]:
    """Generate the ordinary wave roster and the two special enemies."""
    for number in range(5 + wave):
        hp = 22 + 8 * wave + 1.25 * wave**2
        special = SPECIAL_WAVES.get(wave, {}).get(number)
        if special:
            yield specialist(special, hp)
        elif wave > 2 and number % 4 == 3:
            yield EnemySpec("Каменный страж", hp * 1.45, 105 + wave, 4 + wave / 2,
                            8, 2, "armored")
        elif wave > 1 and number % 4 == 1:
            yield EnemySpec("Ищейка", hp * .74, 167 + wave * 2, 0, 5, 1, "runner")
        else:
            yield EnemySpec("Осколок", hp, 131 + wave * 2, 0, 5, 1)
    if wave == 5:
        yield EnemySpec("Хранитель реликвии", 355, 99, 5, 25, 3, "relic")
    if wave == MAX_WAVE:
        yield EnemySpec("Обсидиановый колосс", 1480, 89, 8, 60, 12, "boss")

# Суммарный опыт, открытые карты резерва, доступные позиции бойцов.
LEVELS = ((0, 5, 5), (80, 6, 9), (260, 7, 14), (600, 8, 20))
KILL_XP = 10  # опыт за побеждённого врага
WAVE_XP = 30  # опыт за успешно завершённую волну
# Площадки в порядке открытия. Шахты и казармы не требуют уровня.
FIGHTER_CELLS = (
    (3,2), (5,2), (7,2), (5,4), (3,0),
    (9,2), (3,4), (7,4), (9,4),
    (11,4), (12,2), (10,0), (6,6), (8,6),
    (10,6), (1,2), (7,0), (4,6), (1,6), (11,7),
)

# Рудные точки змейки, вне маршрута и боевых платформ.
ORE_CELLS = ((0, 4), (13, 2), (13, 6))
# Цена уровня = базовая цена × коэффициент в степени (уровень − 1).
MINE_COST_GROWTH = 1.5
# Золото за цикл, длительность в секундах, вместимость вагонетки в золоте.
MINE_TIERS = ((MINE_YIELD, MINE_INTERVAL, 6), (5, 4, 10), (8, 3, 16))

# Гарнизон: цена и пояснение постоянных улучшений обоих постов.
GUARD_HP = 64  # здоровье при выходе
GUARD_RETURN = 6.0  # секунд до нового выхода
GUARD_REVIVE = 15  # мгновенный выход одного рыцаря, золото
GUARD_SHIELD = 28  # поглощаемый урон за жизнь
GUARD_TAUNT = 104  # радиус вызова врага, пиксели
GUARD_TAUNT_SPEED = .45  # доля скорости врага до контакта
GUARD_COUNTER = 14  # урон ответного удара
GUARD_PERIOD = .8  # секунды непрерывного боя до контратаки
GUARD_FAST = 3.5  # секунд после обучения
GUARD_RANGE = 73  # обычный радиус перехвата
GUARD_REACH = 17  # дистанция ближнего боя
GUARD_SPEED = 133  # пикселей в секунду
GUARD_DAMAGE = 22  # урон рыцаря в секунду
GUARD_INCOMING = 26  # получаемый урон в секунду
GUARD_BOSS = 53  # получаемый урон от босса в секунду
RALLY_RANGE = 170  # радиус выбора точки относительно казарм
RALLY_SNAP = 29  # допустимое расстояние от центра дороги
RALLY_SPACING = 40  # дистанция между постами
def seconds(value):
    return f"{value:g}".replace(".", ",")


GUARD_TRAINING = {
    "shield": ("Щит", 30, f"Каждый выход даёт щит на {GUARD_SHIELD} ед. урона."),
    "taunt": ("Провокация", 35, f"Перехват до {GUARD_TAUNT} пикс. Цель замедляется на {1-GUARD_TAUNT_SPEED:.0%} до контакта."),
    "counter": ("Контратака", 40, f"Дополнительно {GUARD_COUNTER} урона каждые {seconds(GUARD_PERIOD)} с боя."),
    "return": ("Возврат", 25, f"Рыцари возвращаются через {seconds(GUARD_FAST)} с вместо {seconds(GUARD_RETURN)} с."),
}
COUNTER_COLOR = 5  # цвет кольца контратаки из палитры Света

# Имя, здоровье относительно базового, скорость, броня, награда, урон Трону, способности.
SPECIALISTS = {
    "thief": ("Вор", .85, 174, 0, 7, 0, ("steal",)),
    "splitter": ("Делитель", .85, 115, 1, 4, 2, ("split",)),
    "shielded": ("Щитоносец", 1.2, 111, 3, 8, 2, ("immune",)),
    "healer": ("Целитель", .95, 117, 0, 8, 1, ("heal",)),
    "saboteur": ("Диверсант", 1., 143, 1, 8, 1, ("disable",)),
    "flyer": ("Летун", .61, 92, 0, 7, 1, ("fly",)),
    "digger": ("Копатель", 1.1, 136, 2, 8, 2, ("dig",)),
    "fragment": ("Осколыш", .32, 162, 0, 2, 1, ()),
}
# Позиции специальных врагов в очереди, считая с нуля. Остальные остаются обычными.
SPECIAL_WAVES = {
    2: {2:"thief"},
    3: {2:"splitter", 6:"thief"},
    4: {2:"shielded", 5:"splitter"},
    5: {2:"shielded", 4:"healer", 7:"thief"},
    6: {2:"saboteur", 5:"healer", 8:"splitter"},
    7: {2:"flyer", 5:"shielded", 8:"saboteur"},
    8: {2:"digger", 4:"healer", 7:"flyer", 10:"thief"},
    9: {2:"splitter", 4:"healer", 6:"saboteur", 8:"shielded", 10:"digger"},
    10: {2:"thief", 4:"digger", 6:"flyer", 8:"splitter", 10:"saboteur", 12:"healer"},
}
STEAL_SHARE = .5  # доля накопленного золота шахты
STEAL_LIMIT = 12  # предел кражи из казны без шахт
STEAL_DISTANCE = 410  # место кражи из казны по длине маршрута, пиксели
SABOTAGE_RANGE = 122  # максимальная дистанция до ближайшего объекта
SABOTAGE_SECONDS = 4.  # одно отключение за проход
HEAL_RANGE = 123  # радиус ауры
HEAL_PERIOD = 1.6  # секунды между импульсами
HEAL_SHARE = .09  # доля максимального здоровья союзника за импульс
SPLIT_COUNT = 2  # потомки при гибели
SPLIT_GAP = 38  # интервал между потомками вдоль дороги, пиксели
IMMUNE_ELEMENT = 1  # огонь
AIR_ELEMENT = 0  # воздух
RANGED_RADIUS = 150  # минимальная дальность остальных стрелков против летунов
DIG_SPAN = (330, 980)  # начало и конец тоннеля в пикселях маршрута

def specialist(kind, base_hp):
    name, factor, speed, armor, reward, leak, abilities = SPECIALISTS[kind]
    return EnemySpec(name, base_hp*factor, speed, armor, reward, leak, kind, abilities)
EARTH_ELEMENT = 3  # цвет частиц при выходе из тоннеля

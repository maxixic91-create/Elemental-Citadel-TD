"""Баланс отдельного режима бесконечных волн."""
from math import exp
from dataclasses import replace
from balance import EnemySpec, SPECIAL_WAVES, MAX_WAVE, specialist

HP_BASE, HP_GAIN, HP_POWER = 26, 6, 1.32  # здоровье рядового врага
SPEED_BASE, SPEED_GAIN, SPEED_SCALE = 130, 66, 27  # скорость и плавное насыщение
GOLD_BASE, GOLD_GAIN, GOLD_SCALE = 5, 5, 32  # награда и насыщение за убийство
WAVE_BASE, WAVE_GAIN, WAVE_SCALE = 24, 42, 28  # бонус за волну
PACK_BASE, PACK_CAP = 5, 34  # базовый размер и предел отряда
LEADER_INDEX = 3  # босс выходит после первых трёх врагов, перед свитой
SPECIAL_EVERY = 3  # интервал специальных врагов после кампании
# Период, тип, имя, множитель здоровья, скорость, броня, множитель награды, урон Трону.
BOSSES = (
    (20, "dragon", "Владыка разлома", 21, 72, 9, 16, 20),
    (10, "titan", "Пепельный титан", 13, 82, 6, 10, 12),
    (5, "warden", "Янтарный страж", 7, 95, 4, 5, 5),
)
# Ротации заклинаний по фазам. Порядок определяет приоритет.
ROTATIONS = {
    "warden": (("haste","heal_self"),),
    "titan": (("silence","summon","drain","heal_self"),),
    "dragon": (("summon","haste","drain"), ("ward","silence","summon"), ("leap","heal_self","silence")),
}
PHASES = (.67, .34)  # доли оставшегося здоровья дракона
FIRST_CAST = 1.7  # подготовка после появления, с
CAST_TIME = 2.4  # окно прерывания, с
RECOVERY = (4., 3., 2.)  # отдых между заклинаниями в каждой фазе, с
INTERRUPT_CD = 14.  # откат срыва, с боя
INTRO = 1.5  # длительность появления дракона, с
LOCK_TIME = 2.5  # отключение, с
LOCK_RANGE = 168  # радиус подавления башен
HASTE_TIME, HASTE_RANGE, HASTE_GAIN = 4., 165, .32  # аура: секунды, радиус, ускорение
HEAL_RATIO = .06  # доля здоровья за лечение
WARD_TIME = 4.  # длительность стихийной защиты, с
WARD_ELEMENTS = (1, 2, 3, 4, 5, 6, 0)  # последовательность стихий
LEAP_DISTANCE = 215  # длина прыжка по маршруту, пиксели
LEAP_RESERVE = 95  # минимальная дистанция до Трона после прыжка
MINIONS = 2  # число прислужников за призыв
MINION_HP = .52  # здоровье от базового
MINION_GAP = 42  # интервал свиты, пиксели
RELIC_DAMAGE, RELIC_HP, RELIC_GOLD = 2, 6, 85  # бонусы на выбор
RELICS = (("Клык", "damage", f"+{RELIC_DAMAGE} урона всем бойцам"),
          ("Сердце", "throne", f"+{RELIC_HP} к запасу и здоровью Трона"),
          ("Сокровище", "gold", f"+{RELIC_GOLD} золота сразу"))
# Подпись, значок и подсказка перед применением.
SPELLS = {
    "haste": ("Марш", "wave", "Ускорение свиты"),
    "heal_self": ("Обновление", "throne", "Восстановление здоровья"),
    "silence": ("Подавление", "range", "Остановка бойцов в круге"),
    "drain": ("Истощение", "mine", "Отключение шахт"),
    "summon": ("Призыв", "arcane", "Подкрепление"),
    "ward": ("Барьер", "shield", "Иммунитет к стихии"),
    "leap": ("Прыжок", "air", "Рывок по дороге"),
}


def curve(wave):
    return (round(HP_BASE + HP_GAIN*wave**HP_POWER),
            round(SPEED_BASE + SPEED_GAIN*(1-exp(-wave/SPEED_SCALE))),
            round(GOLD_BASE + GOLD_GAIN*(1-exp(-wave/GOLD_SCALE))))


def bonus(wave):
    return round(WAVE_BASE + WAVE_GAIN*(1-exp(-wave/WAVE_SCALE)))


def boss(wave):
    for period, kind, name, factor, speed, armor, reward, leak in BOSSES:
        if wave and wave % period == 0:
            hp, _, gold = curve(wave)
            return EnemySpec(name, round(hp*factor), speed, armor, gold*reward, leak, kind, ("boss_cast",))


def roster(wave):
    hp, speed, gold = curve(wave)
    kinds = sorted({kind for mapping in SPECIAL_WAVES.values() for kind in mapping.values()})
    leader = boss(wave)
    for i in range(min(PACK_CAP, PACK_BASE+wave)):
        if leader and i == LEADER_INDEX:
            yield leader
        kind = SPECIAL_WAVES.get(wave, {}).get(i)
        if wave > MAX_WAVE and i % SPECIAL_EVERY == 1:
            kind = kinds[(wave+i//SPECIAL_EVERY) % len(kinds)]
        if kind:
            spec = specialist(kind, hp)
            yield replace(spec, reward=gold, speed=spec.speed*speed/SPEED_BASE)
        else:
            yield EnemySpec("Осколок",hp,speed,0,gold,1)


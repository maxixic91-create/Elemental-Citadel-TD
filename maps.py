"""Карта задаёт дороги, порядок открытия площадок и распределение врагов."""
from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
from balance import LEVELS, IMMUNE_ELEMENT, BOSS_KINDS, LATE_HEALTH_STEP, LATE_AFTER, MAX_WAVE

# Геометрия базовой сетки и число рудных точек.
FALLBACK_ROUTE = (
    (0, 1), (11, 1), (11, 3), (2, 3), (2, 5), (12, 5), (12, 7),
)
GRID = (14, 8)
MAX_ORE = 3
# Случайный модификатор начиная с третьей волны. Веса, имя, значок, описание.
MUTATORS = {
    "plain": (24, "Без усилений", "wave", "Обычные характеристики врагов."),
    "armor": (21, "Бронированные", "shield", "Все враги получают +2 к броне."),
    "fast": (22, "Стремительные", "air", "Скорость движения врагов выше на 15%."),
    "regen": (20, "Регенерация", "light", "Восстанавливают 1% здоровья в секунду."),
    "ward": (13, "Огненный щит", "fire", "Иммунитет к огню. Выбирайте другие стихии."),
}
FIRST_MUTATION = 3  # до этого только обычные волны
ARMOR = 2  # добавочная броня
HASTE = .15  # доля базовой скорости
REGEN = .01  # доля максимального здоровья за секунду
FIRE = IMMUNE_ELEMENT  # стихия иммунитета



@dataclass(frozen=True)
class Map:
    key: str
    name: str
    description: str
    rule: str
    roads: tuple
    slots: tuple
    ore: tuple
    throne: tuple
    pace: float
    gate: tuple | None = None
    difficulty: str = ''
    late_health_step: float = LATE_HEALTH_STEP  # прибавка за волну после реликвии

    late_pace: float | None = None  # скорость в финале кампании, в долях базовой

    def campaign_speed(self,wave):
        if self.late_pace is None:
            return 1.
        progress = min(1.,max(0.,(wave-LATE_AFTER)/(MAX_WAVE-LATE_AFTER)))
        return 1 + (self.late_pace/self.pace-1)*progress

    def lane(self,index,gate):
        if self.rule=="alternate":
            return index%len(self.roads)
        return gate if self.rule=="gate" else 0

    def validate(self):
        def require(value):
            if not value:
                raise ValueError(f"Ошибка карты {self.key}")
        require(all(isinstance(v,str) and v.strip() and v.isprintable()
                    for v in (self.name,self.description)))
        require(type(self.late_health_step) in (float,int) and 0 <= self.late_health_step <= 1)
        require(isinstance(self.difficulty,str) and (not self.difficulty or self.difficulty.isprintable()))
        require(self.rule in ("single","alternate","gate"))
        if self.late_pace is not None:
            require(type(self.late_pace) in (float,int) and math.isfinite(self.late_pace) and self.late_pace>0)
        require(type(self.pace) in (float,int) and math.isfinite(self.pace) and self.pace>0)
        require((self.gate is not None) == (self.rule=="gate"))
        require(len(self.roads)==(1 if self.rule=="single" else 2))
        require(len(self.slots)==LEVELS[-1][2] and 1<=len(self.ore)<=MAX_ORE)
        pads=set(self.slots+self.ore)
        require(len(pads)==len(self.slots)+len(self.ore))
        for road in self.roads:
            require(len(road)>1 and road[-1]==self.throne)
            if self.rule=="gate":
                require(self.gate in road)
            for x,y in (*road,*pads):
                require(type(x) is int and type(y) is int)
                require(0<=x<GRID[0] and 0<=y<GRID[1])
            for (x,y),(a,b) in zip(road,road[1:]):
                require((x==a)!=(y==b))
                require(not any(min(x,a)<=i<=max(x,a) and min(y,b)<=j<=max(y,b) for i,j in pads))


def load(path):
    raw=json.loads(path.read_text("utf-8-sig"))
    if not isinstance(raw,dict) or not isinstance(raw.get("roads"),list):
        raise ValueError("Ожидался объект карты с массивом дорог")
    for key in ("slots","ore"):
        raw[key]=tuple(map(tuple,raw[key]))
    raw["roads"]=tuple(tuple(map(tuple,road)) for road in raw["roads"])
    for key in ("gate","throne"):
        if key in raw:
            raw[key]=tuple(raw[key])
    stage=Map(path.stem,**raw)
    stage.validate()
    return stage


def load_maps(directory):
    """Isolate bad custom files. Return diagnostics for logging after startup."""
    playable, errors = [], []
    try:
        files = sorted(directory.glob("*.json"))
    except OSError as exc:
        errors.append(str(exc))
        files = []
    for path in files:
        try:
            playable.append(load(path))
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
            errors.append(f"{path.name} — {exc}")
    if not playable:
        from balance import FIGHTER_CELLS, ORE_CELLS
        ROUTE = FALLBACK_ROUTE
        fallback = Map("builtin", "Змеиный перевал", "Встроенная карта с одной дорогой.",
                       "single", (ROUTE,), FIGHTER_CELLS, ORE_CELLS, ROUTE[-1], 1.)
        fallback.validate()
        playable.append(fallback)
        errors.append("Нет доступных карт в data/maps. Загружена встроенная карта.")
    return tuple(playable), tuple(errors)


MAPS, LOAD_ERRORS = load_maps(Path(__file__).with_name("data") / "maps")


def roll(rng,wave):
    if wave<FIRST_MUTATION:
        return "plain"
    return rng.choices(tuple(MUTATORS),[row[0] for row in MUTATORS.values()])[0]


def apply(spec,stage,modifier):
    return replace(spec,armor=spec.armor+(ARMOR if modifier=="armor" else 0),
                   speed=spec.speed*stage.pace*(1+HASTE if modifier=="fast" else 1))

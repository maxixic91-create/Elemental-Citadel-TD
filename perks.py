"""Каталог перков. add — сумма прибавок к базе, mul — произведение множителей."""
from dataclasses import dataclass, field
from random import Random
from math import floor

WEIGHTS = (65, 27, 8)  # веса редкостей при каждом выборе
RARITIES = ("Обычный", "Редкий", "Эпический")
ROLL_PRICES = (15, 25, 40, 65, 100)  # стоимость обновлений за волну, далее потолок
CHOICES = 3  # уникальных карт в одном предложении
STACKS = 3  # стандартный предел повторов
CAPS = {"gold": .6, "mine": .75, "xp": .6, "damage": .75, "tempo": .5,
        "enemy": .35, "speed": .65, "power": .9}  # пределы прибавок
ELEMENTS = (("air","Воздух","Буря","Вихрь"),("fire","Огонь","Пламя","Искры"),
            ("water","Вода","Прилив","Поток"),("earth","Земля","Скала","Тремор"),
            ("arcane","Магия","Руны","Пульс"),("light","Свет","Рассвет","Луч"),
            ("shadow","Тьма","Бездна","Сумерки"))
POWER, TEMPO = .15, .10  # урон и скорость атак одной стихии

@dataclass(frozen=True)
class Card:
    name: str
    icon: str
    rarity: int
    description: str
    effects: tuple
    limit: int = STACKS
    rule: str = "add"


# Величины процентов указаны долями, остальное — единицы соответствующего ресурса.
CARDS = {
    "xp": Card("Ученик","arcane",0,"+20% опыта за врагов и волны",(("xp",.20),)),
    "gold": Card("Охотник","gold",1,"+20% золота за убийства",(("gold",.20),)),
    "mine": Card("Богатая жила","mine",1,"+25% золота с каждой выплаты шахт",(("mine",.25),)),
    "shield": Card("Кованая сталь","shield",0,"+12 щита каждому рыцарю при выходе",(("shield",12),)),
    "heal": Card("Реставрация","throne",0,"+2 здоровья Трону после каждой волны",(("heal",2),)),
    "summon": Card("Зов стихий","arcane",2,"Первый призыв перед каждой волной бесплатный",(("free",1),),1),
    "curse": Card("Кровавый пакт","shadow",2,"+30% урона всем бойцам, но враги на 12% быстрее",(("damage",.30),("enemy",.12)),2),
    "tax": Card("Торговый путь","gold",0,"+6 золота за завершение волны",(("bonus",6),)),
    "knight": Card("Острый клинок","damage",0,"+25% урона рыцарей в ближнем бою",(("melee",.25),)),
    "protect": Card("Оберег","throne",1,"+3 щита Трону в начале волны",(("wall",3),)),
    "army": Card("Военный совет","damage",1,"+8% урона всех бойцов",(("damage",.08),)),
    "tempo": Card("Боевой ритм","wave",1,"Все бойцы атакуют на 7% быстрее",(("tempo",.07),)),
    "hybrid": Card("Синтез","arcane",2,"Урон гибридов умножается на 1,2",(("hybrid",.2),),2,"mul"),
    "stars": Card("Созвездие","rank_star",1,"+12% урона бойцов от двух звёзд",(("stars",.12),)),
    "goldrush": Card("Золотая лихорадка","gold",2,"+40% дохода шахт, но враги на 10% быстрее",(("mine",.4),("enemy",.10)),1),
    "rescue": Card("Свежие силы","shield",1,"Время возрождения рыцарей сокращается на 15%",(("return",-.15),),2,"mul"),
    "break": Card("Тишина","air",2,"Перезарядка срыва заклинания короче на 20%",(("interrupt",-.2),),2,"mul"),
}
for index,(icon,element,hit,rate) in enumerate(ELEMENTS):
    CARDS[f"power{index}"] = Card(hit,icon,0,f"{element} · +{POWER:.0%} урона",((f"power{index}",POWER),))
    CARDS[f"speed{index}"] = Card(rate,icon,1,f"{element} · +{TEMPO:.0%} к скорости атак",((f"speed{index}",TEMPO),))
# Одноразовые запасы для очень длинных забегов.
RESERVES = {
    "purse": Card("Кошель","gold",0,"Сразу получить 24 золота",(("cash",24),),rule="once"),
    "repair": Card("Ремонт","throne",1,"Сразу восстановить 8 здоровья Трона",(("repair",8),),rule="once"),
    "reserve": Card("Малый запас","mine",0,"Сразу получить 15 золота",(("cash",15),),rule="once"),
}
ALL = {**CARDS, **RESERVES}


@dataclass
class Perks:
    rng: Random
    stacks: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    remainder: dict = field(default_factory=dict)
    offers: tuple = ()
    rolls: int = 0
    free: bool = False

    @property
    def price(self):
        return ROLL_PRICES[min(self.rolls,len(ROLL_PRICES)-1)]

    def draw(self, endless, max_level, refresh=False):
        pool = [k for k,c in CARDS.items() if self.stacks.get(k,0)<c.limit
                and not any(stat in CAPS and self.values.get(stat,0)>=CAPS[stat]
                            for stat,_ in c.effects if stat!="enemy")
                and (k!="break" or endless) and (k!="xp" or not max_level)]
        if len(pool)<CHOICES:
            pool.extend(RESERVES)
        if refresh and len(pool)-len(set(pool)&set(self.offers))>=CHOICES:
            pool = [k for k in pool if k not in self.offers]
        picks = []
        for _ in range(CHOICES):
            groups = [[k for k in pool if ALL[k].rarity==i] for i in range(len(WEIGHTS))]
            tier = self.rng.choices(groups, [w if group else 0 for w,group in zip(WEIGHTS,groups)])[0]
            key = self.rng.choice(tier)
            pool.remove(key)
            picks.append(key)
        self.offers = tuple(picks)
        self.rolls = self.rolls+1 if refresh else 0

    def description(self,key):
        card = ALL[key]
        if key not in ("mine","goldrush"):
            return card.description
        grant = dict(card.effects)["mine"]
        limit = CAPS["mine"]
        gain = min(grant,max(0.,limit-self.values.get("mine",0)))
        penalty = dict(card.effects).get("enemy",0)
        suffix = f". Враги быстрее на {penalty:.0%}" if penalty else ""
        return f"Шахты +{gain:.0%} к базе. Предел +{limit:.0%}{suffix}"

    def add(self,key):
        card = ALL[key]
        if card.rule=="once" or self.stacks.get(key,0)>=card.limit:
            return
        self.stacks[key] = self.stacks.get(key,0)+1
        for stat,amount in card.effects:
            old = self.values.get(stat,0)
            value = (1+old)*(1+amount)-1 if card.rule=="mul" else old+amount
            self.values[stat] = min(CAPS.get(stat,value),value)

    def scaled(self,stat,amount):
        total = amount*(1+self.values.get(stat,0))+self.remainder.get(stat,0)
        paid = floor(round(total,9))
        self.remainder[stat] = max(0,total-paid)
        return paid

    def fighter(self,unit,stat):
        v = self.values
        damage = stat=="power"
        extra = v.get("damage" if damage else "tempo",0)+v.get(f"{stat}{unit.element}",0)
        for element in unit.recipe[1:]:
            extra += v.get(f"{stat}{element}",0)
        if damage and unit.stars>1:
            extra += v.get("stars",0)
        factor = 1+min(CAPS[stat],extra)
        return factor*(1+v.get("hybrid",0)) if damage and unit.partner else factor

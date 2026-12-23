"""Настройки экономики и состояние решений игрока."""
from dataclasses import dataclass, field
from random import Random
from balance import INTEREST_CAP, INTEREST_DIVISOR
from logic import summon

DRAFT_COUNT = 3  # разных бойца за призыв
REROLL = (8, 14, 22, 32)  # цена обновления до покупки
CONTRACT_HP = .30  # прибавка к здоровью волны
CONTRACT_SPEED = .12  # прибавка к скорости
CONTRACT_BASE, CONTRACT_STEP, CONTRACT_MAX = 22, 3, 80  # бонус за прохождение
BOOST_TIME, BOOST_CD = 20., 55.  # работа и перезарядка, с боя
BOOST_FACTOR = 2.  # множитель производства
FAIL_BASE, FAIL_EXTRA, FAIL_TIME = .15, .15, 8.  # шанс сбоя, надбавка за каждый вид угрозы, простой в секундах
SHOP_GROWTH = .045  # рост цен за пройденную волну
CRATE_VALUES = (0, .5, 1.5, 3.)  # множители возврата от цены ящика
CRATE_WEIGHTS = (25, 35, 30, 10)  # средний возврат 92,5%
REPAIR = 8  # лечение
BLESSING = .25  # бонус урона на одну волну
ARMOR = 10  # щит на одну волну
STOCK = {
    "relic": ("Клык", "damage", 92, "Реликвия · +2 урона всем бойцам до конца забега"),
    "blessing": ("Боевой эликсир","arcane",42,"+25% урона бойцов на следующую волну"),
    "crate": ("Ящик удачи","gold",35,"Выигрыш от 0 до тройной цены. Можно потерять всё."),
    "armor": ("Печать","shield",32,"+10 щита Трону на следующую волну"),
    "repair": ("Мастер","throne",24,"Сразу лечит Трон на 8 ед."),
}
# Название, иконка, требуемый уровень, перезарядка (секунды), радиус, величина эффекта.
SPELLS = (
    ("Метеор","fire",1,22.,97,115),
    ("Заморозка","water",2,27.,117,3.),
    ("Щит","shield",3,36.,0,12),
)
METEOR_SCALE = .12  # прирост урона от номера волны
SPELL_COLORS = (1,2,5)  # цвета стихий
FREEZE_BOSS = .45  # доля длительности заморозки боссов


def interest(gold):
    return min(INTEREST_CAP,gold//INTEREST_DIVISOR)


def bounty(wave):
    return min(CONTRACT_MAX, CONTRACT_BASE + CONTRACT_STEP*wave)


def risk(enemies):
    danger = {e.spec.kind for e in enemies if e.hp>0}
    return FAIL_BASE+FAIL_EXTRA*len(danger & {"thief","saboteur"})


@dataclass
class Market:
    rng: Random
    offers: list = field(default_factory=list)
    rolls: int = 0
    contract: bool = False
    bought: set = field(default_factory=set)
    cooldowns: list = field(default_factory=lambda:[0.]*len(SPELLS))
    message: str = ""
    meteor: tuple | None = None
    fall: float = 0.

    @property
    def price(self):
        return REROLL[min(self.rolls,len(REROLL)-1)]

    def draft(self,first=None):
        old = self.offers
        self.offers = [] if first is None else [first]
        while len(self.offers)<DRAFT_COUNT:
            candidate = summon(self.rng)
            if candidate not in self.offers and candidate not in old:
                self.offers.append(candidate)

    def stock(self,g):
        # Keep the purchased item visible until the next wave.
        repair = "repair" in self.bought or ("armor" not in self.bought and g.throne.hp < g.throne.max_hp)
        return ("relic","blessing","crate","repair" if repair else "armor")

    def can_purchase(self,g,key):
        return (key in self.stock(g) and key not in self.bought
                and (key != "repair" or g.throne.hp < g.throne.max_hp)
                and g.economy.gold >= self.cost(key,g.wave))

    def cost(self,key,wave):
        return round(STOCK[key][2]*(1+SHOP_GROWTH*wave))

    def purchase(self,g,key):
        price = self.cost(key,g.wave)
        if not self.can_purchase(g,key) or not g.economy.try_spend(price):
            return
        self.bought.add(key)
        self.message = "Куплено · "+STOCK[key][0]
        if key=="relic":
            g.relics+=1
        if key=="repair":
            g.throne.heal(REPAIR)
        if key=="crate":
            gain = round(price*self.rng.choices(CRATE_VALUES,CRATE_WEIGHTS)[0])
            g.economy.change(gain)
            self.message = f"Ящик · получено {gain} G, потрачено {price} G"
        g.play("coin")
METEOR_FALL = .42  # секунды до удара

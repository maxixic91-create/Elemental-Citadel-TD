"""Independent gold production for a single ore deposit."""
from dataclasses import dataclass
from balance import MINE_PRICE, MINE_COST_GROWTH, MINE_TIERS


@dataclass
class Mine:
    level: int = 1
    elapsed: float = 0.
    stock: float = 0.
    earned: int = 0
    disabled: float = 0.
    boost_left: float = 0.
    multiplier: float = 1.
    boost_cd: float = 0.

    @property
    def tier(self):
        return MINE_TIERS[self.level - 1]

    @property
    def upgrade_cost(self):
        if self.level < len(MINE_TIERS):
            return round(MINE_PRICE * MINE_COST_GROWTH ** self.level)

    def upgrade(self, economy):
        price = self.upgrade_cost
        if price is None or not economy.try_spend(price):
            return False
        fraction = self.elapsed / self.tier[1]
        self.level += 1
        self.elapsed = fraction * self.tier[1]
        return True

    def steal(self, requested):
        amount = min(max(0, int(requested)), int(self.stock))
        self.stock -= amount
        return amount

    def advance(self, dt):
        """Return whole coins. Fractional ore carries over across payouts."""
        self.boost_cd = max(0.,self.boost_cd-dt)
        amount, period, capacity = self.tier
        blocked = min(dt, self.disabled)
        self.disabled -= blocked
        boosted = max(0., min(dt, self.boost_left) - blocked)
        self.boost_left = max(0., self.boost_left - dt)
        remaining = dt - blocked
        paid = 0
        while remaining > 0:
            part = min(remaining, period - self.elapsed)
            extra = min(part, boosted)
            boosted -= extra
            self.stock = min(capacity, self.stock + (part + extra*(self.multiplier-1))*amount/period)
            remaining -= part
            self.elapsed += part
            # Ignore sub-nanosecond floating point drift at cycle boundaries.
            if round(self.elapsed, 9) >= period:
                coins = int(round(self.stock, 9))
                self.stock = max(0., self.stock-coins)
                paid += coins
                self.elapsed = 0.
        self.earned += paid
        return paid

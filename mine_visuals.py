"""Cosmetic mine state. Only the controller grants income."""
from dataclasses import dataclass
import math
import pygame as pg
import theme as t
from enemy_visuals import Pool


@dataclass(slots=True)
class Dust:
    start: float = -100.
    x: float = 0.
    y: float = 0.
    dx: float = 0.
    dy: float = 0.


def scaled(sprite, width):
    w, h = sprite.get_size()
    return pg.transform.smoothscale(sprite, (width, round(width*h/w)))


class Mines:
    def __init__(self, assets, manifest):
        self.house = self.icon = self.portrait = None
        self.reset()
        try:
            spec = manifest["gold_mine"]
            building = pg.image.load(assets / spec["image"]).convert_alpha()
            sheet = pg.image.load(assets / spec["cart_sheet"]).convert_alpha()
            w, h = sheet.get_size()
            split = spec["cart_top"]
            parts = []
            for part in (building, sheet.subsurface((0, split, w, h-split))):
                bounds = part.get_bounding_rect()
                if not bounds.width:
                    raise ValueError("empty sprite")
                parts.append(part.subsurface(bounds))
            house, cart = parts
            self.cart = scaled(cart, t.MINE_CART_WIDTH)
            self.icon = scaled(house, 22)
            self.portrait = scaled(house, t.MINE_PORTRAIT)
            wagon = scaled(cart, 27)
            self.portrait.blit(wagon, wagon.get_rect(midbottom=self.portrait.get_rect().midbottom))
            self.stages = [scaled(house, width) for width in t.MINE_STAGE_WIDTHS]
            self.house = self.stages[0]
            self.ghosts = []
            for alpha in t.MINE_GHOST_ALPHA:
                ghost = self.house.copy()
                ghost.set_alpha(alpha)
                self.ghosts.append(ghost)
        except (KeyError, TypeError, OSError, ValueError, pg.error):
            return

    def reset(self):
        self.clock = 0.
        self.paid = -100.
        self.sites = {}
        self.earned = {}
        self.dust = Pool(Dust, t.MINE_DUST_CAP)
        self.clouds = []
        for i in range(10):
            cloud = pg.Surface((10, 10), pg.SRCALPHA)
            pg.draw.circle(cloud, (*t.PRIMARY_HOVER, 150-15*i), (5, 5), 2+i//3)
            self.clouds.append(cloud)

    def build(self, cell, pos):
        self.sites[cell] = (pos, self.clock)
        for i in range(14):
            self.puff(pos, (i-6.5)*5, -8-i%4*5, 14)

    def puff(self, pos, vx, vy, offset):
        p = self.dust.take()
        p.start, p.x, p.y = self.clock, pos.x, pos.y+offset
        p.dx, p.dy = vx, vy

    def advance(self, dt):
        self.clock += dt
        for pos, born in self.sites.values():
            if (self.clock-born) % t.MINE_DUST_PERIOD < dt:
                self.puff(pos, 9*math.sin(self.clock+pos.x), -15, 6)

    def payout(self, effects, amount, site=None):
        if not self.sites:
            return
        self.paid = self.clock
        for cell, (pos, _) in self.sites.items():
            if site is not None and site != cell:
                continue
            self.earned[cell] = self.earned.get(cell, 0) + amount
            coin = effects.coins.take()
            coin.start, coin.x, coin.y = effects.clock, pos.x, pos.y-14
            coin.bend = 45*math.sin(pos.x)

    def pulse(self):
        age = self.clock-self.paid-t.ENEMY_COIN_SECONDS
        return math.sin(math.pi*age/t.MINE_PULSE) if 0 < age < t.MINE_PULSE else 0.

    def draw(self, screen, cell, pos, level=1):
        house = self.stages[min(level, len(self.stages))-1]
        age = self.clock-self.sites.get(cell, (None, -100.))[1]
        x, y = int(pos.x), int(pos.y)
        base = y+t.MINE_BASE
        progress = min(1., age/t.MINE_BUILD)
        rect = house.get_rect(midbottom=(x, base))
        if progress < 1:
            height = round(rect.h*(1-(1-progress)**3))
            screen.blit(house, (rect.x, base-height), (0, 0, rect.w, height))
            pg.draw.ellipse(screen, t.PRIMARY_HOVER, (x-26, base-6, 52, 10), 1)
            pg.draw.circle(screen, t.GOLD, (x, base-height), round(6*(1-progress)))
            return
        screen.blit(house, rect)
        if level > 1:
            screen.blit(self.cart, self.cart.get_rect(midbottom=(x+17, base-3)))
        if level > 2:
            screen.blit(self.cart, self.cart.get_rect(midbottom=(x-17, base-3)))
        phase = age + cell[0]*.37 + cell[1]*.21
        light = math.sin(phase*t.MINE_LAMP_RATE)
        pg.draw.circle(screen, t.PRIMARY_HOVER, (x-19, y+1), 2+int(light>.45))
        pg.draw.circle(screen, t.TEXT, (x-19, y+1), 1)
        ray = round(5*max(0, math.cos(phase*t.MINE_GLINT_RATE))**8)
        if ray:
            pg.draw.line(screen, t.TEXT, (x+11-ray, y-30), (x+11+ray, y-30))
            pg.draw.line(screen, t.TEXT, (x+11, y-30-ray), (x+11, y-30+ray))
        trip = min(1., phase % t.MINE_CART_PERIOD/t.MINE_CART_TRIP)
        shift = round(10*math.sin(math.pi*trip)**2)
        screen.blit(self.cart, self.cart.get_rect(midbottom=(x-1, base-7+shift)))

    def draw_dust(self, screen):
        for p in self.dust.items:
            age = self.clock-p.start
            if 0 <= age < t.MINE_DUST_LIFE:
                screen.blit(self.clouds[int(age/t.MINE_DUST_LIFE*10)],
                            (p.x+p.dx*age-5, p.y+p.dy*age-5))

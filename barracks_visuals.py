"""Barracks art, construction and idle effects, independent of combat."""
import math
from dataclasses import dataclass

import pygame as pg
from animation.config import KNIGHT_BARRIER_FLASH, TOWER_DIRECTIONS, HEIGHT

import theme as t
from enemy_visuals import Pool
from mine_visuals import scaled


@dataclass(slots=True)
class Mote:
    start: float = -100.
    x: float = 0.
    y: float = 0.
    speed: float = 0.
    smoke: bool = False


class BarracksVisuals:
    def __init__(self, assets, manifest):
        self.knight = self.knight_icon = None
        try:
            raw = pg.image.load(assets / manifest["knight"]["image"]).convert_alpha()
            sprite = raw.subsurface(raw.get_bounding_rect())
            if sprite.get_width():
                self.knight_icon = scaled(sprite, 39)
                self.knight = scaled(sprite, t.KNIGHT_WIDTH)
                self.right = pg.transform.flip(self.knight, True, False)
        except (OSError, ValueError, KeyError, TypeError, pg.error):
            pass
        self.house = self.icon = self.portrait = None
        self.flash = pg.Surface((64, 64), pg.SRCALPHA)
        for radius in range(31, 0, -1):
            pg.draw.circle(self.flash, (*t.FIGHTER_FLASH, (32-radius)*7), (32, 32), radius)
        self.clouds = []
        for i in range(12):
            puff = pg.Surface((12, 12), pg.SRCALPHA)
            pg.draw.circle(puff, (*t.BARRACKS_SMOKE, 115-i*10), (6, 6), 2+i//3)
            self.clouds.append(puff)
        try:
            raw = pg.image.load(assets / manifest["barracks"]["image"]).convert_alpha()
            sprite = raw.subsurface(raw.get_bounding_rect())
            if not sprite.get_width():
                return
            self.icon = scaled(sprite, 26)
            self.portrait = scaled(sprite, 112)
            self.house = scaled(sprite, t.BARRACKS_WIDTH)
            self.ghosts = []
            for alpha in t.BARRACKS_GHOST:
                ghost = self.house.copy()
                ghost.set_alpha(alpha)
                self.ghosts.append(ghost)
        except (OSError, ValueError, KeyError, TypeError, pg.error):
            return

    def reset(self):
        self.clock = 0.
        self.sites = {}
        self.motes = Pool(Mote, t.BARRACKS_PARTICLES)

    def build(self, cell, point):
        self.sites[cell] = point, self.clock
        for i in range(18):
            mote = self.motes.take()
            mote.start = self.clock + (i % 3)*t.BARRACKS_BUILD_TIME/4
            mote.x, mote.y = point.x, point.y+17
            mote.speed, mote.smoke = (i-8.5)*4, False

    def advance(self, dt):
        self.clock += dt
        for point, born in self.sites.values():
            age = self.clock-born-t.BARRACKS_BUILD_TIME
            if age >= 0 and age % t.BARRACKS_SMOKE_PERIOD < dt:
                mote = self.motes.take()
                mote.start, mote.smoke = self.clock, True
                mote.x, mote.y = point.x-18, point.y-26
                mote.speed = 6+3*math.sin(self.clock+point.x)

    def particles(self, screen):
        for mote in self.motes.items:
            life = t.BARRACKS_SMOKE_LIFE if mote.smoke else t.BARRACKS_SPARK_LIFE
            p = (self.clock-mote.start)/life
            if not 0 <= p < 1:
                continue
            x = mote.x + p*mote.speed
            if mote.smoke:
                screen.blit(self.clouds[int(p*12)], (x-6, mote.y-6-p*19))
            else:
                y = mote.y - (11+abs(mote.speed)*.35)*math.sin(math.pi*p)
                pg.draw.circle(screen, t.PRIMARY_HOVER if p < .4 else t.GOLD,
                               (x, y), 2 if p < .6 else 1)

    def draw(self, screen, defense):
        x, y = map(int, defense.pos)
        site = self.sites.get(defense.cell)
        age = self.clock-site[1] if site else t.BARRACKS_BUILD_TIME
        base = y+t.BARRACKS_BASE
        rect = self.house.get_rect(midbottom=(x, base))
        if age < t.BARRACKS_BUILD_TIME:
            p = age/t.BARRACKS_BUILD_TIME
            height = round(rect.h*(1-(1-p)**3))
            screen.blit(self.house, (rect.left, base-height), (0, 0, rect.w, height))
            self.flash.set_alpha(round(255*math.sin(math.pi*p)))
            screen.blit(self.flash, self.flash.get_rect(center=(x, base-height//2)))
            pg.draw.line(screen, t.FIGHTER_FLASH, (rect.left+4, base-height),
                         (rect.right-4, base-height), 2)
            pg.draw.ellipse(screen, t.GOLD, (x-29, base-9, 58, 10), 1)
            return
        phase = self.clock*t.BARRACKS_FLAG_RATE+x
        pole = x+9
        top = max(screen.get_clip().top+2, rect.top-12)
        pg.draw.line(screen, t.GOLD, (pole, top), (pole, rect.top+6), 2)
        pg.draw.circle(screen, t.PRIMARY_HOVER, (pole, top), 2)
        for i in range(16):
            offset = round(1.5*math.sin(phase-i*.32))
            h = 9-max(0, i-10)
            pg.draw.line(screen, t.BARRACKS_BLUE, (pole+i+1, top+offset+1),
                         (pole+i+1, top+offset+h))
            screen.set_at((pole+i+1, top+offset+1), t.BARRACKS_CLOTH)
            screen.set_at((pole+i+1, top+offset+h), t.GOLD)
        screen.blit(self.house, rect)
        if defense.level == 2:
            for dy in (0, 5):
                pg.draw.lines(screen, t.OUTLINE, False, [(x+6,y+dy),(x+13,y-5+dy),(x+20,y+dy)], 4)
                pg.draw.lines(screen, t.GOLD, False, [(x+6,y+dy),(x+13,y-5+dy),(x+20,y+dy)], 2)
        for dx in (-21, 6):
            flicker = math.sin(self.clock*t.BARRACKS_FLAME_RATE+dx+x)
            pg.draw.circle(screen, t.FIGHTER_FLASH, (x+dx, y+5), 1+int(flicker>.36))
            pg.draw.line(screen, t.GOLD, (x+dx, y+3), (x+dx+1, y+1-round(flicker)))

    def guard(self, screen, soldier, hp_max, throne, animator=None):
        x, y = map(int, soldier.pos)
        if soldier.pos.distance_to(throne) < 36:
            x += round(23*(1-soldier.pos.distance_to(throne)/36))
        m=animator.active.get(id(soldier)) if animator else None
        if m:
            x+=round(m.lane_x-TOWER_DIRECTIONS[m.face][0]*m.separation)
            y+=round(m.lane_y-TOWER_DIRECTIONS[m.face][1]*m.separation)
        pg.draw.ellipse(screen, t.TOWER_SHADOW, (x-11, y+5, 22, 7))
        if soldier.barrier > 0:
            pg.draw.ellipse(screen, t.BARRACKS_CLOTH, (x-18,y-30,36,46), 2)
        if m and m.pulse:
            age=1-m.pulse/KNIGHT_BARRIER_FLASH
            radius=round(17+age*9)
            color=t.blend(t.TEXT,t.BARRACKS_CLOTH,age)
            angle=(0,-math.pi/2,math.pi/2,math.pi)[m.face]
            pg.draw.arc(screen,color,(x-radius,y-7-radius,radius*2,radius*2),
                        angle-1+age*.7,angle+1-age*.7,2 if age<.5 else 1)
        if self.knight:
            if not animator or not animator.paint(screen,soldier,x,y+12,HEIGHT['knight']):
                target = soldier.target
                dest = target.pos if target else soldier.rally
                distance = soldier.pos.distance_to(dest)
                moving = distance > 1
                phase = self.clock*(t.KNIGHT_STEP_RATE if moving else t.KNIGHT_IDLE_RATE)
                lift = round(3*abs(math.sin(phase)) if moving else math.sin(phase))
                sprite = self.right if target and dest.x > soldier.pos.x else self.knight
                if target and distance <= 17:
                    x += round((1 if sprite is self.right else -1)*4*max(0, math.sin(self.clock*t.KNIGHT_LUNGE_RATE)))
                screen.blit(sprite, sprite.get_rect(midbottom=(x, y+12-lift)))
            pg.draw.rect(screen, t.OUTLINE, (x-14, y+12, 28, 5), border_radius=2)
            pg.draw.rect(screen, t.MINT, (x-13, y+13, round(26*soldier.hp/hp_max), 3))
            return
        pg.draw.circle(screen, t.OUTLINE, (x, y-4), 9)
        pg.draw.circle(screen, t.MUTED, (x, y-4), 7)
        pg.draw.line(screen, t.BG, (x-5, y-4), (x+5, y-4), 3)
        pg.draw.line(screen, t.GOLD, (x, y-11), (x, y-3), 2)
        shield = [(x-8,y-1),(x+8,y-1),(x+6,y+6),(x,y+10),(x-6,y+6)]
        pg.draw.polygon(screen, t.BARRACKS_BLUE, shield)
        pg.draw.polygon(screen, t.GOLD, shield, 1)
        pg.draw.circle(screen, t.PRIMARY_HOVER, (x, y+3), 2)
        pg.draw.rect(screen, t.OUTLINE, (x-11, y+11, 22, 4))
        pg.draw.rect(screen, t.MINT, (x-10, y+12, round(20*soldier.hp/hp_max), 2))

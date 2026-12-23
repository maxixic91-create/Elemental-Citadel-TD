"""Presentation data shared by the offline baker, combat and F8."""
from .config import CLIPS, HEIGHT, STRIDE, FPS
import theme

NAMES = dict(armored='Каменный страж', runner='Ищейка', flyer='Летун',
             digger='Копатель', splitter='Делитель', thief='Вор',
             saboteur='Диверсант', shielded='Щитоносец', healer='Целитель',
             fragment='Осколыш', relic='Хранитель реликвии', boss='Обсидиановый колосс',
             warden='Янтарный страж', titan='Пепельный титан', dragon='Владыка разлома')
SPECIAL = dict(digger='Выход из земли', thief='Кража', saboteur='Диверсия',
               shielded='Защита', healer='Лечение', warden='Чары', titan='Чары', dragon='Чары')
CLIPS = {**CLIPS, **{k:dict(CLIPS['shard'], **({'ability':6} if k in SPECIAL else {})) for k in NAMES}}
HEIGHT = {**HEIGHT, **{k:theme.ENEMY_SIZES[k] for k in NAMES}}
STRIDE = {**STRIDE, **{k:HEIGHT[k]*2 for k in NAMES}}
FPS = dict(FPS, ability=10)

import pygame as pg
import math
RUNES = dict(haste=(theme.GOLD,3),heal_self=(theme.MINT,4),silence=(theme.RED,6),
             summon=(theme.ELEMENT_COLORS[4],5),drain=(theme.RED,8),
             ward=(theme.ELEMENT_COLORS[1],6),leap=(theme.GOLD,7),steal=(theme.GOLD,4))

def sigil(screen,x,y,h,spell,p):
    ink,n=RUNES[spell]
    radius=h*(.29+.19*(1-p if spell=='drain' else p))
    y-=h*.46
    thick=max(1,round(h*.04*(1-p)))
    if spell!='leap':
        pg.draw.circle(screen,ink,(x,y),radius,thick)
    for j in range(n):
        a=math.tau*j/n+p*1.8
        u=x+radius*math.cos(a)
        v=y+radius*math.sin(a)
        if spell=='leap':v=y-h*p
        if spell=='heal_self':
            pg.draw.line(screen,ink,(u-4,v),(u+4,v),thick)
            pg.draw.line(screen,ink,(u,v-4),(u,v+4),thick)
        elif spell in ('haste','leap','silence'):
            pg.draw.line(screen,ink,(u,v),(u+(0 if spell=='leap' else h*.1),v-h*.13),thick)
        else:
            pg.draw.circle(screen,ink,(u,v),thick+1)

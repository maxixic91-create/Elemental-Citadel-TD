"""Hybrid collection, discovery and recipe navigation."""
import math
import pygame as pg
import theme as t
from endless_ui import center
from logic import ELEMENTS, CATALOG, EFFECT_NAMES, ElementalInstance
from recipes import RECIPES
from upgrades import TRIGGERS

OPEN = pg.Rect(675,684,510,48)
CLOSE = pg.Rect(1022,74,172,46)
TILES = tuple(pg.Rect(84+i%6*104,201+i//6*124,94,111) for i in range(len(RECIPES)))
NEXT = pg.Rect(827,641,299,43)
HINTS = ("ветер","пламя","дождь","камень","заклинание","сияние","сумрак")


def click(g,pos):
    c = g.collection
    if CLOSE.collidepoint(pos):
        g.reading = False
        g.ui.focus = None
    elif NEXT.collidepoint(pos):
        group = c.entries.get(RECIPES[c.index])
        if group:
            c.variant = (c.variant+1)%len(group)
    else:
        for i,r in enumerate(TILES):
            if r.collidepoint(pos):
                c.index,c.variant = i,0
                break


def handle(g,event):
    if event.type==pg.MOUSEBUTTONDOWN:
        if event.button==1:
            click(g,event.pos)
        elif event.button==3:
            click(g,CLOSE.center)
    elif event.type==pg.KEYDOWN:
        if event.key in (pg.K_ESCAPE,pg.K_b):
            click(g,CLOSE.center)
        elif event.key in (pg.K_RETURN,pg.K_SPACE):
            click(g,NEXT.center)
        else:
            delta = {pg.K_UP:-6,pg.K_DOWN:6,pg.K_LEFT:-1,pg.K_RIGHT:1}.get(event.key)
            if delta:
                click(g,TILES[(g.collection.index+delta)%len(TILES)].center)


def picture(g,key,unit,pos,size):
    sample = unit or ElementalInstance(key[0],key[1]%3)
    image = g.art.portrait(sample,size)
    if not unit:
        image = pg.mask.from_surface(image).to_surface(setcolor=t.BG,unsetcolor=(0,0,0,0))
    g.screen.blit(image,image.get_rect(center=pos))


def show(g):
    c = g.collection
    g.panel(pg.Rect(46,44,1188,710),t.MENU_PANEL)
    g.label("Кодекс гибридов",(84,77),34,t.GOLD,"title")
    g.label(f"Открыто {c.progress}",(474,90),t.TYPE_LG,t.MINT,"bold")
    g.button(CLOSE,"Назад  ·  Esc")
    pg.draw.line(g.screen,t.LINE,(84,139),(1194,139))
    g.label("РЕЦЕПТЫ СЛИЯНИЯ",(84,159),t.TYPE_SM,t.UI_CAPTION,"bold")
    for i,(key,r) in enumerate(zip(RECIPES,TILES)):
        group = c.entries.get(key)
        chosen = c.index==i
        hover = r.collidepoint(g.pointer_position())
        color = t.GOLD if chosen else t.MINT if hover else t.CARD_HYBRID if len(key)==3 else t.LINE
        pg.draw.rect(g.screen,t.LINE if chosen or hover else t.PANEL,r,border_radius=12)
        pg.draw.rect(g.screen,color,r,2 if chosen else 1,12)
        picture(g,key,group[-1] if group else None,(r.centerx,r.y+41),68)
        if group:
            for j,e in enumerate(key):
                g.draw_element_badge(e,(r.centerx+round((j-(len(key)-1)/2)*25),r.y+89),20)
        else:
            center(g,"???",(r.centerx,r.y+89),t.TYPE_MD,t.CARD_HYBRID if len(key)==3 else t.MUTED)
    g.label("Бирюзовая рамка отмечает секретные рецепты.",(84,704),t.TYPE_SM,t.MUTED)
    key = RECIPES[c.index]
    group = c.entries.get(key)
    u = group[c.variant] if group else None
    g.panel(pg.Rect(754,163,440,545))
    x = 974
    center(g,"ТРОЙНОЙ ГИБРИД" if len(key)==3 else "ГИБРИД",(x,191),t.TYPE_SM,t.CARD_HYBRID if len(key)==3 else t.MINT)
    pg.draw.circle(g.screen,t.LINE,(x,287),75,2)
    picture(g,key,u,(x,284),132)
    center(g,u.name if u else "???",(x,388),t.TYPE_XL,t.GOLD)
    if not u:
        center(g,"Секретный рецепт" if len(key)==3 else "Подсказка",(x,459),t.TYPE_LG,t.MINT)
        if len(key)==3:
            g.paragraph("Соедините гибрида с бойцом третьей стихии. Их звёзды должны совпадать.",802,491,355,t.TYPE_LG)
        else:
            center(g,f"{ELEMENTS[key[0]]} и {HINTS[key[1]]}",(x,505),t.TYPE_XL,t.TEXT)
            center(g,"Смешайте бойцов одного ранга.",(x,555),t.TYPE_MD,t.MUTED)
        return
    center(g," + ".join(ELEMENTS[e] for e in key),(x,424),t.TYPE_LG,t.TEXT)
    center(g," + ".join(CATALOG[e][v].name for e,v in u.parents),(x,451),t.TYPE_SM,t.UI_DESCRIPTION)
    center(g,f"Звёзд у каждого  ·  {u.stars}",(x,475),t.TYPE_SM,t.GOLD)
    center(g,f"Урон {u.damage}    Радиус {u.radius}    Интервал {u.interval:.2f} с".replace(".",","),(x,508),t.TYPE_MD,t.TEXT)
    g.paragraph("  ·  ".join(EFFECT_NAMES[e] for e in u.effects),780,529,395,t.TYPE_SM,t.MUTED)
    center(g,f"{u.passive.name}  ·  каждый {TRIGGERS[0]}-й удар",(x,584),t.TYPE_MD,t.MINT)
    g.paragraph(f"{u.passive.description} ({g.passive_strength(u)})",780,601,390,t.TYPE_SM)
    if len(group)>1:
        g.button(NEXT,f"Вариант {c.variant+1} из {len(group)}   ·   Далее")
    else:
        center(g,"Показаны базовые характеристики",(x,666),t.TYPE_SM,t.MUTED)


def reveal(g,u,time,fresh):
    duration = t.SECRET_TIME if u.third else t.RECIPE_TIME
    phase = time/duration
    fade = min(1,phase/t.RECIPE_FADE_IN,(1-phase)/t.RECIPE_FADE_OUT)
    box = pg.Rect(229,174,458,127)
    box.y += round(22*(1-fade))
    bounds = box.inflate(170,195)
    old = g.screen.subsurface(bounds).copy()
    g.panel(box,t.HUD_FILL)
    color = t.CARD_HYBRID if u.third else t.GOLD
    pg.draw.rect(g.screen,color,box,2,12)
    pos = pg.Vector2(box.x+75,box.centery)
    if u.third:
        converge = min(1,phase/t.RECIPE_CONVERGE)
        orbit = t.RECIPE_ORBIT*(1-converge)**2 + 51
        peak = math.sin(math.pi*converge)
        for i in range(t.RECIPE_RAYS):
            axis = pg.Vector2(0,-1).rotate(i*360/t.RECIPE_RAYS + phase*90)
            tint = t.ELEMENT_COLORS[u.recipe[i%3]]
            ray = t.blend(t.HUD_FILL,tint,.25+.6*peak)
            side = axis.rotate(90)*4
            tip = pos + axis*(54+peak*(25 if i%2 else 46))
            pg.draw.polygon(g.screen,ray,[pos+axis*26-side,tip,pos+axis*26+side])
        pg.draw.circle(g.screen,t.GOLD,pos,round(43+peak*6),2)
        for i,e in enumerate(u.recipe):
            angle = 360*(i/3+phase*t.RECIPE_TURNS)
            point = pos+pg.Vector2(0,-orbit).rotate(angle)
            pg.draw.arc(g.screen,t.ELEMENT_COLORS[e],pg.Rect(pos.x-orbit,pos.y-orbit,orbit*2,orbit*2),
                        math.radians(90-angle),math.radians(180-angle),3)
            g.draw_element_badge(e,point,21)
    picture(g,u.recipe,u,pos,round(73+t.RECIPE_PULSE*math.sin(phase*math.pi)))
    center(g,"Открыт новый рецепт" if fresh else "Тройное слияние",(527,box.y+31),t.TYPE_LG,color)
    center(g,u.name,(527,box.y+65),t.TYPE_LG,t.TEXT)
    center(g," + ".join(ELEMENTS[e] for e in u.recipe),(527,box.y+96),t.TYPE_SM,t.MINT)
    old.set_alpha(round((1-fade)*255))
    g.screen.blit(old,bounds)


"""Map selection and scouting views share the simulation's wave plan."""
from collections import Counter
import pygame as pg
import theme as t
import maps
from endless_ui import center, dim

LEFT = pg.Rect(672,148,52,46)
RIGHT = pg.Rect(1136,148,52,46)
PREVIEW = pg.Rect(669,115,201,28)
BACK = pg.Rect(132,537,229,49)
LAUNCH = pg.Rect(495,537,286,49)


def thumbnail(g, field, tile_center):
    image = g.field_surface.copy()
    for cell in (*g.stage.slots,*g.stage.ore):
        pos = tile_center(cell)-field.topleft
        pg.draw.circle(image,t.BG,pos,14)
        pg.draw.circle(image,t.GOLD if cell in g.stage.ore else t.MINT,pos,11)
    for road in g.routes:
        pg.draw.circle(image,t.RED,road[0]-field.topleft,14)
    icon = g.scenery.sprite("throne_crystal",74) or g.art.glyph("throne",60)
    image.blit(icon,icon.get_rect(center=g.route[-1]-field.topleft))
    return pg.transform.smoothscale(image,(510,312))


def menu(g):
    center(g,f"КАРТА   {g.map_index+1} / {len(maps.MAPS)}",(930,113),t.TYPE_SM,t.MINT)
    center(g,g.stage.name,(930,170),t.TYPE_XXL,t.GOLD)
    for rect,sign in ((LEFT,-1),(RIGHT,1)):
        g.button(rect,"")
        x,y = rect.center
        pg.draw.lines(g.screen,t.TEXT,False,[(x-sign*4,y-8),(x+sign*4,y),(x-sign*4,y+8)],3)
    frame = g.thumbnail.get_rect(center=(930,377))
    g.panel(frame.inflate(12,12))
    g.screen.blit(g.thumbnail,frame)
    for x,color,name in ((681,t.RED,"Вход"),(820,t.MINT,"Площадка"),(1027,t.GOLD,"Золотая жила")):
        pg.draw.circle(g.screen,color,(x,566),6)
        g.label(name,(x+16,555),t.TYPE_SM,t.UI_DESCRIPTION)
    g.paragraph(g.stage.description,675,595,510,t.TYPE_LG,t.TEXT)
    if g.stage.difficulty:
        g.label(f"Сложность кампании · {g.stage.difficulty}", (675,650), t.TYPE_SM,t.MINT,"bold")


def groups(g):
    counts = Counter(g.wave_plan(g.wave+1))
    return sorted(counts.items(),key=lambda row: row[0].kind not in maps.BOSS_KINDS)


def portrait(g,kind,pos,size):
    icon = g.enemy_visuals.sprite(kind,False,0,0)
    if icon is None:
        g.draw_glyph("wave",pos,size)
    else:
        icon = g.art.fitted(icon,size)
        g.screen.blit(icon,icon.get_rect(center=pos))


def modifier(g,x,y,width):
    _,name,glyph,hint = maps.MUTATORS[g.modifier]
    g.draw_glyph(glyph,(x+14,y+14),26)
    g.label(name,(x+36,y+1),t.TYPE_LG,t.MINT,"bold")
    g.paragraph(hint,x,y+33,width,t.TYPE_SM)


def compact(g):
    rows = groups(g)
    g.label(f"Волна {g.wave+1}  ·  Врагов {sum(n for _,n in rows)}",(926,176),t.TYPE_LG,t.TEXT,"bold")
    for i,(spec,n) in enumerate(rows):
        x,y = 944+i%4*76,228+i//4*43
        boss = spec.kind in maps.BOSS_KINDS
        pg.draw.circle(g.screen,t.GOLD if boss else t.LINE,(x,y),19,2)
        portrait(g,spec.kind,(x,y),32)
        g.label(f"×{n}",(x+22,y-10),t.TYPE_SM,t.GOLD if boss else t.TEXT,"bold")
    modifier(g,926,350,300)
    if not g.endless and g.wave >= maps.LATE_AFTER:
        g.label("Доп. цель · Трон III с полным HP",(926,411),t.TYPE_SM,t.GOLD,"bold")
        hint = "Улучшите Трон" if g.throne.level < 3 else "Защитите Трон"
        if g.stage.gate:
            hint += " · Ворота " + ("вниз" if g.gate else "вверх")
        g.label(hint,(926,436),t.TYPE_SM,t.MUTED)
    elif g.stage.gate:
        g.label("Ворота открыты " + ("вниз" if g.gate else "вверх"),(926,436),t.TYPE_SM,t.GOLD)
    elif len(rows)<5:
        g.paragraph("Выберите бойца и нажмите на свободную площадку.",926,270,298,t.TYPE_SM,t.MUTED)


def dialog(g,field):
    dim(g,field,t.BOSS_SHADE)
    g.panel(pg.Rect(99,135,718,472))
    rows = groups(g)
    g.label(f"Волна {g.wave+1}  ·  {g.stage.name}",(132,156),t.TYPE_XXL,t.GOLD,"title")
    center(g,f"Врагов  {sum(n for _,n in rows)}",(714,172),t.TYPE_LG,t.TEXT)
    for i,(spec,n) in enumerate(rows):
        x,y = 131+i%2*331,218+i//2*40
        boss = spec.kind in maps.BOSS_KINDS
        color = t.GOLD if boss else t.TEXT
        pg.draw.rect(g.screen,t.HUD_FILL,(x,y-18,319,37),border_radius=7)
        if boss:
            pg.draw.rect(g.screen,t.GOLD,(x,y-18,319,37),2,7)
        portrait(g,spec.kind,(x+21,y),34)
        g.label(spec.name,(x+48,y-10),t.TYPE_MD,color,"bold")
        center(g,f"×{n}",(x+292,y),t.TYPE_MD,color)
    pg.draw.line(g.screen,t.LINE,(132,440),(780,440))
    modifier(g,132,451,640)
    if g.market.contract:
        g.label("Контракт активен",(610,456),t.TYPE_SM,t.GOLD)
    g.button(BACK,"Назад  ·  Esc")
    g.button(LAUNCH,"Начать волну  ·  Space",primary=True)

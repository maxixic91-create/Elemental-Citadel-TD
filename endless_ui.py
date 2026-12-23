"""Endless battle overlays, painted within the existing map viewport."""
import math
import pygame as pg
import theme as t
import endless as rules

ENDLESS = pg.Rect(t.ENDLESS_BUTTON)
BREAK = pg.Rect(t.INTERRUPT_BUTTON)
CHOICES = tuple(map(pg.Rect, t.RELIC_BUTTONS))


def center(g, text, pos, size, color):
    ink = g._caption(text, size, "bold", color)
    g.screen.blit(ink, ink.get_rect(center=pos))


def dim(g, field, alpha):
    layer = g.ui.layer(g.screen.get_size(), panel=False)
    layer.fill((*t.BG,alpha),field)
    layer.set_alpha(255)
    g.screen.blit(layer,field,field)


def rewards(g, field):
    dim(g, field, t.BOSS_SHADE)
    g.panel(pg.Rect(236,249,444,50),t.HUD_FILL)
    center(g, "Выберите награду за босса", (458,274), t.TYPE_XXL, t.UI_SECTION)
    for rect,(name,icon,detail) in zip(CHOICES,rules.RELICS):
        ink,dy = g.button_surface(rect,"secondary",True)
        g.draw_glyph(icon,(rect.centerx,rect.y+25+dy),30)
        center(g,name,(rect.centerx,rect.y+59+dy),t.TYPE_LG,t.GOLD)
        center(g,detail,(rect.centerx,rect.y+91+dy),t.TYPE_XS,ink)


def leader(g, boss, field):
    if g.boss_intro:
        alpha = min(1.,g.boss_intro/t.BOSS_INTRO_FADE)
        dim(g,field,round(t.BOSS_SHADE*alpha))
        portrait = g.enemy_visuals.sprite(boss.spec.kind,False,0,0)
        if portrait:
            g.screen.blit(portrait,portrait.get_rect(center=(458,300)))
        center(g, f"ВОЛНА {g.wave}   ·   СУПЕРБОСС", (458,380), t.TYPE_MD,t.GOLD)
        center(g,boss.spec.name,(458,417),t.TYPE_BANNER,t.TEXT)
        return
    # Keep the battlefield clear by using the existing map header.
    g.label(boss.spec.name,(46,114),t.TYPE_MD,t.GOLD,"bold")
    desc = f"{math.ceil(boss.hp)} / {boss.spec.hp}"
    if boss.spec.kind == "dragon":
        desc = f"Фаза {boss.phase+1}   ·   "+desc
    g.inspector_value(desc,422,115,t.TEXT,t.TYPE_XS)
    g.inspector_bar(47,135,374,boss.hp/boss.spec.hp,t.RED)
    if boss.casting:
        _,icon,description = rules.SPELLS[boss.casting]
        g.draw_glyph(icon,(456,128),20)
        g.label(description,(474,114),t.TYPE_XS,t.TEXT)
        g.inspector_value(f"{boss.cast_left:.1f} с".replace(".",","),863,114,t.GOLD,t.TYPE_XS)
        g.inspector_bar(475,135,388,1-boss.cast_left/rules.CAST_TIME,t.GOLD)
    else:
        status = "Ускорение свиты" if boss.aura_left else "Следующее заклинание"
        if boss.immunity is not None:
            from logic import ELEMENTS
            status = "Барьер · "+ELEMENTS[boss.immunity]
        g.label(status,(475,119),t.TYPE_XS,t.MUTED)
        g.inspector_value(f"{max(0,boss.recovery):.1f} с".replace(".",","),863,119,t.TEXT,t.TYPE_XS)


def interrupt_button(g, boss):
    ready = boss.casting and not g.interrupt_cd
    caption = f"Срыв · {math.ceil(g.interrupt_cd)} с" if g.interrupt_cd else "Сорвать  ·  Q"
    g.button(BREAK,caption,primary=bool(ready),enabled=bool(ready))

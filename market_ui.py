"""Панели призыва, торговца и активных заклинаний."""
import math
import pygame as pg
import theme as t
import market as m
from endless_ui import center,dim
from interface_ui import ease_out
from logic import ELEMENTS

TRADE, CONTRACT, BANK = map(pg.Rect,(t.TRADE,t.CONTRACT,t.BANK))
CAST = tuple(map(pg.Rect,t.CAST_RECTS))
DRAFT = tuple(pg.Rect(72+261*i,228,243,245) for i in range(m.DRAFT_COUNT))
GOODS = tuple(pg.Rect(62+201*i,224,189,248) for i in range(4))
ROLL = pg.Rect(206,519,267,47)
BACK = pg.Rect(490,519,214,47)


def card_rect(g,base):
    return base.move(0,round(t.MARKET_SLIDE*(1-ease_out(g.market_age/t.MARKET_IN))))


def show(g,field):
    market=g.market
    draft=g.window=="draft"
    dim(g,field,t.BOSS_SHADE)
    g.panel(pg.Rect(47,145,822,454),t.HUD_FILL)
    center(g,"Выберите бойца" if draft else "Странствующий торговец",(458,173),t.TYPE_XXL,t.UI_SECTION)
    center(g,f"В казне {g.economy.gold} G",(458,202),t.TYPE_MD,t.GOLD)
    for i,base in enumerate(DRAFT if draft else GOODS):
        rect=card_rect(g,base)
        x,y=rect.centerx,rect.y
        if draft:
            unit=market.offers[i]
            rarity,tone=g.card_type(unit)
            name=unit.name
            price=g.summon_price
            sold=False
        else:
            key=g.stock[i]
            name,icon,_,detail=m.STOCK[key]
            tone=t.GOLD
            sold=key in market.bought
            price=market.cost(key,g.wave)
        available = price <= g.economy.gold if draft else market.can_purchase(g,key)
        hover=available and (rect.collidepoint(g.pointer_position()) or base==g.ui.focus)
        pg.draw.rect(g.screen,t.SLOT_FILL if hover else t.SLOT_RECESS,rect,border_radius=t.PANEL_RADIUS)
        pg.draw.rect(g.screen,t.MINT if hover else tone if not sold else t.LINE,rect,3 if hover else 1,border_radius=t.PANEL_RADIUS)
        glow=g.scenery.glow(tone,113)
        g.screen.blit(glow,glow.get_rect(center=(x,y+58)))
        if draft:
            portrait=g.art.portrait(unit,84)
            g.screen.blit(portrait,portrait.get_rect(center=(x,y+56)))
            center(g,name,(x,y+119),t.TYPE_LG,t.TEXT)
            center(g,f"{rarity} · {ELEMENTS[unit.element]}",(x,y+148),t.TYPE_SM,tone)
            center(g,f"Урон {g.shown_damage(unit)} · Радиус {unit.radius}",(x,y+175),t.TYPE_XS,t.MUTED)
        else:
            g.draw_glyph(icon,(x,y+54),56)
            center(g,name,(x,y+103),t.TYPE_MD,t.TEXT)
            for j,line in enumerate(g.wrapped_lines(detail,t.TYPE_XS,165,"bold")):
                center(g,line,(x,y+131+j*19),t.TYPE_XS,t.MUTED)
        cost="Куплено" if sold else f"{i+1}  ·  {price} G" if price else "Бесплатно"
        center(g,cost,(x,y+215),t.TYPE_MD,t.MINT if sold else t.GOLD if available else t.RED)
    if draft:
        g.button(ROLL,f"Обновить · {market.price} G",enabled=g.economy.gold>=market.price+g.summon_price)
        center(g,"Золото за призыв спишется после выбора",(458,494),t.TYPE_XS,t.MUTED)
    else:
        center(g,market.message or "Товары обновляются после волны",(458,494),t.TYPE_SM,t.MINT)
        center(g,f"Банк сейчас: +{m.interest(g.economy.gold)} G",(332,542),t.TYPE_SM,t.GOLD)
    g.button(BACK,"Закрыть · Esc")


def spells(g):
    for i,(rect,spec) in enumerate(zip(CAST,m.SPELLS)):
        name,icon,level,_,_,_=spec
        cd=g.market.cooldowns[i]
        ready=g.level>=level and not cd
        ink,dy=g.button_surface(rect,"secondary",ready,active=g.aim==i)
        g.draw_glyph(icon,(rect.x+15,rect.centery+dy),23)
        text=f"У{level}" if g.level<level else str(math.ceil(cd)) if cd else "ZXC"[i]
        center(g,text,(rect.x+43,rect.centery+dy),t.TYPE_XS,ink)
        if cd:
            pg.draw.rect(g.screen,t.GOLD,(rect.x+3,rect.bottom-5,round((rect.w-6)*(1-cd/spec[3])),3))

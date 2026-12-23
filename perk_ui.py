"""Перки: карточки и журнал активных эффектов."""
import pygame as pg
import theme as t
import perks as data
from endless_ui import dim, center
from interface_ui import ease_out

CARDS = tuple(pg.Rect(69+i*263,227,249,250) for i in range(data.CHOICES))
ROLL = pg.Rect(323,515,270,48)
LIST = pg.Rect(390,115,138,28)
CLOSE = pg.Rect(359,545,198,42)
LEFT,RIGHT = pg.Rect(180,545,144,42),pg.Rect(594,545,144,42)


def card_pose(g,i):
    show = ease_out((g.perk_age-i*t.PERK_DELAY)/t.PERK_IN)
    lift = g.perk_hover[i]+(1-g.pick_time/t.PERK_PICK if g.perk_pick==i else 0)
    rect = CARDS[i].move(0,round(t.PERK_SLIDE*(1-show)-t.PERK_LIFT*lift))
    return rect,show,lift


def show(g,field):
    dim(g,field,t.BOSS_SHADE)
    g.panel(pg.Rect(50,136,816,463),t.HUD_FILL)
    if g.perk_list:
        entries = list(g.perks.stacks.items())
        page = g.perk_page
        pages = max(1,(len(entries)+t.PERK_ROWS-1)//t.PERK_ROWS)
        center(g,f"Пауза   ·   Активные перки   ·   {page+1} / {pages}",(458,174),t.TYPE_XL,t.GOLD)
        if not entries:
            center(g,"Первый перк появится после волны",(458,337),t.TYPE_LG,t.TEXT)
        for row,(key,count) in enumerate(entries[page*t.PERK_ROWS:][:t.PERK_ROWS]):
            card = data.ALL[key]
            y = 215+row*53
            g.draw_glyph(card.icon,(103,y+15),28)
            g.label(f"{card.name}  ×{count}",(132,y+4),t.TYPE_MD,t.PERK_TONES[card.rarity],"bold")
            g.paragraph(card.description,361,y+3,466,t.TYPE_SM)
        g.button(LEFT,"Назад",enabled=page>0)
        g.button(CLOSE,"Закрыть  ·  Esc / P",primary=True)
        g.button(RIGHT,"Далее",enabled=page+1<pages)
        return
    center(g,f"ВОЛНА {g.wave} ЗАВЕРШЕНА",(458,160),t.TYPE_XS,t.MINT)
    center(g,"Выберите один перк",(458,191),t.TYPE_XXL,t.UI_SECTION)
    for i,key in enumerate(g.perks.offers):
        card = data.ALL[key]
        tint = t.PERK_TONES[card.rarity]
        rect,show,lift = card_pose(g,i)
        selected = g.perk_pick==i
        fade = g.pick_time/t.PERK_PICK if g.perk_pick is not None and not selected else 1
        layer = g.ui.layer(g.screen.get_size(),panel=False)
        screen = g.screen
        g.screen = layer
        try:
            layer.fill((0,0,0,0),rect)
            pg.draw.rect(layer,t.SLOT_RECESS,rect,border_radius=t.PANEL_RADIUS)
            pg.draw.rect(layer,t.GOLD if selected else tint,rect,3 if lift else 2,border_radius=t.PANEL_RADIUS)
            x,y = rect.centerx,rect.y
            center(g,data.RARITIES[card.rarity].upper(),(x,y+22),t.TYPE_XS,tint)
            halo = g.scenery.glow(tint,99)
            layer.blit(halo,halo.get_rect(center=(x,y+73)))
            g.draw_glyph(card.icon,(x,y+73),56)
            center(g,card.name,(x,y+125),t.TYPE_LG,t.UI_SECTION)
            for j,line in enumerate(g.wrapped_lines(g.perks.description(key),t.TYPE_SM,219,"body")):
                center_y = y+157+j*20
                label = g._caption(line,t.TYPE_SM,"body",t.TEXT)
                layer.blit(label,label.get_rect(center=(x,center_y)))
            note = "Разово" if card.rule=="once" else f"Уровень {g.perks.stacks.get(key,0)+1} / {card.limit}"
            center(g,f"{i+1}   ·   {note}",(x,y+226),t.TYPE_XS,tint)
        finally:
            g.screen = screen
        layer.set_alpha(round(255*show*fade))
        screen.blit(layer,rect,rect)
        layer.set_alpha(255)
    enabled = g.economy.gold>=g.perks.price
    g.button(ROLL,f"Обновить  ·  {g.perks.price} G",enabled=enabled,warning="reroll")
    center(g,"Клавиши 1–3 для выбора" if enabled else "Не хватает золота",(458,580),t.TYPE_XS,t.MUTED if enabled else t.RED)

"""Single sale transaction for the inspector, keyboard and both drag sources."""
from dataclasses import dataclass
import math
import pygame as pg

import theme as t
import upgrades as up
from interface_ui import Tooltip
from progression_ui import centered

BIN=pg.Rect(t.SALE_BIN)
SELL=pg.Rect(t.FIGHTER_SELL)
YES=pg.Rect(t.SALE_YES)
NO=pg.Rect(t.SALE_NO)
OPTION=pg.Rect(t.SALE_SETTING)


@dataclass(frozen=True)
class Offer:
    source: int | tuple
    unit: object
    amount: int


@dataclass
class Flight:
    start: float=-100.
    origin: tuple=(0,0)
    frames: tuple=()
    card: bool=False


def at(g,source):
    if isinstance(source,int):
        if 0<=source<g.inventory.capacity:
            return g.inventory.slots[source]
    else:
        defense=g.defenses.get(source)
        if defense and defense.kind=='tower':
            return defense.unit
    return None


def open_for_sale(g):
    return (g.state.name=='BUILD' and not g.album.open and not g.volume_open and not g.window and not g.drafting()
            and not g.perk_list and not g.reward_pending and not g.preview_open
            and not g.workshop.pending and not g.building and not g.rally_mode)


def busy(g,source,unit):
    cue=g.fighter_visuals.arrivals.get(source)
    return (unit.sale_after>g.fighter_visuals.clock or
            bool(cue and cue.kind in ('merge','summon') and g.fighter_visuals.progress(source)<1))


class Sales:
    def __init__(self):
        self.pending=None
        self.pool=[Flight() for _ in range(t.SALE_FLIGHT_POOL)]
        self.cursor=0

    def request(self,g,source):
        if self.pending or not open_for_sale(g):
            if g.state.name=='COMBAT': g.inform('Продажа доступна между волнами',True)
            return False
        unit=at(g,source)
        if unit is None:
            g.inform('Выберите бойца в резерве или на поле',True)
            return False
        if busy(g,source,unit):
            g.inform('Дождитесь окончания призыва или слияния',True)
            return False
        offer=Offer(source,unit,unit.resale)
        if unit.confirm_sale and not g.audio.skip_sale_confirmation:
            self.pending=offer
            g.ui.drag=g.ui.focus=g.ui.tooltip=None
            g.audio.transition(True)
            return False
        return self._commit(g,offer)

    def close(self,g,accept=False):
        offer=self.pending
        self.pending=None
        g.ui.focus=g.ui.tooltip=None
        g.audio.transition(False)
        return bool(offer and accept and self._commit(g,offer))

    def _commit(self,g,offer):
        key,unit,amount=offer.source,offer.unit,offer.amount
        if (not open_for_sale(g) or at(g,key) is not unit or busy(g,key,unit)
                or amount!=unit.resale or not 0<=amount<=unit.invested):
            return False
        card=isinstance(key,int)
        if card:
            origin=g.slot_rect(key).center
            g.inventory.slots[key]=None
            g.inventory.combat.pop(key,None)
        else:
            piece=g.defenses.pop(key)
            origin=tuple(piece.pos)
            g.board.occupied.discard(key)
            motion=g.anim.active.get(id(piece))
            if motion: g.anim.detach(motion)
        # Remove the owner before notifications. Repeated input cannot sell it twice.
        g.fighter_visuals.clear(key)
        g.selected_cell=g.selected_slot=g.ui.drag=g.ui.focus=g.ui.tooltip=None
        g.workshop.reset()
        g.economy.change(amount)
        if amount:
            g.events.emit('onSale',amount=amount,unit=unit)
        g.play('coin' if amount else 'impact')
        g.inform(f'Продано · +{amount} G' if amount else 'Место освобождено')
        self.animate(g,unit,origin,card,amount)
        return True

    def animate(self,g,unit,origin,card,amount):
        clock=g.enemy_visuals.clock
        flight=self.pool[self.cursor]
        self.cursor=(self.cursor+1)%len(self.pool)
        flight.start,flight.origin,flight.card=clock,origin,card
        image=g.art.portrait(unit,t.FIGHTER_INVENTORY_SIZE)
        frames=[]
        for i in range(t.SALE_SPRITES):
            d=max(4,round(image.get_width()*(1-i/t.SALE_SPRITES)))
            frame=pg.transform.smoothscale(image,(d,d))
            frame.set_alpha(220-round(130*i/t.SALE_SPRITES))
            frames.append(frame)
        flight.frames=tuple(frames)
        if amount:
            for i in range(3):
                coin=g.enemy_visuals.coins.take()
                coin.start=clock+t.SALE_SECONDS+i*t.SALE_COIN_GAP
                coin.x,coin.y=BIN.center
                coin.bend=(i-1)*t.SALE_LIFT

    def flights(self,g,screen,project=None):
        clock=g.enemy_visuals.clock
        for f in self.pool:
            elapsed=clock-f.start
            if elapsed<0 or elapsed>=t.SALE_GLOW_SECONDS: continue
            x,y=project(f.origin) if project else f.origin
            color=t.blend(t.GOLD,t.SLOT_ETCH,elapsed/t.SALE_GLOW_SECONDS)
            if f.card:
                pg.draw.rect(screen,color,(x-39,y-33,78,66),2,border_radius=t.SLOT_RADIUS)
            else:
                pg.draw.circle(screen,color,(x,y),25,2)
            if elapsed>=t.SALE_SECONDS: continue
            u=elapsed/t.SALE_SECONDS
            tx,ty=project(BIN.center) if project else BIN.center
            px=x+(tx-x)*u*u
            py=y+(ty-y)*u*u-math.sin(math.pi*u)*t.SALE_LIFT
            sprite=f.frames[min(len(f.frames)-1,int(u*len(f.frames)))]
            screen.blit(sprite,sprite.get_rect(center=(round(px),round(py))))

    def click(self,g,pos):
        if YES.collidepoint(pos): self.close(g,True)
        elif NO.collidepoint(pos): self.close(g)

    def event(self,g,e):
        if e.type==pg.MOUSEBUTTONDOWN:
            if e.button==1: self.click(g,e.pos)
            elif e.button==3: self.close(g)
        elif e.type==pg.KEYDOWN:
            if e.key==pg.K_ESCAPE: self.close(g)
            elif e.key==pg.K_TAB: g.cycle_focus(e)
            elif e.key==pg.K_RETURN: self.close(g,g.ui.focus!=NO)
        elif e.type==pg.WINDOWFOCUSLOST:
            self.close(g)

    def dialog(self,g):
        unit=self.pending.unit
        amount=self.pending.amount
        centered(g,'Продажа бойца' if amount else 'Освободить место',(1076,151),t.UI_SECTION,t.TYPE_SECTION,'title')
        img=g.art.portrait(unit,90)
        g.screen.blit(img,img.get_rect(center=(1076,235)))
        centered(g,unit.name,(1076,301),t.UI_SECTION,t.TYPE_LG,'bold',295)
        centered(g,f'Звёзды {unit.stars}  ·  Улучшения {unit.level}/{unit.ceiling}',(1076,331),t.UI_CAPTION)
        centered(g,f'Вложено {unit.invested} G  ·  Возврат {up.SALE_PERCENT}%',(1076,365),t.MINT)
        centered(g,f'Продать за {amount} G?' if amount else 'Убрать без золота?',
                 (1076,410),t.GOLD,t.TYPE_XXL,'title',292)
        centered(g,'Вернуть бойца будет нельзя',(1076,450),t.UI_CAPTION,t.TYPE_SM)
        g.button(YES,'Продать' if amount else 'Освободить место',danger=True)
        g.button(NO,'Отмена   ·   Esc')

    def button(self,g,unit,source):
        enabled=open_for_sale(g) and not busy(g,source,unit)
        ink,dy=g.button_surface(SELL,'secondary',enabled)
        g.workshop.icons.draw(g,'bin',(SELL.x+16,SELL.centery+dy),23)
        label=f'Продать · {unit.resale} G' if unit.resale else 'Убрать · 0 G'
        centered(g,label,(SELL.centerx+12,SELL.centery+dy),ink,t.TYPE_XS,width=95)

    def draw_bin(self,g):
        drag=g.ui.drag
        moving=drag and drag.active
        unit=at(g,drag.index) if moving else g.inspection()[0]
        ready=open_for_sale(g)
        over=moving and BIN.collidepoint(drag.position)
        locked=moving and unit and busy(g,drag.index,unit)
        flash=any(0<=g.enemy_visuals.clock-f.start<t.SALE_SECONDS for f in self.pool)
        opened=bool(over or flash)
        active=bool(moving and unit and ready and not locked)
        ink,dy=g.button_surface(BIN,'secondary',ready,active)
        if over:
            pg.draw.rect(g.screen,t.GOLD if active else t.RED,BIN,3,border_radius=t.BUTTON_RADIUS)
        g.workshop.icons.draw(g,'bin_open' if opened else 'bin',(BIN.centerx,BIN.y+35+dy),50 if opened else 44)
        label='Корзина'
        if moving and unit:
            label='Ждите' if locked else f'+{unit.resale} G'
            ink=t.RED if locked else t.GOLD
        centered(g,label,(BIN.centerx,BIN.bottom-21+dy),ink,t.TYPE_XS,width=66)

    def tooltip(self,g):
        if not open_for_sale(g):
            return Tooltip('sale','Корзина','Продавать бойцов можно только между волнами.')
        unit,key,_=g.inspection()
        if unit is None:
            return Tooltip('sale','Корзина','Перетащите сюда бойца с карты или из резерва. Шахты и казармы не продаются.')
        if busy(g,key,unit):
            return Tooltip('sale','Подождите','Сначала должен закончиться призыв или слияние.')
        return Tooltip(('sale',unit.resale),'Продать · Delete',
                       f'Вложено {unit.invested} G, возврат {up.SALE_PERCENT}% · {unit.resale} G. Улучшения после слияния не учитываются повторно.')

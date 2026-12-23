"""Tower inspector, rune selection and shared game UI atlas."""
import json
import math
from functools import lru_cache

import pygame as pg
import theme as t
import upgrades as up
from runes import RUNES
from logic import EFFECT_NAMES, ULTIMATES
from interface_ui import Tooltip

BRANCHES=tuple(map(pg.Rect,t.FIGHTER_BRANCHES))
BUY=pg.Rect(t.FIGHTER_UP)
ROW=pg.Rect(t.RUNE_ROW)
CHOICES=tuple(map(pg.Rect,t.RUNE_CARDS))
CANCEL=pg.Rect(t.RUNE_CANCEL)
PORTRAIT=pg.Rect(t.FIGHTER_INFO)
MASTERY=('Ритм','Мощь')


class Icons:
    def __init__(self,assets):
        self.images={}
        root=assets/'ui'/'progression'
        try:
            atlas=pg.image.load(root/'icons.png')
            for key,rect in json.loads((root/'icons.json').read_text('utf8')).items():
                self.images[key]=atlas.subsurface(rect).copy().premul_alpha()
        except (OSError,ValueError,pg.error):
            pass
        self.scaled=lru_cache(maxsize=128)(self._scale)

    def _scale(self,name,size):
        image=self.images.get(name)
        return pg.transform.smoothscale(image,(size,size)) if image is not None else None

    def draw(self,g,name,point,size):
        image=self.scaled(name,size)
        if image is not None:
            g.screen.blit(image,image.get_rect(center=point),special_flags=pg.BLEND_PREMULTIPLIED)
        else:
            g.draw_glyph('arcane',point,size)


def centered(g,text,point,ink=t.TEXT,size=t.TYPE_MD,face='bold',width=None):
    if width:
        while size>t.TYPE_XS and g.font(size,face).size(text)[0]>width:
            size-=1
    label=g._caption(text,size,face,ink)
    if width and label.get_width()>width:
        label=pg.transform.smoothscale(label,(width,label.get_height()))
    g.screen.blit(label,label.get_rect(center=point))


def preview(g,unit,branch):
    name=up.BRANCHES[branch][0]
    better=unit.forecast(branch)
    if not better:
        return name+' · максимум'
    before,after=g.branch_values(unit),g.branch_values(better)
    if branch==4:
        return f'Пассивка · {up.TRIGGERS[unit.ranks[4]]}-й → {up.TRIGGERS[better.ranks[4]]}-й выстрел'
    changes=f'{name}  {before[branch]} → {after[branch]}'
    if branch==1 and 'splash' in unit.effects:
        changes+=f'   ·   Взрыв {unit.splash_radius} → {better.splash_radius}'
    if branch==0 and ('heal' in unit.effects or unit.role=='healer') and unit.guard_heal!=better.guard_heal:
        changes+=f'   ·   Лечение {unit.guard_heal} → {better.guard_heal}'
    return changes


class Workshop:
    def __init__(self,assets):
        self.icons=Icons(assets)
        self.reset()

    def reset(self):
        self.pending=None
        self.selected=None
        self.branch=0
        self.changed=-1.

    def current(self,unit):
        if self.selected is unit:
            return self.branch
        return next((i for i in range(unit.branches) if unit.price(i) is not None),0)

    def select(self,g,unit,i):
        self.selected,self.branch=unit,i
        self.changed=g.ui.clock
        g.ui.tooltip=None

    def handle(self,g,pos):
        if self.pending:
            unit,anchor,i=self.pending
            if CANCEL.collidepoint(pos):
                self.dismiss(g)
            for choice,rect in enumerate(CHOICES):
                if rect.collidepoint(pos):
                    self.dismiss(g)
                    current,where,defense=g.inspection()
                    if current is unit and where==anchor:
                        g.buy_branch(unit,anchor,defense,i,choice)
            return True
        unit,anchor,defense=g.inspection()
        if not unit or g.ui.drag:
            return False
        for i,rect in enumerate(BRANCHES[:unit.branches]):
            if rect.collidepoint(pos):
                self.select(g,unit,i)
                return True
        if BUY.collidepoint(pos):
            i=self.current(unit)
            if unit.needs_choice and unit.price(i) is not None and g.economy.gold>=unit.price(i):
                self.pending=unit,anchor,i
                g.ui.focus=g.ui.tooltip=None
                g.cancel_aim()
                g.audio.transition(True)
            else:
                g.buy_branch(unit,anchor,defense,i)
            return True
        return False

    def dismiss(self,g):
        self.pending=None
        g.ui.focus=g.ui.tooltip=None
        g.audio.transition(False)

    def event(self,g,e):
        if e.type==pg.KEYDOWN:
            if e.key==pg.K_ESCAPE:
                self.dismiss(g)
            elif e.key in (pg.K_1,pg.K_2):
                self.handle(g,CHOICES[e.key-pg.K_1].center)
            elif e.key==pg.K_TAB:
                g.cycle_focus(e)
            elif e.key==pg.K_RETURN and g.ui.focus in (*CHOICES,CANCEL):
                self.handle(g,g.ui.focus.center)
        if e.type==pg.MOUSEBUTTONDOWN:
            if e.button==3: self.dismiss(g)
            elif e.button==1: self.handle(g,e.pos)

    def tooltip(self,g,unit,pos):
        if PORTRAIT.collidepoint(pos):
            effects=' + '.join(EFFECT_NAMES[k] for k in unit.effects)
            if unit.partner:
                effects+=' · '+unit.passive.name
            detail=ULTIMATES[unit.role]+f' Улучшения на {unit.spent} G. При слиянии возврат {up.REFUND:.0%}.'
            return Tooltip(('hero',unit.name,unit.level),effects,detail)
        if ROW.collidepoint(pos):
            if unit.rune is None:
                a,b=RUNES[unit.recipe]
                return Tooltip('runes','Выбор руны',f'На уровне {up.RUNE_LEVEL} — «{a.name}» или «{b.name}». На уровне {up.MASTERY_LEVEL} — «Ритм» или «Мощь».')
            rune=RUNES[unit.recipe][unit.rune]
            return Tooltip(('rune',rune.name,unit.level),rune.name,
                           f'Каждый {unit.rune_period}-й выстрел · '+rune.text(unit.mastery))
        for i,r in enumerate(BRANCHES[:unit.branches]):
            if r.collidepoint(pos):
                name,_,costs=up.BRANCHES[i]
                price=unit.price(i)
                note=preview(g,unit,i)
                if price is not None: note+=f' · {price} G'
                if i>=up.STAT_BRANCHES:
                    note=f'{unit.passive.name} · {unit.passive.description}. '+note
                return Tooltip(('branch',i,unit.ranks[i]),f'{name} · {unit.ranks[i]}/{len(costs)}',note)
        if BUY.collidepoint(pos):
            i=self.current(unit)
            price=unit.price(i)
            status='Максимальный уровень' if price is None else (
                f'Не хватает {price-g.economy.gold} G' if price>g.economy.gold else
                'Далее — выбор руны' if unit.needs_choice else f'Улучшить за {price} G')
            return Tooltip(('buy',i,unit.level),status,preview(g,unit,i))

    def dialog(self,g):
        unit,anchor,i=self.pending
        picking=unit.rune is None
        g.label('Выбор руны' if picking else 'Мастерство',(925,125),t.TYPE_SECTION,t.UI_SECTION,'title')
        g.inspector_value(f'Ур. {unit.level+1}',1227,131,t.GOLD,t.TYPE_MD)
        g.label(preview(g,unit,i),(925,165),t.TYPE_XS,t.MINT,'bold')
        g.label(f'Покупка за {unit.price(i)} G  ·  Бой на паузе' if g.state.name=='COMBAT'
                else f'Покупка за {unit.price(i)} G  ·  Выберите путь',(925,188),t.TYPE_SM,t.UI_CAPTION)
        for j,r in enumerate(CHOICES):
            rune=RUNES[unit.recipe][j if picking else unit.rune]
            title=rune.name if picking else MASTERY[j]
            desc=rune.text() if picking else rune.text(j)
            freq=up.RHYTHM_SHOTS if not picking and j==0 else up.RUNE_SHOTS
            g.button_surface(r,'secondary',True)
            self.icons.draw(g,('sun','moon')[j] if picking else ('time','upgrade')[j],(r.x+30,r.y+32),43)
            g.label(title,(r.x+59,r.y+9),t.TYPE_LG,t.UI_SECTION,'bold')
            g.label(f'Каждый {freq}-й выстрел',(r.x+59,r.y+34),t.TYPE_XS,t.GOLD)
            g.inspector_value(str(j+1),r.right-12,r.top+12,t.MINT,t.TYPE_SM)
            g.paragraph(desc[:1].upper()+desc[1:],r.x+14,r.y+59,r.w-28,t.TYPE_SM,t.TEXT)
        centered(g,'После покупки выбор нельзя изменить',(1076,536),t.GOLD,t.TYPE_XS)
        g.button(CANCEL,'Отмена   ·   Esc')

    def branches(self,g,unit,anchor):
        branch=self.current(unit)
        point=g.pointer_position()
        shown=branch
        values=g.branch_values(unit)
        for i,r in enumerate(BRANCHES[:unit.branches]):
            if r.collidepoint(point): shown=i
            name,icon,costs=up.BRANCHES[i]
            active=branch==i
            ink,dy=g.button_surface(r,'secondary',True,active)
            if i<3:
                g.draw_glyph(icon,(r.x+14,r.y+14+dy),16)
                centered(g,name,(r.x+54,r.y+13+dy),ink,t.TYPE_XS)
                centered(g,values[i],(r.x+29,r.y+34+dy),t.MINT,t.TYPE_SM,'metric',51)
            else:
                stat=values[i] if i==3 else f'{up.TRIGGERS[unit.ranks[4]]}-й'
                centered(g,name+' '+stat,(r.x+56,r.centery+dy),ink,t.TYPE_XS,width=105)
            for n in range(len(costs)):
                x=r.right-11-10*(len(costs)-1-n)
                pg.draw.circle(g.screen,t.GOLD if n<unit.ranks[i] else t.SLOT_DASH,
                               (x,(r.y+35 if i<3 else r.centery)+dy),3)
        if not unit.partner:
            effect=EFFECT_NAMES[unit.effects[0]]
            centered(g,effect+'  ·  '+('Ультимейт активен' if unit.stars==3 else 'Ультимейт с 3 звёзд'),
                     (1076,348),t.UI_CAPTION,t.TYPE_XS,width=300)
        centered(g,preview(g,unit,shown),(1076,378),t.MINT,t.TYPE_SM,width=300)
        if unit.rune is not None:
            self.icons.draw(g,('sun','moon')[unit.rune],(937,403),24)
            name=RUNES[unit.recipe][unit.rune].name
            name+=' · '+(MASTERY[unit.mastery] if unit.mastery is not None else f'выбор на ур. {up.MASTERY_LEVEL}')
        else:
            name=f'Руна на ур. {up.RUNE_LEVEL}'
            self.icons.draw(g,'lock',(937,403),20)
        if g.font(t.TYPE_XS,'bold').size(name)[0]<=218:
            g.label(name,(953,393),t.TYPE_XS,t.GOLD,'bold')
        else:
            centered(g,name,(1062,403),t.GOLD,t.TYPE_XS,width=218)
        g.inspector_value(f'{unit.level} / {unit.ceiling}',1227,393,t.UI_CAPTION,t.TYPE_XS)
        price=unit.price(branch)
        enabled=price is not None and price<=g.economy.gold
        ink,dy=g.button_surface(BUY,'primary',enabled,warning='branch'+str(branch))
        text='Максимум' if price is None else f'Улучшить · {price} G' if enabled else f'Нужно {price} G'
        amount=max(0.,1-(g.ui.clock-self.changed)/t.PRICE_FADE)
        y=BUY.centery+dy+round(amount*4)
        self.icons.draw(g,'upgrade',(BUY.x+19,y),24)
        centered(g,text,(BUY.centerx+13,y),ink if enabled or price is None else t.RED,t.TYPE_SM,width=130)
        g.sales.button(g,unit,anchor)

    def range_preview(self,g,defense):
        if self.pending or defense.cell!=g.selected_cell:
            return
        if not ((self.current(defense.unit)==1 and BUY.collidepoint(g.pointer_position())) or BRANCHES[1].collidepoint(g.pointer_position())):
            return
        better=defense.unit.forecast(1)
        if better:
            box=pg.Rect(0,0,2*better.radius,2*better.radius)
            box.center=defense.pos
            step=math.tau/t.RANGE_SEGMENTS
            for i in range(t.RANGE_SEGMENTS):
                pg.draw.arc(g.screen,t.GOLD,box,step*i,step*(i+.55),2)

    def badge(self,g,unit,center):
        if not unit.level: return
        point=(round(center.x+17),round(center.y-24))
        color=t.GOLD if unit.mastery is not None else t.MINT if unit.rune is not None else t.TEXT
        pg.draw.circle(g.screen,t.BG,point,10)
        pg.draw.circle(g.screen,color,point,10,1)
        centered(g,str(unit.level),point,color,t.TYPE_XS,'metric')

"""F8 tower picker. Variants use the same canonical parent order as crafting."""
from itertools import combinations, product
import pygame as pg
import theme as t
import upgrades
from logic import ElementalInstance, ELEMENTS

OPEN=pg.Rect(66,341,222,40)
GROUPS=tuple(pg.Rect(70+i*287,128,272,44) for i in range(3))
CELLS=tuple(pg.Rect(70+i%7*164,195+i//7*151,150,138) for i in range(21))
PREV=pg.Rect(71,664,149,52)
NEXT=pg.Rect(1052,664,149,52)
RECIPES=(tuple((e,) for v in range(3) for e in range(7)),tuple(combinations(range(7),2)),
         tuple(upgrades.TRIPLES))
VARIANTS=(1,9,27)
TABS=('Элементали   ·   21','Две стихии   ·   189','Три стихии   ·   81')


def model(group,page,i):
    recipe=RECIPES[group][i]
    variants=(i//7,) if not group else tuple((page//3**j)%3 for j in range(group+1))
    parents=tuple(zip(recipe,variants))
    return ElementalInstance(*parents[0],partner=parents[1] if group else None,
                             third=parents[2] if group==2 else None)


class Gallery:
    def __init__(self):
        self.group=self.page=0
        self.selected=model(0,0,1)
        self.open=False

    def change(self,delta):
        self.page=(self.page+delta)%VARIANTS[self.group]

    def select(self,i):
        self.selected=model(self.group,self.page,i)
        self.open=False

    def event(self,e):
        if e.type==pg.KEYDOWN:
            if e.key==pg.K_ESCAPE:self.open=False
            elif e.key in (pg.K_LEFT,pg.K_RIGHT):self.change(1 if e.key==pg.K_RIGHT else -1)
            elif e.key==pg.K_TAB:
                self.group=(self.group+1)%3
                self.page=0
        if e.type==pg.MOUSEBUTTONDOWN and e.button==1:
            for i,r in enumerate(GROUPS):
                if r.collidepoint(e.pos):
                    self.group,self.page=i,0
            for i in range(len(RECIPES[self.group])):
                if CELLS[i].collidepoint(e.pos):self.select(i)
            if PREV.collidepoint(e.pos):self.change(-1)
            if NEXT.collidepoint(e.pos):self.change(1)

    def draw(self,g):
        for i,r in enumerate(GROUPS):
            g.button(r,TABS[i],primary=self.group==i,size=t.TYPE_MD)
        for i,recipe in enumerate(RECIPES[self.group]):
            unit=model(self.group,self.page,i)
            rect=CELLS[i]
            hot=rect.collidepoint(g.pointer_position()) or unit==self.selected
            pg.draw.rect(g.screen,(28,56,50) if hot else (15,37,34),rect,border_radius=10)
            pg.draw.rect(g.screen,t.GOLD if hot else t.LINE,rect,2 if hot else 1,border_radius=10)
            art=g.art.portrait(unit,85)
            g.screen.blit(art,art.get_rect(center=(rect.centerx,rect.y+49)))
            labels=unit.name.split(' / ')
            if len(recipe)==3:labels.append(' · '.join(ELEMENTS[e] for e in recipe))
            for j,line in enumerate(labels):
                ink=g._caption(line,t.TYPE_SM if not j else t.TYPE_XS,'bold',t.TEXT if not j else t.MUTED)
                if ink.get_width()>140:
                    ink=pg.transform.smoothscale(ink,(140,ink.get_height()))
                g.screen.blit(ink,ink.get_rect(center=(rect.centerx,rect.y+102+19*j)))
        if self.group:
            g.button(PREV,'←   Назад',size=t.TYPE_MD)
            g.button(NEXT,'Далее   →',size=t.TYPE_MD)
            digits='  /  '.join(str(self.page//3**j%3+1) for j in range(self.group+1))
            text=f'Варианты родителей   {digits}      ·      Страница {self.page+1} из {VARIANTS[self.group]}'
        else:
            text='Выберите элементаля для просмотра анимаций'
        ink=g._caption(text,t.TYPE_LG,'bold',t.GOLD)
        g.screen.blit(ink,ink.get_rect(center=(636,692)))

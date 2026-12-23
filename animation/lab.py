"""F8 inspection room. Uses the menu's existing input and presentation transform."""
import pygame as pg
import theme as t
from .config import UNITS, DIRECTIONS, RELEASE
from .foes import CLIPS, HEIGHT, FPS, SPECIAL, sigil, NAMES as FOES
from endless import ROTATIONS
from .controller import read_clip
from .gallery import Gallery, OPEN
from .towers import Rig, is_spark, resized

NAMES = ('Рыцарь','Осколок','Искорка')
LABELS = dict(idle='Покой',walk='Шаг',attack='Атака',hit='Урон',death='Гибель',respawn='Возврат',merge='Слияние')
FACES = ('Вправо','Вниз','Вверх','Влево')
RATES = (.25,.5,1,1.5,2)
CLOSE=pg.Rect(1092,50,118,41)
UNITS_UI=[pg.Rect(66,170+i*62,222,50) for i in range(3)]
ACTION_UI=[pg.Rect(66,423+i*47,222,39) for i in range(6)]
FACE_UI=[pg.Rect(347+i*143,138,133,40) for i in range(4)]
SPEED_UI=[pg.Rect(951+i*89,234,81,42) for i in range(3)]
TOOLS=[pg.Rect(951,323+i*54,258,44) for i in range(4)]
PLAY=[pg.Rect(354,568,100,46),pg.Rect(467,568,314,46),pg.Rect(794,568,100,46)]
FRAMES=[pg.Rect(348+i*145,646,132,96) for i in range(6)]


BEST=pg.Rect(890,50,185,41)
CARDS=[pg.Rect(66+i%4*289,132+i//4*153,274,139) for i in range(16)]
KINDS=('shard',*FOES)
SPELL=pg.Rect(951,535,144,46)
TITLES=dict(haste='Ускорение',heal_self='Лечение',silence='Блокировка',summon='Призыв',
            drain='Истощение',ward='Защита',leap='Рывок',steal='Кража')
PREVIEWS=dict(thief=('steal',),healer=('heal_self',),shielded=('ward',),
              digger=('leap',),saboteur=('silence',))
for kind,phases in ROTATIONS.items():
    PREVIEWS[kind]=tuple(dict.fromkeys(sp for phase in phases for sp in phase))


class Laboratory:
    foe='shard'
    browsing=False
    spell=0

    @property
    def kind(self):
        return self.foe if self.unit==1 else UNITS[self.unit]

    def __init__(self,anim):
        self.anim=anim
        self.unit,self.direction,self.rate=0,0,2
        self.playing=self.anchor=True
        self.light=self.compare=False
        self.zoom=1
        self.gallery=Gallery()
        self.choose(0)

    def choose(self,i):
        self.spell=0
        self.actions=tuple(CLIPS[self.kind])
        self.action=i%len(self.actions)
        self.clip=self.actions[self.action]
        self.count=CLIPS[self.kind][self.clip]
        self.frame=0.
        self.rig=None
        if self.unit==2 and not is_spark(self.gallery.selected) and self.anim.towers:
            self.rig=Rig(self.anim.towers.art,self.gallery.selected.parents,q=2)
            self.cache={}
            return
        self.rows=read_clip(self.anim.root/self.kind/self.clip,self.count)
        self.cache={}
        self.original=None
        try:
            self.original=pg.image.load(self.anim.root/self.kind/'seed/v1.png')
        except (OSError,pg.error):
            pass

    def advance(self,dt):
        if self.playing and not self.browsing and not self.gallery.open:
            self.frame=(self.frame+dt*FPS[self.clip]*RATES[self.rate])%self.count

    def tool(self,i):
        if i==0:self.anchor=not self.anchor
        if i==1:self.light=not self.light
        if i==2:self.compare=not self.compare
        if i==3:self.zoom=(self.zoom+1)%3

    def step(self,i):
        self.playing=False
        self.frame=(int(self.frame)+i)%self.count

    def event(self,g,e):
        if self.gallery.open:
            if e.type==pg.KEYDOWN and e.key==pg.K_F8:
                g.lab=None
                return
            if e.type==pg.MOUSEBUTTONDOWN and CLOSE.collidepoint(e.pos):
                self.gallery.open=False
                return
            self.gallery.event(e)
            if not self.gallery.open:
                self.unit=2
                self.choose(self.action if self.clip in ("attack","idle") else 0)
            return
        click=e.type==pg.MOUSEBUTTONDOWN and e.button==1
        if (click and BEST.collidepoint(e.pos)) or (e.type==pg.KEYDOWN and e.key==pg.K_v):
            self.browsing=not self.browsing
            return
        if self.browsing:
            if e.type==pg.KEYDOWN and e.key==pg.K_F8:g.lab=None
            if e.type==pg.KEYDOWN and e.key==pg.K_ESCAPE:self.browsing=False
            if click:
                if CLOSE.collidepoint(e.pos):self.browsing=False
                for k,r in zip(KINDS,CARDS):
                    if r.collidepoint(e.pos):
                        self.foe,self.unit,self.browsing=k,1,False
                        self.choose(1)
            return
        if click and self.clip=='ability' and SPELL.collidepoint(e.pos):
            self.spell=(self.spell+1)%len(PREVIEWS[self.kind])
            return
        if ((e.type==pg.MOUSEBUTTONDOWN and e.button==1 and OPEN.collidepoint(e.pos))
                or (e.type==pg.KEYDOWN and e.key==pg.K_e)):
            self.gallery.open=True
            return
        if e.type==pg.KEYDOWN:
            k=e.key
            if k in (pg.K_ESCAPE,pg.K_F8):g.lab=None
            elif k==pg.K_SPACE:self.playing=not self.playing
            elif k in (pg.K_LEFT,pg.K_RIGHT):self.step(1 if k==pg.K_RIGHT else -1)
            elif k in (pg.K_UP,pg.K_DOWN):self.choose(self.action+(1 if k==pg.K_DOWN else -1))
            elif k in (pg.K_1,pg.K_2,pg.K_3):
                self.unit=k-pg.K_1
                self.choose(0)
            elif k==pg.K_TAB:self.direction=(self.direction+1)%4
            return
        if e.type!=pg.MOUSEBUTTONDOWN or e.button!=1:return
        if CLOSE.collidepoint(e.pos):g.lab=None
        for i,r in enumerate(UNITS_UI):
            if r.collidepoint(e.pos):
                self.unit=i
                self.choose(0)
        for i,r in enumerate(ACTION_UI[:len(self.actions)]):
            if r.collidepoint(e.pos):self.choose(i)
        for i,r in enumerate(FACE_UI):
            if r.collidepoint(e.pos):self.direction=i
        for i,r in enumerate(SPEED_UI):
            if r.collidepoint(e.pos):self.rate=2 if i==1 else max(0,min(4,self.rate+i-1))
        for i,r in enumerate(TOOLS):
            if r.collidepoint(e.pos):self.tool(i)
        for i,r in enumerate(PLAY):
            if r.collidepoint(e.pos):
                if i==1:self.playing=not self.playing
                else:self.step(i-1)
        for i,r in enumerate(FRAMES[:self.count]):
            if r.collidepoint(e.pos):
                self.playing=False
                self.frame=i

    def sprite(self,g,i,x,y,h,original=False):
        key=(self.direction,i,h,original)
        if self.rig:
            if key not in self.cache:
                if original:
                    src=g.art.portrait(self.gallery.selected,256)
                    self.cache[key]=pg.transform.smoothscale(src.premul_alpha(),(h,h))
                else:
                    self.cache[key]=resized(self.rig.pose(self.clip,i,self.direction),h)
            f=self.cache[key]
            g.screen.blit(f,(x-f.get_width()//2,y-(h+f.get_height())//2),special_flags=pg.BLEND_PREMULTIPLIED)
            return
        if key not in self.cache:
            if original or not self.rows:
                if not self.original:return
                d=self.direction%3
                src=self.original.subsurface(d*384,0,384,384)
                if self.direction==3:src=pg.transform.flip(src,True,False)
                w=round(384*h/304)
                offset=round(w*348/384)
            else:
                src=self.rows[self.direction][i]
                w=round(512*h/304)
                offset=round(w*410/512)
            self.cache[key]=pg.transform.smoothscale(src.copy().premul_alpha(),(w,w)),offset
        if self.clip=='ability' and not original:
            sigil(g.screen,x,y,h,PREVIEWS[self.kind][self.spell],i/self.count)
        f,dy=self.cache[key]
        g.screen.blit(f,(x-f.get_width()//2,y-dy),special_flags=pg.BLEND_PREMULTIPLIED)

    def draw(self,g):
        screen=g.screen
        index=int(self.frame)
        def text(s,x,y,c=t.TEXT,size=t.TYPE_LG):
            g.label(s,(x,y),size,c,'bold')
        def btn(rect,s,active=False):
            g.button(rect,s,primary=active,active=active,size=t.TYPE_MD)
        g.panel(pg.Rect(36,30,1208,734),t.HUD_FILL)
        text("Анимационная лаборатория",65,51,t.UI_SECTION,t.TYPE_SECTION)
        title="Каталог башен" if self.gallery.open else self.gallery.selected.name if self.unit==2 else NAMES[self.unit]
        if not self.gallery.open:
            btn(BEST,'Враги   ·   V',self.browsing)
            if self.browsing:title='Каталог врагов'
            elif self.unit==1:title=FOES.get(self.foe,NAMES[1])
        text(title,575,59,t.GOLD,t.TYPE_LG)
        btn(CLOSE,'Назад' if self.gallery.open or self.browsing else 'Выход')
        pg.draw.line(screen,t.LINE,(66,109),(1210,109))
        if self.gallery.open:
            self.gallery.draw(g)
            return
        if self.browsing:
            for k,r in zip(KINDS,CARDS):
                btn(r,'',self.unit==1 and k==self.foe)
                frames=self.anim.bank[k][HEIGHT[k]].get('idle')
                if frames:
                    f=frames[1][0]
                    screen.blit(f,(r.centerx-f.get_width()//2,r.top+104-round(f.get_height()*.8)),special_flags=pg.BLEND_PREMULTIPLIED)
                label=g._caption(FOES.get(k,NAMES[1]),t.TYPE_MD,'bold',t.TEXT)
                screen.blit(label,label.get_rect(center=(r.centerx,r.bottom-18)))
            return
        if self.clip=='ability':
            opts=PREVIEWS[self.kind]
            btn(SPELL,TITLES[opts[self.spell]]+('  ›' if len(opts)>1 else ''))
        text('Персонаж',66,132,t.GOLD)
        for i,r in enumerate(UNITS_UI):btn(r,'Башни' if i==2 else FOES.get(self.foe,NAMES[i]) if i==1 else NAMES[i],self.unit==i)
        btn(OPEN,'Каталог башен   ·   E')
        text('Состояние',66,390,t.GOLD)
        for i,a in enumerate(self.actions):btn(ACTION_UI[i],SPECIAL[self.kind] if a=='ability' else LABELS[a],i==self.action)
        for i,r in enumerate(FACE_UI):btn(r,FACES[i],i==self.direction)
        field=pg.Rect(348,197,560,351)
        bg=(204,195,164) if self.light else (19,46,43)
        pg.draw.rect(screen,bg,field,border_radius=12)
        pg.draw.rect(screen,t.LINE,field,1,border_radius=12)
        clip=screen.get_clip()
        screen.set_clip(field)
        base=487
        if self.anchor:
            pg.draw.line(screen,(115,138,116),(368,base),(888,base))
        h=(106,197,234)[self.zoom] if self.rig else (106,197,252)[self.zoom]
        x=760 if self.compare else 628
        if self.compare:
            self.sprite(g,0,493,base,h,True)
            text("Эталон",458,507,t.BG if self.light else t.MUTED,t.TYPE_SM)
        self.sprite(g,index,x,base,h)
        if self.anchor:
            pg.draw.circle(screen,t.GOLD,(x,base),5,2)
        info='Выброс магии' if self.unit==2 and self.clip=='attack' and index==RELEASE else SPECIAL[self.kind] if self.clip=='ability' else LABELS[self.clip]
        ink=g._caption(info,t.TYPE_SM,'bold',t.BG if self.light else t.GOLD)
        screen.blit(ink,ink.get_rect(center=(x,525)))
        screen.set_clip(clip)
        text('Скорость',951,141,t.GOLD)
        text(f'{FPS[self.clip]} FPS   ·   кадр {index+1} из {self.count}',951,184)
        for r,s in zip(SPEED_UI,('−',f'{RATES[self.rate]:g}×','+')):btn(r,s)
        for r,s,on in zip(TOOLS,('Линия опоры','Светлый фон','Сравнить с эталоном',f'Масштаб   ·   {self.zoom+1} / 3'),
                          (self.anchor,self.light,self.compare,False)):btn(r,s,on)
        text('На карте',951,600,t.MUTED,t.TYPE_SM)
        self.sprite(g,index,1151,630,HEIGHT[self.kind])
        for r,s in zip(PLAY,('←','Пауза   ·   Space' if self.playing else 'Пуск   ·   Space','→')):btn(r,s)
        for i,r in enumerate(FRAMES[:self.count]):
            pg.draw.rect(screen,bg,r,border_radius=8)
            pg.draw.rect(screen,t.GOLD if i==index else t.LINE,r,2,border_radius=8)
            self.sprite(g,i,r.centerx,r.bottom-16,65)
            text(str(i+1),r.x+7,r.y+6,t.GOLD if not self.light else t.BG,t.TYPE_SM)

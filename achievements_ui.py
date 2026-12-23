"""Russian achievement album. The same logical layout is used from battle and menu."""
from datetime import datetime
import pygame as pg

from achievements import RULES, BY_ID, CATEGORIES
from logic import ELEMENTS
from upgrades import PASSIVES, TRIPLES
from progression_ui import centered
import theme as t

MENU=pg.Rect(t.AWARD_MENU)
PAUSE=pg.Rect(t.AWARD_PAUSE)
RESET=pg.Rect(t.AWARD_RESET)
ERASE=pg.Rect(416,486,213,55)
KEEP=pg.Rect(651,486,213,55)
TOAST=pg.Rect(t.AWARD_TOAST)
CLOSE=pg.Rect(1055,68,153,48)
TABS=tuple(pg.Rect(70+i*165,145,152,44) for i in range(1+len(CATEGORIES)))
FILTERS=tuple(pg.Rect(70+i*151,201,141,38) for i in range(3))
BASE=pg.Rect(t.AWARD_CARD)
CELLS=tuple(BASE.move((i%t.AWARD_COLUMNS)*(BASE.w+t.AWARD_GAP[0]),
                       (i//t.AWARD_COLUMNS)*(BASE.h+t.AWARD_GAP[1])) for i in range(t.AWARD_COLUMNS*t.AWARD_ROWS))
PREV=pg.Rect(833,691,105,44)
NEXT=pg.Rect(1105,691,105,44)
BACK=pg.Rect(74,686,225,48)
LABELS=('Все','Получено','Не получено')


def date(stamp):
    return 'Из Кодекса' if stamp=='codex' else datetime.fromisoformat(stamp).strftime('%d.%m.%Y')


def level_name(rule,n):
    if not n: return 'Не получено',t.UI_CAPTION
    if len(rule['targets'])==1: return 'Получено',t.MINT
    return t.AWARD_LEVELS[n-1]


def bar(g,rect,ratio,color):
    pg.draw.rect(g.screen,t.BG,rect,border_radius=5)
    if ratio>0:
        pg.draw.rect(g.screen,color,(rect.x,rect.y,max(3,round(rect.w*ratio)),rect.h),border_radius=5)


def status(item,rule):
    goals=rule['targets']
    index=min(len(item.dates),len(goals)-1)
    return goals[index], f'{int(item.value)} / {goals[index]}'


class Album:
    def __init__(self,profile):
        self.profile=profile
        self.open=False
        self.resetting=False
        self.reset_result=''
        self.detail=None
        self.category=self.filter=self.page=0
        self.age=0.
        self.toast=None

    def show(self,g,key=None):
        if not self.open:
            self.category=self.filter=self.page=0
        self.open=True
        self.detail=key
        g.ui.focus=g.ui.tooltip=g.ui.drag=None
        self.profile.flush()
        if g.state.name=='COMBAT': g.audio.transition(True)
        if key:
            self.page=next(i for i,r in enumerate(RULES) if r['id']==key)//len(CELLS)
            self.toast=None
            self.age=0.

    def close(self,g):
        g.ui.focus=g.ui.tooltip=None
        if self.detail:
            self.detail=None
            return
        self.open=False
        if g.state.name=='COMBAT': g.audio.transition(False)

    def can_notify(self,g):
        return (g.state.name in ('BUILD','COMBAT','GAME_OVER') and not self.open
                and not (g.workshop.pending or g.sales.pending or g.volume_open or g.perk_list
                         or g.window or g.preview_open or g.drafting() or g.ui.drag)
                and not (g.state.name=='BUILD' and g.reward_pending))

    def advance(self,g,dt):
        if not self.toast and not self.profile.queue: return
        if not self.can_notify(g): return
        if self.toast:
            self.age+=dt
            if self.age>=t.AWARD_TIME:
                self.toast=None
        if not self.toast and self.profile.queue:
            self.toast=self.profile.queue.popleft()
            self.age=0.
            g.play('coin')

    def notify(self,g):
        if not self.toast or not self.can_notify(g): return
        key,n=self.toast
        rule=BY_ID[key]
        title,tone=level_name(rule,n)
        amount=min(1.,self.age/t.AWARD_FADE,(t.AWARD_TIME-self.age)/t.AWARD_FADE)
        r=TOAST.move(0,round(7*(1-amount)**2))
        pg.draw.rect(g.screen,t.INSPECTOR_INSET,r,border_radius=t.SLOT_RADIUS)
        edge=t.blend(t.LINE,tone,amount)
        pg.draw.rect(g.screen,edge,r,1,border_radius=t.SLOT_RADIUS)
        g.workshop.icons.draw(g,rule['icon'],(r.x+26,r.centery),round(26+15*amount))
        g.label(title if len(rule['targets'])>1 else 'Достижение',(r.x+52,r.y+3),t.TYPE_XS,tone,'bold')
        name=rule['name']
        text=g._caption(name,t.TYPE_SM,'bold',t.UI_SECTION)
        if text.get_width()>168:
            text=pg.transform.smoothscale(text,(168,text.get_height()))
        g.screen.blit(text,(r.x+52,r.y+24))
        button=pg.Rect(r.right-100,r.top+8,94,33)
        pg.draw.rect(g.screen,t.BUTTON_HOVER if r.collidepoint(g.pointer_position()) else t.BUTTON_FILL,
                     button,border_radius=t.BUTTON_RADIUS)
        centered(g,'Посмотреть',button.center,t.MINT,t.TYPE_XS)
        pg.draw.line(g.screen,edge,(r.left+6,r.bottom-2),(r.left+6+(r.w-12)*(1-self.age/t.AWARD_TIME),r.bottom-2),2)

    def selected(self):
        return [r for r in RULES if (not self.category or r['category']==CATEGORIES[self.category-1])
                and (not self.filter or bool(self.profile.items[r['id']].dates)==(self.filter==1))]

    def controls(self):
        if self.detail: return (BACK,CLOSE)
        count=len(self.selected())
        cells=CELLS[:max(0,count-self.page*len(CELLS))]
        return (*TABS,*FILTERS,*cells,*((PREV,) if self.page else ()),
                *((NEXT,) if count>(self.page+1)*len(CELLS) else ()),CLOSE)

    def click(self,g,pos):
        if CLOSE.collidepoint(pos):
            self.detail=None
            self.close(g)
            return
        if self.detail:
            if BACK.collidepoint(pos): self.close(g)
            return
        for controls,attr in ((TABS,'category'),(FILTERS,'filter')):
            for i,r in enumerate(controls):
                if r.collidepoint(pos):
                    setattr(self,attr,i)
                    self.page=0
                    return
        rows=self.selected()
        for rect,rule in zip(CELLS,rows[self.page*len(CELLS):]):
            if rect.collidepoint(pos):
                self.detail=rule['id']
                g.ui.focus=None
                return
        if PREV.collidepoint(pos): self.step(-1)
        if NEXT.collidepoint(pos): self.step(1)

    def step(self,by):
        count=len(self.selected())
        self.page=max(0,min((count-1)//len(CELLS),self.page+by))

    def event(self,g,e):
        if e.type==pg.KEYDOWN:
            if e.key in (pg.K_ESCAPE,pg.K_BACKSPACE):
                self.close(g)
            elif e.key==pg.K_TAB: g.cycle_focus(e)
            elif e.key==pg.K_RETURN and g.ui.focus in self.controls():
                self.click(g,g.ui.focus.center)
            elif not self.detail and e.key in (pg.K_LEFT,pg.K_RIGHT):
                self.step(1 if e.key==pg.K_RIGHT else -1)
        elif e.type==pg.MOUSEBUTTONDOWN:
            g.ui.focus=None
            if e.button==1: self.click(g,e.pos)
            elif e.button==3: self.close(g)
        elif e.type==pg.MOUSEWHEEL and not self.detail: self.step(-e.y)
        elif e.type==pg.WINDOWFOCUSLOST and g.state.name=='COMBAT':
            g.pause()

    def draw(self,g):
        panel=pg.Rect(34,32,1212,734)
        g.panel(panel,t.MENU_PANEL)
        g.workshop.icons.draw(g,'cup',(104,91),65)
        g.label('Достижения',(155,64),t.TYPE_MODAL,t.UI_SECTION,'title')
        n=self.profile.unlocked
        g.label(f'Получено {n} из {len(RULES)}',(616,65),t.TYPE_LG,t.GOLD,'bold')
        bar(g,pg.Rect(615,98,387,10),n/len(RULES),t.GOLD)
        g.button(CLOSE,'Закрыть')
        pg.draw.line(g.screen,t.LINE,(70,131),(1209,131))
        if self.detail:
            self.draw_detail(g,BY_ID[self.detail])
            return
        for i,(r,label) in enumerate(zip(TABS,('Все разделы',*CATEGORIES))):
            g.button(r,label,primary=i==self.category,size=t.TYPE_MD)
        for i,(r,label) in enumerate(zip(FILTERS,LABELS)):
            g.button(r,label,active=i==self.filter,size=t.TYPE_SM)
        rows=self.selected()
        pages=max(1,(len(rows)+len(CELLS)-1)//len(CELLS))
        g.inspector_value(f'Найдено {len(rows)}',1207,210,t.MUTED,t.TYPE_SM)
        for rect,rule in zip(CELLS,rows[self.page*len(CELLS):]):
            self.card(g,rect,rule)
        if not rows:
            g.workshop.icons.draw(g,'book',(640,408),105)
            centered(g,'В этой выборке пока нет достижений',(640,496),t.TEXT,t.TYPE_XL,'title')
            centered(g,'Попробуйте другой раздел или фильтр',(640,535),t.UI_CAPTION)
        g.button(PREV,'Назад',enabled=self.page>0)
        g.button(NEXT,'Далее',enabled=self.page+1<pages)
        centered(g,f'{self.page+1} / {pages}',(1022,712),t.TEXT,t.TYPE_LG,'metric')
        if self.profile.error:
            note='Диск недоступен. Прогресс хранится в памяти до выхода.'
        elif self.profile.recovered:
            note='Прогресс восстановлен из резервной копии.'
        else:
            note='Нажмите карточку для подробностей.   ←  →  Страницы     Esc  Выход'
        g.label(note,(71,702),t.TYPE_SM,t.RED if self.profile.error else t.UI_CAPTION)

    def card(self,g,rect,r):
        item=self.profile.items[r['id']]
        n=len(item.dates)
        title,color=level_name(r,n)
        secret=r.get('hidden') and not n
        hover=rect.collidepoint(g.pointer_position()) or g.ui.focus==rect
        bg=t.BUTTON_HOVER if hover else t.UI_PANEL_INSET if n else t.INSPECTOR_INSET
        edge=t.MINT if hover else color if n else t.LINE
        pg.draw.rect(g.screen,bg,rect,border_radius=t.PANEL_RADIUS)
        pg.draw.rect(g.screen,edge,rect,2 if hover else 1,border_radius=t.PANEL_RADIUS)
        x,y=rect.topleft
        pos=(x+50,y+48)
        pg.draw.circle(g.screen,t.BG,pos,35)
        pg.draw.circle(g.screen,edge,pos,35,1)
        g.workshop.icons.draw(g,'lock' if secret else r['icon'],pos,54)
        g.label(r['category'],(x+98,y+18),t.TYPE_SM,color,'bold')
        name='???' if secret else r['name']
        size=t.TYPE_XL
        while size>t.TYPE_MD and g.font(size,'title').size(name)[0]>rect.w-109: size-=1
        g.label(name,(x+98,y+42),size,t.UI_SECTION,'title')
        text='???' if secret else r['description']
        g.paragraph(text,x+19,y+88,rect.w-38,t.TYPE_SM,t.UI_DESCRIPTION)
        goal,value=status(item,r)
        bar(g,pg.Rect(x+19,y+148,rect.w-38,7),0 if secret else item.value/goal,color)
        g.label(title,(x+19,y+164),t.TYPE_XS,color,'bold')
        if n: centered(g,date(item.dates[-1]),(rect.centerx,y+174),t.UI_CAPTION,t.TYPE_XS,'body')
        g.inspector_value('—' if secret else value,rect.right-19,y+164,t.TEXT,t.TYPE_SM)

    def draw_detail(self,g,r):
        item=self.profile.items[r['id']]
        secret=r.get('hidden') and not item.dates
        g.workshop.icons.draw(g,'lock' if secret else r['icon'],(180,250),163)
        g.label(r['category'],(306,170),t.TYPE_LG,t.MINT,'bold')
        g.label('???' if secret else r['name'],(306,201),t.TYPE_MODAL,t.UI_SECTION,'title')
        g.paragraph('???' if secret else r['description'],306,266,855,t.TYPE_LG,t.TEXT)
        goal,value=status(item,r)
        bar(g,pg.Rect(306,331,715,12),0 if secret else item.value/goal,t.GOLD)
        g.inspector_value('—' if secret else value,1179,324,t.GOLD,t.TYPE_LG)
        for index,target in enumerate(r['targets']):
            earned=index<len(item.dates)
            badge,color=level_name(r,index+1)
            if len(r['targets'])==1: badge='Эмблема'
            rect=pg.Rect(75+index*385,376,359,72)
            pg.draw.rect(g.screen,t.INSPECTOR_INSET,rect,border_radius=t.BUTTON_RADIUS)
            g.workshop.icons.draw(g,'medal' if earned else 'lock',(rect.x+35,rect.centery),45)
            label=badge if secret or len(r['targets'])==1 else f'{badge} · {target}'
            g.label(label,(rect.x+68,rect.y+11),t.TYPE_LG,color if earned else t.MUTED,'bold')
            g.label(date(item.dates[index]) if earned else 'Не получено',(rect.x+68,rect.y+39),t.TYPE_SM,t.UI_CAPTION)
        if r['mode']=='unique':
            recipes=PASSIVES if r['id']=='pairs' else TRIPLES
            for i,recipe in enumerate(recipes):
                key=','.join(map(str,recipe))
                earned=key in item.recipes
                x,y=80+i//7*385,466+i%7*28
                pg.draw.circle(g.screen,t.GOLD if earned else t.LINE,(x+5,y+11),5,0 if earned else 1)
                g.label(' + '.join(ELEMENTS[e] for e in recipe),(x+20,y),t.TYPE_SM,t.TEXT if earned else t.MUTED)
        elif not secret:
            g.label('Памятная награда',(76,503),t.TYPE_XL,t.GOLD,'title')
            g.label('Эмблемы хранятся в коллекции и не влияют на силу бойцов или стартовое золото.',
                    (76,546),t.TYPE_MD,t.UI_CAPTION)
        g.button(BACK,'К списку   ·   Esc')

    def settings(self,g):
        g.panel(pg.Rect(t.UI_SCALE_PANEL),t.OVERLAY_PANEL)
        g.workshop.icons.draw(g,'book',(640,257),94)
        centered(g,'Сбросить достижения?',(640,351),t.UI_SECTION,t.TYPE_BANNER,'title')
        centered(g,'Все отметки, даты и прогресс будут удалены.',(640,405),t.TEXT,t.TYPE_LG)
        centered(g,'Рекорды и Кодекс сохранятся.',(640,440),t.UI_CAPTION,t.TYPE_MD)
        g.button(ERASE,'Сбросить',danger=True)
        g.button(KEEP,'Отмена   ·   Esc',primary=True)

    def reset_event(self,g,e):
        if e.type==pg.KEYDOWN and e.key==pg.K_ESCAPE:
            self.resetting=False
        elif e.type==pg.MOUSEBUTTONDOWN and e.button==1:
            if ERASE.collidepoint(e.pos):
                self.profile.reset()
                self.toast=None
                self.reset_result='Ошибка записи на диск' if self.profile.error else 'Достижения сброшены'
                self.resetting=False
            elif KEEP.collidepoint(e.pos):
                self.resetting=False

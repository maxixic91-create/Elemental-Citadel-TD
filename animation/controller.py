"""Animation bank. No gameplay state is stored on actors."""
from functools import lru_cache
import json
import math
import pygame as pg
import theme
import endless
from .foes import NAMES, CLIPS, HEIGHT, STRIDE, FPS, sigil
from .towers import TowerBank, is_spark, inactive
from .config import (CAPACITY, HIT_GAP, RELEASE,
                     TURN_TIME, KNIGHT_ATLAS, KNIGHT_HIT_GAP,
                     KNIGHT_REACH_PX, KNIGHT_REAPPEAR_STEP,
                     KNIGHT_PAIR_GAP, KNIGHT_LANE_EASE, KNIGHT_BARRIER_FLASH,
                     KNIGHT_BARRIER_GAP, KNIGHT_CONTACT_FRAME, TOWER_DIRECTIONS)


@lru_cache(maxsize=6)
def read_clip(folder, count):
    try:
        version=KNIGHT_ATLAS if folder.parent.name=='knight' else 'v1'
        meta = json.loads((folder/(version+'.json')).read_text())
        sheet = pg.image.load(folder/(version+'.png'))
        w = meta['size']
        if meta['frames'] != count or sheet.get_size() != (w*count,3*w):
            return ()
        rows = [tuple(sheet.subsurface(i*w,d*w,w,w) for i in range(count)) for d in range(3)]
        rows.append(tuple(pg.transform.flip(f,True,False) for f in rows[0]))
        return tuple(rows)
    except (OSError, ValueError, TypeError, KeyError, pg.error):
        return ()


@lru_cache(maxsize=4)
def prepare(root):
    bank = {}
    for unit in CLIPS:
        heights = (43,47,53) if unit=='spark' else (HEIGHT[unit],)
        bank[unit] = {h:{} for h in heights}
        for action,count in CLIPS[unit].items():
            rows = read_clip(root/unit/action,count)
            if not rows:
                continue
            for h in heights:
                w=round(h*512/304)
                bank[unit][h][action]=tuple(tuple(pg.transform.smoothscale(f.copy().premul_alpha(),(w,w))
                                                   for f in row) for row in rows)
    return bank


class Motion:
    __slots__ = ('owner','unit','clip','age','face','old','turn','x','y','hp',
                 'seen','last_hit','distance','step','key','separation','charging','frames','model',
                 'lane_x','lane_y','barrier','pulse','barrier_wait','spell','effect')

    def bind(self, owner, unit, pos):
        self.owner, self.key, self.unit = owner, id(owner), unit
        self.x,self.y = pos
        self.spell=''
        self.effect=0.
        self.separation=0.
        self.lane_x=self.lane_y=self.pulse=self.barrier_wait=0.
        self.barrier=getattr(owner,'barrier',0)
        self.frames=self.model=None
        self.charging=False
        self.hp = getattr(owner,'hp',0)
        self.face = self.old = 1 if unit=='spark' else 0
        self.turn = self.distance = self.step = self.last_hit = 0.
        self.play('respawn' if unit=='knight' else 'idle')

    def play(self,clip,age=0.):
        self.clip,self.age=clip,age

    def aim(self,dx,dy,instant=False):
        if abs(dx)+abs(dy)<.01:
            return
        direction=(0 if dx>0 else 3) if abs(dx)>abs(dy) else (1 if dy>0 else 2)
        if self.face!=direction:
            self.old,self.face=self.face,direction
            self.turn=0 if instant else TURN_TIME

    def advance(self,dt):
        self.effect=max(0.,self.effect-dt)
        self.turn=max(0.,self.turn-dt)
        self.last_hit=max(0.,self.last_hit-dt)
        if self.clip=='walk':
            return
        self.age+=dt
        duration=CLIPS[self.unit][self.clip]/FPS[self.clip]
        if self.age+1e-9>=duration and self.clip!='death':
            self.play('idle',self.age-duration if self.clip=='idle' else 0.)

    def observe(self, target=None, contact=False, frozen=False):
        o=self.owner
        dx,dy=o.pos.x-self.x,o.pos.y-self.y
        self.x,self.y=o.pos.x,o.pos.y
        distance=math.hypot(dx,dy)
        if distance>.01:
            if not (contact and self.unit=='knight'):
                self.aim(dx,dy,not self.distance)
            self.distance+=distance
            self.step=(self.step+distance/STRIDE[self.unit])%1
        elif target is not None and not contact:
            self.aim(target.pos.x-self.x,target.pos.y-self.y)
        if self.unit=='knight' and contact and target is not None:
            # Face the actual contact point. Keep the last heading at coincidence.
            tx,ty=target.pos.x-self.x,target.pos.y-self.y
            if abs(tx)+abs(ty)>1:
                self.aim(tx,ty)
        if (self.clip=='respawn' and self.age>=KNIGHT_REAPPEAR_STEP
                and (contact or distance>.01)):
            self.play('idle')
        if o.hp<=0:
            self.play('death')
        elif o.hp<self.hp and self.last_hit<=0:
            self.play('hit')
            self.last_hit=KNIGHT_HIT_GAP if self.unit=='knight' else HIT_GAP if contact else .22
        elif self.clip not in ('hit','respawn'):
            if self.effect:
                self.play('ability',6/FPS['ability']-self.effect)
            elif self.unit in NAMES and o.casting:
                self.play('ability',min(2,int(3*(1-o.cast_left/endless.CAST_TIME)))/FPS['ability'])
            elif contact and not frozen:
                if self.clip!='attack':
                    self.play('attack')
            elif distance>.01:
                self.play('walk',self.step*CLIPS[self.unit]['walk']/FPS['walk'])
            elif self.clip!='idle':
                self.play('idle')
        self.hp=o.hp

    def index(self):
        return min(CLIPS[self.unit][self.clip]-1,int(self.age*FPS[self.clip]+1e-8))


class Animator:
    def __init__(self,assets,art=None):
        self.towers=TowerBank(art) if art else None
        self.root=assets/'sprites'
        self.bank=prepare(self.root)
        for frames in self.bank['spark'].values():
            if 'idle' in frames and 'inactive' not in frames:
                frames['inactive']=inactive(frames['idle'])
        self.turn_layers={}
        for heights in self.bank.values():
            for h in heights:
                w=round(h*512/304)
                self.turn_layers[h]=pg.Surface((w,w),pg.SRCALPHA)
        self.weights=tuple((i,)*4 for i in range(256))
        self.turn_next={k:v.copy() for k,v in self.turn_layers.items()}
        self.reset()

    def reset(self):
        self.active={}
        self.free=[Motion() for _ in range(CAPACITY)]
        self.dying=[]
        self.epoch=0
        self.dt=0.

    def track(self,owner,unit,pos):
        key=id(owner)
        m=self.active.get(key)
        if m is None:
            if not self.free:
                return None
            m=self.free.pop()
            m.bind(owner,unit,pos)
            self.active[key]=m
        m.seen=self.epoch
        return m

    def detach(self,m):
        del self.active[m.key]
        m.owner=m.frames=m.model=None
        if m.clip=='death':
            self.dying.append(m)
        else:
            self.free.append(m)

    def begin(self,dt):
        self.epoch+=1
        self.dt=dt
        self.advance_deaths(dt)
        for m in self.active.values():
            m.advance(dt)

    def advance_deaths(self,dt):
        for i in range(len(self.dying)-1,-1,-1):
            m=self.dying[i]
            m.advance(dt)
            if m.age>=CLIPS[m.unit]['death']/FPS['death']:
                self.free.append(self.dying.pop(i))

    def finish(self):
        # Detach stale bindings outside iteration (wave change, recall, escape).
        while True:
            for m in self.active.values():
                if m.seen!=self.epoch:
                    self.detach(m)
                    break
            else:
                return

    def guard(self,guard,contact):
        m=self.track(guard,'knight',guard.pos)
        if m:
            m.barrier_wait=max(0.,m.barrier_wait-self.dt)
            m.pulse=max(0.,m.pulse-self.dt)
            if guard.barrier<m.barrier and (not m.barrier_wait or not guard.barrier):
                m.pulse=KNIGHT_BARRIER_FLASH
                m.barrier_wait=KNIGHT_BARRIER_GAP
            m.barrier=guard.barrier
            m.observe(guard.target,contact)
            # Keep the two silhouettes readable when gameplay positions coincide.
            gap=max(0.,KNIGHT_REACH_PX-guard.pos.distance_to(guard.target.pos)) if contact and guard.target else 0.
            m.separation+=(gap-m.separation)*min(1.,self.dt*20)
            if guard.hp<=0:
                self.detach(m)

    def guard_pair(self,first,second):
        """Separate drawings and health bars, never positions or targets."""
        a=self.active.get(id(first))
        b=self.active.get(id(second))
        amount=0.
        horizontal=True
        if a and b:
            ax,ay=TOWER_DIRECTIONS[a.face]
            bx,by=TOWER_DIRECTIONS[b.face]
            dx=a.x-ax*a.separation-b.x+bx*b.separation
            dy=a.y-ay*a.separation-b.y+by*b.separation
            horizontal=abs(first.rally.x-second.rally.x)>=abs(first.rally.y-second.rally.y)
            along,across=(dx,dy) if horizontal else (dy,dx)
            if abs(along)<KNIGHT_PAIR_GAP:
                amount=max(0.,math.sqrt(KNIGHT_PAIR_GAP**2-along**2)-abs(across))*.5
                if across>0:amount=-amount
        blend=min(1.,self.dt*KNIGHT_LANE_EASE)
        if a:
            a.lane_x+=((0 if horizontal else -amount)-a.lane_x)*blend
            a.lane_y+=((-amount if horizontal else 0)-a.lane_y)*blend
        if b:
            b.lane_x+=((0 if horizontal else amount)-b.lane_x)*blend
            b.lane_y+=((amount if horizontal else 0)-b.lane_y)*blend

    def counter(self,guard):
        m=self.active.get(id(guard))
        if m and m.clip not in ('death','hit'):
            m.play('attack',KNIGHT_CONTACT_FRAME/FPS['attack'])

    def bind_enemy(self,foe):
        kind=foe.spec.kind
        if kind=='normal' or kind in NAMES:
            return self.track(foe,'shard' if kind=='normal' else kind,foe.pos)

    def trigger(self,foe,spell):
        m=self.bind_enemy(foe)
        if m and 'ability' in CLIPS[m.unit]:
            m.spell=spell
            m.effect=6/FPS['ability']

    def enemy(self,foe,blocked):
        m=self.bind_enemy(foe)
        if m:
            m.observe(contact=blocked,frozen=foe.stun>0)
            if foe.hp<=0:
                if foe.hidden:m.play('idle')
                self.detach(m)

    def tower(self,tower,combat):
        unit=tower.unit
        if unit:
            m=self.active.get(id(tower))
            if m is None:
                m=self.track(tower,'spark',tower.pos)
            else:
                m.seen=self.epoch
            if not m:return
            if unit is not m.model:
                m.model=unit
                m.frames=self.towers.warm(unit) if self.towers else None
                if not is_spark(unit) and not m.frames:
                    self.detach(m)
                    return
                m.age=(tower.cell[0]*.173+tower.cell[1]*.319)%(6/FPS['idle'])
            if tower.cooldown==0 and m.charging:
                # Wind-up elapsed without a target. Never synthesize a release.
                m.play('idle')
                m.charging=False
            if tower.disabled:
                m.play('idle')
                m.charging=False
            elif not combat:
                if m.clip!='idle':m.play('idle')
                m.charging=False
            elif 0<tower.cooldown<=RELEASE/FPS['attack'] and tower.shots:
                m.charging=True
                m.play('attack',RELEASE/FPS['attack']-tower.cooldown)

    def fire(self,tower,center,target):
        m=self.active.get(id(tower))
        if m:
            m.charging=False
            m.aim(target.x-center.x,target.y-center.y,True)
            m.play('attack',RELEASE/FPS['attack'])

    def merge(self,screen,x,y,progress,unit):
        if not is_spark(unit):
            frames=self.towers.load(unit,theme.FIGHTER_INVENTORY_SIZE,True) if self.towers else None
            if not frames:return False
            f=frames[min(len(frames)-1,int(progress*len(frames)))]
            screen.blit(f,(round(x-f.get_width()/2),round(y-f.get_height()/2)),special_flags=pg.BLEND_PREMULTIPLIED)
            return True
        rows=self.bank['spark'][43].get('merge')
        if not rows:
            return False
        f=rows[1][min(len(rows[1])-1,int(progress*len(rows[1])))]
        screen.blit(f,(round(x-f.get_width()/2),round(y-f.get_height()/2)),special_flags=pg.BLEND_PREMULTIPLIED)
        return True

    def paint(self,screen,owner,x,y,height):
        m=self.active.get(id(owner))
        return m is not None and self.blit(screen,m,x,y,height)

    def blit(self,screen,m,x,y,height):
        if m.unit=='spark' and m.owner.disabled:
            frames=m.frames or self.bank['spark'].get(height)
            if not frames or 'idle' not in frames:return False
            f=frames['inactive'][m.face]
            half=f.get_width()/2
            screen.blit(f,(round(x-half),round(y-height/2-half)),special_flags=pg.BLEND_PREMULTIPLIED)
            return True
        if m.frames is not None:
            f=m.frames[m.clip][m.face][m.index()]
            half=f.get_width()/2
            screen.blit(f,(round(x-half),round(y-height/2-half)),special_flags=pg.BLEND_PREMULTIPLIED)
            return True
        clips=self.bank[m.unit].get(height)
        if not clips:return False
        rows=clips.get(m.clip)
        if not rows:return False
        if m.clip=='death' and m.unit=='knight':
            x+=m.lane_x-TOWER_DIRECTIONS[m.face][0]*m.separation
            y+=m.lane_y-TOWER_DIRECTIONS[m.face][1]*m.separation
        i=m.index()
        f=rows[m.face][i]
        if m.turn>0:
            # Short double exposure, composited on a reusable premultiplied layer.
            old=rows[m.old][i]
            surface=self.turn_layers[height]
            blend=round(255*m.turn/TURN_TIME)
            surface.fill((0,0,0,0))
            surface.blit(old,(0,0))
            surface.fill(self.weights[blend],special_flags=pg.BLEND_RGBA_MULT)
            other=self.turn_next[height]
            other.fill((0,0,0,0))
            other.blit(f,(0,0))
            other.fill(self.weights[255-blend],special_flags=pg.BLEND_RGBA_MULT)
            surface.blit(other,(0,0),special_flags=pg.BLEND_RGBA_ADD)
            f=surface
        if m.effect and m.clip!='death':
            sigil(screen,x,y,height,m.spell,1-m.effect*FPS['ability']/6)
        w=f.get_width()
        screen.blit(f,(round(x-w*.5),round(y-w*410/512)),special_flags=pg.BLEND_PREMULTIPLIED)
        return True

    def deaths(self,screen):
        for m in self.dying:
            h=HEIGHT[m.unit]
            dy=12 if m.unit=='knight' else 10 if m.unit=='shard' else h*.25
            self.blit(screen,m,m.x,m.y+dy-(theme.FLIGHT_HEIGHT if m.unit=='flyer' else 0),h)

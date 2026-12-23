"""Articulated tower poses. Only existing portraits are sampled. No combat RNG."""
from functools import lru_cache
from math import sin, cos, pi, tau
import pygame as pg
from logic import ElementalInstance
import theme
from .config import (TOWER_RIGS, SPECIAL_RIGS, ELEMENT_MOTION, TOWER_SWING,
                     TOWER_RECOIL, TOWER_FLASH, TOWER_MERGE, TOWER_DIRECTIONS, RELEASE)

BASE = 128
C = 102
SIDE = C*2


def is_spark(unit):
    return unit.element == 1 and unit.variant == 0 and not unit.partner


def layer(q=1):
    return pg.Surface((SIDE*q,SIDE*q),pg.SRCALPHA)


def center(dst, image, x, y):
    dst.blit(image,image.get_rect(center=(round(x),round(y))))


def pivot(dst, image, axis, angle, shift):
    turned=pg.transform.rotozoom(image,angle,1) if angle else image
    point=axis+(pg.Vector2(image.get_width()/2,image.get_height()/2)-axis).rotate(-angle)+shift
    center(dst,turned,point.x,point.y)


def cut(source, spec):
    """Separate the outer lobes (wings, gauntlets, sleeves) at their hinges."""
    size=source.get_width()
    q=size//BASE
    x,y,top,reach,bottom,_=spec
    body=source.copy()
    arms=[]
    for sign in (1,-1):
        mask=pg.Surface((size,size),pg.SRCALPHA)
        points=[(-1,top),(x-6,top),(x+1,y-11),(reach,y),(reach-5,bottom-4),
                (x-4,bottom),(-1,bottom+3)]
        pg.draw.polygon(mask,'white',[(round((a if sign==1 else 100-a)*size/100),
                                      round(b*size/100)) for a,b in points])
        arm=source.copy()
        arm.blit(mask,(0,0),special_flags=pg.BLEND_RGBA_MULT)
        body.blit(mask,(0,0),special_flags=pg.BLEND_RGBA_SUB)
        arms.append((arm,pg.Vector2((x if sign==1 else 100-x)*size/100,y*size/100),sign))
    # A narrow inset of the source covers the inner joints as they open.
    base=pg.Surface(body.get_size(),pg.SRCALPHA)
    center(base,pg.transform.smoothscale(source,(round(size*(.8 if spec[-1]>=17 else .89)),round(size*.98))),size//2,size//2)
    base.blit(body,(0,0))
    # Keep the torso uninterrupted under wings and moving hands.
    core=source.subsurface((33*q,0,62*q,size))
    base.blit(core,(33*q,0))
    return base,arms


def star(dst,x,y,r,color):
    x,y=round(x),round(y)
    pg.draw.polygon(dst,color,[(x,y-r),(x+1,y-1),(x+r,y),(x+1,y+1),
                               (x,y+r),(x-1,y+1),(x-r,y),(x-1,y-1)])


def accent(dst,element,phase,color,boost):
    style=ELEMENT_MOTION[element][3]
    for k in range(3):
        a=phase+k*tau/3
        x=round(C+cos(a)*62)
        y=round(C+sin(a)*42)
        r=round(2+boost*2+cos(a))
        if style=='wind':
            pg.draw.arc(dst,color,(C-76,C-24,152,57),a,a+.57,2)
        elif style=='flame':
            y=C+42-round(95*(a/tau%1))
            pg.draw.polygon(dst,color,[(x-r,y),(x+1,y-3*r),(x+r,y),(x,y+r)])
        elif style=='bubble':
            pg.draw.circle(dst,color,(x,y),r+1,1)
            pg.draw.circle(dst,'white',(x-1,y-1),1)
        elif style=='stone':
            y=C+45+round(4*sin(a))
            x=C+(-47,39,56)[k]
            pg.draw.polygon(dst,color,[(x-r,y),(x,y-r),(x+r,y+1),(x,y+r)])
        elif style=='wisp':
            pg.draw.arc(dst,color,(x-6,y-6,13,13),a,a+3.6,3)
        elif style=='ray':
            star(dst,x,y,r+2,color)
        else:
            pg.draw.lines(dst,color,True,[(x-r,y),(x,y-r-2),(x+r,y),(x,y+r+2)],2)


class Rig:
    def __init__(self,art,parents,q=1):
        self.q=q
        size=BASE*q
        primary=parents[0]
        self.element,self.variant=primary
        self.elements=tuple(e for e,v in parents)
        self.colors=tuple(theme.ELEMENT_COLORS[e] for e in self.elements)
        self.spec=SPECIAL_RIGS.get(parents[:2],TOWER_RIGS[self.element][self.variant])
        self.bespoke=parents[:2] in art.hybrid_images
        partner=parents[1] if len(parents)>1 else None
        # Retain the bespoke pair artwork or the game's exact secondary tint.
        core=ElementalInstance(*primary,partner=partner)
        self.source=art.portrait(core,size)
        self.body,self.arms=cut(self.source,self.spec)
        if self.spec[-1]>=17:
            # Flexible wing roots stay fixed to the chest as the tips sweep.
            for x in range(size):
                gap=min(x,size-x-1)
                if gap>=24*q:continue
                strip=self.source.subsurface((x,0,1,size)).copy()
                strip.set_alpha(round(255*(gap/(24*q))**2))
                self.body.blit(strip,(x,0))
        self.badge=None
        if len(parents)==3:
            self.badge=art.glyph(theme.ELEMENT_GLYPHS[parents[2][0]],35*q)

    def pose(self,action,i,direction):
        q=self.q
        dst=layer(q)
        size=BASE*q
        phase=tau*i/6
        height,breath,sway,_=ELEMENT_MOTION[self.element]
        beat=sin(phase)
        attack=action=='attack'
        merge=TOWER_MERGE[i] if action=='merge' else 0
        cast=TOWER_SWING[i] if attack else 0
        if direction==3:
            return pg.transform.flip(self.pose(action,i,0),True,False)
        dx,dy=TOWER_DIRECTIONS[direction]
        recoil=BASE*TOWER_RECOIL[i] if attack else 0
        x=C+dx*recoil
        y=C+dy*recoil-height*beat
        angle=sway*beat-cast*dx*7
        # Wings are behind the head. Fists move across the breastplate.
        wings=self.spec[-1]>=17
        frame=layer(q)
        scale=1+breath*beat+.065*merge-.035*abs(cast)
        body=pg.transform.smoothscale(self.body,(round(size*(2-scale)),round(size*scale)))
        if attack and direction in (1,2):
            # Compress the floating body along the cast axis.
            body=pg.transform.smoothscale(body,(body.get_width(),round(body.get_height()*(1-.09*abs(cast)))))
            y+=dy*abs(cast)*5
        if not wings:center(frame,body,C*q,C*q)
        for arm,axis,sign in self.arms:
            lift=sin(phase+.6+sign*.22)*self.spec[-1]
            swing=cast*(16+8*sign*dx)
            shift=pg.Vector2(C-BASE/2+dx*cast*10-sign*merge*6,
                             C-BASE/2+dy*cast*11-abs(cast)*4+beat*2)
            pivot(frame,arm,axis,sign*(lift*.62+swing),shift*q)
        if wings:
            center(frame,body,C*q,C*q)
        flash=TOWER_FLASH[i] if attack else round(140*merge)
        if flash:frame.fill((flash,flash,flash//2,0),special_flags=pg.BLEND_RGBA_ADD)
        if self.badge:
            for j,color in enumerate(self.colors):
                start=phase*.07+j*tau/3
                arc=[(round(q*(C+63*cos(start+k*.025))),round(q*(C-63*sin(start+k*.025)))) for k in range(80)]
                pg.draw.lines(dst,color,False,arc,4*q)
            center(dst,self.badge,C*q,(C-56)*q)
        center(dst,pg.transform.rotozoom(frame,angle,.78 if self.badge else 1),x*q,y*q)
        paint=dst if q==1 else layer()
        accent(paint,self.element,phase,self.colors[0],abs(cast))
        if len(self.colors)>1:
            for j,color in enumerate(self.colors[1:]):
                a=phase+pi*j
                star(paint,C+59*cos(a),C-54*sin(a),6,color)
        if attack:
            cx,cy=C+dx*60,C+dy*60
            if i<=RELEASE:
                r=(4,9,14)[i]
                for n in range(5,0,-1):
                    pg.draw.circle(paint,theme.blend(self.colors[-1],theme.TEXT,1-n/5),(cx,cy),round(r*n/5))
                star(paint,cx,cy,round(r*1.48),theme.TEXT)
            if i in (RELEASE,RELEASE+1):
                for k in (-1,0,1):
                    a=17+k*3
                    pg.draw.line(paint,self.colors[k%len(self.colors)],
                                 (cx+dx*14-dy*k*11,cy+dy*14+dx*k*11),
                                 (cx+dx*(a+8)-dy*k*18,cy+dy*(a+8)+dx*k*18),3)
        if merge:
            r=round(28+11*i)
            pg.draw.circle(paint,theme.GOLD,(C,C),r,2)
            for k in range(6):
                a=k*tau/6+phase*.15
                star(paint,C+cos(a)*r,C+sin(a)*r,round(3+merge*7),theme.TEXT)
        if q>1:
            dst.blit(pg.transform.scale(paint,dst.get_size()),(0,0))
        return dst


def resized(src,h):
    w=round(SIDE*h/BASE)
    return pg.transform.smoothscale(src.premul_alpha(),(w,w))


def inactive(rows):
    frozen=[]
    for row in rows:
        f=row[0].copy()
        f.fill((108,125,139,255),special_flags=pg.BLEND_RGBA_MULT)
        frozen.append(f)
    return tuple(frozen)


class TowerBank:
    def __init__(self,art):
        self.art=art
        self.rig=lru_cache(maxsize=32)(lambda parents:Rig(art,parents))
        self.frames=lru_cache(maxsize=64)(self._frames)

    def warm(self,unit):
        # Prepare poses at acquisition, before the tower enters the update loop.
        return self.load(unit,theme.FIGHTER_SIZE_BY_RANK[unit.stars-1])

    def _frames(self,parents,height,merge):
        rig=self.rig(parents)
        if merge:
            return tuple(resized(rig.pose('merge',i,1),height) for i in range(6))
        idle=tuple(resized(rig.pose('idle',i,1),height) for i in range(6))
        attack=tuple(tuple(resized(rig.pose('attack',i,d),height) for i in range(6)) for d in range(3))
        attack+= (tuple(pg.transform.flip(f,True,False) for f in attack[0]),)
        return {'idle':(idle,)*4,'attack':attack, 'inactive':inactive((idle,)*4)}

    def load(self,unit,height,merge=False):
        if is_spark(unit) or (unit.element,unit.variant) not in self.art.fighter_images:
            return None
        return self.frames(unit.parents,height,merge)

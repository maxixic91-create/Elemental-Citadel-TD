"""Specialisations. One deterministic secondary effect per marked projectile."""
from dataclasses import dataclass
import json
from pathlib import Path

import balance as cfg
from enemy_abilities import can_hit
import upgrades as up


@dataclass(frozen=True)
class Rune:
    name: str
    description: str
    action: str
    target: str
    condition: str
    value: float
    count: int

    def power(self, mastery):
        return self.value * (1 + up.RUNE_BONUS if mastery == 1 else 1)

    def text(self, mastery=None):
        value = f'{self.power(mastery):g}'.replace('.', ',')
        return self.description.format(v=value)


def load():
    data=json.loads((Path(__file__).parent/'data/runes.json').read_text('utf8'))
    return {tuple(map(int,key.split(','))):tuple(Rune(**r) for r in choices)
            for key,choices in data.items()}


RUNES=load()


def guards(game):
    for piece in game.defenses.values():
        for post in piece.posts:
            if post.soldier and post.soldier.hp>0:
                yield post.soldier


def wounded(game):
    return min((g for g in guards(game) if g.hp<cfg.GUARD_HP),key=lambda g:g.hp,default=None)


def eligible(condition,game,foe,origin,unit,before_hp,before_burn):
    throne=game.throne
    if condition=='any': return True
    if condition=='armor': return foe.spec.armor>0
    if condition=='far': return origin.distance_squared_to(foe.pos)>=(up.FAR_FRACTION*unit.radius)**2
    if condition=='weak': return foe.hp<=foe.spec.hp*up.EXECUTE_HP
    if condition=='fresh': return before_hp>=foe.spec.hp*up.AMBUSH_HP
    if condition=='stunned': return foe.stun>0
    if condition=='burning': return foe.burn>0
    if condition=='hot_armor': return foe.burn>0 and foe.spec.armor>0
    if condition=='unlit': return not before_burn
    if condition=='safe': return throne.hp==throne.max_hp
    if condition=='killed': return foe.hp<=0
    if condition=='wounded': return foe.hp<foe.spec.hp*up.WOUNDED
    if condition=='pinned':
        return foe.slow>0 and any(g.target is foe and g.pos.distance_to(foe.pos)<=cfg.GUARD_REACH
                                  for g in guards(game))
    if condition=='chilled': return foe.slow>0
    if condition=='healthy': return wounded(game) is None
    if condition=='wall': return throne.shield>0
    if condition=='exposed': return not throne.shield
    if condition=='broken': return foe.stun>0 and foe.spec.armor>0
    if condition=='boss': return foe.spec.kind in cfg.BOSS_KINDS
    if condition=='danger_hp': return throne.hp<throne.max_hp*up.WOUNDED
    if condition=='eclipse': return throne.hp==throne.max_hp and foe.hp<foe.spec.hp
    if condition=='critical':
        guard=wounded(game)
        return guard is not None and guard.hp<cfg.GUARD_HP*up.WOUNDED
    if condition=='alone':
        return not any(e is not foe and e.hp>0 and can_hit(unit,e)
                       and e.pos.distance_squared_to(foe.pos)<=up.RUNE_RANGE**2 for e in game.enemies)
    raise ValueError(condition)


def recipients(game,r,foe,origin,unit,prior):
    mode=r.target
    if mode=='target': return (foe,) if foe.hp>0 else ()
    if mode=='prior': return (prior,) if prior and prior.hp>0 else ()
    def distance(obj):
        return obj.pos.distance_squared_to(foe.pos)
    if mode in ('guard','free','fighting','hurt','protected'):
        allies=list(guards(game))
        if mode=='free': allies=[g for g in allies if g.target is None]
        if mode=='fighting': allies=[g for g in allies if g.target and g.pos.distance_to(g.target.pos)<=cfg.GUARD_REACH]
        if mode in ('hurt','protected'):
            allies=[g for g in allies if g.hp<cfg.GUARD_HP]
            if mode=='protected':
                allies=[g for g in allies if any(e.hp>0 and e.stun and e.pos.distance_squared_to(g.pos)
                                               <=up.RUNE_RANGE**2 for e in game.enemies)]
            return sorted(allies,key=lambda g:g.hp)[:r.count]
        return sorted(allies,key=distance)[:r.count]
    pool=[e for e in game.enemies if e.hp>0 and can_hit(unit,e)]
    if mode in ('duel','danger'):
        ally=wounded(game)
        if not ally: return ()
        if mode=='duel': return (ally.target,) if ally.target in pool else ()
        return sorted(pool,key=lambda e:e.pos.distance_squared_to(ally.pos))[:1]
    if mode in ('flyer','hot_flyer','swift','cold_front'):
        local=[e for e in pool if e.pos.distance_squared_to(origin)<=unit.radius**2]
        if mode=='swift': return sorted(local,key=lambda e:-e.spec.speed)[:1]
        if mode=='cold_front': return sorted((e for e in local if e.slow),key=lambda e:-e.progress)[:1]
        return sorted((e for e in local if e.airborne and (mode=='flyer' or e.burn)),key=distance)[:r.count]
    near=[e for e in pool if e is not foe and distance(e)<=up.RUNE_RANGE**2]
    if mode=='behind': near=[e for e in near if e.route==foe.route and e.progress<foe.progress]
    elif mode=='slowed': near=[e for e in near if e.slow]
    elif mode=='armored': near=[e for e in near if e.spec.armor]
    elif mode=='injured': near=[e for e in near if e.hp<e.spec.hp]
    elif mode=='ordinary': near=[e for e in near if e.spec.kind not in cfg.BOSS_KINDS]
    elif mode=='hot': near=[e for e in near if e.burn]
    elif mode=='weakest': return sorted(near,key=lambda e:e.hp)[:1]
    elif mode=='healthiest': return sorted(near,key=lambda e:-e.hp)[:1]
    elif mode=='front': return sorted(near,key=lambda e:-e.progress)[:1]
    elif mode=='fork': return sorted(near,key=distance)[1:1+r.count]
    elif mode!='near': raise ValueError(mode)
    return sorted(near,key=distance)[:r.count]


def trigger(game,projectile,color,before_hp,before_burn,prior):
    unit,foe,origin=projectile.unit,projectile.target,projectile.rune_origin
    r=RUNES[unit.recipe][unit.rune]
    if not eligible(r.condition,game,foe,origin,unit,before_hp,before_burn):
        return
    value=r.power(unit.mastery)
    for obj in recipients(game,r,foe,origin,unit,prior):
        if r.action=='hit':
            damage=game.power(unit)*value/100
            obj.hp-=damage
            game.enemy_visuals.hit(obj,damage,color,foe.pos)
        elif r.action=='slow':
            obj.slow=max(obj.slow,value)
        elif r.action=='stun':
            obj.stun=max(obj.stun,value*(cfg.BOSS_STUN if obj.spec.kind in cfg.BOSS_KINDS else 1))
        elif r.action in ('burn','burn_long'):
            obj.burn_power=max(obj.burn_power if obj.burn else 0,value)
            obj.burn=max(obj.burn,up.RUNE_BURN if r.action=='burn' else up.LONG_BURN)
        elif r.action=='shield':
            obj.barrier=max(obj.barrier,min(up.RUNE_SHIELD_CAP,obj.barrier+value))
        elif r.action=='heal':
            game.heal_guard(obj,value,foe.pos)
        else:
            raise ValueError(r.action)
        game.combat_vfx.ring(obj.pos,unit.element,up.RUNE_STRIKE_RADIUS)

"""Passive actions called on impact, using the existing combat effects pools."""
import upgrades as up
from enemy_abilities import can_hit
from balance import BOSS_KINDS, BOSS_STUN


def trigger(game, projectile, color, guard_max):
    unit, target = projectile.unit, projectile.target
    spec = unit.passive
    scale = 1 + unit.ranks[3] * up.POWER_STEP
    value = up.strength(unit)
    action = spec.action
    if action in ("heal", "heal_all", "heal_one", "radiance", "balance", "shield"):
        throne = game.throne
        points = int(value)
        if action == "balance":
            action = "heal" if throne.hp < throne.max_hp else "shield"
        if action == "shield":
            throne.shield = max(throne.shield, min(up.SHIELD_CAP, throne.shield + points))
        if action in ("heal", "radiance"):
            throne.heal(points)
        if action in ("heal_all", "heal_one", "radiance"):
            guards = [p.soldier for d in game.defenses.values() for p in d.posts
                      if p.soldier and 0 < p.soldier.hp < guard_max]
            if action == "heal_one" and guards:
                guards = [min(guards, key=lambda g: g.hp)]
            for guard in guards:
                gain = value * up.RADIANCE_GUARD if action == "radiance" else value
                game.heal_guard(guard,gain,target.pos)
        return

    nearby = [e for e in game.enemies if e is not target and e.hp > 0 and can_hit(unit,e)
              and e.pos.distance_squared_to(target.pos) <= up.AREA**2]
    if spec.condition == "alone" and nearby or spec.condition == "burning" and not target.burn:
        return
    victims = [target]
    if spec.target == "area":
        victims.extend(nearby)
        game.combat_vfx.ring(target.pos, unit.element, up.AREA, area=True)
    elif spec.target == "neighbor":
        victims = sorted(nearby, key=lambda e: e.pos.distance_squared_to(target.pos))[:1]
    for foe in victims:
        if spec.condition == "armor" and not foe.spec.armor:
            continue
        if spec.condition == "slow" and not foe.slow:
            continue
        if spec.condition == "wounded" and foe.hp > foe.spec.hp * up.WOUNDED:
            continue
        if action in ("hit", "mud"):
            damage = game.power(unit) * (value if action == "hit" else up.MUD_DAMAGE * scale)
            foe.hp -= damage
            game.enemy_visuals.hit(foe, damage, color, target.pos)
        if action in ("slow", "mud"):
            foe.slow = max(foe.slow, value)
        elif action == "stun":
            foe.stun = max(foe.stun, value * (BOSS_STUN if foe.spec.kind in BOSS_KINDS else 1))
        elif action == "burn":
            if not foe.burn:
                foe.burn_power = 0
            foe.burn = max(foe.burn, up.BURN_SECONDS)
            foe.burn_power = max(foe.burn_power, value)

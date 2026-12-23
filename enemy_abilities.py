"""Enemy ability hooks. All mutable state lives on enemies and defenses."""
import math
import theme
import balance as cfg
import maps as stages
from pygame import Vector2 as V
from garrison import project

HOOKS = {}


def hook(name, phase):
    def register(fn):
        HOOKS.setdefault(name, {})[phase] = fn
        return fn
    return register


def run(phase, game, enemy, *args):
    for name in enemy.spec.abilities:
        fn = HOOKS[name].get(phase)
        if fn:
            fn(game, enemy, *args)


def can_hit(unit, foe):
    elements = unit.recipe if unit.partner else (unit.element,)
    return (not foe.hidden and not (foe.fire_ward and cfg.IMMUNE_ELEMENT in elements)
            and foe.immunity not in elements
            and (not foe.airborne or cfg.AIR_ELEMENT in elements or unit.radius >= cfg.RANGED_RADIUS))


@hook("fly", "spawn")
def fly(game, foe, route):
    foe.airborne = True
    foe.route = (route[0], route[-1])


@hook("immune", "spawn")
def shield(game, foe, route):
    foe.immunity = cfg.IMMUNE_ELEMENT
    game.anim.trigger(foe,'ward')


@hook("steal", "spawn")
def raid(game, foe, route):
    mines = [d for d in game.defenses.values() if d.mine]
    if not mines:
        remaining = cfg.STEAL_DISTANCE
        raid_path = [route[0]]
        for a,b in zip(route,route[1:]):
            length = a.distance_to(b)
            if remaining <= length:
                raid_path.append(a.move_towards(b,remaining))
                break
            raid_path.append(b)
            remaining -= length
        foe.route = tuple(raid_path)
        return
    target = min(mines, key=lambda d: d.pos.distance_squared_to(foe.pos))
    foe.raid_cell = target.cell
    point, start, _ = project(target.pos, route)
    foe.route = (*route[:route.index(start)+1], point, target.pos)


@hook("steal", "end")
def steal(game, foe):
    if foe.returning:
        return
    building = game.defenses.get(foe.raid_cell)
    if building and building.mine:
        mine = building.mine
        foe.loot = mine.steal(math.ceil(mine.stock*cfg.STEAL_SHARE))
    elif foe.raid_cell is None:
        foe.loot = min(cfg.STEAL_LIMIT, game.economy.gold)
        game.economy.change(-foe.loot)
    foe.returning = True
    game.anim.trigger(foe,'steal')
    foe.route = tuple(reversed(foe.route))
    foe.next_point = 1
    game.inform(f"Вор уносит {foe.loot} G! Остановите его." if foe.loot else "Вор ушёл с пустыми руками.", bool(foe.loot))


@hook("steal", "death")
def recover(game, foe):
    if foe.loot:
        game.economy.change(foe.loot)
        game.inform(f"Украденное золото возвращено: +{foe.loot} G")


@hook("disable", "tick")
def sabotage(game, foe, dt):
    if foe.used:
        return
    candidates = [d for d in game.defenses.values() if (d.unit or d.mine) and not (d.mine or d).disabled]
    nearest = min(candidates, key=lambda d: d.pos.distance_squared_to(foe.pos), default=None)
    if nearest and nearest.pos.distance_to(foe.pos) <= cfg.SABOTAGE_RANGE:
        (nearest.mine or nearest).disabled = cfg.SABOTAGE_SECONDS
        foe.used = True
        game.anim.trigger(foe,'silence')
        game.inform("Диверсант отключил шахту" if nearest.mine else "Диверсант отключил бойца", True)


@hook("heal", "tick")
def heal(game, foe, dt):
    foe.heal_clock += dt
    if foe.heal_clock < cfg.HEAL_PERIOD:
        return
    foe.heal_clock -= cfg.HEAL_PERIOD
    for ally in game.enemies:
        if ally is foe or ally.hidden or not 0 < ally.hp < ally.spec.hp:
            continue
        if ally.pos.distance_to(foe.pos) <= cfg.HEAL_RANGE:
            ally.hp = min(ally.spec.hp, ally.hp + ally.spec.hp*cfg.HEAL_SHARE)
            game.combat_vfx.heal(foe.pos, ally.pos)
            game.anim.trigger(foe,'heal_self')


@hook("dig", "tick")
def tunnel(game, foe, dt):
    was_hidden = foe.hidden
    foe.hidden = cfg.DIG_SPAN[0] <= foe.progress < cfg.DIG_SPAN[1]
    if foe.hidden and not was_hidden:
        foe.burn = foe.burn_power = foe.stun = foe.slow = 0.
    if was_hidden and not foe.hidden:
        game.anim.trigger(foe,'leap')
        game.combat_vfx.ring(foe.pos, cfg.EARTH_ELEMENT, theme.EMERGE_RADIUS)
        for i in range(theme.EMERGE_COUNT):
            velocity = V(theme.EMERGE_SPEED, 0).rotate(360*i/theme.EMERGE_COUNT)
            game.combat_vfx.spawn(cfg.EARTH_ELEMENT, foe.pos, velocity.x, velocity.y)


@hook("split", "death")
def split(game, foe):
    for i in range(cfg.SPLIT_COUNT):
        spec = cfg.specialist("fragment", foe.spec.hp)
        child = type(foe)(stages.apply(spec, game.stage, game.modifier))
        child.route = foe.route
        child.fire_ward = foe.fire_ward
        child.next_point = foe.next_point
        child.pos = foe.pos.copy()
        back = min(foe.progress, i*cfg.SPLIT_GAP)
        child.progress = foe.progress-back
        while back > 0 and child.next_point > 0:
            previous = child.route[child.next_point-1]
            length = child.pos.distance_to(previous)
            if length >= back:
                child.pos.move_towards_ip(previous, back)
                break
            child.pos = previous.copy()
            back -= length
            child.next_point -= 1
        child.next_point = max(1, child.next_point)
        game.enemies.append(child)
        game.enemy_visuals.track(child)
        game.wave_total += 1
        game.extra_spawns += 1

# Боссы используют тот же реестр событий, что и рядовые враги.
import endless as rules



@hook("boss_cast", "spawn")
def introduce(game, foe, route):
    foe.recovery = rules.FIRST_CAST
    if foe.spec.kind == "dragon":
        game.boss_intro = rules.INTRO
        game.play("dragon")
        game.combat_vfx.shake(theme.VFX_SHAKE_MAX)


def advance_road(foe, distance):
    """Move the jump along the route, never crossing the throne."""
    while distance > 0 and foe.next_point < len(foe.route):
        goal = foe.route[foe.next_point]
        length = goal.distance_to(foe.pos)
        if foe.next_point == len(foe.route)-1:
            distance = min(distance, max(0., length-rules.LEAP_RESERVE))
        travel = min(distance, length)
        foe.pos.move_towards_ip(goal, travel)
        foe.progress += travel
        distance -= travel
        if length > travel:
            break
        foe.next_point += 1


@hook("boss_cast", "tick")
def prepare(game, foe, dt):
    kind = foe.spec.kind
    rotations = rules.ROTATIONS[kind]
    phase = min(len(rotations)-1, sum(foe.hp <= foe.spec.hp*t for t in rules.PHASES))
    if phase > foe.phase:
        foe.phase, foe.cycle = phase, 0
        foe.casting = ""
        foe.recovery = rules.FIRST_CAST
        game.combat_vfx.shake(theme.VFX_SHAKE_MAX)
        game.inform(f"{foe.spec.name} · фаза {phase+1}")
    foe.ward_left = max(0., foe.ward_left-dt)
    if not foe.ward_left:
        foe.immunity = None
    foe.aura_left = max(0., foe.aura_left-dt)
    if foe.aura_left:
        for ally in game.enemies:
            if ally is not foe and ally.pos.distance_to(foe.pos) <= rules.HASTE_RANGE:
                ally.hasted = True
    # Control delays a spell without consuming the player's interrupt.
    dt = max(0.,dt-foe.stun)
    if not dt:
        return
    if foe.casting:
        foe.cast_left -= dt
        if foe.cast_left <= 0:
            run(foe.casting, game, foe)
            game.anim.trigger(foe,foe.casting)
            foe.casting = ""
            foe.recovery = rules.RECOVERY[foe.phase]
        return
    foe.recovery -= dt
    if foe.recovery <= 0:
        spells = rotations[foe.phase]
        foe.casting = spells[foe.cycle % len(spells)]
        foe.cycle += 1
        foe.cast_left = rules.CAST_TIME


@hook("boss_cast", "haste")
def haste(game, foe):
    foe.aura_left = rules.HASTE_TIME


@hook("boss_cast", "heal_self")
def restore(game, foe):
    foe.hp = min(foe.spec.hp, foe.hp+rules.HEAL_RATIO*foe.spec.hp)
    game.combat_vfx.heal(foe.pos, foe.pos, strong=True)


@hook("boss_cast", "silence")
def silence(game, foe):
    for d in game.defenses.values():
        if d.unit and d.pos.distance_to(foe.pos) <= rules.LOCK_RANGE:
            d.disabled = max(d.disabled, rules.LOCK_TIME)


@hook("boss_cast", "drain")
def drain(game, foe):
    for d in game.defenses.values():
        if d.mine:
            d.mine.disabled = max(d.mine.disabled, rules.LOCK_TIME)


@hook("boss_cast", "summon")
def escort(game, foe):
    hp, speed, _ = rules.curve(game.wave)
    for i in range(rules.MINIONS):
        spec = cfg.EnemySpec("Прислужник",round(hp*rules.MINION_HP),speed,0,0,1)
        child = type(foe)(stages.apply(spec, game.stage, game.modifier),foe.pos.copy(),foe.next_point,foe.progress)
        child.route = foe.route
        child.fire_ward = foe.fire_ward
        advance_road(child, rules.MINION_GAP*i)
        game.enemies.append(child)
        game.enemy_visuals.track(child)
        game.wave_total += 1
        game.extra_spawns += 1


@hook("boss_cast", "ward")
def ward(game, foe):
    foe.immunity = rules.WARD_ELEMENTS[foe.wards % len(rules.WARD_ELEMENTS)]
    foe.wards += 1
    foe.ward_left = rules.WARD_TIME


@hook("boss_cast", "leap")
def leap(game, foe):
    game.combat_vfx.ring(foe.pos, theme.BOSS_COLOR, theme.BOSS_RING)
    advance_road(foe, rules.LEAP_DISTANCE)
    game.combat_vfx.ring(foe.pos, theme.BOSS_COLOR, theme.BOSS_RING)
    game.combat_vfx.shake(theme.VFX_SHAKE_MAX)

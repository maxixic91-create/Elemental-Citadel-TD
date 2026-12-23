"""Run events, combat registries and simulation snapshots."""
from functools import partial
from pickle import dumps
from balance import BOSS_KINDS, SLOW, STUN, BURN, BOSS_STUN


class Events:
    def __init__(self):
        self.listeners = {}

    def subscribe(self, name, callback):
        self.listeners.setdefault(name, []).append(callback)

    def emit(self, name, **payload):
        for callback in tuple(self.listeners.get(name, ())):
            callback(**payload)


def refresh(enemy, name, duration):
    setattr(enemy, name, max(getattr(enemy, name), duration))


def burn(enemy, stacks):
    refresh(enemy, "burn", BURN[0])
    refresh(enemy, "burn_power", BURN[1] * stacks)


def timed(name, curve, enemy, stacks):
    duration = curve[0] + curve[1] * stacks
    if name == "stun" and enemy.spec.kind in BOSS_KINDS:
        duration *= BOSS_STUN
    refresh(enemy, name, duration)


STATUSES = {"slow": partial(timed, "slow", SLOW),
            "stun": partial(timed, "stun", STUN), "burn": burn}


def apply_status(name, enemy, stacks):
    STATUSES[name](enemy, stacks)


ABILITIES = {name: partial(apply_status, name) for name in STATUSES}


def snapshot(game):
    """Trusted in-process snapshot. Preserve shared enemy/projectile references."""
    keys = """state resume_state speed xp rng run_stream stage map_index routes route cell_levels map_rng gate modifier spawn_index perk_list perk_page preview_open market window stock aim perks perk_pick pick_time endless reward_pending interrupt_cd boss_intro throne inventory board defenses enemies
              projectiles queue wave score kills escaped extra_spawns wave_total relics spawn_in
              victory selected_slot selected_cell building""".split()
    return dumps(dict(gold=game.economy.gold, **{k: getattr(game, k) for k in keys}))

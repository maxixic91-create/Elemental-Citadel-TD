"""SDL integration tests for campaign, input and record persistence."""

import os
import tempfile
import unittest
from pathlib import Path
from random import Random
from unittest.mock import patch

from audio import AudioBus, DEFAULT_VOLUME, SOUND_KEYS, load_volume
from main import load_record, main, save_record
from game import (
    trade, BARRACKS, HEIGHT, MINE, PLAY, SOUND_MENU, SOUND_PAUSE, SOUND_SLIDERS,
    SUMMON, UPGRADE, WIDTH,
    Enemy, Game, Projectile, State, pg, tile_center,
)
from logic import ElementalInstance, combine_elementals, wave_roster

ASSETS = Path(__file__).resolve().parent / "assets"
DEPLOY_ORDER = (
    (3, 2), (5, 2), (7, 2), (9, 2), (3, 4), (5, 4), (7, 4), (9, 4),
    (11, 4), (12, 2), (10, 0), (6, 6), (8, 6), (10, 6), (1, 2), (7, 0),
    (4, 6), (3, 0),
)


def key(game, value):
    """Send a real Pygame keyboard event through the controller."""
    game.event(pg.event.Event(pg.KEYDOWN, key=value))


def pick_first(game):
    game.click(SUMMON.center)
    if game.window=="draft":
        game.click(trade.DRAFT[0].center)


def deploy(game, button, cell):
    """Select a purchase and click the specified map tile."""
    game.click(button.center)
    if button == SUMMON and game.window=="draft":
        game.click(trade.DRAFT[0].center)
    game.click(tuple(tile_center(cell)))


def upgrade_branch(game, rect, choice=0):
    """Select a branch, buy and confirm a milestone through the current inspector."""
    from progression_ui import BUY, CHOICES
    game.click(rect.center)
    game.click(BUY.center)
    if game.workshop.pending:
        game.click(CHOICES[choice].center)


def drag_card(game, slot, target):
    """Send a complete pointer drag through the event dispatcher."""
    origin = game.slot_rect(slot).center
    game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, pos=origin, button=1))
    game.event(pg.event.Event(pg.MOUSEMOTION, pos=target))
    game.event(pg.event.Event(pg.MOUSEBUTTONUP, pos=target, button=1))


def merge_duplicates(game, available):
    """Merge eligible deployed copies through recall and inventory actions."""
    cells = [cell for cell, defense in game.defenses.items() if defense.unit]
    for first in cells:
        if first not in game.defenses:
            continue
        source = game.defenses[first].unit
        for second in cells:
            if first == second or second not in game.defenses:
                continue
            target = game.defenses[second].unit
            result = combine_elementals(source, target)
            if result is None or (source != target and game.wave < 7):
                continue
            game.recall_or_cancel(tuple(tile_center(first)))
            game.recall_or_cancel(tuple(tile_center(second)))
            game.click(game.slot_rect(0).center)
            game.click(game.slot_rect(1).center)
            game.click(tuple(tile_center(first)))
            available.append(second)
            break


def prepare_defenses(game, available):
    """Play a repeatable campaign using only normal purchases and actions."""
    if game.wave == 0:
        deploy(game, MINE, (0, 4))
    elif game.wave == 2:
        deploy(game, BARRACKS, (11, 7))
    elif game.wave == 3:
        game.click(UPGRADE.center)
    for _ in range(5 if game.wave == 0 else 2):
        if not available or game.economy.gold < 20:
            break
        deploy(game, SUMMON, available.pop(0))
    if game.wave >= 4:
        merge_duplicates(game, available)


class CampaignTests(unittest.TestCase):
    """Exercise the real controller with a virtual video driver."""

    @classmethod
    def setUpClass(cls):
        cls.environment = patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"})
        cls.environment.start()
        pg.display.init()
        pg.font.init()
        cls.screen = pg.display.set_mode((WIDTH, HEIGHT))

    @classmethod
    def tearDownClass(cls):
        pg.quit()
        cls.environment.stop()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.record = Path(folder.name) / "highscore.json"

    def game(self, seed=4, assets=ASSETS):
        """Return a fresh run backed by the test's isolated record file."""
        return Game(self.screen, assets, load_record(self.record),
                    lambda score, wave: save_record(self.record, score, wave), Random(seed))

    def test_broken_map_isolated_and_fallback_playable(self):
        import json
        import maps
        folder = self.record.parent
        valid = Path(maps.__file__).parent / "data/maps/01-pass.json"
        raw = valid.read_text("utf8")
        (folder / "ok.json").write_text(raw, "utf8")
        (folder / "syntax.json").write_text("{", "utf8")
        (folder / "structure.json").write_text("[]", "utf8")
        for name, change in (("invalid", {"pace": 0}), ("type", {"name": 1}),
                             ("missing", {"roads": [None]}), ("float", {"pace": float("nan")})):
            (folder / (name+".json")).write_text(json.dumps(dict(json.loads(raw),**change)), "utf8")
        playable, errors = maps.load_maps(folder)
        self.assertEqual([m.key for m in playable], ["ok"])
        self.assertEqual(len(errors), 6)
        self.assertTrue(any("syntax.json" in error for error in errors))
        (folder / "ok.json").unlink()
        for directory in (folder,folder/"absent"):
            playable, errors = maps.load_maps(directory)
            self.assertEqual([m.key for m in playable], ["builtin"])
            with patch.object(maps,"MAPS",playable), patch.object(maps,"LOAD_ERRORS",errors):
                g = self.game()
                g.draw()
                g.click(PLAY.center)
                g.start_wave()
                for _ in range(25):
                    g.tick()
                g.draw()
                self.assertTrue(g.enemies)

    def test_spell_aim_ignores_field_header(self):
        from game import cards, FIELD
        g = self.game()
        g.new_run()
        g.gain_xp(600)
        g.start_wave()
        for i,button in enumerate((pg.K_z,pg.K_x)):
            key(g,button)
            g.click((FIELD.x+1, FIELD.y+1))
            self.assertEqual(g.aim,i)
            g.click(cards.LIST.center)
            self.assertTrue(g.perk_list)
            self.assertIsNone(g.aim)
            self.assertNotIn("Выберите область",g.notice)
            self.assertIsNone(g.market.meteor)
            self.assertEqual(g.market.cooldowns[i],0)
            key(g,pg.K_ESCAPE)
            key(g,button)
            g.click(tuple(tile_center((2,1))))
            self.assertGreater(g.market.cooldowns[i],0)
            if i == 0:
                self.assertIsNotNone(g.market.meteor)
                for _ in range(60):
                    g.tick()
                self.assertIsNone(g.market.meteor)

    def test_master_requires_damage_at_checkout(self):
        g = self.game()
        g.new_run()
        g.throne.hp = 21
        g.click(trade.TRADE.center)
        self.assertEqual(g.stock[-1],"repair")
        g.click(trade.BACK.center)
        g.click(UPGRADE.center)
        before = g.economy.gold
        self.assertEqual(g.throne.hp,g.throne.max_hp)
        g.market.purchase(g,"repair")
        self.assertEqual(g.economy.gold,before)
        self.assertNotIn("repair",g.market.bought)
        g.click(trade.TRADE.center)
        self.assertEqual(g.stock[-1],"armor")
        g.new_run()
        g.throne.hp -= 1
        g.click(trade.TRADE.center)
        g.throne.heal(1)
        g.click(trade.GOODS[-1].center)
        self.assertEqual(g.economy.gold,160)
        g.throne.hp -= 1
        g.click(trade.GOODS[-1].center)
        self.assertEqual(g.throne.hp,g.throne.max_hp)
        g.click(trade.BACK.center)
        g.click(trade.TRADE.center)
        self.assertEqual(g.stock[-1],"repair")
        g.click(trade.GOODS[-1].center)
        self.assertEqual(g.economy.gold,136)

    def test_draft_repeat_cannot_place_on_map(self):
        from game import stages
        g = self.game()
        g.select_map(next(i for i,m in enumerate(stages.MAPS) if m.rule=="alternate"))
        x,y = trade.DRAFT[2].center
        def press(pos):
            for kind in (pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP):
                g.event(pg.event.Event(kind,button=1,pos=pos))
        with patch("game.monotonic",return_value=1.) as clock:
            for method in ("double","other","delayed","keyboard"):
                g.new_run()
                press(SUMMON.center)
                clock.return_value = 1.
                if method=="keyboard":
                    key(g,pg.K_3)
                else:
                    press((x,y))
                if method=="double":
                    clock.return_value = 1.12
                    press((x+2,y+1))
                    self.assertFalse(g.defenses)
                    self.assertIsNotNone(g.inventory.slots[0])
                if method=="delayed":
                    clock.return_value = 2.
                cell = g.stage.slots[0] if method=="other" else (11,3)
                press(tuple(tile_center(cell)) if method=="other" else (x,y))
                self.assertIn(cell,g.defenses)
                self.assertEqual(g.economy.gold,140)

    def test_recalled_fighter_keeps_combat_state(self):
        from pickle import loads
        g = self.game()
        g.new_run()
        a,b = g.stage.slots[:2]
        deploy(g,SUMMON,a)
        d = g.defenses[a]
        d.disabled,d.cooldown,d.shots = 2.,.7,4
        g.recall_or_cancel(tuple(d.pos))
        drag_card(g,0,g.slot_rect(2).center)
        self.assertEqual(loads(g.snapshot())["inventory"].combat[2].shots,4)
        drag_card(g,2,tuple(tile_center(b)))
        tower = g.defenses[b]
        self.assertEqual((tower.disabled,tower.cooldown,tower.shots),(2.,.7,4))
        self.assertEqual(g.economy.gold,140)
        self.assertFalse(g.inventory.combat)
        g.recall_or_cancel(tuple(tower.pos))
        g.start_wave()
        g.speed = 2
        for _ in range(30):
            g.tick()
        g.pause()
        for _ in range(60):
            g.tick()
        self.assertAlmostEqual(g.inventory.combat[0].disabled,1.)
        self.assertEqual(g.inventory.combat[0].cooldown,.7)
        g.new_run()
        self.assertFalse(g.inventory.combat)

    def test_merge_preserves_longest_disable(self):
        from logic import Inventory,ReserveCombat
        for order in ((0,1),(1,0)):
            bag = Inventory()
            bag.slots[:2] = [ElementalInstance(1,0),ElementalInstance(1,0,2)]
            bag.combat = {0:ReserveCombat(1,.4,3),1:ReserveCombat(2,.7,4)}
            self.assertIsNone(bag.try_merge_slots(*order))
            self.assertEqual(len(bag.combat),2)
            bag.slots[1] = bag.slots[0]
            self.assertEqual(bag.try_merge_slots(*order).stars,2)
            self.assertEqual(bag.combat,{order[0]:ReserveCombat(2.)})


    def test_tower_catalog_matches_recipes(self):
        from animation.gallery import RECIPES,VARIANTS,model
        seen=set()
        for group,recipes in enumerate(RECIPES):
            for page in range(VARIANTS[group]):
                for i in range(len(recipes)):
                    u=model(group,page,i)
                    parents=[ElementalInstance(*k) for k in u.parents]
                    actual=parents[0]
                    for other in parents[1:]:
                        actual=combine_elementals(actual,other)
                    self.assertEqual(actual,u)
                    seen.add(u.parents)
        self.assertEqual(len(seen),291)

    def test_tower_layers_and_mirrors(self):
        from animation.gallery import model
        g=self.game()
        for unit in (model(0,0,15),model(1,0,6),model(2,22,1)):
            frames=g.anim.towers.warm(unit)
            self.assertIs(frames,g.anim.towers.warm(unit))
            for row in frames['attack']:
                self.assertEqual(len(row),6)
                self.assertTrue(all(f.get_bounding_rect() for f in row))
            self.assertNotEqual(pg.image.tobytes(frames['idle'][0][0],'RGBA'),
                                pg.image.tobytes(frames['idle'][0][2],'RGBA'))
            for right,left in zip(frames['attack'][0],frames['attack'][3]):
                self.assertEqual(pg.image.tobytes(pg.transform.flip(right,True,False),'RGBA'),
                                 pg.image.tobytes(left,'RGBA'))

    def test_tower_cast_and_silence(self):
        from animation.gallery import model
        from animation.config import RELEASE
        g=self.game()
        g.new_run(seed=37)
        g.inventory.slots[0]=model(2,12,1)
        g.click_slot(0)
        cell=g.stage.slots[0]
        g.click(tuple(tile_center(cell)))
        t=g.defenses[cell]
        g.start_wave()
        t.disabled=.3
        for _ in range(8):
            g.tick()
            g.draw()
            self.assertEqual(t.shots,0)
        shots=0
        for _ in range(240):
            g.tick()
            if t.shots>shots:
                m=g.anim.active[id(t)]
                self.assertEqual((m.clip,m.index()),('attack',RELEASE))
                shots=t.shots
        self.assertGreater(shots,1)
        self.assertIsNotNone(g.anim.active[id(t)].frames)

    def test_knight_pose_priorities_and_barrier(self):
        from game import Soldier,V
        from animation.config import KNIGHT_CONTACT_FRAME
        g=self.game()
        a=g.anim
        guard=Soldier(V(60,0),V(0,0),barrier=28)
        a.track(guard,"knight",guard.pos)
        m=a.active[id(guard)]
        for _ in range(17):
            a.begin(1/60)
            guard.pos.x+=2
            a.guard(guard,False)
        self.assertEqual(m.clip,"walk")
        foe=Enemy(next(iter(wave_roster(1))),guard.pos+V(7,0))
        guard.target=foe
        guard.barrier-=1
        a.guard(guard,True)
        self.assertGreater(m.pulse,0)
        self.assertEqual((m.clip,m.face),("attack",0))
        a.counter(guard)
        self.assertEqual(m.index(),KNIGHT_CONTACT_FRAME)
        guard.hp-=1
        a.guard(guard,True)
        a.counter(guard)
        self.assertEqual(m.clip,"hit")
        guard.hp=0
        a.guard(guard,True)
        self.assertEqual(m.clip,"death")
        self.assertNotIn(id(guard),a.active)
        self.assertIn(m,a.dying)

    def test_knight_pair_gameplay_and_speed(self):
        from game import TRAIN
        def simulate(speed,visuals):
            g=self.game()
            g.new_run(seed=4)
            for _ in range(2):
                deploy(g,BARRACKS,(3,2))
            house=g.defenses[3,2]
            g.selected_cell=house.cell
            g.click(TRAIN[0].center)
            g.start_wave()
            g.speed=speed
            if not visuals:
                g.anim.guard=lambda *_:None
                g.anim.guard_pair=lambda *_:None
                g.anim.counter=lambda *_:None
            trace=[]
            poses=[]
            for k in range(360):
                for _ in range(2//speed):
                    g.tick()
                if k==68:
                    g.pause()
                    before=[(m.clip,m.age,m.turn,m.pulse,m.lane_x,m.lane_y)
                            for m in g.anim.active.values()]
                    for _ in range(20):g.tick()
                    g.draw()
                    self.assertEqual(before,[(m.clip,m.age,m.turn,m.pulse,m.lane_x,m.lane_y)
                                             for m in g.anim.active.values()])
                    g.pause()
                trace.append((g.score,g.kills,g.escaped,g.economy.gold,g.throne.hp,
                              tuple((tuple(p.soldier.pos),p.soldier.hp,p.soldier.barrier,p.cooldown)
                                    for p in house.posts),
                              tuple((e.hp,tuple(e.pos)) for e in g.enemies)))
                poses.append([(m.clip,m.index(),m.face,m.lane_x,m.lane_y)
                              for m in g.anim.active.values() if m.unit=='knight'])
            return trace,poses
        normal=simulate(1,True)
        self.assertEqual(normal,simulate(2,True))
        self.assertEqual(normal[0],simulate(1,False)[0])
        self.assertTrue(any(abs(y)>5 for frame in normal[1] for *_,y in frame))
        self.assertGreater(sum(1 for a,b in zip(normal[0],normal[0][1:])
                               if a[5][0][1]<=0<b[5][0][1]),0)

    def test_late_wave_animation_timing(self):
        import balance_lab
        from animation.config import CAPACITY
        def run(speed,wave):
            g=self.game()
            balance_lab.stress(g,wave,speed)
            def snapshot():
                pool=g.anim
                self.assertEqual(len(pool.active)+len(pool.free)+len(pool.dying),CAPACITY)
                return tuple((m.unit,m.clip,m.index(),m.age,m.face,m.turn,m.step,m.effect,m.x,m.y)
                             for m in (*pool.active.values(),*pool.dying))
            history=[]
            for step in range(150):
                for _ in range(2//speed):
                    g.tick()
                history.append(snapshot())
                if step==80:
                    g.pause()
                    for _ in range(60):
                        g.tick()
                    g.draw()
                    self.assertTrue(snapshot()==history[-1])
                    g.pause()
            self.assertEqual(g.state,State.COMBAT)
            return history
        for wave in (30,40):
            normal=run(1,wave)
            fast=run(2,wave)
            for i,(a,b) in enumerate(zip(normal,fast)):
                self.assertTrue(a==b,(wave,i))

    def test_enemy_cast_feedback(self):
        import balance_lab
        import enemy_abilities
        from animation.foes import CLIPS, NAMES, HEIGHT
        g=self.game()
        for k in NAMES:
            bank=g.anim.bank[k][HEIGHT[k]]
            self.assertEqual(set(bank),set(CLIPS[k]))
            for action,rows in bank.items():
                self.assertEqual(len(rows),4)
                for row in rows:
                    self.assertEqual(len(row),CLIPS[k][action])
                    self.assertTrue(all(frame.get_bounding_rect().width for frame in row))
        boss=balance_lab.stress(g,30,1)
        boss.casting='heal_self'
        boss.cast_left=.01
        boss.stun=1.
        enemy_abilities.prepare(g,boss,.1)
        g.anim.enemy(boss,False)
        motion=g.anim.active[id(boss)]
        self.assertEqual((motion.clip,motion.effect),('ability',0))
        g.interrupt()
        g.anim.enemy(boss,False)
        self.assertEqual((motion.clip,motion.effect),('idle',0))
        boss.stun=0
        boss.casting='heal_self'
        enemy_abilities.prepare(g,boss,.1)
        g.anim.enemy(boss,False)
        self.assertGreater(motion.effect,0)
        self.assertEqual(motion.spell,'heal_self')
        boss.hp-=1
        g.anim.enemy(boss,False)
        self.assertEqual(motion.clip,'hit')
        boss.hp=0
        g.anim.enemy(boss,False)
        self.assertIn(motion,g.anim.dying)

    def test_pilot_frames_and_fallback(self):
        from animation.config import CLIPS, HEIGHT
        from animation.controller import Animator
        from animation.lab import Laboratory
        g = self.game()
        for unit, clips in CLIPS.items():
            for name, n in clips.items():
                directions = g.anim.bank[unit][HEIGHT[unit]][name]
                self.assertEqual(len(directions), 4)
                for row in directions:
                    self.assertEqual(len(row), n)
                    for i, f in enumerate(row):
                        if name != 'respawn' or i:
                            self.assertGreater(f.get_bounding_rect().width, 2, (unit, name, i))
        empty = Animator(self.record.parent)
        self.assertFalse(empty.bank["shard"][34])
        self.assertFalse(Laboratory(empty).rows)

    def test_pilot_menu_and_lab(self):
        g = self.game()
        key(g, pg.K_F8)
        key(g, pg.K_3)
        key(g, pg.K_DOWN)
        key(g, pg.K_TAB)
        self.assertEqual((g.lab.unit, g.lab.clip, g.lab.direction), (2, "attack", 1))
        key(g, pg.K_RIGHT)
        g.tick()
        self.assertEqual(g.lab.frame, 1)
        g.draw()
        key(g, pg.K_ESCAPE)
        self.assertIsNone(g.lab)
        self.assertEqual(g.state, State.MENU)

    def test_pilot_speed_pause_and_release(self):
        from animation.config import RELEASE, CAPACITY
        def run(speed):
            g = self.game()
            g.new_run(seed=42)
            deploy(g, BARRACKS, (3,2))
            g.inventory.slots[0]=ElementalInstance(1,0)
            g.click_slot(0)
            g.click(tuple(tile_center((5,2))))
            tower=g.defenses[5,2]
            g.start_wave()
            g.speed=speed
            shots=0
            seen=set()
            for _ in range(270//speed):
                g.tick()
                if tower.shots>shots:
                    m=g.anim.active[id(tower)]
                    self.assertEqual((m.clip,m.index()),('attack', RELEASE))
                    shots=tower.shots
                seen.update(m.unit for m in g.anim.active.values())
                self.assertEqual(len(g.anim.free)+len(g.anim.active)+len(g.anim.dying), CAPACITY)
            self.assertGreater(shots,0)
            self.assertEqual(seen,{'shard','knight','spark'})
            def poses():
                return [(m.unit,m.clip,m.age,m.face,m.x,m.y) for m in g.anim.active.values()]
            before=poses()
            g.pause()
            for _ in range(8):
                g.tick()
            g.draw()
            self.assertEqual(poses(),before)
            return before, g.kills, g.score, g.throne.hp, shots, g.economy.gold
        self.assertEqual(run(1),run(2))

    def test_pilot_walk_hit_death(self):
        from animation.controller import Animator
        from game import V
        a=Animator(ASSETS)
        e=Enemy(next(iter(wave_roster(1))))
        m=a.track(e,'shard',e.pos)
        e.pos+=V(10,0)
        a.enemy(e,False)
        phase=m.step
        e.pos+=V(0,10)
        a.enemy(e,False)
        self.assertAlmostEqual(m.step,phase*2)
        self.assertEqual((m.clip,m.face),('walk',1))
        e.hp-=1
        a.enemy(e,True)
        self.assertEqual(m.clip,'hit')
        e.hp=0
        a.enemy(e,True)
        self.assertEqual(m.clip,'death')
        self.assertIn(m,a.dying)
        a.begin(.7)
        self.assertIn(m,a.free)

    def test_low_perk_pause_and_snapshot(self):
        from pickle import loads
        from game import PAUSE
        g=self.game()
        g.new_run()
        g.start_wave()
        key(g,pg.K_p)
        before=g.spawn_in
        saved=loads(g.snapshot())
        self.assertTrue(saved["perk_list"])
        self.assertEqual(saved["perk_page"],0)
        for _ in range(30):
            g.tick()
        self.assertEqual(before,g.spawn_in)
        g.click(PAUSE.center)
        self.assertFalse(g.perk_list)
        self.assertEqual(g.state,State.PAUSE)
        key(g,pg.K_ESCAPE)
        self.assertEqual(g.state,State.COMBAT)
        key(g,pg.K_p)
        key(g,pg.K_ESCAPE)
        self.assertFalse(loads(g.snapshot())["perk_list"])

    def test_low_guard_and_bank_tips(self):
        from game import TRAIN
        g=self.game()
        g.new_run()
        deploy(g,BARRACKS,g.stage.slots[0])
        self.assertIn("пикс. Цель",g.tooltip_at(TRAIN[1].center).detail)
        self.assertEqual(g.tooltip_at(trade.BANK.center).key,"bank")

    def test_low_fixed_steps(self):
        from main import frame_steps,FPS
        for frames in ([16,17,17]*60,[100]*30,[200]*15,[500]*6):
            carry=total=0
            for ms in frames:
                steps,carry=frame_steps(carry,ms)
                total+=steps
            self.assertEqual((total,carry),(3*FPS,0))
        self.assertEqual(frame_steps(0,30000),frame_steps(0,500))

    def test_medium_perk_clicks_and_caps(self):
        from game import cards
        g = self.game()
        for i in range(3):
            g.new_run()
            g.perks.draw(False,False)
            key(g,pg.K_1+i)
            self.assertEqual(g.perk_pick,i)
        g.new_run()
        g.perks.add("mine")
        g.perks.add("mine")
        self.assertIn("+25%",g.perks.description("goldrush"))
        self.assertIn("+75%",g.perks.description("goldrush"))
        g.perks.offers = ("goldrush","army","tempo")
        r=cards.CARDS[0]
        g.pointer_position=lambda:r.center
        for _ in range(75):
            g.tick()
        top=(r.centerx,r.top-4)
        g.pointer_position=lambda:top
        g.tick()
        self.assertTrue(cards.card_pose(g,0)[0].collidepoint(top))
        g.click(top)
        self.assertEqual(g.perk_pick,0)
        g.update(.5)
        self.assertEqual(g.perks.scaled("mine",100),175)
        self.assertAlmostEqual(g.perks.values["enemy"],.10)
        g.click(SUMMON.center)
        button=trade.DRAFT[0]
        g.click((button.centerx,button.top+1))
        self.assertEqual(g.window,"draft")
        g.click((button.centerx,button.bottom+1))
        self.assertIsNotNone(g.inventory.slots[0])

    def test_medium_boss_control_and_thief_paths(self):
        import balance as cfg
        import enemy_abilities as foes
        import endless
        from systems import apply_status
        from game import stages
        g=self.game()
        for i,stage in enumerate(stages.MAPS):
            g.select_map(i)
            g.new_run()
            for path in g.routes:
                thief=Enemy(cfg.specialist("thief",100),path[0].copy(),route=path)
                foes.run("spawn",g,thief,path)
                self.assertAlmostEqual(sum(a.distance_to(b) for a,b in zip(thief.route,thief.route[1:])),cfg.STEAL_DISTANCE)
                self.assertTrue(thief.step(20,False))
                foes.run("end",g,thief)
                self.assertTrue(thief.step(20,False))
                self.assertEqual(thief.pos,path[0])
        g.new_run(True)
        g.gain_xp(999)
        g.wave=29
        g.start_wave()
        for spec in [list(wave_roster(w))[-1] for w in (5,10)]+[endless.boss(w) for w in (5,30,40)]:
            enemy=Enemy(spec)
            apply_status("stun",enemy,1)
            self.assertAlmostEqual(enemy.stun,sum(cfg.STUN)*cfg.BOSS_STUN)
        for _ in range(360):
            g.tick()
            if g.leader() and g.leader().casting:
                break
        boss=g.leader()
        self.assertTrue(boss.casting)
        remaining=boss.cast_left
        g.cast(1,boss.pos)
        self.assertAlmostEqual(boss.stun,1.35)
        self.assertIn("1,35",g.tooltip_at(trade.CAST[1].center).detail)
        for _ in range(60):
            g.tick()
        self.assertEqual(boss.cast_left,remaining)
        for _ in range(40):
            g.tick()
        self.assertLess(boss.cast_left,remaining)
        key(g,pg.K_q)
        self.assertFalse(boss.casting)

    def test_medium_keyboard_pause_and_focus(self):
        from game import stages,cards,atlas_ui,PAUSE
        g=self.game()
        g.select_map(next(i for i,m in enumerate(stages.MAPS) if m.rule=="gate"))
        g.new_run()
        def activate(rect):
            for _ in range(len(g.focusable_buttons())):
                key(g,pg.K_TAB)
                if g.ui.focus==rect:
                    key(g,pg.K_RETURN)
                    return
            self.fail(str(rect))
        activate(trade.TRADE)
        self.assertEqual(g.window,"shop")
        key(g,pg.K_ESCAPE)
        activate(trade.CONTRACT)
        self.assertTrue(g.market.contract)
        activate(cards.LIST)
        self.assertTrue(g.perk_list)
        key(g,pg.K_ESCAPE)
        activate(g.gate_button)
        self.assertEqual(g.gate,1)
        activate(atlas_ui.PREVIEW)
        activate(atlas_ui.BACK)
        self.assertFalse(g.preview_open)
        activate(atlas_ui.PREVIEW)
        activate(atlas_ui.LAUNCH)
        self.assertIs(g.state,State.COMBAT)
        key(g,pg.K_z)
        g.click(PAUSE.center)
        key(g,pg.K_ESCAPE)
        self.assertIs(g.state,State.COMBAT)
        self.assertIsNone(g.aim)
        g.speed=2
        key(g,pg.K_p)
        for kind in (pg.WINDOWFOCUSLOST,pg.WINDOWFOCUSLOST,pg.WINDOWFOCUSGAINED):
            g.event(pg.event.Event(kind))
        before=g.spawn_in
        for _ in range(60):
            g.tick()
        self.assertIs(g.state,State.PAUSE)
        self.assertFalse(g.perk_list)
        self.assertEqual(before,g.spawn_in)
        key(g,pg.K_ESCAPE)
        self.assertIs(g.state,State.COMBAT)
        self.assertEqual(g.speed,2)

    def test_medium_inspector_and_seeds(self):
        from game import stages
        from viewport import window_size,Layout
        import theme
        g=self.game()
        offers=[]
        for _ in range(3):
            g.new_run()
            g.perks.draw(False,False)
            offers.append((g.perks.offers,g.market.rng.random(),g.map_rng.random()))
        self.assertEqual(len(set(offers)),3)
        for _ in range(2):
            g.new_run(seed=4)
            g.perks.draw(False,False)
            self.assertEqual((g.perks.offers,g.market.rng.random(),g.map_rng.random()),offers[0])
        g.new_run()
        g.perks.add("mine")
        deploy(g,MINE,g.stage.ore[0])
        mine=g.inspected_mine()
        self.assertIn("3,75",g.mine_income(mine))
        mine.boost_left,mine.multiplier=10.,2.
        self.assertIn("7,5",g.tooltip_at(tuple(tile_center(g.stage.ore[0]))).detail)
        deploy(g,SUMMON,g.stage.slots[0])
        u=g.defenses[g.stage.slots[0]].unit
        g.relics=2
        self.assertEqual(g.shown_damage(u),g.power(u)+4)
        self.assertEqual(str(g.shown_damage(u)),g.branch_values(u)[0])
        g.start_wave()
        self.assertIn("между волнами",g.tooltip_at(tuple(tile_center(g.stage.slots[0]))).detail)
        size=window_size((540,780),(1920,1080))
        self.assertEqual(size,(1100,780))
        for scale in theme.UI_SCALES:
            layout=Layout(theme.UI_MIN_WINDOW,scale)
            self.assertTrue(all(layout.min_type*dst.h/src.h>=13 for src,dst in layout.regions))
        self.assertEqual(window_size((540,540),(1024,768)),(992,688))
        self.assertTrue(all(m.difficulty for m in stages.MAPS if m.key in ("01-pass","02-fronts","03-gates")))


    def test_speed_equivalence(self):
        from game import SPEED
        from pickle import loads
        normal, fast = self.game(), self.game()
        history = []
        for game in (normal, fast):
            key(game, pg.K_RETURN)
            events = []
            history.append(events)
            for name in ("onWaveStart", "onEnemyDeath", "onGoldChange", "onWaveEnd"):
                game.events.subscribe(name, lambda n=name, log=events, **kw: log.append((n, kw)))
            prepare_defenses(game, list(DEPLOY_ORDER))
            key(game, pg.K_SPACE)
        fast.click(SPEED.center)
        self.assertEqual(fast.speed, 2)
        key(fast, pg.K_ESCAPE)
        frozen = fast.snapshot()
        fast.tick()
        self.assertEqual(frozen, fast.snapshot())
        key(fast, pg.K_ESCAPE)
        for _ in range(1800):
            normal.tick()
            if normal.state is State.COMBAT:
                normal.tick()
            fast.tick()
            self.assertEqual(history[0], history[1])
            self.assertEqual(normal.throne.hp, fast.throne.hp)
            self.assertEqual(normal.kills, fast.kills)
            if fast.state is State.BUILD:
                break
        self.assertEqual(history[1][-1][0], "onWaveEnd")
        self.assertGreater(fast.kills, 0)
        fast.click((100,300))
        fast.update(.5)
        fast.start_wave()
        self.assertEqual(loads(fast.snapshot())["speed"], 2)
        key(fast, pg.K_f)
        self.assertEqual(fast.speed, 1)

    def test_player_levels_and_locks(self):
        from game import CELL_LEVEL
        from logic import HIGHLANDS
        from pickle import loads
        g = self.game()
        g.new_run()
        self.assertEqual(set(CELL_LEVEL), set(HIGHLANDS))
        self.assertEqual((g.level, g.inventory.capacity), (1, 5))
        locked = tuple(tile_center((9, 2)))
        self.assertIn("уровне 2", g.tooltip_at(locked).detail)
        self.assertIn("уровне 2", g.tooltip_at(g.slot_rect(5).center).detail)
        for _ in range(5):
            pick_first(g)
        before = g.inventory.slots.copy()
        gold = g.economy.gold
        pick_first(g)
        drag_card(g, 0, g.slot_rect(5).center)
        drag_card(g, 0, locked)
        self.assertEqual(g.inventory.slots, before)
        self.assertFalse(g.defenses)
        self.assertEqual(gold, g.economy.gold)
        g.gain_xp(79)
        self.assertEqual(g.level, 1)
        g.gain_xp(1)
        drag_card(g, 0, locked)
        self.assertIn((9, 2), g.defenses)
        for _ in range(2):
            pick_first(g)
        g.recall_or_cancel(locked)
        self.assertIn((9, 2), g.defenses)
        g.gain_xp(180)
        g.recall_or_cancel(locked)
        self.assertIsNotNone(g.inventory.slots[6])
        g.gain_xp(340)
        self.assertEqual((g.level, g.inventory.capacity), (4, 8))
        self.assertEqual(loads(g.snapshot())["xp"], 600)
        g.new_run()
        self.assertEqual((g.xp, g.inventory.capacity), (0, 5))

    def test_fighter_branches_move_and_refund(self):
        from game import BRANCH_RECTS
        from pickle import loads
        g = self.game()
        g.new_run()
        base = combine_elementals(ElementalInstance(1,0), ElementalInstance(2,0))
        g.inventory.slots[:2] = [base, base]
        g.click_slot(0)
        upgrade_branch(g, BRANCH_RECTS[0])
        pos = tuple(tile_center((3,2)))
        g.click(pos)
        upgrade_branch(g, BRANCH_RECTS[3])
        upgraded = g.inspection()[0]
        self.assertEqual(upgraded.spent, 60)
        self.assertGreater(upgraded.damage, base.damage)
        self.assertEqual(loads(g.snapshot())["defenses"][3,2].unit, upgraded)
        g.recall_or_cancel(pos)
        self.assertEqual(g.inventory.slots[0], upgraded)
        g.click_slot(1)
        upgrade_branch(g, BRANCH_RECTS[4])
        self.assertIn("75 G", g.tooltip_at(g.slot_rect(0).center).detail)
        g.click_slot(0)
        self.assertEqual(g.economy.gold, 135)
        self.assertEqual(g.inventory.slots[1], combine_elementals(base,base))
        g.economy.gold = 0
        upgrade_branch(g, BRANCH_RECTS[1])
        self.assertEqual(g.inventory.slots[1].spent, 0)
        g.economy.gold = 1000
        for rect in BRANCH_RECTS:
            for _ in range(3):
                upgrade_branch(g, rect)
        gold = g.economy.gold
        for rect in BRANCH_RECTS:
            upgrade_branch(g, rect)
        self.assertEqual(gold, g.economy.gold)
        self.assertEqual(g.inspection()[0].ranks, (3,3,3,2,2))
        g.draw()

    def test_all_hybrid_passives(self):
        import upgrades as up
        from game import Soldier, Defense, V
        from logic import EnemySpec
        g = self.game()
        g.new_run()
        self.assertEqual(len(up.PASSIVES), 21)
        seen = set()
        for a in range(7):
            for b in range(a+1,7):
                for left in range(3):
                    for right in range(3):
                        u = combine_elementals(ElementalInstance(a,left), ElementalInstance(b,right))
                        seen.add(u.passive.name)
                        self.assertLess(up.strength(u), up.strength(u.improved(3)))
                        self.assertLess(up.strength(u.improved(3)), up.strength(u.improved(3).improved(3)))
                        e = Enemy(EnemySpec("Цель",1000,10,3,0,1))
                        e.hp = 450
                        e.slow = e.burn = 1
                        other = Enemy(e.spec)
                        other.slow = 1
                        g.enemies = [e] if u.passive.condition == "alone" else [e,other]
                        guard = Soldier(V(), V(), hp=10)
                        g.defenses[3,2] = Defense((3,2), "barracks", soldier=guard)
                        g.throne.hp, g.throne.shield = 10, 0
                        g.resolve_hit(Projectile(e.pos.copy(), e, u, False, 0, passive_ready=True))
                        self.assertLess(e.hp,450)
                        if u.passive.action in ("radiance", "heal_all", "heal_one"):
                            self.assertGreater(guard.hp,10)
                        if u.passive.action in ("hit", "mud") and u.passive.target != "single":
                            self.assertLess(other.hp,1000)
                        if u.passive.action == "stun":
                            self.assertGreater(e.stun,0)
        self.assertEqual(len(seen),21)

    def test_knight_training_orders_and_revive(self):
        from game import RALLY, TRAIN, REVIVE, V
        from pickle import loads
        g = self.game()
        g.new_run()
        cell = (3, 2)
        deploy(g, BARRACKS, cell)
        deploy(g, BARRACKS, cell)
        house = g.defenses[cell]
        g.click(RALLY.center)
        g.click(tuple(tile_center((10,1))))
        self.assertIsNone(house.rally_point)
        g.click(tuple(tile_center((4,1))))
        self.assertEqual(house.rally_point, tile_center((4,1)))
        g.click(TRAIN[0].center)
        g.click(TRAIN[0].center)
        g.click(TRAIN[1].center)
        self.assertEqual((house.training, g.economy.gold), ({"shield"}, 20))
        g.economy.change(100)
        for button in TRAIN[1:]:
            g.click(button.center)
        self.assertEqual(g.economy.gold, 20)
        g.start_wave()
        g.tick()
        self.assertEqual(house.soldier.barrier, 28)
        self.assertEqual(house.reserve.soldier.barrier, 28)
        self.assertEqual(house.cooldown, 3.5)
        other = house.reserve.soldier
        house.soldier.hp = 0
        g.click(REVIVE[0].center)
        self.assertEqual((g.economy.gold, house.soldier.hp), (5,64))
        self.assertIs(other, house.reserve.soldier)
        house.soldier.hp = 0
        g.click(REVIVE[0].center)
        self.assertEqual(house.soldier.hp, 0)
        g.click(RALLY.center)
        g.click(tuple(tile_center((3,3))))
        self.assertEqual(house.rally_point, tile_center((3,3)))
        saved = loads(g.snapshot())["defenses"][cell]
        self.assertEqual(saved.rally_point, house.rally_point)
        self.assertEqual(saved.training, house.training)
        g.draw()

    def test_guard_taunt_counter_shield(self):
        from game import TRAIN, V
        from logic import EnemySpec
        g = self.game()
        g.new_run()
        deploy(g, BARRACKS, (3,2))
        for rect in TRAIN[:3]:
            g.click(rect.center)
        g.start_wave()
        g.tick()
        knight = g.defenses[3,2].soldier
        foe = Enemy(EnemySpec("Цель", 300,100,0,0,1), knight.rally-V(90,0))
        g.enemies.append(foe)
        g.enemy_visuals.track(foe)
        self.assertFalse(g.move_guards(.01))
        self.assertTrue(foe.taunted)
        foe.step(.1, False)
        self.assertAlmostEqual(foe.progress, 4.5)
        knight.pos = knight.rally.copy()
        foe.pos = knight.pos.copy()
        for _ in range(49):
            self.assertIn(foe,g.move_guards(1/60))
        self.assertAlmostEqual(foe.hp,300-22*49/60-14)
        self.assertEqual(knight.hp,64)
        self.assertAlmostEqual(knight.barrier,28-26*49/60)
        g.draw()

    def test_specialist_registry_and_defenses(self):
        import balance as cfg
        import enemy_abilities as foes
        from game import WAYPOINTS, V
        g = self.game()
        g.new_run()
        self.assertTrue(set(cfg.SPECIALISTS) <= set(g.art.enemy_images))
        deploy(g, MINE, cfg.ORE_CELLS[0])
        mine = g.inspected_mine()
        g.start_wave()
        def spawn(kind):
            foe = Enemy(cfg.specialist(kind,100))
            foes.run("spawn",g,foe,WAYPOINTS)
            g.enemies.append(foe)
            g.enemy_visuals.track(foe)
            return foe
        thief = spawn("thief")
        mine.stock = 3
        self.assertTrue(thief.step(20,False))
        foes.run("end",g,thief)
        self.assertEqual((thief.loot,mine.stock),(2,1))
        self.assertEqual(thief.route[-1],WAYPOINTS[0])
        before = g.economy.gold
        g.defeat_enemy(thief)
        self.assertEqual(g.economy.gold,before+2+thief.spec.reward)
        sabotage = spawn("saboteur")
        sabotage.pos = tile_center(cfg.ORE_CELLS[0])
        foes.run("tick",g,sabotage,.1)
        self.assertEqual(mine.disabled,cfg.SABOTAGE_SECONDS)
        mine.advance(1)
        self.assertEqual(mine.elapsed,0)
        healer = spawn("healer")
        shield = spawn("shielded")
        shield.hp -= 20
        foes.run("tick",g,healer,cfg.HEAL_PERIOD)
        self.assertGreater(shield.hp,shield.spec.hp-20)
        fire,water,air = (ElementalInstance(i,0) for i in (1,2,0))
        self.assertFalse(foes.can_hit(fire,shield))
        self.assertTrue(foes.can_hit(water,shield))
        flyer = spawn("flyer")
        self.assertEqual(flyer.route,(WAYPOINTS[0],WAYPOINTS[-1]))
        self.assertFalse(foes.can_hit(water,flyer))
        self.assertTrue(foes.can_hit(air,flyer))
        self.assertTrue(foes.can_hit(ElementalInstance(4,0),flyer))
        digger = spawn("digger")
        digger.progress = cfg.DIG_SPAN[0]
        foes.run("tick",g,digger,.1)
        self.assertFalse(foes.can_hit(air,digger))
        digger.progress = cfg.DIG_SPAN[1]
        foes.run("tick",g,digger,.1)
        self.assertTrue(foes.can_hit(air,digger))
        parent = spawn("splitter")
        parent.step(1,False)
        count = g.wave_total
        g.defeat_enemy(parent)
        kids = [e for e in g.enemies if e.spec.kind=="fragment"]
        self.assertEqual(len(kids),2)
        self.assertNotEqual(kids[0].pos,kids[1].pos)
        self.assertEqual(g.wave_total,count+2)
        g.draw()

    def test_thief_escapes_without_throne_damage(self):
        import balance as cfg
        g = self.game()
        g.new_run()
        g.start_wave()
        g.queue = [cfg.specialist("thief",100)]
        g.wave_total = 1
        hp, gold = g.throne.hp,g.economy.gold
        for _ in range(220):
            g.tick()
        self.assertTrue(g.enemies[0].returning)
        self.assertEqual(g.economy.gold,gold-cfg.STEAL_LIMIT)
        for _ in range(150):
            g.tick()
        self.assertEqual((g.throne.hp,g.escaped,g.kills),(hp,1,0))
        self.assertEqual(g.state,State.BUILD)

    def test_endless_mode_and_record(self):
        import endless as mode
        from game import arena
        from pickle import loads
        g = self.game()
        g.click(arena.ENDLESS.center)
        self.assertTrue(g.endless)
        for wave,kind in [(5,"warden"),(10,"titan"),(20,"dragon"),(30,"titan"),(40,"dragon")]:
            self.assertEqual(mode.boss(wave).kind,kind)
            self.assertIn(kind,g.art.enemy_images)
        self.assertIsNone(mode.boss(21))
        self.assertEqual(len(list(mode.roster(500))),mode.PACK_CAP+1)
        for i,w in enumerate((5,10,20)):
            g.wave=w-1
            g.start_wave()
            g.queue=[mode.boss(w)]
            for _ in range(24):
                g.tick()
            g.draw()
            g.leader().hp=0
            g.tick()
            self.assertTrue(g.reward_pending)
            self.assertIs(g.state,State.BUILD)
            self.assertTrue(loads(g.snapshot())["reward_pending"])
            g.start_wave()
            self.assertEqual(g.wave,w)
            g.draw()
            g.click(arena.CHOICES[i].center)
            self.assertFalse(g.reward_pending)
            g.click((100,300))
            g.update(.5)
        self.assertEqual((g.relics,g.throne.max_hp),(1,30))
        g.start_wave()
        self.assertEqual(g.wave,21)
        g.finish(False)
        self.assertEqual(load_record(self.record)["wave"],21)

    def test_boss_casts_and_interrupt(self):
        import endless as mode
        import enemy_abilities as foes
        from game import WAYPOINTS
        g = self.game()
        g.new_run(True)
        deploy(g,MINE,(0,4))
        deploy(g,SUMMON,(3,2))
        g.wave=19
        g.start_wave()
        boss=Enemy(mode.boss(20))
        g.enemies.append(boss)
        foes.run("spawn",g,boss,WAYPOINTS)
        foes.run("tick",g,boss,mode.FIRST_CAST)
        self.assertEqual(boss.casting,"summon")
        key(g,pg.K_q)
        self.assertFalse(boss.casting)
        self.assertEqual(g.interrupt_cd,mode.INTERRUPT_CD)
        foes.run("tick",g,boss,mode.RECOVERY[0])
        key(g,pg.K_q)
        self.assertTrue(boss.casting)
        foes.run("tick",g,boss,mode.CAST_TIME)
        self.assertTrue(boss.aura_left)
        boss.hp=boss.spec.hp*.6
        foes.run("tick",g,boss,mode.FIRST_CAST)
        self.assertEqual((boss.phase,boss.casting),(1,"ward"))
        foes.run("tick",g,boss,mode.CAST_TIME)
        self.assertIsNotNone(boss.immunity)
        boss.pos=tile_center((3,1))
        for ability in ("silence","drain","summon"):
            foes.run(ability,g,boss)
        self.assertEqual(g.defenses[3,2].disabled,mode.LOCK_TIME)
        self.assertEqual(g.defenses[0,4].mine.disabled,mode.LOCK_TIME)
        self.assertEqual(len(g.enemies),1+mode.MINIONS)
        boss.hp=boss.spec.hp*.25
        foes.run("tick",g,boss,mode.FIRST_CAST)
        self.assertEqual((boss.phase,boss.casting),(2,"leap"))
        foes.run("tick",g,boss,mode.CAST_TIME)
        self.assertEqual(boss.progress,mode.LEAP_DISTANCE)
        foes.run("heal_self",g,boss)
        self.assertGreater(boss.hp,boss.spec.hp*.25)
        g.draw()

    def test_perk_choices_and_free_summon(self):
        from game import cards
        from pickle import loads
        g=self.game()
        g.new_run()
        g.start_wave()
        g.end_wave()
        g.update(.6)
        before=g.perks.offers
        self.assertEqual(len(set(before)),3)
        self.assertEqual(loads(g.snapshot())["perks"].offers,before)
        g.economy.gold=14
        g.click(cards.ROLL.center)
        self.assertEqual((g.perks.offers,g.economy.gold),(before,14))
        g.economy.gold=15
        g.click(cards.ROLL.center)
        self.assertFalse(set(before)&set(g.perks.offers))
        self.assertEqual((g.perks.price,g.economy.gold),(25,0))
        g.perks.offers=("summon","mine","curse")
        g.update(.6)
        key(g,pg.K_1)
        key(g,pg.K_2)
        g.start_wave()
        self.assertEqual(g.wave,1)
        g.update(.4)
        self.assertEqual(g.perks.stacks,{"summon":1})
        g.inventory.slots[:5]=[ElementalInstance(1,0)]*5
        pick_first(g)
        self.assertTrue(g.perks.free)
        g.inventory.slots[0]=None
        pick_first(g)
        self.assertFalse(g.perks.free)
        self.assertIsNotNone(g.inventory.slots[0])
        self.assertEqual(g.economy.gold,0)
        g.start_wave()
        key(g,pg.K_p)
        frozen=g.spawn_in
        g.tick()
        self.assertEqual(g.spawn_in,frozen)
        key(g,pg.K_ESCAPE)
        g.tick()
        self.assertLess(g.spawn_in,frozen)
        g.new_run()
        self.assertFalse(g.perks.stacks)

    def test_perk_stacks_economy_and_exhaustion(self):
        import perks
        p=perks.Perks(Random(0))
        self.assertGreaterEqual(len(perks.CARDS),30)
        p.add("mine")
        self.assertEqual(sum(p.scaled("mine",3) for _ in range(4)),15)
        p.add("goldrush")
        p.add("mine")
        self.assertEqual(sum(p.scaled("mine",8) for _ in range(10)),140)
        for name,card in perks.CARDS.items():
            for _ in range(card.limit+1):
                p.add(name)
            self.assertEqual(p.stacks[name],card.limit)
        self.assertAlmostEqual(p.values["hybrid"],.44)
        self.assertAlmostEqual(p.values["return"],.85**2-1)
        self.assertLessEqual(p.values["enemy"],.35)
        self.assertEqual(p.scaled("gold",100),160)
        p.draw(True,True)
        self.assertEqual(set(p.offers),set(perks.RESERVES))
        g=self.game()
        g.new_run()
        g.perks=p
        g.perk_list=True
        g.draw()
        from game import cards
        for _ in range(9):
            g.click(cards.RIGHT.center)
            g.draw()
        self.assertEqual(g.perk_page,5)

    def test_perk_combat_modifiers(self):
        g=self.game()
        g.new_run()
        for name in ("xp","power1","speed2","shield","protect","curse","heal","tax"):
            g.perks.add(name)
        unit=combine_elementals(ElementalInstance(1,0),ElementalInstance(2,0))
        self.assertEqual(g.power(unit),round(unit.damage*1.45))
        self.assertAlmostEqual(g.interval(unit),unit.interval/1.1)
        deploy(g,BARRACKS,(3,2))
        g.start_wave()
        self.assertEqual(g.throne.shield,3)
        for _ in range(30):
            g.tick()
        self.assertEqual(g.defenses[3,2].soldier.barrier,12)
        self.assertEqual(g.enemies[0].curse_speed,.12)
        g.throne.hp=10
        g.end_wave()
        self.assertEqual((g.throne.hp,g.xp),(12,36))

    def test_summon_draft_and_cancel(self):
        from pickle import loads
        g=self.game()
        g.new_run()
        g.click(SUMMON.center)
        original=tuple(g.market.offers)
        self.assertEqual(len(set(original)),3)
        g.draw()
        key(g,pg.K_ESCAPE)
        g.click(SUMMON.center)
        self.assertEqual(tuple(g.market.offers),original)
        self.assertEqual(g.economy.gold,160)
        g.click(trade.ROLL.center)
        self.assertFalse(set(original)&set(g.market.offers))
        self.assertEqual(g.economy.gold,152)
        chosen=g.market.offers[2]
        self.assertEqual(loads(g.snapshot())["market"].offers[2],chosen)
        key(g,pg.K_3)
        self.assertEqual(g.inventory.slots[0],chosen)
        self.assertEqual(g.economy.gold,132)
        self.assertFalse(g.market.offers)

    def test_shop_and_contract(self):
        import market
        g=self.game()
        g.new_run()
        g.click(trade.TRADE.center)
        g.draw()
        for _ in range(2):
            g.click(trade.GOODS[1].center)
        self.assertEqual(g.economy.gold,118)
        g.click(trade.BACK.center)
        g.click(trade.CONTRACT.center)
        g.start_wave()
        spec=next(iter(wave_roster(1)))
        self.assertAlmostEqual(g.queue[-1].hp,spec.hp*1.3)
        self.assertAlmostEqual(g.queue[-1].speed,spec.speed*1.12)
        g.end_wave()
        self.assertEqual(g.economy.gold,118+11+27+market.bounty(1))
        self.assertFalse(g.market.contract or g.market.bought)
        self.assertEqual(market.interest(10000),18)

    def test_overdrive_and_spells(self):
        import market
        from game import V
        import balance as cfg
        g=self.game()
        g.new_run()
        deploy(g,MINE,cfg.ORE_CELLS[0])
        mine=g.inspected_mine()
        g.start_wave()
        key(g,pg.K_c)
        self.assertEqual(g.throne.shield,0)
        g.gain_xp(600)
        key(g,pg.K_c)
        key(g,pg.K_c)
        self.assertEqual(g.throne.shield,12)
        with patch.object(g.market.rng,"random",return_value=.99):
            g.overdrive(mine)
        self.assertEqual(mine.advance(5),6)
        self.assertEqual(mine.boost_left,15)
        g.enemies=[Enemy(cfg.specialist(k,100)) for k in ("saboteur","thief")]
        self.assertAlmostEqual(market.risk(g.enemies),.45)
        mine.boost_cd=mine.boost_left=0
        with patch.object(g.market.rng,"random",return_value=.3):
            g.overdrive(mine)
        self.assertEqual(mine.disabled,8)
        target=g.enemies[0].pos.copy()
        g.cast(1,target)
        self.assertEqual(g.enemies[0].stun,3)
        g.cast(0,target)
        g.pause()
        g.tick()
        self.assertEqual(g.market.fall,market.METEOR_FALL)
        g.pause()
        for _ in range(28):
            g.tick()
        self.assertIsNone(g.market.meteor)
        self.assertGreaterEqual(g.kills,2)

    def test_two_fronts_and_gates(self):
        from game import atlas_ui, stages
        g = self.game()
        self.assertGreaterEqual(len(stages.MAPS),3)
        for index,stage in enumerate(stages.MAPS):
            g.select_map(index)
            g.new_run()
            self.assertEqual(g.board.platforms,stage.slots)
            self.assertTrue(all(path[-1]==tile_center(stage.throne) for path in g.routes))
            if stage.gate:
                g.click(g.gate_button.center)
                self.assertEqual(g.gate,1)
            g.click(atlas_ui.PREVIEW.center)
            self.assertTrue(g.preview_open)
            g.click(atlas_ui.LAUNCH.center)
            for i in range(3):
                g.spawn_in = 0
                g.tick()
                lane = i%2 if stage.rule=="alternate" else g.gate
                self.assertEqual(g.enemies[-1].route,g.routes[lane])
            if stage.gate:
                g.click(g.gate_button.center)
                self.assertEqual(g.gate,1)

    def test_preview_matches_spawn_queue(self):
        from game import atlas_ui, stages
        g = self.game()
        for endless in (True,False):
            for modifier in stages.MUTATORS:
                g.new_run(endless)
                g.wave = 9
                g.modifier = modifier
                g.market.contract = True
                rng = g.map_rng.getstate()
                g.click(atlas_ui.PREVIEW.center)
                expected = tuple(g.wave_plan(10))
                self.assertTrue(any(spec.kind in stages.BOSS_KINDS for spec in expected))
                g.draw()
                g.click(atlas_ui.BACK.center)
                self.assertEqual(g.map_rng.getstate(),rng)
                g.start_wave()
                self.assertEqual(tuple(reversed(g.queue)),expected)

    def test_wave_modifiers(self):
        from game import stages, foes
        from types import SimpleNamespace
        g = self.game()
        g.new_run()
        spec = next(g.wave_plan(1))
        self.assertEqual(stages.apply(spec,g.stage,"armor").armor,spec.armor+stages.ARMOR)
        self.assertGreater(stages.apply(spec,g.stage,"fast").speed,spec.speed)
        g.modifier = "ward"
        g.start_wave()
        g.spawn_in = 0
        g.tick()
        actor = g.enemies[0]
        self.assertFalse(foes.can_hit(SimpleNamespace(element=stages.FIRE,partner=None),actor))
        g.modifier = "regen"
        actor.hp = 1
        g.update(1/60)
        self.assertAlmostEqual(actor.hp,1+actor.spec.hp*stages.REGEN/60)

    def test_disabled_upgrade_keeps_timer(self):
        from game import BRANCH_RECTS
        g=self.game()
        g.new_run()
        g.inventory.slots[0]=ElementalInstance(0,0,2)
        g.click_slot(0)
        cell=g.stage.slots[0]
        g.click_field(tuple(tile_center(cell)))
        d=g.defenses[cell]
        d.disabled=2.
        upgrade_branch(g, BRANCH_RECTS[0])
        self.assertEqual((d.unit.ranks[0],d.disabled),(1,2.))
        g.start_wave()
        g.tick()
        self.assertAlmostEqual(d.disabled,2.-1/60)
        self.assertEqual(d.shots,0)

    def test_thief_lost_target(self):
        import balance as cfg
        import enemy_abilities as foes
        g=self.game()
        g.new_run()
        deploy(g,MINE,g.stage.ore[0])
        thief=Enemy(cfg.specialist("thief",100))
        foes.run("spawn",g,thief,g.route)
        g.defenses.pop(thief.raid_cell)
        before=g.economy.gold
        self.assertTrue(thief.step(20,False))
        foes.run("end",g,thief)
        self.assertTrue(thief.returning)
        self.assertEqual((thief.loot,g.economy.gold),(0,before))
        self.assertTrue(thief.step(20,False))

    def test_boss_blocks_merge_and_cancels_old_drag(self):
        import endless
        g=self.game()
        g.new_run(True)
        pair=[ElementalInstance(i,0) for i in (1,2)]
        g.inventory.slots[:2]=pair
        g.event(pg.event.Event(pg.MOUSEBUTTONDOWN,pos=g.slot_rect(0).center,button=1))
        self.assertIsNotNone(g.ui.drag)
        g.wave=29
        g.start_wave()
        self.assertIsNone(g.ui.drag)
        g.enemies.append(Enemy(endless.boss(30)))
        drag_card(g,0,g.slot_rect(1).center)
        self.assertEqual(g.inventory.slots[:2],pair)
        self.assertFalse(g.collection.entries)

    def test_double_pause_and_resume(self):
        from game import SPEED
        g=self.game()
        g.new_run()
        deploy(g,MINE,g.stage.ore[0])
        mine=g.inspected_mine()
        g.click(SPEED.center)
        g.start_wave()
        for _ in range(30):
            g.tick()
        self.assertAlmostEqual(mine.elapsed,1.)
        for _ in range(3):
            g.pause()
            before=(mine.elapsed,g.spawn_in,g.enemies[0].pos.copy(),g.economy.gold)
            for _ in range(60):
                g.tick()
            self.assertEqual(before,(mine.elapsed,g.spawn_in,g.enemies[0].pos,g.economy.gold))
            g.pause()
            self.assertEqual(g.speed,2)
            g.tick()
        self.assertAlmostEqual(mine.elapsed,1.1)

    def test_guides_once(self):
        from tutorial import Guide,LESSONS
        path=self.record.with_name("tutorial.json")
        g=self.game()
        g.guide=Guide(path)
        g.new_run()
        g.click(MINE.center)
        g.tick()
        self.assertEqual(g.guide.active,"mine")
        for k in LESSONS:
            g.guide.enter(k)
            g.draw()
            g.guide.enter(None)
            g.guide.enter(k)
            self.assertIsNone(g.guide.active)
        self.assertEqual(Guide(path).seen,set(LESSONS))


    def step_wave(self, game):
        """Run a wave to completion without using wall-clock time."""
        key(game, pg.K_SPACE)
        self.assertIs(game.state, State.COMBAT)
        for _ in range(3600):
            game.update(1 / 60)
            if game.state is not State.COMBAT:
                break
        self.assertIsNot(game.state, State.COMBAT)
        if game.drafting():
            game.draw()
            key(game,pg.K_1)
            game.update(.5)
            self.assertFalse(game.drafting())

    def test_upgrade_on_full_board_and_independent_knights(self):
        from logic import HIGHLANDS
        game = self.game()
        key(game, pg.K_RETURN)
        cell = (5, 2)
        deploy(game, BARRACKS, cell)
        post = game.defenses[cell]
        for tile in HIGHLANDS:
            if tile != cell:
                game.board.place(tile)
        self.assertFalse(game.platform_space())
        self.assertTrue(game.mine_space())
        game.economy.gold = 54
        deploy(game, BARRACKS, cell)
        self.assertEqual((post.level, game.economy.gold), (1, 54))
        game.economy.gold = 110
        deploy(game, BARRACKS, cell)
        self.assertEqual((post.level, game.economy.gold), (2, 55))
        self.assertIs(game.defenses[cell], post)
        self.assertEqual(len(game.board.occupied), len(HIGHLANDS))
        game.click_field(tuple(tile_center(cell)))
        game.board.occupied.remove((1, 2))
        deploy(game, BARRACKS, cell)
        self.assertEqual((post.level, game.economy.gold), (2, 55))
        key(game, pg.K_SPACE)
        game.move_guards(.01)
        first, second = (p.soldier for p in post.posts)
        self.assertNotEqual(first.rally, second.rally)
        self.assertIsNotNone(game.garrison.knight)
        first.hp = 0
        second.hp = 45
        game.move_guards(3.)
        self.assertEqual(post.cooldown, 3.)
        self.assertEqual(post.reserve.soldier.hp, 45)
        game.draw()
        game.move_guards(3.)
        self.assertIsNot(first, post.soldier)
        self.assertIs(second, post.reserve.soldier)
        self.assertEqual(post.soldier.hp, 64)

    def test_two_barracks_and_guard_feedback(self):
        game = self.game()
        key(game, pg.K_RETURN)
        initial = game.economy.gold
        for cell in ((11, 7), (3, 2)):
            deploy(game, BARRACKS, cell)
        self.assertIsNotNone(game.garrison.house)
        self.assertEqual(len(game.garrison.sites), 2)
        self.assertEqual(game.economy.gold, initial - 110)
        self.assertEqual(game.inventory.slots, [None]*8)
        game.update(.25)
        game.draw()
        key(game, pg.K_SPACE)
        post = game.defenses[(3, 2)]
        for _ in range(900):
            game.update(1/60)
            if post.soldier and post.soldier.hp <= 0:
                break
        fallen = post.soldier
        self.assertLessEqual(fallen.hp, 0)
        self.assertGreater(game.defenses[(11, 7)].soldier.hp, 0)
        self.assertEqual(game.guard_status(post)[2], 0)
        key(game, pg.K_ESCAPE)
        before = game.garrison.clock, post.cooldown
        game.update(.5)
        self.assertEqual(before, (game.garrison.clock, post.cooldown))
        key(game, pg.K_ESCAPE)
        for _ in range(180):
            game.update(1/60)
        self.assertAlmostEqual(game.guard_status(post)[2], .5)
        game.draw()
        for _ in range(182):
            game.update(1/60)
        self.assertIsNot(post.soldier, fallen)
        game.new_run()
        self.assertFalse(game.garrison.sites)

    def test_ore_sites_and_upgrades(self):
        from balance import ORE_CELLS
        from game import MINE_UP
        from pickle import loads
        g = self.game()
        g.new_run()
        initial = g.economy.gold
        deploy(g, MINE, (3, 0))
        self.assertEqual(g.economy.gold, initial)
        self.assertFalse(g.defenses)
        g.click(tuple(tile_center(ORE_CELLS[0])))
        mine = g.inspected_mine()
        mine.advance(2.5)
        g.click(MINE_UP.center)
        self.assertEqual((mine.level, mine.elapsed, g.economy.gold), (2, 2, initial-45-68))
        g.click(MINE_UP.center)
        self.assertEqual(mine.level, 2)
        g.economy.change(300)
        g.click(MINE_UP.center)
        gold = g.economy.gold
        g.click(MINE_UP.center)
        self.assertEqual((mine.level, mine.elapsed, g.economy.gold), (3, 1.5, gold))
        for cell in ORE_CELLS[1:]:
            deploy(g, MINE, cell)
        self.assertFalse(g.board.occupied)
        self.assertFalse(g.mine_space())
        self.assertTrue(g.platform_space())
        g.start_wave()
        g.click(MINE_UP.center)
        self.assertEqual(g.inspected_mine().level, 1)
        for _ in range(100):
            g.tick()
        self.assertGreater(mine.earned, 0)
        self.assertEqual(g.inspected_mine().earned, 0)
        self.assertEqual(loads(g.snapshot())["defenses"][ORE_CELLS[0]].mine, mine)
        g.draw()

    def test_mine_modifiers(self):
        from mining import Mine
        m = Mine(disabled=2, boost_left=7, multiplier=2)
        self.assertEqual(m.advance(2), 0)
        self.assertEqual(m.elapsed, 0)
        m.advance(2.5)
        self.assertEqual(m.steal(8), 3)
        self.assertEqual(m.advance(2.5), 3)
        m.boost_left, m.multiplier = 5, 4
        self.assertEqual(m.advance(5), 6)
        self.assertEqual(m.advance(5), 3)

    def test_mine_feedback_tracks_each_clock_and_resets(self):
        game = self.game()
        key(game, pg.K_RETURN)
        initial = game.economy.gold
        cells = [(0, 4), (13, 2)]
        for cell in cells:
            deploy(game, MINE, cell)
        self.assertEqual(game.economy.gold, initial - 90)
        self.assertIsNotNone(game.mines.house)
        game.update(.25)
        game.draw()
        self.assertEqual(game.mine_time, 0)
        key(game, pg.K_SPACE)
        for _ in range(301):
            game.update(1/60)
        self.assertEqual(game.economy.gold, initial - 84)
        self.assertEqual(game.mines.earned, dict.fromkeys(cells, 3))
        game.draw()
        key(game, pg.K_ESCAPE)
        before = game.mine_time, game.mines.clock
        game.update(.5)
        self.assertEqual(before, (game.mine_time, game.mines.clock))
        game.new_run()
        self.assertFalse(game.mines.sites or game.mines.earned)

    def test_complete_campaign_relic_boss_and_persisted_record(self):
        game = self.game()
        game.draw()
        key(game, pg.K_RETURN)
        available = list(DEPLOY_ORDER)
        while game.state is State.BUILD:
            prepare_defenses(game, available)
            self.step_wave(game)
        self.assertTrue(game.victory)
        self.assertEqual((game.wave, game.relics, game.mine_count), (10, 1, 1))
        self.assertEqual(game.kills + game.escaped, 107 + game.extra_spawns)
        self.assertFalse(game.enemies)
        self.assertEqual(self.game().record, {"score": game.score, "wave": 10})
        game.draw()

    def test_pause_freezes_simulation_timers_and_render_is_safe(self):
        game = self.game()
        key(game, pg.K_RETURN)
        prepare_defenses(game, list(DEPLOY_ORDER))
        key(game, pg.K_SPACE)
        for _ in range(170):
            game.update(1 / 60)
        self.assertTrue(game.enemies)

        def snapshot():
            return ([(enemy.pos.copy(), enemy.hp) for enemy in game.enemies],
                    [(bolt.pos.copy(), bolt.target) for bolt in game.projectiles],
                    game.spawn_in, game.mine_time, game.throne.hp,
                    game.scenery_clock, game.throne_pulse, game.fighter_visuals.clock,
                    game.fighter_visuals.arrivals.copy(), game.fighter_visuals.strikes.copy(),
                        game.enemy_visuals.clock, game.combat_vfx.clock, game.ui.clock)

        before = snapshot()
        key(game, pg.K_ESCAPE)
        self.assertIs(game.state, State.PAUSE)
        for _ in range(120):
            game.update(1 / 60)
        game.draw()
        self.assertEqual(snapshot(), before)
        key(game, pg.K_ESCAPE)
        self.assertIs(game.state, State.COMBAT)
        game.update(1 / 60)
        self.assertNotEqual(snapshot(), before)

    def test_defeat_restart_and_missing_optional_assets(self):
        game = self.game(assets=self.record.parent)
        self.assertFalse(game.art.cells)
        game.draw()
        game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=PLAY.center))
        while game.state is State.BUILD:
            self.step_wave(game)
        self.assertIs(game.state, State.GAME_OVER)
        self.assertFalse(game.victory)
        self.assertEqual((game.throne.hp, load_record(self.record)["wave"]), (0, game.wave))
        game.draw()
        key(game, pg.K_RETURN)
        self.assertEqual((game.state, game.wave, game.throne.hp), (State.BUILD, 0, 24))
        self.assertFalse(game.defenses)

    def test_corrupt_record_recovery_and_independent_best_values(self):
        self.record.write_text("broken", encoding="utf-8")
        with self.assertLogs(level="WARNING"):
            self.assertEqual(load_record(self.record), {"score": 0, "wave": 0})
            save_record(self.record, 620, 5)
        save_record(self.record, 400, 7)
        self.assertEqual(load_record(self.record), {"score": 620, "wave": 7})

    def test_hybrid_hit_and_third_rank_ultimate(self):
        game = self.game()
        first = Enemy(next(iter(wave_roster(5))))
        neighbor = Enemy(first.spec)
        game.enemies = [first, neighbor]
        hybrid = combine_elementals(ElementalInstance(1, 1, 3), ElementalInstance(2, 0, 3))
        game.resolve_hit(Projectile(first.pos.copy(), first, hybrid, True, 0))
        self.assertLess(first.hp, first.spec.hp)
        self.assertGreater(first.burn, 0)
        self.assertEqual((first.slow, neighbor.slow), (3., 3.))
        self.assertEqual(neighbor.hp, neighbor.spec.hp)

    def test_enemy_feedback_uses_render_offsets_and_pays_gold_once(self):
        game = self.game()
        enemy = Enemy(next(iter(wave_roster(1))))
        game.enemies.append(enemy)
        visual = game.enemy_visuals
        state = visual.track(enemy)
        before = enemy.pos.copy()
        attacker = ElementalInstance(1, 0)
        game.resolve_hit(Projectile(enemy.pos + pg.Vector2(-20, 0), enemy, attacker, False, 0))
        self.assertEqual(enemy.pos, before)
        self.assertEqual(enemy.hp, enemy.spec.hp - attacker.damage)
        self.assertNotEqual(visual.pose(enemy)[0], before)
        visual.observe(enemy, 1 / 60)
        self.assertEqual(state.trailing_hp, enemy.spec.hp)
        visual.advance(.18)
        visual.observe(enemy, .18)
        self.assertLess(state.trailing_hp, enemy.spec.hp)
        self.assertGreater(state.trailing_hp, enemy.hp)
        gold = game.economy.gold
        enemy.hp = 0.
        game.defeat_enemy(enemy)
        self.assertNotIn(enemy, visual.motion)
        self.assertEqual(visual.coins.cursor, 1)
        self.assertEqual(game.economy.gold, gold + enemy.spec.reward)
        visual.advance(1.)
        self.assertEqual(game.economy.gold, gold + enemy.spec.reward)

    def test_field_tooltip_timing_and_edges(self):
        from game import START, PAUSE
        from interface_ui import Tooltip
        import theme
        game = self.game()
        key(game, pg.K_RETURN)
        with patch("pygame.mouse.get_pos", return_value=START.center):
            game.update(.01)
            game.update(.29)
            self.assertEqual(game.ui.tooltip_alpha(), 0)
            game.update(.03)
            self.assertGreater(game.ui.tooltip_alpha(), 0)
            game.draw()
        for rect in (START, PAUSE, MINE, SUMMON, BARRACKS, UPGRADE, game.slot_rect(7)):
            tip = game.tooltip_at(rect.center)
            box, _, _ = game.tooltip_layout(tip, rect.center, 255)
            self.assertFalse(box.colliderect(rect))
            self.assertTrue(self.screen.get_rect().contains(box))
        tip = Tooltip("test", "Элементаль"*7, "Сверхдлинноеописание"*8)
        for point in ((0,0), (WIDTH-1,0), (0,HEIGHT-1), (WIDTH-1,HEIGHT-1)):
            box, rows, _ = game.tooltip_layout(tip, point, 1)
            self.assertTrue(self.screen.get_rect().contains(box))
            self.assertTrue(all(row.get_width() <= box.w-2*theme.TOOLTIP_PAD for row in rows))

    def test_reward_labels_use_real_amounts_and_expire(self):
        import theme
        game = self.game()
        key(game, pg.K_RETURN)
        deploy(game, MINE, (0, 4))
        key(game, pg.K_SPACE)
        for _ in range(302):
            game.update(1/60)
        fx = game.enemy_visuals
        active = [n for n in fx.numbers.items if n.reward and fx.clock-n.start < theme.ENEMY_DAMAGE_NUMBER_SECONDS]
        self.assertEqual([n.damage for n in active], [3])
        enemy = game.enemies[0]
        game.defeat_enemy(enemy)
        self.assertEqual(fx.numbers.items[fx.numbers.cursor-1].damage, enemy.spec.reward)
        gold = game.economy.gold
        game.draw()
        fx.advance(1.)
        game.draw()
        self.assertEqual(gold, game.economy.gold)
        self.assertTrue(all(fx.clock-n.start >= theme.ENEMY_DAMAGE_NUMBER_SECONDS for n in fx.numbers.items))

    def test_combat_effects_follow_damage_radius_and_real_healing(self):
        game = self.game()
        species = next(iter(wave_roster(5)))
        target, inside, outside = (Enemy(species) for _ in range(3))
        inside.pos.x += 39
        outside.pos.x += 43
        game.enemies.extend((target, inside, outside))
        magic = ElementalInstance(4, 0)
        game.resolve_hit(Projectile(target.pos.copy(), target, magic, False, 0))
        self.assertAlmostEqual(inside.hp, species.hp - .48 * magic.damage)
        self.assertEqual(outside.hp, species.hp)
        self.assertTrue(any(ring.area and ring.radius == 42 for ring in game.combat_vfx.rings.items))

        light = ElementalInstance(5, 0)
        shot = Projectile(target.pos.copy(), target, light, False, 0, True)
        game.resolve_hit(shot)
        self.assertEqual(game.combat_vfx.heals.cursor, 0)
        game.throne.hurt(3)
        hp = game.throne.hp
        game.resolve_hit(shot)
        self.assertEqual(game.throne.hp, hp + 1)
        self.assertEqual(game.combat_vfx.heals.cursor, 1)

    def test_effect_quality_cycles_and_survives_a_new_run(self):
        game = self.game()
        key(game, pg.K_F3)
        self.assertEqual(game.combat_vfx.quality, "medium")
        key(game, pg.K_F3)
        key(game, pg.K_RETURN)
        self.assertEqual(game.combat_vfx.quality, "low")
        game.combat_vfx.shake(5.)
        self.assertEqual(game.combat_vfx.camera_offset(), (0, 0))
        key(game, pg.K_F3)
        self.assertEqual(game.combat_vfx.quality, "high")

    def test_card_preview_and_full_inventory_do_not_change_units(self):
        game = self.game(28)
        key(game, pg.K_RETURN)
        for _ in range(8):
            pick_first(game)
        game.update(.18)
        game.draw()
        original = game.inventory.slots.copy()
        pick_first(game)
        self.assertEqual(game.inventory.slots, original)
        game.selected_slot = 1
        self.assertEqual(game.merge_preview(4).stars, 2)
        self.assertIsNone(game.merge_preview(1))
        self.assertIsNotNone(game.merge_preview(0).partner)
        with patch("pygame.mouse.get_pos", return_value=tuple(tile_center((5, 4)))):
            game.draw()
        self.assertIn(original[1].radius, game.fighter_visuals.ranges)
        self.assertFalse(game.defenses)
        self.assertEqual(game.inventory.slots, original)

    def test_inventory_toast_timing_and_slot_hits(self):
        import theme
        game = self.game()
        key(game, pg.K_RETURN)
        game.inform("Казармы II уровня · теперь выходят два рыцаря")
        pose = game.ui.toast_pose
        self.assertEqual(pose(game.notice_time)[0], 0)
        game.update(theme.TOAST_IN)
        self.assertEqual(pose(game.notice_time), (255, 0))
        game.update(3.)
        self.assertEqual(pose(game.notice_time), (255, 0))
        game.update(theme.TOAST_OUT/2)
        self.assertTrue(0 < pose(game.notice_time)[0] < 255)
        game.update(theme.TOAST_OUT)
        self.assertEqual(pose(game.notice_time)[0], 0)
        for i in range(8):
            rect = game.slot_rect(i)
            with patch("pygame.mouse.get_pos", return_value=rect.center):
                game.update(.2)
                game.draw()
            self.assertEqual(game.slot_at(rect.topleft), i)
            self.assertEqual(game.slot_at((rect.right-1, rect.bottom-1)), i)
            self.assertIsNone(game.slot_at((rect.right, rect.centery)))
            self.assertEqual(game.slot_rect(i), rect)

    def test_drag_deploy_merge_and_invalid_drop(self):
        game = self.game()
        key(game, pg.K_RETURN)
        first = ElementalInstance(1, 0)
        second = ElementalInstance(2, 0)
        game.inventory.slots[:2] = [first, second]
        gold = game.economy.gold
        drag_card(game, 0, tuple(tile_center((1, 1))))
        self.assertEqual(game.inventory.slots[:2], [first, second])
        self.assertFalse(game.defenses)
        drag_card(game, 0, game.slot_rect(2).center)
        self.assertIs(game.inventory.slots[2], first)
        self.assertIsNone(game.inventory.slots[0])
        drag_card(game, 2, game.slot_rect(1).center)
        self.assertEqual(game.inventory.slots[2].name, "Паровой Алхимик")
        self.assertIsNone(game.inventory.slots[1])
        drag_card(game, 2, tuple(tile_center((3, 0))))
        self.assertIsNone(game.inventory.slots[2])
        self.assertEqual(game.defenses[3, 0].unit.name, "Паровой Алхимик")
        self.assertEqual(game.economy.gold, gold)

    def test_inspector_switch_and_health_ease(self):
        import theme
        game = self.game()
        key(game, pg.K_RETURN)
        game.update(.5)
        pick_first(game)
        game.update(.01)
        game.update(theme.INSPECTOR_SWAP_SECONDS / 3)
        alpha, shift = game.ui.inspector_pose()
        self.assertTrue(0 < alpha < 255 and shift > 0)
        game.draw()
        game.throne.hurt(6)
        game.update(.01)
        self.assertTrue(.75 < game.ui.health["throne"] < 1.)
        game.update(1.)
        self.assertEqual(game.ui.inspector_pose(), (255, 0))
        self.assertEqual(game.ui.health["throne"], .75)
        game.click(UPGRADE.center)
        self.assertEqual(game.throne.level, 2)

    def test_inspector_copy_fits_all_species_and_hybrids(self):
        from logic import EFFECT_NAMES, ULTIMATES
        game = self.game()
        base = [ElementalInstance(i, j) for i in range(7) for j in range(3)]
        for unit in base + [combine_elementals(a,b) for a in base for b in base if a.element < b.element]:
            self.assertLessEqual(len(game.wrapped_lines(unit.name, 15, 201, "title")), 2)
            effects = " + ".join(EFFECT_NAMES[k] for k in unit.effects)
            self.assertLessEqual(game.inspector_text(effects, 336), 381)
            self.assertLessEqual(game.inspector_text(ULTIMATES[unit.role], 412), 469)

    def test_controls_focus_and_wave_states(self):
        from game import START
        game = self.game()
        key(game, pg.K_RETURN)
        self.assertEqual(SUMMON.size, MINE.size)
        self.assertEqual(BARRACKS.size, UPGRADE.size)
        self.assertEqual(game.wave_button_state(), "ready")
        key(game, pg.K_TAB)
        self.assertEqual(game.ui.focus, SUMMON)
        before = game.economy.gold
        key(game, pg.K_RETURN)
        self.assertEqual(game.window,"draft")
        key(game,pg.K_1)
        self.assertEqual(game.economy.gold, before-20)
        game.economy.gold = 0
        key(game, pg.K_TAB)
        self.assertEqual(game.ui.focus, START)
        game.event(pg.event.Event(pg.KEYDOWN, key=pg.K_TAB, mod=pg.KMOD_SHIFT))
        self.assertNotEqual(game.ui.focus, START)
        key(game, pg.K_TAB)
        key(game, pg.K_RETURN)
        self.assertEqual(game.wave_button_state(), "waiting")
        game.update(.33)
        self.assertEqual(game.wave_button_state(), "combat")
        self.assertEqual(game.wave_resolved(), 0)
        game.draw()

    def test_button_easing_reverses_without_jump(self):
        from interface_ui import ButtonMotion
        import theme
        idle = (theme.BUTTON_FILL, theme.TEXT, theme.LINE, 0., 0.)
        down = (theme.UI_BUTTON_DOWN, theme.TEXT, theme.MINT, 1., 1.)
        state = ButtonMotion(idle, 0.)
        state.sample(down, 0.)
        mid = theme.BUTTON_DURATION/2
        before = state.sample(down, mid)
        self.assertTrue(0 < before[3] < 1)
        self.assertEqual(before, state.sample(idle, mid))
        self.assertEqual(state.sample(idle, 1.), idle)

    def test_responsive_layout_input_and_long_values(self):
        import theme
        from viewport import Presenter, project
        from game import START, PAUSE, SOUND_DONE
        game = self.game()
        key(game, pg.K_RETURN)
        for size in [(1280,720), (1920,1080), (2560,1440)]:
            view = Presenter(game, pg.Surface(size).convert())
            for i, scale in enumerate(theme.UI_SCALES):
                game.new_run()
                game.set_scale_index(i)
                view.refresh()
                layout = view.layout
                self.assertEqual(layout.percent, scale)
                for src, dst in layout.regions:
                    self.assertTrue(layout.window.contains(dst))
                    self.assertGreaterEqual(layout.min_type*dst.h/src.h, 13)
                    for other, box in layout.regions:
                        if src != other:
                            self.assertFalse(dst.colliderect(box))
                for rect in (START, SUMMON, MINE, BARRACKS, UPGRADE, PAUSE):
                    self.assertTrue(rect.collidepoint(layout.logical(layout.physical(rect.center),game)))
                for idx in range(8):
                    point = layout.physical(game.slot_rect(idx).center)
                    self.assertEqual(game.slot_at(layout.logical(point,game)),idx)
                def pointer(kind, point):
                    view.event(pg.event.Event(kind,button=1,pos=layout.physical(point)))
                pointer(pg.MOUSEBUTTONDOWN, SUMMON.center)
                pointer(pg.MOUSEBUTTONDOWN, trade.DRAFT[0].center)
                pointer(pg.MOUSEBUTTONDOWN, game.slot_rect(0).center)
                pointer(pg.MOUSEMOTION, tuple(tile_center((3,2))))
                pointer(pg.MOUSEBUTTONUP, tuple(tile_center((3,2))))
                self.assertIn((3,2), game.defenses)
                game.economy.gold = 9999
                game.score = 999999
                game.inventory.slots[0] = combine_elementals(ElementalInstance(0,1), ElementalInstance(4,1))
                game.click_slot(0)
                game.update(1.5)
                view.draw()
                pointer(pg.MOUSEBUTTONDOWN, PAUSE.center)
                self.assertIs(game.state, State.PAUSE)
                game.open_volume()
                src,dst = layout.regions_for(game)[0]
                self.assertTrue(layout.window.contains(dst))
                self.assertTrue(SOUND_DONE.collidepoint(layout.logical(project(SOUND_DONE.center,src,dst),game)))
                game.close_volume()

    def test_ui_scale_mouse_keys_and_restore(self):
        from game import SOUND_DONE
        settings = self.record.parent/"settings.json"
        game = Game(self.screen, ASSETS, {}, lambda *_: {}, audio_settings_path=settings)
        game.open_volume()
        slider = SOUND_SLIDERS["scale"]
        game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=slider.midleft))
        game.event(pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=slider.midleft))
        self.assertEqual(game.audio.ui_scale, 90)
        key(game,pg.K_RIGHT)
        self.assertEqual(game.audio.ui_scale, 100)
        key(game,pg.K_END)
        game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=SOUND_DONE.center))
        self.assertFalse(game.volume_open)
        self.assertEqual(AudioBus(ASSETS,settings).ui_scale,115)
        self.assertEqual(load_volume(settings),DEFAULT_VOLUME)

    def test_hud_fixed_columns_pulses_and_pause(self):
        from game import PAUSE
        import theme
        game = self.game()
        key(game, pg.K_RETURN)
        font = game.font(theme.TYPE_HUD, "metric")
        self.assertEqual(len({font.size(str(i))[0] for i in range(10)}), 1)
        for i, value in enumerate(("36/36", "9999 G", "20", "10/10", "999999")):
            width = theme.HUD_COLUMNS[i+1]-theme.HUD_COLUMNS[i]-theme.HUD_VALUE_OFFSET
            self.assertLess(font.size(value)[0], width)
        game.economy.gold = 9999
        game.score = 999999
        game.update(.05)
        game.update(.1)
        self.assertGreater(game.ui.hud_pulse("score"), 0)
        self.assertGreater(game.ui.hud_pulse("gold"), 0)
        self.assertEqual(game.ui.hud_pulse("wave"), 0)
        self.assertTrue(0 < game.ui.score < game.score)
        game.click(PAUSE.center)
        self.assertIs(game.state, State.PAUSE)
        frozen = game.ui.clock, game.ui.gold, game.ui.score
        game.update(.5)
        self.assertEqual(frozen, (game.ui.clock, game.ui.gold, game.ui.score))
        key(game, pg.K_ESCAPE)
        self.assertIs(game.state, State.BUILD)
        game.update(2.)
        self.assertEqual(game.ui.hud_pulse("score"), 0)
        self.assertEqual((game.ui.score, game.ui.gold), (999999, 9999))
        game.draw()

    def test_animated_gold_warning_and_wave_announcement(self):
        game = self.game()
        key(game, pg.K_RETURN)
        pick_first(game)
        game.update(1 / 60)
        self.assertGreater(game.ui.gold, game.economy.gold)
        game.economy.gold = 0
        pick_first(game)
        self.assertGreater(game.ui.flash_amount("summon"), 0.)
        self.assertGreater(game.ui.flash_amount("gold"), 0.)
        key(game, pg.K_SPACE)
        self.assertEqual(game.ui.announced_wave, 1)
        self.assertEqual(game.wave_fraction(), 0.)
        game.update(.18)
        self.assertGreater(game.ui.banner_pose()[0], 0)
        game.draw()

    def test_sound_panel_keeps_its_screen_and_saves_independent_volumes(self):
        settings = self.record.parent / "audio_settings.json"
        game = Game(self.screen, ASSETS, load_record(self.record),
                    lambda score, wave: save_record(self.record, score, wave),
                    audio_settings_path=settings)
        game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=SOUND_MENU.center))
        self.assertTrue(game.volume_open)
        key(game, pg.K_LEFT)
        slider = SOUND_SLIDERS["effects"]
        point = slider.center
        game.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=point))
        game.event(pg.event.Event(pg.MOUSEMOTION, pos=(slider.right + 20, point[1])))
        game.event(pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=(slider.right + 20, point[1])))
        self.assertEqual(game.audio.volume, {"music": DEFAULT_VOLUME["music"] - 5, "effects": 100})
        self.assertEqual(load_volume(settings), game.audio.volume)
        game.draw()
        key(game, pg.K_ESCAPE)
        self.assertFalse(game.volume_open)
        self.assertIs(game.state, State.MENU)
        key(game, pg.K_RETURN)
        key(game, pg.K_ESCAPE)
        game.click(SOUND_PAUSE.center)
        self.assertTrue(game.volume_open)
        key(game, pg.K_ESCAPE)
        self.assertFalse(game.volume_open)
        self.assertIs(game.state, State.PAUSE)


class AudioMixerTests(unittest.TestCase):
    """Verify the actual sound bank through a virtual SDL mixer."""

    def test_all_battle_cues_and_the_independent_music_channel(self):
        with patch.dict(os.environ, {"SDL_AUDIODRIVER": "dummy"}):
            pg.mixer.init()
            try:
                bus = AudioBus(ASSETS)
                self.assertTrue(set(SOUND_KEYS).issubset(bus.sounds))
                self.assertTrue(bus.music.get_busy())
                self.assertIsNot(bus.sounds["victory"], bus.sounds["defeat"])
                bus.set_volume("music", 0)
                self.assertEqual(bus.music.get_volume(), 0)
                self.assertGreater(bus.sounds["impact"].get_volume(), 0)
                bus.play("merge", preview=True)
                self.assertTrue(bus.priority.get_busy())
                bus.transition(paused=True)
                self.assertEqual(bus.sounds["merge"].get_num_channels(),0)
                bus.transition()
                self.assertTrue(bus.music.get_busy())
                bus.play("merge",preview=True)
                bus.transition()
                self.assertEqual(bus.sounds["merge"].get_num_channels(),0)
                bus.set_volume("music", 60)
                bus.set_volume("effects", 0)
                self.assertGreater(bus.music.get_volume(), .5)
                self.assertEqual(bus.sounds["impact"].get_volume(), 0)
            finally:
                pg.mixer.quit()


class StartupTests(unittest.TestCase):
    """Verify the actual entry point with optional resources unavailable."""

    def test_main_loop_starts_without_assets_audio_or_valid_record(self):
        class StartAndQuit(Game):
            """Request exit once the first main-loop frame is ready."""

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.assert_fallbacks()
                pg.event.post(pg.event.Event(pg.QUIT))

            def assert_fallbacks(self):
                if self.record != {"score": 0, "wave": 0} or self.art.cells or self.sounds:
                    raise AssertionError("Startup failed to use fallback resources")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "highscore.json").write_text("broken", encoding="utf-8")
            with (
                patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}),
                patch("main.ROOT", root),
                patch("main.Game", StartAndQuit),
                patch("main.logging.basicConfig"),
                patch("main.pygame.mixer.init", side_effect=pg.error("No audio device")),
                self.assertLogs(level="INFO") as logs,
            ):
                self.assertEqual(main(), 0)
            self.assertTrue(any("Audio unavailable" in message for message in logs.output))
            self.assertTrue(any("Cannot read high score" in message for message in logs.output))


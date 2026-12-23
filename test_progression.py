"""Regression checks for the inspector, sales and cross-run progress."""
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from unittest.mock import patch

import pygame as pg

import balance as cfg
import game as app
from game import Game, State, Enemy, Defense, Soldier, Projectile, V, tile_center
from logic import ElementalInstance as Unit, combine_elementals
import progression_ui as ui
import upgrades as up
import runes

ROOT=Path(__file__).resolve().parent


class ProgressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env=patch.dict(os.environ,{"SDL_VIDEODRIVER":"dummy","SDL_AUDIODRIVER":"dummy"})
        cls.env.start()
        pg.init()
        cls.screen=pg.display.set_mode((app.WIDTH,app.HEIGHT))

    @classmethod
    def tearDownClass(cls):
        pg.quit()
        cls.env.stop()

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def game(self):
        rec=dict(score=0,wave=0)
        g=Game(self.screen,ROOT/'assets',rec,lambda *_:rec,Random(42),
               codex_path=self.folder/'codex.json',audio_settings_path=self.folder/'audio_settings.json')
        g.new_run(seed=8)
        return g

    def test_choice_and_single_star_combat(self):
        g=self.game()
        u=Unit(2,1)
        self.assertEqual((u.level,u.ceiling,u.guard_heal),(0,9,7))
        g.inventory.slots[0]=u
        g.click_slot(0)
        cell=(3,2)
        g.click_field(tuple(tile_center(cell)))
        g.start_wave()
        t=g.defenses[cell]
        t.cooldown=.36
        g.click(ui.BRANCHES[2].center)
        self.assertEqual(t.unit,u)
        g.click(ui.BUY.center)
        self.assertAlmostEqual(t.cooldown/t.unit.interval,.36/u.interval)
        g.click(ui.BRANCHES[0].center)
        g.click(ui.BUY.center)
        g.click(ui.BUY.center)
        old=g.economy.gold
        self.assertTrue(g.workshop.pending)
        g.tick()
        self.assertEqual(g.queue and t.unit.level,2)
        self.assertEqual(g.economy.gold,old)
        g.event(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE))
        self.assertFalse(g.workshop.pending)
        self.assertEqual(g.economy.gold,old)
        g.click(ui.BUY.center)
        g.click(ui.CHOICES[1].center)
        self.assertEqual(t.unit.guard_heal,8)
        self.assertEqual(t.unit.rune,1)
        self.assertEqual(g.economy.gold,old-45)
        g.pause()
        g.click(ui.BUY.center)
        self.assertEqual(t.unit.level,3)

    def test_all_rank_paths_and_recipe_resets(self):
        for k in runes.RUNES:
            unit=Unit(k[0],0,partner=(k[1],0) if len(k)>1 else None,third=(k[2],0) if len(k)>2 else None)
            old=unit
            for branch in range(unit.branches):
                while unit.price(branch) is not None:
                    if unit.needs_choice:
                        self.assertIsNone(unit.improved(branch))
                    unit=unit.improved(branch,1 if unit.needs_choice else None)
                self.assertIsNone(unit.improved(branch))
            self.assertEqual((unit.mastery,unit.rune),(1,1))
            self.assertEqual(unit.level,unit.ceiling)
            self.assertEqual(unit.spent,645 if unit.partner else 430)
            self.assertEqual(combine_elementals(unit,old),replace(old,stars=2))
        self.assertEqual(Unit(4,0).improved(1).splash_radius,44)

    def test_every_rune_has_a_real_recipient(self):
        g=self.game()
        self.assertEqual(set(runes.RUNES),{(i,) for i in range(7)}|set(up.PASSIVES)|set(up.TRIPLES))
        hits=0
        for k,options in runes.RUNES.items():
            for choice,r in enumerate(options):
                with self.subTest(name=r.name):
                    unit=Unit(k[0],0,partner=(k[1],0) if len(k)>1 else None,
                              third=(k[2],0) if len(k)>2 else None,rune=choice)
                    spec=cfg.EnemySpec("Проверка",1000,100,4,0,1,'boss' if r.condition=='boss' else 'normal')
                    other=replace(spec,kind='normal')
                    origin=V(100,180)
                    target=Enemy(spec,V(220,180),progress=100)
                    target.hp=0 if r.condition=='killed' else 250
                    target.stun=.05
                    target.burn=target.slow=.05
                    nearby=[Enemy(other,V(210+i*3,180),progress=20+i) for i in range(4)]
                    for e in nearby:
                        e.slow=e.burn=e.stun=.05
                        e.hp=500
                        e.airborne=r.target in ('flyer','hot_flyer')
                    g.enemies=[target]+([] if r.condition=='alone' else nearby)
                    ally=Soldier(V(220,180),V(218,180),hp=cfg.GUARD_HP if r.condition=='healthy' else 12,
                                 target=None if r.target=='free' else target)
                    g.defenses={(3,2):Defense((3,2),'barracks',soldier=ally)}
                    g.throne.hp=1 if r.condition=='danger_hp' else g.throne.max_hp
                    g.throne.shield=int(r.condition=='wall')
                    p=Projectile(target.pos.copy(),target,unit,False,0,rune_origin=origin)
                    def values():
                        return (ally.hp,ally.barrier,[(e.hp,e.burn_power,e.slow,e.stun) for e in g.enemies])
                    old=values()
                    runes.trigger(g,p,app.GOLD,1000,0,ally)
                    self.assertNotEqual(old,values(),r.name)
                    self.assertAlmostEqual(r.power(1),r.value*1.25)
                    self.assertLessEqual(len(g.wrapped_lines(r.text(1),15,279)),4)
                    hits+=1
        self.assertEqual(hits,62)

    def test_snapshot_at_shot_and_recall(self):
        g=self.game()
        unit=replace(Unit(0,0),ranks=(1,1,1,0,0),rune=0,spent=75)
        g.inventory.slots[0]=unit
        g.click_slot(0)
        pos=tile_center((3,2))
        g.click_field(pos)
        g.recall_or_cancel(pos)
        self.assertIs(g.inventory.slots[0],unit)
        g.click_slot(0)
        g.click_field(pos)
        t=g.defenses[3,2]
        t.shots=5
        e=Enemy(cfg.EnemySpec("Цель",1000,1,0,0,1),pos+V(90,0))
        g.enemies=[e]
        g.fire_towers(0)
        p=g.projectiles[-1]
        self.assertEqual(p.rune_origin,pos)
        g.click(ui.BRANCHES[0].center)
        g.click(ui.BUY.center)
        self.assertNotEqual(t.unit,p.unit)
        self.assertIs(p.unit,unit)
        self.assertAlmostEqual(unit.interval,t.unit.interval)

    def test_paid_history_and_locks(self):
        from sales import BIN,YES
        from game import trade
        g=self.game()
        g.perks.free=True
        for idx in (0,1):
            g.open_market('draft')
            g.market.offers[0]=Unit(idx,0)
            g.market_click(trade.DRAFT[0].center,pointer=False)
            self.assertEqual(g.inventory.slots[idx].paid,idx*20)
            g.click(BIN.center)
            self.assertFalse(g.sales.pending)
            self.assertIsNotNone(g.inventory.slots[idx])
        g.click_slot(0)
        u=g.inventory.slots[1]
        self.assertEqual((u.paid,u.resale),(20,12))
        g.click(ui.BUY.center)
        g.click(BIN.center)
        self.assertFalse(g.sales.pending)
        cell=tile_center((3,2))
        g.click_field(cell)
        g.click(BIN.center)
        self.assertFalse(g.sales.pending)
        for _ in range(70): g.tick()
        g.click(BIN.center)
        self.assertIsNotNone(g.sales.pending)
        g.click(YES.center)
        self.assertEqual(g.economy.gold,cfg.START_GOLD-20-25+27)
        self.assertNotIn((3,2),g.defenses)
        self.assertNotIn((3,2),g.board.occupied)

    def test_total_returns_and_stale_sale(self):
        import sales
        g=self.game()
        g.inventory.slots[:2]=[Unit(0,1,paid=20).improved(0),Unit(1,0,paid=20).improved(1)]
        g.economy.gold=0
        g.click_slot(0)
        g.click_slot(1)
        u=g.inventory.slots[0]
        self.assertEqual((u.paid,u.spent,u.resale,g.economy.gold),(40,0,24,33))
        g.speed=2
        for _ in range(32):g.tick()
        g.sales.request(g,0)
        g.inventory.slots[0]=replace(u)
        g.click(sales.YES.center)
        self.assertEqual(g.economy.gold,33)
        self.assertIsNotNone(g.inventory.slots[0])
        g.sales.request(g,0)
        g.click(sales.YES.center)
        g.click(sales.YES.center)
        self.assertEqual(g.economy.gold,57)
        self.assertIsNone(g.inventory.slots[0])
        for count in range(13):
            for price in (0,20,75,430,645):
                u=Unit(1,0,paid=20*count,spent=price)
                self.assertLessEqual(u.resale,u.invested)
                self.assertEqual(u.resale,(count*20+price)*60//100)

    def test_zero_sale_delete_full_inventory_and_blocked_combat(self):
        import sales
        g=self.game()
        g.inventory.slots[0]=Unit(0,0)
        g.click_slot(0)
        delete=pg.event.Event(pg.KEYDOWN,key=pg.K_DELETE)
        g.event(delete)
        self.assertEqual(g.sales.pending.amount,0)
        g.click(sales.NO.center)
        g.click_field(tile_center((3,2)))
        g.inventory.slots[:5]=[Unit(1,0,paid=20) for _ in range(5)]
        self.assertTrue(g.inventory.full)
        g.event(delete)
        g.click(sales.YES.center)
        self.assertTrue(g.inventory.full)
        self.assertNotIn((3,2),g.defenses)
        self.assertEqual(g.economy.gold,cfg.START_GOLD)
        g.click_slot(0)
        g.event(delete)
        g.event(delete)
        self.assertEqual(g.economy.gold,cfg.START_GOLD+12)
        g.click_slot(1)
        g.start_wave()
        g.click(g.slot_rect(1).center)
        g.event(delete)
        g.click(sales.SELL.center)
        g.click(sales.BIN.center)
        g.pause()
        g.event(delete)
        self.assertIsNotNone(g.inventory.slots[1])
        self.assertEqual(g.economy.gold,cfg.START_GOLD+12)

    def test_field_drag_drop_and_settings(self):
        import sales
        g=self.game()
        g.inventory.slots[0]=Unit(0,0,paid=20).improved(1)
        g.click_slot(0)
        origin=tuple(tile_center((3,2)))
        g.click_field(origin)
        for end in ((sales.BIN.x-1,sales.BIN.centery),sales.BIN.center):
            g.event(pg.event.Event(pg.MOUSEBUTTONDOWN,pos=origin,button=1))
            g.event(pg.event.Event(pg.MOUSEMOTION,pos=end))
            g.draw()
            g.event(pg.event.Event(pg.MOUSEBUTTONUP,pos=end,button=1))
            self.assertEqual(bool(g.sales.pending),end==sales.BIN.center)
            self.assertIn((3,2),g.defenses)
        g.click(sales.NO.center)
        g.pause()
        g.open_volume()
        g.event(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=sales.OPTION.center))
        g.close_volume()
        g.pause()
        self.assertTrue(g.audio.skip_sale_confirmation)
        self.assertTrue(self.game().audio.skip_sale_confirmation)
        g.click(sales.SELL.center)
        self.assertIsNone(g.sales.pending)
        self.assertNotIn((3,2),g.defenses)
        self.assertEqual(g.economy.gold,cfg.START_GOLD+24)
        g.draw()


    def test_buildings_guards_and_spells_emit_achievements(self):
        g=self.game()
        stats=g.achievements.items
        g.economy.change(2000)
        for cell in g.stage.ore[:3]:
            g.click(app.MINE.center)
            g.click(tuple(tile_center(cell)))
        for _ in range(2):
            g.click(app.MINE_UP.center)
        self.assertEqual((stats['depth'].value,stats['veins'].value),(3,3))
        cell=(3,2)
        for _ in range(2):
            g.click(app.BARRACKS.center)
            g.click(tuple(tile_center(cell)))
        for rect in app.TRAIN:
            g.click(rect.center)
        self.assertEqual((stats['garrison'].value,stats['training'].value),(1,4))
        g.start_wave()
        g.tick()
        self.assertTrue(stats['together'].dates)
        self.assertEqual(stats['revive'].value,0)
        house=g.defenses[cell]
        house.soldier.hp=0
        g.click(app.REVIVE[0].center)
        self.assertEqual((stats['revive'].value,stats['rescue'].value),(1,1))
        point=V(400,290)
        target=cfg.EnemySpec("Цель",10,1,0,0,1)
        g.enemies=[Enemy(target,point+V(i,0)) for i in range(5)]
        g.spell_effect(1,point)
        self.assertTrue(stats['ice'].dates)
        g.spell_effect(0,point)
        self.assertTrue(stats['meteor'].dates)
        self.assertEqual(g.kills,5)
        self.assertEqual(stats['hunter'].value,g.kills)

    def test_toast_stops_and_resumes_actual_combat(self):
        import achievements_ui as album
        g=self.game()
        g.speed=2
        g.start_wave()
        g.economy.change(100)
        for _ in range(35): g.tick()
        self.assertEqual(g.album.toast,('gold',1))
        self.assertTrue(g.enemies)
        g.click(album.TOAST.center)
        self.assertEqual(g.album.detail,'gold')
        before=g.anim.epoch,g.enemies[0].progress,g.spawn_in,g.economy.gold
        for _ in range(50): g.tick()
        g.draw()
        self.assertEqual((g.anim.epoch,g.enemies[0].progress,g.spawn_in,g.economy.gold),before)
        g.click(album.CLOSE.center)
        g.tick()
        self.assertEqual(g.state,State.COMBAT)
        self.assertGreater(g.enemies[0].progress,before[1])
        self.assertEqual(g.speed,2)


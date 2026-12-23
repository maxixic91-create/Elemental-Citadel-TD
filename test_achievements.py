"""Contract tests for all counters, tiers, per-run constraints and recovery."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from achievements import Achievements, RULES, BY_ID
from game import Defense
from logic import ElementalInstance as Unit, combine_elementals
from systems import Events
from upgrades import PASSIVES, TRIPLES


class AchievementTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile=Path(folder.name)/'achievements.json'
        self.a=Achievements(self.profile)
        self.new()

    def new(self):
        events=Events()
        self.a.attach(events)
        self.emit=events.emit

    def assertLocked(self,*keys):
        for key in keys:
            self.assertEqual(self.a.items[key].dates,[],key)

    def test_all_48_and_all_medals(self):
        a=self.a
        ev=self.emit
        ev('onWaveStart',wave=1,gold=0)
        ev('onGuardContact')
        ev('onWaveEnd',wave=1,hp=24,interest=18,contract=True)
        self.assertEqual([x[0] for x in a.queue],['watch','interest','contract','alive','broke'])
        for i in range(2,11):
            ev('onWaveStart',wave=i,gold=20)
            ev('onCombatSpeed',speed=2)
            ev('onWaveEnd',wave=i,hp=24,interest=0,contract=True)
        ev('onVictory',map='01-pass')
        self.new()
        self.emit('onWaveStart',wave=10,gold=20)
        self.emit('onThroneLoss')
        self.emit('onWaveEnd',wave=10,hp=1,interest=0,contract=False)
        self.emit('onVictory',map='02-fronts')
        self.new()
        self.emit('onVictory',map='03-gates')
        self.new()
        ev=self.emit
        for i in range(1,41):
            ev('onWaveStart',wave=i,gold=200)
            ev('onWaveEnd',wave=i,hp=11,interest=18,contract=True,endless=True)
        for i in range(200):
            ev('onEnemyDeath',kind='dragon' if i<10 else 'normal',loot=0)
        ev('onEnemyDeath',kind='thief',loot=6)
        ev('onGoldChange',gold=1000,delta=20)
        ev('onMineUpgrade',level=3)
        ev('onBuild',kind='mine',mines=3)
        ev('onMinePayout',amount=2000)
        ev('onSale',amount=1200)
        for _ in range(15): ev('onMineBoost')
        ev('onSummon',unit=Unit(1,1))
        ev('onMerge',unit=Unit(1,2,3))
        army=[Unit(0,0) for _ in range(7)]
        for first,second in PASSIVES:
            u=combine_elementals(Unit(first,0),Unit(second,0))
            ev('onMerge',unit=u)
            army.append(u)
        for x,y,z in TRIPLES:
            u=combine_elementals(combine_elementals(Unit(x,0),Unit(y,0)),Unit(z,0))
            ev('onMerge',unit=u)
            army.append(u)
        ev('onFormation',defenses={i:Defense((i,0),unit=u) for i,u in enumerate(army)})
        ev('onFighterUpgrade',unit=Unit(1,0,ranks=(3,3,3,0,0),rune=1,mastery=1))
        ev('onBuild',kind='barracks',mines=0)
        for _ in range(100): ev('onGuardSpawn',pair=True,revived=True,paid=True)
        ev('onTraining',count=4)
        for _ in range(200): ev('onCounter')
        ev('onGuardHeal',amount=2000)
        ev('onInterrupt',remaining=.3)
        ev('onSpellImpact',spell=0,hits=3)
        ev('onSpellImpact',spell=1,hits=5)
        a.flush()
        again=Achievements(self.profile)
        self.assertEqual(len(RULES),48)
        self.assertEqual(len({r['icon'] for r in RULES}),48)
        for key,rule in BY_ID.items():
            self.assertEqual(again.items[key].value,rule['targets'][-1],key)
            self.assertEqual(len(again.items[key].dates),len(rule['targets']),key)
        self.assertEqual(again.unlocked,48)
        self.assertEqual(len(a.queue),sum(len(r['targets']) for r in RULES))
        self.assertEqual(len(a.queue),len(set(a.queue)))
        self.assertFalse(again.queue)

    def test_denied_conditions_and_attempts(self):
        ev=self.emit
        ev('onBuild',kind='mine',mines=1)
        ev('onBuild',kind='barracks',mines=1)
        ev('onCast',spell=1)
        ev('onSummon',unit=Unit(1,0))
        ev('onWaveStart',wave=6,gold=0)
        ev('onThroneLoss',amount=2)
        ev('onBreach')
        ev('onCombatSpeed',speed=1)
        ev('onCombatSpeed',speed=2)
        ev('onGuardContact')
        ev('onGuardDeath')
        ev('onGuardSpawn',pair=False,revived=False,paid=False)
        ev('onWaveEnd',wave=6,endless=True,contract=False,hp=24,interest=0)
        ev('onVictory',map='01-pass')
        self.assertLocked('crown','speed','broke','earth','miner','veterans','magic','alone',
                          'bonus','alive','revive','together','survive','perfect')
        self.assertEqual(self.a.items['revive'].value,0)
        ev('onEnemyDeath',kind='thief',loot=0)
        ev('onInterrupt',remaining=.301)
        ev('onSpellImpact',spell=0,hits=2)
        ev('onSpellImpact',spell=1,hits=4)
        self.assertLocked('thief','last','meteor','ice')
        self.new()
        self.emit('onWaveStart',wave=2,gold=0)
        self.emit('onWaveEnd',wave=2,hp=24)
        self.assertLocked('alive')
        self.assertTrue(self.a.items['broke'].dates)
        self.assertTrue(self.a.items['alone'].dates)

    def test_tiers_import_once_and_reset(self):
        old=tuple(PASSIVES)[:7]+tuple(TRIPLES)[:2]
        a=Achievements(self.profile,old)
        self.assertEqual(a.items['pairs'].dates,['codex','codex'])
        self.assertEqual(a.items['triples'].value,2)
        self.assertEqual(a.unlocked,2)
        self.assertFalse(a.queue)
        a.receive('onMerge',unit=combine_elementals(Unit(0,2),Unit(1,1)))
        self.assertEqual(a.items['pairs'].value,7)
        a.reset()
        for f in (self.profile,a.backup):
            self.assertEqual(json.loads(f.read_text('utf8'))['items'],{})
        a=Achievements(self.profile,old)
        self.assertEqual(a.unlocked,0)
        self.assertEqual(a.items['pairs'].value,0)

    def test_atomic_recovery_and_unavailable_storage(self):
        self.emit('onGoldChange',gold=820)
        self.emit('onGuardHeal',amount=8)
        self.a.flush()
        self.profile.write_text('{','utf8')
        a=Achievements(self.profile)
        self.assertTrue(a.recovered)
        self.assertEqual(a.items['gold'].value,820)
        self.assertFalse(a.error)
        cached=self.profile.read_bytes()
        with patch('achievements.os.replace',side_effect=PermissionError):
            a.receive('onGoldChange',gold=1500)
            self.assertTrue(a.error)
            self.assertEqual(a.items['gold'].value,1000)
            self.assertEqual(self.profile.read_bytes(),cached)
            self.assertFalse(list(self.profile.parent.glob('.awards-*')))
        a.flush()
        self.assertFalse(a.error)
        self.assertEqual(Achievements(self.profile).items['gold'].value,1000)
        missing=Achievements(self.profile/'bad'/'achievements.json')
        missing.receive('onGoldChange',gold=999)
        self.assertTrue(missing.error)
        self.assertEqual(missing.unlocked,1)

    def test_state_survives_restart_but_not_run_constraints(self):
        for i in range(37): self.emit('onEnemyDeath',kind='normal')
        self.emit('onCombatSpeed',speed=1)
        self.a.flush()
        again=Achievements(self.profile)
        self.assertEqual(again.items['hunter'].value,37)
        self.assertEqual(len(again.items['hunter'].dates),1)
        self.assertFalse(again.queue)
        self.assertTrue(again.run.fast)

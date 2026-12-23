"""Headless regression tests for the game's domain model."""

import unittest
from random import Random
from unittest.mock import Mock

from logic import (
    CATALOG, HIGHLANDS, INTEREST_CAP, MAX_WAVE, BoardManager, EconomyManager,
    ElementalInstance, Inventory, Throne, combine_elementals, summon, wave_roster,
)


class EconomyTests(unittest.TestCase):
    """Validate the economy and throne transactions."""

    def test_interest_cap_and_reward_order(self):
        small = EconomyManager(19)
        self.assertEqual(small.settle_wave(1), (27, 1))
        self.assertEqual(small.gold, 47)
        large = EconomyManager(800)
        self.assertEqual(large.settle_wave(5), (39, INTEREST_CAP))
        self.assertEqual(large.gold, 800 + 39 + INTEREST_CAP)

    def test_purchases_and_throne_upgrades(self):
        economy, throne = EconomyManager(44), Throne()
        self.assertFalse(throne.upgrade(economy))
        self.assertFalse(economy.try_spend(-5))
        self.assertEqual((economy.gold, throne.level), (44, 1))
        economy.gold += 1
        throne.hurt(8)
        self.assertTrue(throne.upgrade(economy))
        self.assertEqual((economy.gold, throne.hp, throne.max_hp, throne.level), (0, 25, 30, 2))
        throne.shield = 2
        throne.hurt(3)
        self.assertEqual((throne.shield, throne.hp), (0, 24))
        throne.hurt(50)
        throne.heal(5)
        self.assertEqual(throne.hp, 0)


class SummonTests(unittest.TestCase):
    """Validate probability ranges and atomic purchasing."""

    def test_variant_boundaries(self):
        for roll, variant in ((0, 0), (44, 0), (45, 1), (89, 1), (90, 2), (99, 2)):
            with self.subTest(roll=roll):
                rng = Mock(spec=Random)
                rng.randrange.side_effect = (6, roll)
                self.assertEqual(summon(rng), ElementalInstance(6, variant))
                self.assertEqual([call.args for call in rng.randrange.call_args_list], [(7,), (100,)])

    def test_full_inventory_and_insufficient_funds(self):
        inventory, economy, rng = Inventory(), EconomyManager(160), Random(2026)
        for index in range(8):
            self.assertEqual(inventory.try_summon(economy, rng)[0], index)
        self.assertEqual(economy.gold, 0)
        before = inventory.slots.copy()
        economy.gold = 20
        self.assertIsNone(inventory.try_summon(economy, rng)[0])
        self.assertEqual((economy.gold, inventory.slots), (20, before))
        inventory.slots[0] = None
        economy.gold = 19
        self.assertIsNone(inventory.try_summon(economy, rng)[0])
        self.assertEqual(economy.gold, 19)
        self.assertIsNone(inventory.slots[0])

    def test_catalog_has_three_distinct_species_per_element(self):
        self.assertEqual(len(CATALOG), 7)
        species = [unit for group in CATALOG for unit in group]
        self.assertEqual(len(set(species)), 21)
        self.assertTrue(all(len(group) == 3 for group in CATALOG))


class MergeTests(unittest.TestCase):
    """Cover the recipes, maximum rank and transactional rejection."""

    def test_identical_pair_ranks_up_to_three(self):
        one = ElementalInstance(0, 0)
        two = combine_elementals(one, one)
        self.assertEqual(two, ElementalInstance(0, 0, 2))
        three = combine_elementals(two, two)
        self.assertEqual(three, ElementalInstance(0, 0, 3))
        self.assertIsNone(combine_elementals(three, three))

    def test_different_common_pair_becomes_rare(self):
        rare = combine_elementals(ElementalInstance(0, 0, 2), ElementalInstance(0, 1, 2))
        self.assertEqual((rare.name, rare.variant, rare.stars), ("Ураган", 2, 2))

    def test_hybrid_inherits_parent_effects_in_both_orders(self):
        fire, water = ElementalInstance(1, 0), ElementalInstance(2, 0)
        hybrid = combine_elementals(fire, water)
        self.assertEqual(hybrid, combine_elementals(water, fire))
        self.assertEqual((hybrid.name, hybrid.effects), ("Паровой Алхимик", ("rapid", "slow")))
        self.assertIsNone(combine_elementals(hybrid, fire))
        self.assertEqual(combine_elementals(hybrid, hybrid).stars, 2)
        self.assertIsNone(combine_elementals(fire, ElementalInstance(2, 0, 2)))

    def test_inventory_keeps_both_units_when_merge_is_rejected(self):
        inventory = Inventory()
        inventory.slots[:2] = [ElementalInstance(0, 0), ElementalInstance(0, 2)]
        before = inventory.slots.copy()
        for pair in ((0, 1), (-1, 0), (0, 0), (0, 4), (0, 8)):
            self.assertIsNone(inventory.try_merge_slots(*pair))
        self.assertEqual(inventory.slots, before)
        inventory.slots[1] = ElementalInstance(0, 1)
        self.assertEqual(inventory.try_merge_slots(0, 1).name, "Ураган")
        self.assertIsNone(inventory.slots[1])


class MapAndWaveTests(unittest.TestCase):
    """Cover placement restrictions and the special wave roster."""

    def test_only_empty_highlands_accept_a_unit(self):
        board = BoardManager()
        self.assertFalse(board.place((2, 1)))
        self.assertFalse(board.place((-1, 0)))
        self.assertTrue(board.place(HIGHLANDS[0]))
        self.assertFalse(board.place(HIGHLANDS[0]))

    def test_special_waves_and_growth(self):
        self.assertEqual(list(wave_roster(5))[-1].kind, "relic")
        self.assertEqual(list(wave_roster(MAX_WAVE))[-1].kind, "boss")
        self.assertGreater(list(wave_roster(9))[0].hp, list(wave_roster(1))[0].hp)

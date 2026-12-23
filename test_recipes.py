import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from logic import ElementalInstance as Unit, combine_elementals as merge
from recipes import Collection, RECIPES
from upgrades import TRIPLES, PASSIVES


class RecipeTests(unittest.TestCase):
    def test_all_recipes_roundtrip(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"codex.json"
            book = Collection(path)
            for key in RECIPES:
                a,b,*rest = [Unit(e,0) for e in key]
                u = merge(a,b)
                if rest:
                    u = merge(u,rest[0])
                self.assertEqual(u.recipe,key)
                self.assertTrue(book.add(u))
                self.assertFalse(book.add(u.improved(0)))
                self.assertFalse(book.add(merge(u,u)))
            copy = Collection(path)
            self.assertEqual(copy.entries,book.entries)
            self.assertEqual(len(copy.entries),len(PASSIVES)+len(TRIPLES))
            self.assertTrue(all(len(group)==2 for group in copy.entries.values()))

    def test_secret_constraints(self):
        for key,name in TRIPLES.items():
            a,b,c = [Unit(e,1) for e in key]
            pair = merge(a,b)
            triple = merge(c,pair)
            self.assertEqual(triple,merge(pair,c))
            self.assertEqual(triple.name,name)
            self.assertEqual(triple.passive,pair.passive)
            self.assertGreater(triple.damage,pair.damage)
            self.assertEqual(triple.effects,pair.effects+c.effects)
            self.assertIsNone(merge(pair,merge(c,c)))
            self.assertIsNone(merge(triple,a))
            self.assertIsNone(merge(triple,pair))

    def test_invalid_save_and_variants(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"codex.json"
            path.write_text("broken")
            book = Collection(path)
            self.assertTrue(book.error)
            path.write_text('[[0,1,2,1,1],[1,0,2,999,1],null,[-1,0,1,0,3]]')
            book = Collection(path)
            self.assertEqual(len(book.entries),1)
            self.assertFalse(book.add(merge(Unit(0,2),Unit(2,2))))
            self.assertEqual(len(Collection(path).entries[(0,2)]),2)

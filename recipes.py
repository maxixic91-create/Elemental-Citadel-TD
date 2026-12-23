"""Persistent collection of parent variants and ranks, independent of run state."""
from pathlib import Path
import json
import logging
from tempfile import NamedTemporaryFile
from logic import CATALOG, ElementalInstance
from upgrades import PASSIVES, TRIPLES

RECIPES = (*PASSIVES,*TRIPLES)


class Collection:
    def __init__(self,path=None):
        self.path = path
        self.entries = {}
        self.index = self.variant = 0
        self.error = False
        if not path or not path.exists():
            return
        try:
            rows = json.loads(path.read_text("utf8"))
            if not isinstance(rows,list):
                raise ValueError()
            for row in rows:
                if not isinstance(row,list) or len(row) not in (5,7) or any(type(i)!=int for i in row):
                    continue
                ids, variants, rank = tuple(row[:-1:2]), row[1:-1:2], row[-1]
                if ids not in RECIPES or rank not in (1,2,3):
                    continue
                if any(not 0<=v<len(CATALOG[e]) for e,v in zip(ids,variants)):
                    continue
                unit = ElementalInstance(*row[:2],rank,tuple(row[2:4]),
                                         third=tuple(row[4:6]) if len(row)==7 else None)
                self.entries.setdefault(ids,[])
                if unit not in self.entries[ids]:
                    self.entries[ids].append(unit)
            if self.entries:
                self.index = RECIPES.index(next(reversed(self.entries)))
        except (ValueError,OSError):
            self.error = True
            logging.warning("Cannot read collection %s",path)

    @property
    def progress(self):
        return f"{len(self.entries)} из {len(RECIPES)}"

    def add(self,unit):
        key = unit.recipe
        fresh = key not in self.entries
        variants = self.entries.setdefault(key,[])
        unit = ElementalInstance(unit.element,unit.variant,unit.stars,unit.partner,third=unit.third)
        self.index = RECIPES.index(key)
        if unit in variants and not self.error:
            self.variant = variants.index(unit)
            return False
        if unit not in variants:
            variants.append(unit)
        self.variant = variants.index(unit)
        if self.path:
            rows = [[*(i for pair in u.parents for i in pair),u.stars]
                    for group in self.entries.values() for u in group]
            try:
                with NamedTemporaryFile("w",dir=self.path.parent,delete=False,encoding="utf8") as f:
                    json.dump(rows,f)
                Path(f.name).replace(self.path)
                self.error = False
            except OSError:
                self.error = True
                logging.exception("Cannot save collection")
        return fresh

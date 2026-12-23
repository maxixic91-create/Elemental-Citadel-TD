"""Event-driven achievements. Profile data is independent of run snapshots."""
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile
from operator import ge, gt, le, lt
import json
import os

from logic import ELEMENTS
from upgrades import PASSIVES, TRIPLES

DATA=Path(__file__).parent/'data/achievements.json'
RULES=json.loads(DATA.read_text('utf8'))
BY_ID={rule['id']:rule for rule in RULES}
CATEGORIES=tuple(dict.fromkeys(r['category'] for r in RULES))
OPERATORS={'>=':ge,'<=':le,'>':gt,'<':lt}
PROFILE_VERSION=1
BATCH_SIZE=24
PRESERVE_FROM_WAVE=6


def matches(payload,conditions):
    for key,expect in conditions.items():
        if key not in payload:
            return False
        actual=payload[key]
        if isinstance(expect,dict):
            if not all(OPERATORS[op](actual,x) for op,x in expect.items()):
                return False
        elif actual!=expect:
            return False
    return True


@dataclass
class Progress:
    value: float=0
    dates: list=field(default_factory=list)
    recipes: set=field(default_factory=set)

    def record(self):
        result=dict(value=self.value,dates=self.dates)
        if self.recipes: result['recipes']=sorted(self.recipes)
        return result


def decode(raw):
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('version')!=PROFILE_VERSION or not isinstance(data.get('items'),dict):
        raise ValueError('profile')
    items={}
    for key,item in data['items'].items():
        if key not in BY_ID: continue
        if not isinstance(item,dict): raise ValueError(key)
        targets=BY_ID[key]['targets']
        value=item.get('value',0)
        if type(value) not in (int,float) or not 0<=value<=targets[-1]:
            raise ValueError(key)
        dates=item.get('dates',[])
        if not isinstance(dates,list) or len(dates)!=sum(value>=n for n in targets):
            raise ValueError(key)
        for stamp in dates:
            if not isinstance(stamp,str): raise ValueError(key)
            if stamp!='codex': datetime.fromisoformat(stamp)
        unique=item.get('recipes',[])
        if not isinstance(unique,list) or not all(isinstance(u,str) for u in unique):
            raise ValueError(key)
        if BY_ID[key]['mode']=='unique' and len(set(unique))!=value:
            raise ValueError(key)
        items[key]=Progress(value,dates,set(unique))
    return items


def atomic(path,raw):
    tmp=None
    try:
        with NamedTemporaryFile('w',dir=path.parent,prefix='.awards-',suffix='.tmp',
                                delete=False,encoding='utf8') as f:
            tmp=Path(f.name)
            f.write(raw)
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink(missing_ok=True)


@dataclass
class Run:
    intact: bool=True
    fast: bool=True
    veterans: bool=True
    mines: int=0
    barracks: int=0
    spells: int=0
    summons: int=0
    streak: int=0
    broke: bool=False
    contact: bool=False
    death: bool=False
    damage: bool=False
    leaked: bool=False
    hp: int=0


class Achievements:
    """Dispatch by event name, never scan the game from a render/update loop."""
    def __init__(self,path=None,known=()):
        self.path=path
        self.backup=path.with_suffix('.bak.json') if path else None
        self.queue=deque()
        self.items={key:Progress() for key in BY_ID}
        self.rules=defaultdict(list)
        for row in RULES:
            self.rules[row['event']].append(row)
        self.run=Run()
        self.error=False
        self.recovered=False
        self.dirty=0
        self.last_good=None
        self.clear_backup=False
        if path:
            for candidate in (path,self.backup):
                try:
                    raw=candidate.read_text('utf8')
                    self.items.update(decode(raw))
                    self.last_good=raw
                    self.recovered=candidate==self.backup
                    self.error=False
                    if self.recovered:
                        self.dirty=1
                        self.flush()
                    return
                except FileNotFoundError:
                    continue
                except (ValueError,TypeError,OSError,OverflowError,RecursionError):
                    self.error=True
            if not self.error:
                for recipe in known:
                    if recipe in PASSIVES or recipe in TRIPLES:
                        self.apply('onMerge',dict(size=len(recipe),recipe=recipe),importing=True)
                if self.dirty: self.flush()

    @property
    def unlocked(self):
        return sum(bool(item.dates) for item in self.items.values())

    def attach(self,events):
        self.flush()
        self.run=Run()
        for name in set(self.rules).union(('onWaveStart','onWaveEnd','onBuild','onSummon','onThroneLoss',
                                           'onBreach','onCombatSpeed','onGuardContact','onGuardDeath',
                                           'onCast','onRunEnd','onVictory')):
            events.subscribe(name,partial(self.receive,name))

    def receive(self,event,**data):
        state=self.run
        if event=='onWaveStart':
            state.broke=data.get('gold',-1)==0
            state.contact=state.death=state.damage=state.leaked=False
            if data['wave']>=PRESERVE_FROM_WAVE and state.summons:
                state.veterans=False
        elif event=='onBuild':
            state.mines+=int(data['kind']=='mine')
            state.barracks+=int(data['kind']=='barracks')
        elif event=='onSummon': state.summons+=1
        elif event=='onCast': state.spells+=1
        elif event=='onThroneLoss':
            state.damage=True
            state.intact=False
        elif event=='onBreach': state.leaked=True
        elif event=='onCombatSpeed' and data['speed']!=2: state.fast=False
        elif event=='onGuardContact': state.contact=True
        elif event=='onGuardDeath': state.death=True
        elif event=='onWaveEnd':
            state.streak=0 if state.leaked else state.streak+1
            state.hp=data.get('hp',0)
            data.update(broke=state.broke,summons=state.summons,undamaged=not state.damage,
                        survived=state.contact and not state.death,streak=state.streak,
                        campaign=not data.get('endless',False))
            state.summons=0
        elif event=='onVictory':
            data.update(intact=state.intact,fast=state.fast,mines=state.mines,barracks=state.barracks,
                        spells=state.spells,veterans=state.veterans,hp=state.hp)
        elif event=='onFighterUpgrade':
            unit=data['unit']
            data.update(full=unit.level==unit.ceiling,mastery=unit.mastery is not None)
        elif event=='onMerge':
            unit=data['unit']
            data.update(stars=unit.stars,size=len(unit.recipe),recipe=unit.recipe,
                        alchemist=unit.parents==((1,0),(2,0)))
        elif event=='onFormation':
            counts=[0]*len(ELEMENTS)
            elements=set()
            triples=set()
            for piece in data['defenses'].values():
                unit=piece.unit
                if unit is None: continue
                if not unit.partner: counts[unit.element]+=1
                elements.update(unit.recipe)
                if unit.third: triples.add(unit.recipe)
            data.update(same=max(counts),elements=len(elements),distinct_triples=len(triples))
        fresh=self.apply(event,data)
        if fresh or event in ('onWaveEnd','onRunEnd') or self.dirty>=BATCH_SIZE:
            self.flush()

    def apply(self,event,data,importing=False):
        fresh=False
        for rule in self.rules.get(event,()):
            key=rule['id']
            item=self.items[key]
            targets=rule['targets']
            if item.value>=targets[-1] or not matches(data,rule.get('when',{})):
                continue
            if 'value' in rule and rule['value'] not in data: continue
            amount=data[rule['value']] if 'value' in rule else 1
            if rule['mode']=='unique':
                item.recipes.add(','.join(map(str,amount)))
                value=len(item.recipes)
            elif rule['mode']=='sum':
                value=item.value+amount
            else:
                value=max(item.value,amount)
            if value<=item.value: continue
            item.value=min(value,targets[-1])
            self.dirty+=1
            while len(item.dates)<len(targets) and item.value>=targets[len(item.dates)]:
                stamp='codex' if importing else datetime.now().astimezone().isoformat(timespec='seconds')
                item.dates.append(stamp)
                if not importing:
                    self.queue.append((key,len(item.dates)))
                fresh=True
        return fresh

    def flush(self):
        if not self.dirty: return
        if not self.path:
            self.dirty=0
            return
        raw=json.dumps(dict(version=PROFILE_VERSION,items={k:i.record() for k,i in self.items.items()
                                                        if i.value}),ensure_ascii=False)
        try:
            atomic(self.backup,raw if self.clear_backup else self.last_good or raw)
            atomic(self.path,raw)
        except OSError:
            self.error=True
            self.dirty=1
            return
        self.last_good=raw
        self.dirty=0
        self.error=False
        self.clear_backup=False

    def reset(self):
        self.items={key:Progress() for key in BY_ID}
        self.queue.clear()
        self.recovered=False
        self.clear_backup=True
        self.dirty=1
        self.flush()

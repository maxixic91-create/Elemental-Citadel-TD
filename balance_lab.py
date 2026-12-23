"""Reproducible balance and frame probes using the real fixed-step controller."""
import os
os.environ.update(SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy",PYGAME_HIDE_SUPPORT_PROMPT="1")
import argparse
import csv
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter
import pygame as pg
from game import Game,State,WIDTH,HEIGHT,trade,MINE,SUMMON,BARRACKS,UPGRADE,tile_center,Enemy,foes
from viewport import Presenter
from balance import TICK_HZ,MAX_WAVE,BARRACKS_PRICE
from maps import MAPS

STRATEGIES = {"rush":(0,0),"mixed":(1,1),"mining":(2,0)}  # mines, barracks
ROOT = Path(__file__).resolve().parent


def setup():
    pg.display.init()
    pg.font.init()
    pg.display.set_mode((WIDTH,HEIGHT))
    record = dict(score=0,wave=0)
    return Game(pg.Surface((WIDTH,HEIGHT)).convert(),ROOT/"assets",record,lambda *_:record,Random(0))


def place(g,button,cell):
    g.click(button.center)
    if g.window=="draft":
        g.click(trade.DRAFT[0].center)
    g.click(tuple(tile_center(cell)))
    assert cell in g.defenses, (button,cell,g.economy.gold)


def prepare(g,strategy):
    if g.reward_pending:
        g.choose_reward(0)
    if g.drafting():
        g.perk_pick=0
        g.finish_perk()
    mines,guards=STRATEGIES[strategy]
    if not g.wave:
        for cell in g.stage.ore[:mines]:
            place(g,MINE,cell)
    if guards and g.wave==2 and g.economy.gold>=BARRACKS_PRICE:
        place(g,BARRACKS,g.stage.slots[-1])
    if g.wave>=3 and g.wave%3==0:
        g.click(UPGRADE.center)
    for cell in g.stage.slots:
        if cell not in g.defenses and not g.locked_cell(cell) and g.economy.gold>=g.summon_price:
            place(g,SUMMON,cell)
    g.selected_cell=g.selected_slot=None


def simulate(g,strategy,seed,limit,infinite):
    g.new_run(infinite,seed=seed)
    while g.state is State.BUILD and g.wave<limit:
        initial=g.economy.gold
        prepare(g,strategy)
        gold=g.economy.gold
        kills,escapes=g.kills,g.escaped
        modifier=g.modifier
        g.start_wave()
        assert g.state is State.COMBAT
        for _ in range(TICK_HZ*180):
            g.tick()
            if g.state is not State.COMBAT:
                break
        else:
            raise RuntimeError("Wave timeout")
        yield dict(strategy=strategy,seed=seed,wave=g.wave,modifier=modifier,
                   survived=int(g.throne.hp>0),hp=g.throne.hp,spent=initial-gold,
                   income=g.economy.gold-gold,gold=g.economy.gold,
                   mined=sum(d.mine.earned for d in g.defenses.values() if d.mine),
                   kills=g.kills-kills,escaped=g.escaped-escapes)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--seeds",type=int,default=3)
    parser.add_argument("--waves",type=int,default=MAX_WAVE)
    parser.add_argument("--endless",action="store_true")
    parser.add_argument("--map",type=int,default=1,choices=range(1,len(MAPS)+1))
    parser.add_argument("--csv",default="balance_runs.csv")
    parser.add_argument("--bench",action="store_true")
    args=parser.parse_args()
    if args.seeds<1 or args.waves<1:
        parser.error("Positive seeds and waves required")
    g=setup()
    if args.bench:
        return bench(g)
    g.select_map(args.map-1)
    g.update_interface=lambda dt:None  # exclude pointer hover and HUD from unattended trials
    rows=[]
    for strategy in STRATEGIES:
        for seed in range(args.seeds):
            rows.extend(simulate(g,strategy,seed,args.waves,args.endless))
        print(strategy,"wave survival% hp spent income gold mined escapes")
        for wave in range(1,args.waves+1):
            group=[r for r in rows if r["strategy"]==strategy and r["wave"]==wave]
            if not group:
                break
            print(wave,round(100*sum(r["survived"] for r in group)/args.seeds,1),
                  *(round(mean(r[k] for r in group),1) for k in ("hp","spent","income","gold","mined","escaped")),flush=True)
    with open(args.csv,"w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def stress(g,wave,speed):
    """Peak density fixture. Seed the full pack along the road and cast an escort."""
    g.new_run(True,seed=wave)
    g.gain_xp(10000)
    g.economy.change(2000)
    place(g,BARRACKS,g.stage.slots[-1])
    for cell in g.stage.slots[:-1]:
        place(g,SUMMON,cell)
    for cell in g.stage.ore:
        place(g,MINE,cell)
    g.selected_cell=None
    g.wave=wave-1
    g.speed=speed
    g.start_wave()
    for i,spec in enumerate(reversed(g.queue)):
        e=Enemy(spec,g.route[0].copy(),route=g.route)
        foes.run("spawn",g,e,g.route)
        g.enemies.append(e)
        g.enemy_visuals.track(e)
        if not e.raid_cell and not e.airborne:
            foes.advance_road(e, (i+1)*47)
    g.queue.clear()
    boss=g.leader()
    assert boss
    foes.escort(g,boss)
    g.boss_intro=g.level_time=0
    return boss


def bench(g):
    presenter=Presenter(g,pg.display.get_surface())
    for wave in (30,40):
        for speed in (1,2):
            boss=stress(g,wave,speed)
            frames=[]
            for i in range(320):
                start=perf_counter()
                g.tick()
                presenter.draw()
                pg.display.flip()
                if i>=20:
                    frames.append((perf_counter()-start)*1000)
            assert boss in g.enemies
            print(wave,speed,"frames",len(frames),"mean_ms",round(mean(frames),2),
                  "p95_ms",round(sorted(frames)[int(.95*len(frames))],2),
                  "max_ms",round(max(frames),2),"over_budget",sum(f>1000/TICK_HZ for f in frames),
                  "fps",round(1000/mean(frames),1),flush=True)


if __name__=="__main__":
    main()


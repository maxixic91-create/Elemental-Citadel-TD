"""Presentation only. All durations use game seconds."""
UNITS = ("knight", "shard", "spark")
DIRECTIONS = ("right", "down", "up", "left")
CLIPS = {
    "knight": dict(idle=6, walk=6, attack=6, hit=3, death=6, respawn=6),
    "shard": dict(idle=6, walk=6, attack=6, hit=3, death=6),
    "spark": dict(idle=6, attack=6, merge=6),
}
FPS = dict(idle=7, walk=10, attack=12, hit=12, death=10, respawn=10, merge=10)
STRIDE = {"shard": 79., "knight": 80.}
HEIGHT = {"knight": 38, "shard": 34, "spark": 43}
RELEASE = 2
HIT_GAP = .72
TURN_TIME = .083
CAPACITY = 192
# Baked poses: anticipation, wind-up, contact, follow-through, recovery.
SWING = (0, .55, 1., -1., -.72, -.18)
CAST = (0, -.7, 1., .6, .25, .08)
JUMP = (0, .35, .85, 1.08, .95, 1.)

# Tower rig measurements in percentages of the original square portrait.
# x/y of each lateral pivot, outside cut height, inward reach, lower edge, swing.
TOWER_RIGS = (
    ((34,51,22,42,76,13), (32,50,21,40,73,17), (33,65,48,43,84,10)),
    ((31,61,43,41,81,11), (30,65,45,41,86,11), (25,43,0,32,88,19)),
    ((32,51,24,41,84,15), (29,47,27,40,63,12), (31,64,42,44,81,10)),
    ((29,64,49,39,83,9), (31,63,35,43,90,10), (31,63,46,40,85,8)),
    ((33,63,47,42,81,15), (33,56,31,42,85,9), (30,58,39,40,91,10)),
    ((29,51,33,36,80,16), (30,60,40,39,78,10), (26,40,0,32,85,20)),
    ((30,63,45,43,87,11), (31,52,20,37,83,17), (30,67,47,43,82,14)),
)
SPECIAL_RIGS = {
    ((1,0),(2,0)):(27,67,43,36,86,10),
    ((0,0),(3,0)):(29,64,45,40,81,12),
    ((3,0),(5,0)):(30,67,49,41,85,9),
}
# Float height, breathing, sway in degrees and accent effect.
ELEMENT_MOTION = (
    (4,.032,5,'wind'), (2.8,.048,2,'flame'), (4,.044,3,'bubble'),
    (.7,.024,1,'stone'), (3,.036,3,'rune'), (3,.027,2,'ray'), (3,.042,4,'wisp'),
)
TOWER_SWING = (-.35,-1,1,.58,.21,0)
TOWER_RECOIL = (-.015,-.052,.072,-.071,-.034,0)
TOWER_FLASH = (0,10,42,17,5,0)
TOWER_MERGE = (0,.45,1,.76,.35,0)
TOWER_DIRECTIONS = ((1,0),(0,1),(0,-1),(-1,0))

# Knight v2. Angles in degrees, offsets in 512 px master-canvas coordinates.
KNIGHT_SWING = (
    (0, 24, 61, -50, -68, -19),
    (0, -16, -42, 45, 66, 20),
    (0, -18, -43, 43, 56, 18),
)
KNIGHT_DRIVE = (0, -.26, -.38, 1, .68, .16)
KNIGHT_BRACE = (0, .48, .85, .4, .24, 0)
KNIGHT_FALL = (0, .12, .36, .72, .96, 1)
KNIGHT_RETURN = (.32, .78, 1.04, 1.08, .95, 1)
KNIGHT_GAIT = (1., .52, -.52, -1., -.52, .52)
KNIGHT_PLUME_SWAY = 7
KNIGHT_CAPE_SWAY = 9
KNIGHT_REACH_PX = 23
KNIGHT_REAPPEAR_STEP = .2
KNIGHT_HIT_GAP = .84
KNIGHT_ATLAS = 'v2'
KNIGHT_PAIR_GAP = 36
KNIGHT_LANE_EASE = 18.
KNIGHT_BARRIER_FLASH = .24
KNIGHT_BARRIER_GAP = .43
KNIGHT_CONTACT_FRAME = 3

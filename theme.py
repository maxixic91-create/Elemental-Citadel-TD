"""Shared color, type and surface tokens for the hand-painted fantasy UI."""

Color = tuple[int, int, int]

# Charcoal-teal surfaces, parchment text and brass highlights.
BG = (15, 26, 26)
BACKDROP_END = (24, 40, 36)
PANEL = (25, 43, 41)
LINE = (61, 84, 75)
TEXT = (248, 233, 206)
MUTED = (176, 193, 184)
GOLD = (229, 184, 115)
MINT = (154, 218, 178)
RED = (249, 151, 125)
OUTLINE = (22, 36, 39)

ELEMENT_COLORS: tuple[Color, ...] = (
    (183, 230, 210),  # Air, ivory mint
    (253, 142, 84),   # Fire, amber and vermilion
    (114, 194, 252),  # Water, bright blue
    (172, 201, 115),  # Earth, moss over warm stone
    (202, 154, 248),  # Arcane, amethyst
    (250, 222, 148),  # Light, ivory gold
    (187, 154, 215),  # Shadow, violet
)
ELEMENT_GLYPHS = ("air", "fire", "water", "earth", "arcane", "light", "shadow")
RANK_GLYPH = "rank_star"
RARE = (206, 161, 231)
GLYPH_INSET = (21, 32, 31)

BODY_FONTS = ("segoeui", "dejavusans", "liberationsans", "arial")
TITLE_FONTS = ("georgia", "dejavuserif", "liberationserif")
TITLE_OPTIONS = ("Forum-Regular", "Philosopher-Bold", "CormorantSC-SemiBold")
FONT_FILES = {"title": "Philosopher-Bold", "body": "FiraSans-Regular",
              "bold": "FiraSans-SemiBold", "numeric": "FiraMono-Medium"}
FONT_WEIGHTS = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700}
TYPE_XS, TYPE_SM, TYPE_MD, TYPE_LG, TYPE_XL, TYPE_XXL = 14, 15, 16, 18, 22, 24
TYPE_COPY, TYPE_ACTION, TYPE_SUBHEAD = 17, 19, 20
TYPE_METRIC, TYPE_BANNER, TYPE_MODAL, TYPE_LOGO = 25, 31, 40, 84
TYPE_HUD = 28
TYPE_LEADING = 1.35
TYPE_TRACKING = {"body": 0, "bold": 0, "numeric": 0, "title": 0, "caps": 1}
TYPE_SECTION = 26
UI_SECTION = (255, 244, 218)
UI_ENTITY = (240, 234, 212)
UI_VALUE = (242, 248, 243)
UI_DESCRIPTION = (213, 226, 217)
UI_CAPTION = (189, 208, 199)
UI_TEXT_EDGE = (9, 19, 19)
UI_EDGE_OFFSETS = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0),
                   (-1, 1), (0, 1), (1, 1))
PANEL_RADIUS = 12
BUTTON_RADIUS = 7
BUTTON_DURATION = .15
BUTTON_FOCUS = (174, 232, 211)
BUTTON_PRICE = (255, 211, 132)
BUTTON_SHORT = (255, 170, 148)
BUTTON_DANGER = (77, 42, 42)
BUTTON_DANGER_HOVER = (109, 51, 46)
BUTTON_DANGER_DOWN = (91, 39, 38)
BUTTON_DANGER_LINE = (172, 90, 77)
BUTTON_COST_BG = (19, 35, 33)
BUTTON_ROW = ((43, 662, 191, 44), (43, 714, 191, 44))
BUTTON_WAVE = (1043, 662, 192, 96)
SALE_BIN = (960, 662, 73, 96)
SALE_YES = (925, 489, 303, 48)
SALE_NO = (925, 551, 303, 48)
SALE_SETTING = (412, 517, 225, 31)
SALE_SECONDS = .54
SALE_COIN_GAP = .075
SALE_GLOW_SECONDS = .72
SALE_SPRITES = 10
SALE_FLIGHT_POOL = 12
SALE_LIFT = 66
SALE_ALPHA = 164
BUTTON_PRICE_WIDTH = 44
BUTTON_ICON = 23
BUTTON_COIN = 16
BUTTON_PRESS_OFFSET = 2
SLOT_RADIUS = 8
PANEL_SHADOW = (10, 20, 20)
PANEL_SHADOW_OFFSET = 3

PRIMARY_HOVER = (247, 213, 155)
BUTTON_FILL = (36, 58, 51)
BUTTON_HOVER = (52, 78, 64)
DISABLED_FILL = (26, 42, 40)
DISABLED_INK = (175, 191, 181)
DISABLED_BORDER = (47, 66, 61)
SLOT_FILL = (27, 47, 44)
SLOT_SELECTED = (49, 73, 59)
SLOT_EMPTY = (46, 68, 62)
SLOT_DASH = (74, 97, 81)
# Защита от повторного клика по закрывшейся карточке, секунды и пиксели игрового поля.
DRAFT_REPEAT_TIME = .4
DRAFT_REPEAT_RADIUS = 8
SLOT_LAYOUT = (245, 686, 89, 81, 70)
SLOT_LIFT = 3
SLOT_BADGE = (13, 29, 30)
SLOT_BADGE_LINE = (76, 103, 94)
SLOT_RECESS = (19, 36, 35)
SLOT_ETCH = (60, 87, 78)
SLOT_CREST = (87, 120, 106)
SLOT_RANK_STRIP = (18, 32, 33)
SLOT_SELECTED_EDGE = (255, 210, 124)
TOAST_RECT = (389, 656, 560, 24)
TOAST_IN = .18
TOAST_HOLD = 3.
TOAST_OUT = .24
TOAST_DURATION = TOAST_IN + TOAST_HOLD + TOAST_OUT
TOAST_SLIDE = 16
TOAST_BASE = (16, 34, 32)
TOAST_ERROR = (53, 35, 34)
MENU_PANEL = (22, 39, 37)
MENU_RING = (59, 83, 70)
MENU_SPOKE = (51, 74, 65)
MENU_NODE = (31, 53, 46)
MENU_CENTER = (27, 51, 44)
OVERLAY_TINT = (5, 15, 15, 199)
OVERLAY_PANEL = (27, 47, 42)

# Battlefield and existing procedural stand-ins.
FIELD_EDGE = (20, 47, 42)
GRASS = (31, 61, 48)
GRASS_GRID = (32, 65, 51)
GRASS_DETAIL = (51, 82, 59)
ROAD_LAYERS = (
    ((13, 34, 31), 48),
    ((115, 121, 91), 40),
    ((80, 92, 74), 34),
    ((87, 101, 81), 26),
)
ROAD_SEAM = (68, 80, 68)
ROAD_MARK = (163, 159, 119)
PAD_SHADOW = (19, 44, 36)
PAD_AVAILABLE = (45, 98, 67)
PAD_FILL = (41, 75, 59)
PAD_BORDER = (102, 149, 100)
PAD_MARK = (121, 170, 119)
RANGE_LINE = (153, 190, 149)
THRONE_SHADOW = (10, 28, 24)
THRONE_BASE = (73, 98, 88)
THRONE_REFLECTION = (82, 175, 147)
TOWER_SHADOW = (16, 42, 35)
MINE_STONE = (128, 112, 78)
MINE_DOOR = (39, 49, 41)
MINE_BUILD = .52
MINE_CART_PERIOD = 7.5
MINE_CART_TRIP = 3.4
MINE_LAMP_RATE = 8.
MINE_GLINT_RATE = 2.6
MINE_DUST_PERIOD = .85
MINE_DUST_LIFE = .78
MINE_DUST_CAP = 96
MINE_PULSE = .42
MINE_WIDTH = 58
MINE_PORTRAIT = 97
MINE_CART_WIDTH = 16
MINE_BASE = 23
MINE_GHOST_ALPHA = (83, 202)
BARRACKS_STONE = (140, 150, 118)
BARRACKS_ROOF = (163, 91, 72)
BARRACKS_DOOR = (41, 58, 47)
BARRACKS_WIDTH = 58
KNIGHT_WIDTH = 35
KNIGHT_IDLE_RATE = 3.6
KNIGHT_STEP_RATE = 14.
KNIGHT_LUNGE_RATE = 11.
BARRACKS_BASE = 24
BARRACKS_BUILD_TIME = .64
BARRACKS_FLAG_RATE = 5.3
BARRACKS_FLAME_RATE = 10.
BARRACKS_SMOKE_PERIOD = .46
BARRACKS_SMOKE_LIFE = 1.48
BARRACKS_SPARK_LIFE = .65
BARRACKS_PARTICLES = 128
BARRACKS_BLUE = (48, 107, 184)
BARRACKS_CLOTH = (74, 151, 232)
BARRACKS_SMOKE = (222, 212, 185)
BARRACKS_GHOST = (75, 204)
GUARD_OUTLINE = (18, 46, 40)
ENEMY_SHADOW = (28, 39, 34)
ENEMY_FILL = {"normal": (201, 116, 104), "armored": (193, 173, 151),
              "runner": (215, 152, 100)}
ENEMY_OUTLINE = (53, 47, 43)
ENEMY_CORE = (252, 201, 144)
BOSS_FALLBACK = (235, 111, 102)
CRYSTAL_FALLBACK = (252, 239, 192)

# Map texture, lighting and visual feedback.
MAP_SEED = 2213
MAP_GRASS_WEIGHTS = (56, 17, 12, 15)
MAP_VIGNETTE = (8, 18, 16, 11)
MAP_EDGE_SHADE = (8, 18, 16, 22)
MAP_BACKDROP_TINT = (6, 17, 17, 158)
ROAD_SHADOW = (18, 30, 25)
ROAD_SHOULDER = (92, 91, 65)
ROAD_UNDERLAY = (100, 100, 75)
ROAD_CURVE = 30
ROAD_WIDTH = 42
ROAD_SHOULDER_WIDTH = 49
ROAD_SHADOW_WIDTH = 54
FIREFLY = (203, 192, 113)
GRASS_SWAY = (105, 132, 84)
PLATFORM_IDLE = (130, 134, 96)
PLATFORM_HOVER = (194, 232, 167)
PLATFORM_VALID = (130, 192, 130)
PLATFORM_PULSE_SECONDS = 1.7
THRONE_GLOW = (115, 217, 201)
THRONE_HURT_GLOW = (255, 126, 99)
THRONE_HEAL_GLOW = (152, 250, 147)
THRONE_HURT_SECONDS = .48
THRONE_HEAL_SECONDS = .85
THRONE_BOB_SECONDS = 3.1

# Fighter animations and feedback.
FIGHTER_IDLE_SECONDS = 2.35
FIGHTER_ATTACK_SECONDS = .27
FIGHTER_SUMMON_SECONDS = .96
FIGHTER_DEPLOY_SECONDS = .78
FIGHTER_MERGE_SECONDS = 1.02
CARD_OPEN_FRACTION = .32
CARD_MATCH_SECONDS = 1.55
CARD_RUNE_SPEED = 2.4
CARD_HOP = .14
CARD_STRETCH = .17
CARD_GHOST_ALPHA = 185
CARD_COMMON = (126, 171, 158)
CARD_BACK = (31, 53, 50)
CARD_RUNE = (68, 98, 89)
CARD_HYBRID = (127, 220, 225)
CARD_BEAM = .98
CARD_RUNES = 10
FIGHTER_RANGE_FADE_SECONDS = .22
FIGHTER_RANGE_COLOR = (182, 241, 200)
FIGHTER_RANK_GLOW = (249, 209, 129)
FIGHTER_FLASH = (255, 240, 207)
FIGHTER_SIZE_BY_RANK = (43, 47, 53)
FIGHTER_INVENTORY_SIZE = 44
FIGHTER_INSPECTOR_SIZE = 79
FIGHTER_SUMMON_PARTICLES = 9
FIGHTER_MERGE_PARTICLES = 16
FIGHTER_PORTRAIT_CACHE = 384
FIGHTER_OUTLINE_CACHE = 96

# Enemy movement, damage readouts and loot feedback.
ENEMY_SIZES = {"normal": 34, "armored": 42, "runner": 33, "relic": 48, "boss": 64}
ENEMY_STEP_PIXELS = {"normal": 24, "armored": 31, "runner": 22, "relic": 32, "boss": 42}
ENEMY_REWARD_ACCENT = {
    "normal": (162, 117, 106), "armored": (194, 173, 148), "runner": (213, 143, 105),
    "relic": (192, 132, 219), "boss": (235, 114, 104),
}
ENEMY_BAR_BACK = (32, 26, 27)
ENEMY_BAR_TAIL = (255, 239, 221)
ENEMY_BAR_NORMAL = (241, 119, 106)
ENEMY_HIT_WHITE = (255, 253, 243)
ENEMY_HIT_SECONDS = .12
ENEMY_RECOIL_FALLOFF = 15.
ENEMY_HP_DELAY_SECONDS = .14
ENEMY_HP_FOLLOW_RATE = 6.
ENEMY_DAMAGE_NUMBER_SECONDS = .82
FIELD_NUMBER_RISE = 36
FIELD_REWARD_SHIFT = 43
FIELD_NUMBER_GAP = 32
FIELD_NUMBER_FADE = .46
FIELD_NUMBER_EDGE = tuple((x, y) for x in range(-2, 3) for y in range(-2, 3)
                          if 0 < x*x+y*y <= 5)
FIELD_REWARD = (255, 212, 109)
FIELD_BANNER_FILL = (15, 33, 32)
FIELD_BANNER_LINE = (66, 96, 81)
FIELD_BANNER_HEIGHT = 28
FIELD_BANNER_PADDING = 12
ENEMY_FRAGMENT_SECONDS = .56
ENEMY_COIN_SECONDS = .72
ENEMY_DEBRIS_CAPACITY = 144
ENEMY_NUMBER_CAPACITY = 60
ENEMY_COIN_CAPACITY = 24
ENEMY_TEXT_CACHE = 160
ENEMY_EFFECT_SEED = 4381
HUD_RECT = (32, 19, 1216, 77)
HUD_SPEED = (1110, 34, 60, 46)  # переключатель рядом с паузой
HUD_PAUSE = (1180, 34, 46, 46)
HUD_FILL = (20, 38, 37)
HUD_RULE = (59, 86, 77)
HUD_COLUMNS = (302, 472, 637, 752, 907, 1106)
HUD_ICON_OFFSET = 31
HUD_VALUE_OFFSET = 55
HUD_BASELINE = 79
HUD_ICON_Y = 65
HUD_LABEL_Y = 29
HUD_PULSE_TIME = .42
HUD_PULSE_LIFT = 3
HUD_SCORE_SPEED = 12.
GOLD_HUD_TARGET = (HUD_COLUMNS[1]+HUD_ICON_OFFSET, HUD_ICON_Y)

# Code-drawn elemental bolts, bursts and healing.
VFX_QUALITY_LABELS = {"high": "Высокое", "medium": "Среднее", "low": "Низкое"}
VFX_DEFAULT_QUALITY = "high"
VFX_TRAIL_RATE = {"high": 21, "medium": 13, "low": 7}
VFX_BURST_COUNT = {"high": 10, "medium": 6, "low": 3}
VFX_MOTES = 360
VFX_RINGS = 48
VFX_HEAL_STREAMS = 18
VFX_ROTATIONS = 16
VFX_RANDOM_SEED = 7927
VFX_SHAKE_SECONDS = .27
VFX_SHAKE_MAX = 5.
VFX_HEAL_SECONDS = .62
VFX_HEAL_COLOR = (129, 252, 160)
VFX_BOLT_CORE = (255, 241, 207)
VFX_EMBER_SMOKE = (100, 70, 66)
VFX_SHADOW_CORE = (52, 33, 68)
VFX_STONE = (145, 117, 82)

# Interface timing, highlights and its small icon atlas.
HUD_GLYPHS = ("throne", "gold", "mine", "wave", "score", "damage", "range", "shield")
HUD_ICON = 34
UI_DRAG_DISTANCE = 7
UI_GOLD_SPEED = 12.
UI_WAVE_SPEED = 11.
UI_HOVER_SPEED = 17.
UI_HOVER_DELAY = .30
TOOLTIP_WIDTH = 310
TOOLTIP_MARGIN = 10
TOOLTIP_PAD = 14
TOOLTIP_GAP = 15
TOOLTIP_LINE = 20
TOOLTIP_TITLE_LINE = 22
TOOLTIP_SLIDE = 5
UI_TOOLTIP_FADE = .15
UI_GOLD_FLASH_SECONDS = .56
UI_ENTRANCE_SECONDS = .31
UI_MODAL_SECONDS = .24
UI_SCALES = (90, 100, 115)
UI_DEFAULT_SCALE = 100
UI_SCALE_PANEL = (380, 177, 520, 446)
UI_SCALE_SLIDER = (412, 490, 456, 28)
UI_SETTINGS_DONE = (720, 554, 146, 44)
UI_SAFE_FRAME = (24, 12, 1232, 766)
UI_BASE_SIZE = (1280, 800)
UI_MIN_WINDOW = (1100, 700)  # размер области игры для читаемости при масштабе 90%
UI_MIN_PIXELS = 13
UI_MAX_MINIMUM = 17
UI_LAYOUT_GAP = 10
INSPECTOR_SWAP_SECONDS = .19
INSPECTOR_SLIDE = 9
INSPECTOR_BAR_SPEED = 14.
INSPECTOR_BODY = (914, 166, 325, 303)
INSPECTOR_THRONE = (924, 479, 305, 73)
INSPECTOR_ACTIONS = ((924, 563, 148, 48), (1081, 563, 148, 48))
INSPECTOR_STATS = ((925, 282, 147, 45), (1080, 282, 148, 45))
INSPECTOR_TRACK = (47, 72, 65)
INSPECTOR_INSET = (17, 34, 34)
INSPECTOR_EMPHASIS = (166, 229, 203)
INSPECTOR_BAR_HEIGHT = 8
INSPECTOR_NAME_LEADING = 1.12
INSPECTOR_KEYWORDS = ("лечит", "замедляет", "оглушение", "щит", "мощный выстрел",
                      "по площади", "поджог", "лечение", "усиление", "пробой", "замедление",
                      "укрепление", "скорострельность")
UI_BANNER_SECONDS = 1.63
UI_PANEL_INSET = (26, 47, 43)
UI_CARD_FOCUS = (82, 111, 88)
UI_GHOST_FILL = (32, 54, 50, 231)
UI_BANNER_FILL = (23, 47, 44)
UI_TOOLTIP_FILL = (23, 43, 41)
UI_BAR_TRACK = (35, 54, 48)
UI_WARNING_FILL = (111, 49, 43)
UI_BUTTON_DOWN = (65, 89, 72)
UI_GOLD_DOWN = (211, 160, 94)


def blend(first: Color, second: Color, weight: float = .5) -> Color:
    """Mix two palette colors for hybrids and background transitions."""
    return (
        round(first[0] + (second[0] - first[0]) * weight),
        round(first[1] + (second[1] - first[1]) * weight),
        round(first[2] + (second[2] - first[2]) * weight),
    )



LEVEL_SECONDS = 2.4  # длительность баннера и подсветки в игровых секундах
LEVEL_FADE = .32  # время появления и исчезновения
LEVEL_SLIDE = 16  # смещение баннера в пикселях
LEVEL_PULSES = 2  # вспышки при открытии
XP_HOVER = (179, 59, 112, 29)  # область подсказки опыта
XP_TRACK = (182, 81, 105, 4)  # полоска под счётчиком опыта


MINE_UPGRADE_RECT = (926, 418, 300, 42)  # действие в инспекторе
MINE_STAGE_WIDTHS = (58, 64, 70)  # размер здания по уровням
ORE_RADIUS = 20  # радиус отметки жилы

# Раскладка веток в инспекторе: характеристики, сила пассивки и частота.
FIGHTER_BRANCHES = ((925,279,97,49), (1028,279,97,49), (1131,279,97,49),
                    (925,333,148,32), (1080,333,148,32))
PASSIVE_INFO = (925,333,303,32)
FIGHTER_INFO = (925,173,303,99)
FIGHTER_UP = (925,420,170,45)
FIGHTER_SELL = (1103,420,125,45)
RUNE_ROW = (925,390,303,27)
RUNE_CARDS = ((923,218,307,142),(923,371,307,142))
RUNE_CANCEL = (925,560,303,46)
PRICE_FADE = .22
RANGE_SEGMENTS = 38
UPGRADE_SECONDS = .56  # длительность вспышки на портрете, с
UPGRADE_GLOW = 120  # диаметр подсветки, пиксели

RALLY_BUTTON = (1044, 231, 181, 36)  # выбор точки сбора
TRAIN_BUTTONS = ((925, 375, 149, 41), (1079, 375, 149, 41),
                 (925, 422, 149, 41), (1079, 422, 149, 41))
REVIVE_BUTTONS = ((1111, 282, 117, 34), (1111, 326, 117, 34))
FLAG_SWAY = 3  # колебание полотна в пикселях
COUNTER_RADIUS = 27  # радиус эффекта ответного удара

# Размер, оттенок метки и подпись в подсказке.
ENEMY_SIZES.update(thief=40, saboteur=41, splitter=41, shielded=44, healer=42, flyer=47, digger=42, fragment=25)
ENEMY_FILL.update(thief=GOLD, saboteur=RED, splitter=ELEMENT_COLORS[4], shielded=ELEMENT_COLORS[1],
                  healer=MINT, flyer=ELEMENT_COLORS[6], digger=ELEMENT_COLORS[3], fragment=ELEMENT_COLORS[4])
ENEMY_NOTES = {
    "thief":"Крадёт золото и убегает. Убейте его, чтобы вернуть добычу.",
    "saboteur":"Отключает ближайшую шахту или бойца.",
    "splitter":"При гибели оставляет двух осколышей.",
    "shielded":"Иммунитет к огню. Используйте другие стихии.",
    "healer":"Лечит раненых союзников в круге.",
    "flyer":"Летит к Трону. Нужны воздух или дальние атаки.",
    "digger":"Под землёй неуязвим.",
    "fragment":"Малый осколок Делителя.",
}
FLIGHT_HEIGHT = 9  # высота полёта
FLIGHT_RATE = 6  # угловая частота взмахов
FLIGHT_SWAY = 3  # пиксели колебания
AURA_ALPHA = 24  # прозрачность зоны лечения
EMERGE_RADIUS = 36  # радиус кольца при выходе из земли
EMERGE_SPEED = 84  # скорость частиц земли
EMERGE_COUNT = 12  # частицы при выходе из земли

# Оформление режима и окна награды, координаты в базовом разрешении.
ENEMY_SIZES.update(warden=62, titan=78, dragon=98)
ENEMY_FILL.update(warden=GOLD, titan=RED, dragon=ELEMENT_COLORS[4])
ENDLESS_BUTTON = (96, 457, 510, 48)
INTERRUPT_BUTTON = BUTTON_ROW[0]  # во время боя вместо призыва
RELIC_BUTTONS = ((91, 323, 237, 119), (339, 323, 237, 119), (587, 323, 237, 119))
BOSS_SHADE = 145  # затемнение при появлении
BOSS_INTRO_FADE = .28  # длительность плавного появления
BOSS_RING = 62  # размер вспышки при перемещении
BOSS_COLOR = 4  # цвет магии

PERK_TONES = (MINT, BARRACKS_CLOTH, ELEMENT_COLORS[4])  # обычный, редкий, эпический
PERK_IN = .32  # появление карты в секундах
PERK_DELAY = .07  # задержка соседней карты
PERK_PICK = .27  # подтверждение выбора
PERK_HOVER = .12  # время подъёма
PERK_LIFT = 8  # пиксели при наведении
PERK_SLIDE = 31  # стартовое смещение
PERK_ROWS = 6  # строк на странице активных перков
PERK_SEED_BITS = 64  # размер независимого начального значения

# Панель подготовки и области выбора.
TRADE = (45,115,143,28)
CONTRACT = (196,115,184,28)
BANK = (537,115,123,28)
CAST_RECTS = ((43,714,60,44),(108,714,60,44),(173,714,61,44))
MARKET_IN = .28  # появление панелей, секунды
MARKET_SLIDE = 18  # смещение при открытии
SHIELD_RING = 46  # радиус эффекта щита
METEOR_OFFSET = (-110,-190)  # начало траектории относительно точки удара
METEOR_SIZE = 42  # диаметр огненного ядра
BOOST_RATE = 5.  # пульсация активной шахты

# Время раскрытия рецепта в секундах и радиус орбиты стихий.
RECIPE_TIME = 2.4
SECRET_TIME = 3.3
RECIPE_ORBIT = 84
RECIPE_TURNS = 1.25
# Доля времени на появление, исчезновение и схождение трёх стихий.
RECIPE_FADE_IN, RECIPE_FADE_OUT, RECIPE_CONVERGE = .14, .20, .33
RECIPE_RAYS = 12  # лучи вокруг портрета при тройном слиянии
RECIPE_PULSE = 12  # прибавка к размеру портрета при раскрытии

# Коллекция достижений и короткая лента в шапке инспектора.
AWARD_TIME = 3.8
AWARD_FADE = .24
AWARD_BRONZE = (222, 160, 114)
AWARD_SILVER = (192, 215, 233)
AWARD_GOLD = (255, 212, 112)
AWARD_LEVELS = (("Бронза", AWARD_BRONZE), ("Серебро", AWARD_SILVER), ("Золото", AWARD_GOLD))
AWARD_TOAST = (913,117,327,49)
AWARD_MENU = (96,94,304,56)
AWARD_PAUSE = (689,364,171,40)
AWARD_RESET = (647,517,221,31)
AWARD_CARD = (70,255,368,199)
AWARD_GAP = (18,15)
AWARD_COLUMNS = 3
AWARD_ROWS = 2


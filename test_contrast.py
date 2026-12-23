"""WCAG relative luminance checks for the game's text palette."""
import unittest

import theme as t


def luminance(rgb):
    def linear(channel):
        c = channel / 255
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    return sum(w * linear(c) for w, c in zip((.2126, .7152, .0722), rgb))


def contrast(ink, fill):
    light, dark = sorted((luminance(ink), luminance(fill)), reverse=True)
    return (light + .05) / (dark + .05)


def text_pairs():
    yield t.FIELD_REWARD, t.UI_TEXT_EDGE
    for ink in (t.UI_SECTION, t.UI_DESCRIPTION):
        yield ink, t.FIELD_BANNER_FILL
        yield ink, t.UI_TOOLTIP_FILL
    yield t.RED, t.TOAST_ERROR
    yield t.MINT, t.TOAST_BASE
    yield t.TEXT, t.SLOT_BADGE
    yield t.UI_CAPTION, t.SLOT_BADGE
    yield t.BG, t.SLOT_SELECTED_EDGE
    for ink in (t.BUTTON_PRICE, t.BUTTON_SHORT):
        yield ink, t.BUTTON_COST_BG
    for fill in (t.BUTTON_DANGER, t.BUTTON_DANGER_HOVER, t.BUTTON_DANGER_DOWN):
        yield t.TEXT, fill
    yield t.INSPECTOR_EMPHASIS, t.PANEL
    for ink in (t.TEXT, t.MINT, t.UI_CAPTION):
        yield ink, t.INSPECTOR_INSET
    for ink in (t.UI_SECTION, t.UI_VALUE, t.UI_CAPTION, t.MINT, t.GOLD, t.RED):
        yield ink, t.HUD_FILL
    for ink in (t.TEXT, t.UI_SECTION, t.UI_ENTITY, t.UI_DESCRIPTION, t.UI_CAPTION,
                t.MINT, t.GOLD, t.RED, t.RARE, t.CARD_COMMON, t.CARD_HYBRID):
        yield ink, t.PANEL
    for fill in (t.MENU_PANEL, t.OVERLAY_PANEL, t.UI_TOOLTIP_FILL, t.UI_BANNER_FILL):
        for ink in (t.TEXT, t.UI_SECTION, t.UI_CAPTION, t.GOLD, t.UI_VALUE):
            yield ink, fill
    yield t.UI_VALUE, t.UI_PANEL_INSET
    for fill in (t.CARD_BACK, t.SLOT_SELECTED):
        yield t.UI_CAPTION, fill
    for ink in (t.UI_DESCRIPTION, t.UI_SECTION, t.TEXT, t.GOLD, t.MINT):
        yield ink, t.UI_TEXT_EDGE
    for step in range(101):
        yield t.blend(t.GOLD, t.RED, step / 100), t.UI_TEXT_EDGE
    for ink in (*t.ELEMENT_COLORS, t.MUTED):
        yield t.blend(ink, t.ENEMY_HIT_WHITE, .32), t.UI_TEXT_EDGE
    for fill in (t.GOLD, t.PRIMARY_HOVER, t.UI_GOLD_DOWN):
        yield t.BG, fill
    for fill in (t.BUTTON_FILL, t.BUTTON_HOVER, t.UI_BUTTON_DOWN, t.DISABLED_FILL):
        ink = t.DISABLED_INK if fill == t.DISABLED_FILL else t.TEXT
        for step in range(101):
            yield ink, t.blend(fill, t.UI_WARNING_FILL, step / 100)


class TextContrastTests(unittest.TestCase):
    def test_palette_meets_aa(self):
        for ink, fill in text_pairs():
            self.assertGreaterEqual(contrast(ink, fill), 4.5, (ink, fill))

"""Responsive Pygame presentation. All combat positions remain in board coordinates."""
import math
import pygame as pg
import theme
from achievements_ui import TOAST
from game import FIELD, INSPECTOR, CONTROLS, MODAL, SOUND_PANEL, State


def project(point, source, target):
    return (target.x + round((point[0]-source.x)*target.w/source.w),
            target.y + round((point[1]-source.y)*target.h/source.h))


def window_size(requested, desktop):
    """Keep the field legible without forcing a window larger than the desktop."""
    return tuple(max(current,min(minimum,max(1,limit-margin)))
                 for current,minimum,limit,margin in zip(requested,theme.UI_MIN_WINDOW,desktop,(32,80)))


class Layout:
    def __init__(self, size, percent):
        w, h = size
        self.size, self.percent = size, percent
        self.window = pg.Rect((0, 0), size)
        self.base = min(w/theme.UI_BASE_SIZE[0], h/theme.UI_BASE_SIZE[1])
        self.frame = pg.Rect(theme.UI_SAFE_FRAME)
        self.zoom = min(self.base*percent/100, w/self.frame.w)
        self.menu = self.centered(self.frame, min(self.zoom,h/self.frame.h))
        gap = max(1, round(theme.UI_LAYOUT_GAP*self.base))
        hud = pg.Rect(theme.HUD_RECT)
        top = self.centered(hud, self.zoom)
        bottom = self.centered(CONTROLS, self.zoom)
        top.top = gap
        bottom.bottom = h-gap
        middle = bottom.top-top.bottom-2*gap
        side_scale = min(self.zoom, middle/INSPECTOR.h)
        side = self.centered(INSPECTOR, side_scale)
        board_scale = min(middle/FIELD.h, (w-side.w-3*gap)/FIELD.w)
        board = self.centered(FIELD, board_scale)
        board.left = (w-board.w-side.w-gap)//2
        side.left = board.right+gap
        board.centery = side.centery = (top.bottom+bottom.top)//2
        self.regions = ((hud,top),(FIELD,board),(INSPECTOR,side),(CONTROLS,bottom))
        smallest = min(dst.h/src.h for src,dst in self.regions)
        self.min_type = min(theme.UI_MAX_MINIMUM, math.ceil(theme.UI_MIN_PIXELS/smallest))

    def centered(self, source, factor):
        r = pg.Rect(0,0,max(1,round(source.w*factor)),max(1,round(source.h*factor)))
        r.center = self.window.center
        return r

    def regions_for(self, game):
        if game.album.open:
            return ((self.frame,self.menu),)
        if game.volume_open:
            return ((SOUND_PANEL, self.centered(SOUND_PANEL, self.zoom)),)
        if game.state is State.MENU:
            return ((self.frame,self.menu),)
        if game.state in (State.PAUSE, State.GAME_OVER):
            regions=((MODAL,self.centered(MODAL,self.zoom)),)
            if game.album.toast and game.album.can_notify(game):
                regions+=((TOAST,self.toast_rect()),)
            return regions
        return self.regions

    def toast_rect(self):
        side=self.regions[2][1]
        rect=self.centered(TOAST, min(self.zoom,side.width/TOAST.width))
        rect.midtop=side.midtop
        return rect

    def logical(self, point, game):
        for src, dst in self.regions_for(game):
            if dst.collidepoint(point) or game.volume_open:
                return project(point,dst,src)
        return (-1,-1)

    def physical(self, point):
        for src, dst in self.regions:
            if src.collidepoint(point):
                return project(point,src,dst)
        return project(point,self.regions[1][0],self.regions[1][1])


class Presenter:
    """Keep display resizing, hit testing and frame composition on one transform."""
    def __init__(self, game, display):
        self.game, self.display = game, display
        self.layout = None
        self.overlay = pg.Surface(theme.UI_BASE_SIZE,pg.SRCALPHA)
        self.refresh()
        game.pointer_position = self.pointer

    def pointer(self):
        return self.layout.logical(pg.mouse.get_pos(),self.game)

    def refresh(self):
        size = self.display.get_size()
        if not self.layout or size != self.layout.size:
            self.background = pg.transform.smoothscale(self.game.backdrop,size)
            self.shade = pg.Surface(size)
            self.shade.fill(theme.OVERLAY_TINT[:3])
        if not self.layout or size != self.layout.size or self.layout.percent != self.game.audio.ui_scale:
            self.layout = Layout(size,self.game.audio.ui_scale)
            if self.game.min_type != self.layout.min_type:
                self.game.min_type = self.layout.min_type
                self.game._caption.cache_clear()

    def event(self, event):
        self.refresh()
        if hasattr(event,"pos"):
            event = pg.event.Event(event.type,dict(event.dict,pos=self.layout.logical(event.pos,self.game)))
        self.game.event(event)

    def blit(self, image, source, dest):
        sub = image.subsurface(source)
        if source.size == dest.size:
            self.display.blit(sub,dest)
        elif sub.get_flags() & pg.SRCALPHA or sub.get_masks() != self.display.get_masks():
            self.display.blit(pg.transform.smoothscale(sub,dest.size),dest)
        else:
            pg.transform.smoothscale(sub,dest.size,self.display.subsurface(dest))

    def draw(self):
        self.refresh()
        g, layout = self.game, self.layout
        self.display.blit(self.background,(0,0))
        g.screen.blit(g.backdrop,(0,0))
        if g.album.open:
            g.album.draw(g)
            self.blit(g.screen,layout.frame,layout.menu)
            return
        if g.state is State.MENU:
            g.draw_menu()
            self.blit(g.screen,layout.frame,layout.menu)
        else:
            g.draw_battle(coins=False)
            for src,dst in layout.regions:
                self.blit(g.screen,src,dst)
            g.sales.flights(g,self.display,layout.physical)
            g.enemy_visuals.draw_coins(self.display,layout.physical)
            if g.state in (State.PAUSE, State.GAME_OVER):
                self.modal(MODAL,g.draw_modal_contents,g.ui.modal_time)
                if g.album.toast and g.album.can_notify(g):
                    self.paint_overlay(lambda:g.album.notify(g),TOAST,layout.toast_rect())
            else:
                self.floating()
        if g.volume_open:
            self.modal(SOUND_PANEL,g.draw_volume_controls,g.volume_open_time)

    def modal(self, rect, painter, age):
        progress = 1-(1-min(1,age/theme.UI_MODAL_SECONDS))**3
        self.shade.set_alpha(round(theme.OVERLAY_TINT[3]*progress))
        self.display.blit(self.shade,(0,0))
        self.paint_overlay(painter,rect,self.layout.centered(rect,self.layout.zoom),progress)

    def paint_overlay(self,painter,src,dst,opacity=1.):
        g = self.game
        previous = g.screen
        g.screen = self.overlay
        self.overlay.fill((0,0,0,0),src)
        try:
            painter()
        finally:
            g.screen = previous
        image = pg.transform.smoothscale(self.overlay.subsurface(src),dst.size)
        image.set_alpha(round(255*opacity))
        self.display.blit(image,dst)

    def floating(self):
        g = self.game
        drag = g.ui.drag
        if drag and drag.active:
            if isinstance(drag.index,int) and FIELD.collidepoint(drag.position) and not g.board.placement_error(g.cell_at(drag.position)):
                return
            src = g.drag_bounds(drag.position)
        elif g.ui.tooltip and g.ui.tooltip_alpha():
            pointer = g.pointer_position()
            if pointer == (-1,-1):
                return
            src = g.tooltip_layout(g.ui.tooltip,pointer,g.ui.tooltip_alpha())[0]
        else:
            return
        dst = self.layout.centered(src,self.layout.zoom)
        x,y = pg.mouse.get_pos()
        gap = round(theme.TOOLTIP_GAP*self.layout.zoom)
        dst.left = x+gap if x+gap+dst.w < self.layout.size[0] else x-gap-dst.w
        dst.top = y+gap if y+gap+dst.h < self.layout.size[1] else y-gap-dst.h
        if not (drag and drag.active):
            for source,target in self.layout.regions:
                if target.collidepoint((x,y)):
                    dst.y = project(src.topleft,source,target)[1]
                    if dst.collidepoint((x,y)):
                        dst.bottom = y-gap
                    break
        dst.clamp_ip(self.layout.window)
        painter = g.draw_drag_ghost if drag and drag.active else lambda: g.draw_tooltip(pointer)
        self.paint_overlay(painter,src,dst)

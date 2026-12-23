"""Prepared woodland scenery and delta-time effects for the battlefield."""

import logging
import math
from collections.abc import Callable
from pathlib import Path
from random import Random

import pygame as pg

import theme

V = pg.Vector2
GridLoader = Callable[[Path, object, int], list[pg.Surface]]


def cover(image: pg.Surface, size: tuple[int, int]) -> pg.Surface:
    """Scale and center-crop an illustration to cover a rectangular surface."""
    scale = max(size[0] / image.get_width(), size[1] / image.get_height())
    width, height = (max(dim, math.ceil(source * scale))
                     for dim, source in zip(size, image.get_size()))
    scaled = pg.transform.smoothscale(image, (width, height))
    return scaled.subsurface(((width - size[0]) // 2, (height - size[1]) // 2, *size)).copy()


def filled_texture(image: pg.Surface, size: int, inset: float) -> pg.Surface:
    """Crop an opaque interior region for repeatable terrain texture."""
    width, height = image.get_size()
    side = max(1, round(min(width, height) * inset))
    rect = pg.Rect(0, 0, side, side)
    rect.center = (width // 2, height // 2)
    return pg.transform.smoothscale(image.subsurface(rect).convert(), (size, size))


def texture_grid(image: pg.Surface) -> tuple[pg.Surface, ...]:
    """Reflect repeatable tile edges so neighboring texture patches meet."""
    return tuple(pg.transform.flip(image, bool(i & 1), bool(i & 2)) for i in range(4))


def feather_tile(image: pg.Surface) -> pg.Surface:
    """Blend optional grass detail into the base ground around the tile edges."""
    patch = pg.Surface(image.get_size(), pg.SRCALPHA)
    patch.blit(image, (0, 0))
    mask = pg.Surface(image.get_size(), pg.SRCALPHA)
    feather = max(1, image.get_width() // 5)
    for step in range(1, feather + 1):
        alpha = round(255 * step / feather)
        rect = mask.get_rect().inflate(-2 * step, -2 * step)
        pg.draw.rect(mask, (255, 255, 255, alpha), rect, border_radius=feather - step)
    patch.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
    return patch


def curve_route(points: list[V]) -> list[V]:
    """Round visible elbows while keeping the original route for simulation."""
    rounded = [points[0]]
    for previous, elbow, following in zip(points, points[1:], points[2:]):
        radius = min(theme.ROAD_CURVE, previous.distance_to(elbow) / 2,
                     elbow.distance_to(following) / 2)
        enter = elbow.move_towards(previous, radius)
        leave = elbow.move_towards(following, radius)
        for step in range(9):
            t = step / 8
            rounded.append(enter.lerp(elbow, t).lerp(elbow.lerp(leave, t), t))
    return [*rounded, points[-1]]


def stroke(
    surface: pg.Surface, route: list[V], color: theme.Color, width: int,
    offset: V | None = None,
) -> None:
    """Draw a continuous road stroke with rounded joins and end caps."""
    points = route if offset is None else [point + offset for point in route]
    pg.draw.lines(surface, color, False, points, width)
    for point in points:
        pg.draw.circle(surface, color, point, width // 2)


class Scenery:
    """Cache background art, terrain and crystal effects independently of combat."""

    def __init__(self, assets: Path, manifest: dict, load_grid: GridLoader) -> None:
        self.terrain: list[pg.Surface] = []
        self.props: dict[str, pg.Surface] = {}
        if "terrain" in manifest:
            self.terrain = load_grid(assets, manifest["terrain"], 4)
        props = manifest.get("map_props")
        if isinstance(props, dict):
            names = props.get("names")
            if names == ["platform", "throne_crystal", "shrub", "spruce"]:
                self.props = dict(zip(names, load_grid(assets, props, len(names))))
        files = manifest.get("scenery", {})
        self.road = self.load_picture(assets, files.get("road")) if isinstance(files, dict) else None
        self.woodland = (
            self.load_picture(assets, files.get("backdrop")) if isinstance(files, dict) else None
        )
        self.scaled: dict[tuple[str, int], pg.Surface] = {}
        self.light: dict[tuple[theme.Color, int], pg.Surface] = {}
        rng = Random(theme.MAP_SEED)
        self.fireflies = [(rng.random(), rng.random(), rng.random() * math.tau)
                          for _ in range(16)]
        self.grass: list[tuple[V, float]] = []

    @staticmethod
    def load_picture(assets: Path, filename: object) -> pg.Surface | None:
        """Load and crop an optional single image referenced by the manifest."""
        if not isinstance(filename, str):
            return None
        try:
            image = pg.image.load(assets / filename).convert_alpha()
            bounds = image.get_bounding_rect(min_alpha=32)
            return image.subsurface(bounds).copy() if bounds else None
        except (OSError, pg.error) as error:
            logging.info("Scenery image unavailable: %s", error)
            return None

    def sprite(self, name: str, size: int) -> pg.Surface | None:
        """Fit a reusable prop at its on-screen size."""
        if name not in self.props:
            return None
        key = name, size
        if key not in self.scaled:
            image = self.props[name]
            ratio = size / max(image.get_size())
            dims = tuple(max(1, round(dim * ratio)) for dim in image.get_size())
            self.scaled[key] = pg.transform.smoothscale(image, dims)
        return self.scaled[key]

    def backdrop(self, size: tuple[int, int]) -> pg.Surface | None:
        """Prepare a low-contrast woodland image behind the playing surface."""
        if self.woodland is None:
            return None
        trim = max(2, self.woodland.get_height() // 65)
        artwork = self.woodland.subsurface(self.woodland.get_rect().inflate(-2 * trim, -2 * trim))
        result = cover(artwork, size).convert()
        tint = pg.Surface(size, pg.SRCALPHA)
        tint.fill(theme.MAP_BACKDROP_TINT)
        result.blit(tint, (0, 0))
        return result

    def field(
        self, size: tuple[int, int], origin: V, tile: int, route: list[V],
        highlands: tuple[tuple[int, int], ...], extra_routes=(),
    ) -> pg.Surface:
        """Paint the static tilemap once, including the road's masked texture."""
        rng = Random(theme.MAP_SEED)
        surface = pg.Surface(size).convert()
        surface.fill(theme.FIELD_EDGE)
        fills = [filled_texture(cell, tile, .84) for cell in self.terrain]
        base = texture_grid(fills[0]) if fills else ()
        details = [[pg.transform.rotate(feather_tile(cell), rotation)
                    for rotation in (0, 90, 180, 270)] for cell in fills[1:]]
        self.grass.clear()
        for y in range(8):
            for x in range(14):
                corner = origin + V(x * tile, y * tile)
                center = corner + V(tile / 2, tile / 2)
                if base:
                    surface.blit(base[(x % 2) + 2 * (y % 2)], corner)
                    variant, = rng.choices(range(4), weights=theme.MAP_GRASS_WEIGHTS)
                    turn = rng.randrange(4)
                    if variant:
                        surface.blit(details[variant - 1][turn], corner)
                else:
                    delta = rng.randrange(-6, 7)
                    color = tuple(channel + delta for channel in theme.GRASS)
                    pg.draw.rect(surface, color, (*corner, tile, tile))
                if (x, y) in highlands or any(self.near_route(center, path, tile * .68) for path in (route,*extra_routes)):
                    continue
                edge = x in (0, 13) or y in (0, 7)
                if edge and rng.random() < .72:
                    plant = "spruce" if rng.random() < .6 else "shrub"
                    art = self.sprite(plant, 43 if plant == "spruce" else 31)
                    if art is not None:
                        surface.blit(art, art.get_rect(center=center))
                elif rng.random() < .25:
                    self.grass.append((center, rng.random() * math.tau))
        for path in (route,*extra_routes):
            self.draw_road(surface, curve_route(path), tile)
        shade = pg.Surface(size, pg.SRCALPHA)
        shade.fill(theme.MAP_EDGE_SHADE)
        for margin, tone in ((10, theme.MAP_VIGNETTE), (28, (0, 0, 0, 0))):
            pg.draw.rect(shade, tone, shade.get_rect().inflate(-2 * margin, -2 * margin),
                         border_radius=85)
        surface.blit(shade, (0, 0))
        return surface

    @staticmethod
    def near_route(point: V, route: list[V], radius: float) -> bool:
        """Keep vegetation away from the route and its shoulders."""
        for start, end in zip(route, route[1:]):
            delta = end - start
            t = max(0., min(1., (point - start).dot(delta) / delta.length_squared()))
            if point.distance_squared_to(start + delta * t) <= radius * radius:
                return True
        return False

    def draw_road(self, surface: pg.Surface, route: list[V], tile: int) -> None:
        """Combine rounded road edges with a clipped painted stone texture."""
        size = surface.get_size()
        doubled = tuple(2 * value for value in size)
        large_route = [point * 2 for point in route]
        edging = pg.Surface(doubled, pg.SRCALPHA)
        stroke(edging, large_route, theme.ROAD_SHADOW, theme.ROAD_SHADOW_WIDTH * 2, V(0, 6))
        stroke(edging, large_route, theme.ROAD_SHOULDER, theme.ROAD_SHOULDER_WIDTH * 2)
        stroke(edging, large_route, theme.ROAD_UNDERLAY, (theme.ROAD_WIDTH + 2) * 2)
        surface.blit(pg.transform.smoothscale(edging, size), (0, 0))
        if self.road is None:
            return
        stone = filled_texture(self.road, tile, .79)
        textures = texture_grid(stone)
        texture = pg.Surface(size, pg.SRCALPHA)
        for row, y in enumerate(range(0, size[1], tile)):
            for column, x in enumerate(range(0, size[0], tile)):
                texture.blit(textures[(column % 2) + 2 * (row % 2)], (x, y))
        mask = pg.Surface(doubled, pg.SRCALPHA)
        stroke(mask, large_route, (255, 255, 255), theme.ROAD_WIDTH * 2)
        mask = pg.transform.smoothscale(mask, size)
        texture.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
        surface.blit(texture, (0, 0))

    def ambient(self, screen: pg.Surface, field: pg.Rect, clock: float) -> None:
        """Draw small code-driven swaying grass and fireflies over the terrain."""
        offset = V(field.topleft)
        for base, phase in self.grass:
            point = base + offset
            sway = math.sin(clock * 1.65 + phase) * 2.3
            for shift in (-3, 0, 3):
                pg.draw.aaline(screen, theme.GRASS_SWAY, point + V(shift, 0),
                              point + V(shift * 1.4 + sway, -4 - (shift == 0) * 2))
        for x, y, phase in self.fireflies:
            light = (1 + math.sin(clock * 1.6 + phase)) / 2
            if light < .34:
                continue
            center = (field.left + 22 + x * (field.width - 44) + 8 * math.sin(clock + phase),
                      field.top + 40 + y * (field.height - 63) + 4 * math.cos(clock + phase))
            color = theme.blend(theme.GRASS, theme.FIREFLY, light * .67)
            pg.draw.circle(screen, color, center, 1 if light < .68 else 2)

    def glow(self, color: theme.Color, size: int) -> pg.Surface:
        """Cache a small radial glow for the throne's idle, hurt and heal states."""
        key = color, size
        if key not in self.light:
            glow = pg.Surface((size, size), pg.SRCALPHA)
            for radius in range(size // 2, 0, -1):
                strength = (.96 - radius / size * 1.9) ** 2
                pg.draw.circle(glow, (*color, round(172 * strength)), (size // 2, size // 2), radius)
            self.light[key] = glow
        return self.light[key]

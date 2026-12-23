"""Road projection and rally formation independent of the renderer."""
from pygame import Vector2 as V
from balance import RALLY_SPACING, RALLY_RANGE, RALLY_SNAP


def project(point, route):
    p = V(point)
    def segment(a, b):
        axis = b-a
        return a + axis * max(0, min(1, (p-a).dot(axis)/axis.length_squared())), a, b
    return min((segment(a,b) for a,b in zip(route, route[1:])),
               key=lambda item: p.distance_squared_to(item[0]))


def chosen_point(home, pointer, route):
    point = project(pointer, route)[0]
    if point.distance_to(home) <= RALLY_RANGE and point.distance_to(pointer) <= RALLY_SNAP:
        return point


def formation(home, selected, index, route):
    point, a, b = project(home if selected is None else selected, route)
    if index:
        for end in sorted((a,b), key=point.distance_to, reverse=True):
            other = point.move_towards(end, RALLY_SPACING)
            if other != point and home.distance_to(other) <= RALLY_RANGE:
                return other
    return point

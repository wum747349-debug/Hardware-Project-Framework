"""Check the copper geometry submitted to an offline PCB preview, in mm."""
from collections.abc import Mapping
from contextlib import contextmanager
from math import isfinite

from shapely import MultiPolygon, Polygon, get_coordinate_dimension, union_all
from shapely.errors import GEOSException

from .core import evidence, number, require, unique


@contextmanager
def geometry_evidence(emit, name):
    with evidence(emit, name):
        try:
            yield
        except GEOSException as exc:
            raise ValueError(f"unsupported geometry: {exc}") from exc


def area(shape):
    value = shape.area
    require(isfinite(value), "non-finite geometry area")
    return value


def polygon_union(shapes, label):
    if isinstance(shapes, (Polygon, MultiPolygon)):
        if shapes.is_empty:
            return Polygon()
        shapes = [shapes]
    require(not isinstance(shapes, (str, bytes, Mapping)), f"{label} needs polygon geometry")
    polygons = []
    for shape in shapes:
        require(isinstance(shape, (Polygon, MultiPolygon))
                and get_coordinate_dimension(shape) == 2 and shape.is_valid and area(shape) > 0,
                f"{label} contains non-polygonal, non-planar, invalid or degenerate geometry")
        polygons.append(shape)
    return union_all(polygons) if polygons else Polygon()


def copper_for_layer(shapes, holes):
    """Union planar copper polygons and subtract explicit through-hole or slot polygons."""
    return polygon_union(shapes, "source").difference(polygon_union(holes, "drills"))


def inspect(source, drawn, holes, emit, *, area_tol_mm2=0):
    """Compare source and submitted draw geometry keyed by layer.

    Include every layer in scope in source. Use an empty sequence or empty
    polygon for known empty geometry; a missing drawn key is missing evidence.
    Pass an empty sequence for known absence of through drills, or None if the
    drill inventory is unavailable. Tolerance is per layer and difference kind.
    """
    with geometry_evidence(emit, "preview"):
        tol = number(area_tol_mm2, zero=True)
        require(isinstance(source, Mapping) and source, "missing source layer inventory")
        require(isinstance(drawn, Mapping), "missing drawn layer inventory")
        unique(source)
        unique(drawn)

        drill_shape = None
        with geometry_evidence(emit, "drills"):
            require(holes is not None, "missing drill geometry")
            drill_shape = polygon_union(holes, "drills")

        for name in dict.fromkeys((*source, *drawn)):
            with geometry_evidence(emit, name):
                compare_layer(name, source, drawn, drill_shape, tol, emit)


def compare_layer(name, source, drawn, holes, tol, emit):
    if name not in drawn:
        emit("UNVERIFIED", name, "missing drawn layer geometry")
        return

    actual = polygon_union(drawn[name], "drawn")
    residual = area(actual.intersection(holes)) if holes is not None else 0
    if residual > tol:
        emit("FAIL", name, f"copper in drill openings: {residual:.12g} mm²")

    if name not in source:
        unexpected = area(actual)
        if unexpected > tol:
            emit("FAIL", name, f"copper on unexpected layer: {unexpected:.12g} mm²")
        return

    raw = polygon_union(source[name], "source")
    outside_drills = actual.difference(holes) if holes is not None else actual
    extra = area(outside_drills.difference(raw))
    if extra > tol:
        emit("FAIL", name, f"extra copper outside source layer geometry: {extra:.12g} mm²")

    if holes is None:
        return

    missing = area(raw.difference(holes).difference(actual))
    if missing > tol:
        emit("FAIL", name, f"missing copper: {missing:.12g} mm²")
    if max(residual, extra, missing) <= tol:
        emit("PASS", name, "submitted copper matches drilled source geometry")

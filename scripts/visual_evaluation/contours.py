"""Geometry helpers shared by deterministic matching and metrics."""

import math

import numpy as np
from scipy.spatial import cKDTree


def sample_paths(paths, spacing=0.0015, limit=192):
    """Sample each polyline by arclength so source vertex density does not dominate."""
    samples = []
    for path in paths:
        if len(path) < 2:
            continue
        points = np.asarray(path, dtype=float)
        distances = np.linalg.norm(np.diff(points, axis=0), axis=1)
        keep = np.r_[True, distances > 1e-10]
        points = points[keep]
        cumulative = np.r_[0, np.cumsum(distances[distances > 1e-10])]
        length = cumulative[-1]
        if length <= 1e-10:
            continue
        count = min(limit, max(8, math.ceil(length / spacing)))
        locations = np.linspace(0, length, count + 1)
        samples.append(np.column_stack([np.interp(locations, cumulative, axis) for axis in points.T]))
    return np.concatenate(samples) if samples else np.empty((0, 2))


def nearest_distances(source, target):
    return cKDTree(target).query(source)[0], cKDTree(source).query(target)[0]


def rgba(element, role):
    """Return encoded sRGB and effective alpha for a resolved solid paint."""
    if role == "text":
        paint = element.get("text_color_rgba") or element.get("fill_rgba") or element.get("fill")
        role = "fill"
    else:
        paint = element.get(f"{role}_rgba") or element.get(role)
    if not isinstance(paint, (tuple, list)) or len(paint) not in {3, 4}:
        return None
    alpha = paint[3] if len(paint) == 4 else 1
    alpha *= element.get("opacity", 1)
    alpha *= element.get(f"{role}_opacity") if element.get(f"{role}_opacity") is not None else 1
    return [*paint[:3], alpha]

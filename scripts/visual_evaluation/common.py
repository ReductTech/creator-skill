"""Shared report primitives and CLI output handling."""

import argparse
import json
import math
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


def write_json(path, document):
    with path.open("w", encoding="utf-8") as stream:
        json.dump(document, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


@contextmanager
def new_output(destination):
    """Publish a complete run at a fresh location while preserving existing files."""
    destination = Path(destination).absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Output already exists: {destination}. Choose a new directory.")
    with TemporaryDirectory(prefix=".figure-evaluation-", dir=destination.parent) as staging:
        result = Path(staging) / "result"
        result.mkdir()
        yield result
        if os.name == "nt":
            # Windows rename fails if another run already owns the destination.
            result.rename(destination)
        else:
            destination.mkdir()
            try:
                result.replace(destination)
            except OSError:
                if destination.is_dir() and not any(destination.iterdir()):
                    destination.rmdir()
                raise


def parse_bbox(value):
    try:
        bounds = tuple(float(part) for part in value.split(","))
        x0, y0, x1, y1 = bounds
        if not all(map(math.isfinite, bounds)) or x1 <= x0 or y1 <= y0:
            raise ValueError
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected finite x0,y0,x1,y1 with positive area") from exc
    return bounds


def box_fields(bounds):
    x0, y0, x1, y1 = bounds
    return {
        "bbox": list(bounds), "x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0,
        "center": [(x0 + x1) / 2, (y0 + y1) / 2],
    }


def intersection(a, b):
    bounds = [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]
    return bounds if bounds[0] <= bounds[2] and bounds[1] <= bounds[3] else None


def union_bounds(boxes):
    boxes = list(boxes)
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def bounds_iou(a, b):
    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1]) if box else 0

    overlap = area(intersection(a, b))
    total = area(a) + area(b) - overlap
    return overlap / total if total else None


def pdf_arguments(parser):
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--page", type=int, required=True, help="1-based PDF page number")
    parser.add_argument("--bbox", type=parse_bbox,
                        help="unrotated CropBox-relative PDF points, x0,y0,x1,y1")

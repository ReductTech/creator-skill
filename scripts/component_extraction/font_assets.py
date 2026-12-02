"""Wrap supported name-keyed PDF CFF subsets for editable browser text."""

from io import BytesIO
import re

from fontTools import agl
from fontTools.cffLib import CFFFontSet
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import newTable


def wrap_cff(data, family):
    cff = CFFFontSet()
    cff.decompile(BytesIO(data), None)
    top = cff[0]
    matrix = top.FontMatrix
    if matrix[0] <= 0 or matrix[1:3] != [0, 0] or matrix[0] != matrix[3] or any(matrix[4:]):
        raise ValueError("Unsupported PDF CFF FontMatrix")
    if hasattr(top, "ROS"):
        raise ValueError("CID-keyed CFF requires a PDF-specific character map")
    units = round(1/matrix[0])
    order, cmap, metrics, bounds = list(top.charset), {}, {}, []
    for name in order:
        if name != ".notdef":
            match = re.fullmatch(r"(?:uni([0-9A-Fa-f]{4})|u([0-9A-Fa-f]{4,6}))", name)
            unicode_text = chr(int(match[1] or match[2], 16)) if match else agl.toUnicode(name)
            if len(unicode_text) == 1:
                cmap[ord(unicode_text)] = name
        pen = BoundsPen(None)
        char = top.CharStrings[name]
        char.draw(pen)
        metrics[name] = (round(char.width), round(pen.bounds[0]) if pen.bounds else 0)
        if pen.bounds:
            bounds.append(pen.bounds)
    if not cmap or not bounds:
        raise ValueError("The CFF subset has no usable Unicode glyph map")
    ascent = max(0, round(max(b[3] for b in bounds)))
    descent = min(0, round(min(b[1] for b in bounds)))
    builder = FontBuilder(units,isTTF=False)
    # A PDF subset provides no trustworthy creation timestamp.
    builder.font["head"].created = 2082844800
    builder.font["head"].modified = 2082844800
    builder.font.recalcTimestamp = False
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(cmap)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=ascent,descent=descent)
    builder.setupNameTable({key: family for key in ("familyName","uniqueFontIdentifier","fullName","psName")}
                           | {"styleName":"Regular"})
    builder.setupOS2(sTypoAscender=ascent,sTypoDescender=descent,usWinAscent=ascent,usWinDescent=-descent)
    builder.setupPost()
    builder.setupMaxp()
    table = newTable("CFF ")
    table.cff = cff
    builder.font["CFF "] = table
    stream = BytesIO()
    builder.font.save(stream)
    return stream.getvalue(), set(cmap)

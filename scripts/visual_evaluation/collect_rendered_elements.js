(root, { selected }) => {
  const svgNS = "http://www.w3.org/2000/svg";
  const scroll = [window.scrollX, window.scrollY];
  const elements = [];
  const issues = [];
  const definitions = new Set(["defs", "symbol", "clippath", "mask", "pattern", "marker",
    "lineargradient", "radialgradient", "filter", "metadata", "desc", "title", "style", "script"]);
  const svgGeometry = new Set(["rect", "circle", "ellipse", "line", "polyline", "polygon", "path"]);
  const paintContext = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true });
  const colors = new Map();
  function color(value) {
    if (!value || !CSS.supports("color", value)) return null;
    if (!colors.has(value)) {
      paintContext.clearRect(0, 0, 1, 1);
      paintContext.fillStyle = value;
      paintContext.fillRect(0, 0, 1, 1);
      colors.set(value, Array.from(paintContext.getImageData(0, 0, 1, 1).data, n => n / 255));
    }
    return colors.get(value);
  }

  const rectBox = rect => [rect.x, rect.y, rect.x + rect.width, rect.y + rect.height];
  const docBox = bounds => bounds.map((value, index) => value + scroll[index % 2]);
  const boundsOf = points => [
    Math.min(...points.map(p => p[0])), Math.min(...points.map(p => p[1])),
    Math.max(...points.map(p => p[0])), Math.max(...points.map(p => p[1])),
  ];
  const mapPoint = (matrix, [x, y]) => {
    return [matrix.a * x + matrix.c * y + matrix.e, matrix.b * x + matrix.d * y + matrix.f];
  };
  const matrixValues = matrix => matrix ? [matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f] : null;
  const boxFields = bbox => ({
    bbox, x: bbox[0], y: bbox[1], width: bbox[2] - bbox[0], height: bbox[3] - bbox[1],
    center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
  });
  const intersect = (a, b) => {
    const box = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
    return box[0] <= box[2] && box[1] <= box[3] ? box : null;
  };
  const windowBox = [0, 0, Math.max(innerWidth, document.documentElement.scrollWidth),
    Math.max(innerHeight, document.documentElement.scrollHeight)];
  const figureBox = selected ? docBox(rectBox(root.getBoundingClientRect())) : windowBox;
  const figure = { bbox: figureBox, screen_bbox: selected ? rectBox(root.getBoundingClientRect()) : null };
  const zeroSize = bbox => bbox[2] === bbox[0] || bbox[3] === bbox[1];
  const cssNumber = value => Number.parseFloat(value) || 0;

  function samplePath(geometry) {
    const length = geometry.getTotalLength();
    if (!length) return [];
    const count = Math.min(256, Math.max(24, Math.ceil(length / 2)));
    return Array.from({ length: count + 1 }, (_, i) => {
      const point = geometry.getPointAtLength(i * length / count);
      return [point.x, point.y];
    });
  }

  function contours(node, tag) {
    if (!(node instanceof SVGGeometryElement)) return [];
    if (tag !== "path") return [samplePath(node)].filter(path => path.length);
    const computed = getComputedStyle(node).d;
    const data = computed.startsWith('path("') ? computed.slice(6, -2) : node.getAttribute("d");
    const subpaths = data?.match(/[mM][^mM]*/g) ?? [];
    if (subpaths.length < 2) return [samplePath(node)].filter(path => path.length);
    let offset = [0, 0];
    return subpaths.map(data => {
      const path = document.createElementNS(svgNS, "path");
      path.setAttribute("d", data);
      const points = samplePath(path);
      const [x, y] = data.startsWith("m") ? offset : [0, 0];
      const moved = points.map(([px, py]) => [px + x, py + y]);
      if (moved.length) offset = moved.at(-1);
      else {
        // A moveto with no painted segments still changes the current point.
        const point = path.getPointAtLength(0);
        offset = [point.x + x, point.y + y];
      }
      return moved;
    }).filter(path => path.length);
  }

  function localGeometry(node, tag, matrix) {
    if (!matrix || typeof node.getBBox !== "function") return {};
    const bounds = rectBox(node.getBBox());
    const viewportSvg = node.ownerSVGElement || (tag === "svg" ? node : null);
    const svgMatrix = viewportSvg?.getScreenCTM();
    const corners = [[bounds[0], bounds[1]], [bounds[2], bounds[1]],
      [bounds[2], bounds[3]], [bounds[0], bounds[3]]];
    const paths = contours(node, tag);
    const renderedPaths = paths.map(path => path.map(point => {
      const [x, y] = mapPoint(matrix, point);
      return [x + scroll[0], y + scroll[1]];
    }));
    const viewBox = viewportSvg?.viewBox.baseVal;
    return {
      local_bbox: bounds, local_paths: paths, paths: renderedPaths,
      svg_viewbox: viewBox ? [viewBox.x, viewBox.y, viewBox.width, viewBox.height] : null,
      viewbox_bbox: svgMatrix && (svgMatrix.a * svgMatrix.d - svgMatrix.b * svgMatrix.c) !== 0
        ? boundsOf(corners.map(point => mapPoint(svgMatrix.inverse(), mapPoint(matrix, point)))) : null,
      svg_screen_ctm: matrixValues(svgMatrix),
    };
  }

  function append(tag, bbox, parent, state, properties) {
    const id = "html-" + String(elements.length + 1).padStart(6, "0");
    const coverage = state.clip && intersect(bbox, state.clip);
    const visible = Boolean(coverage && properties.visibility_reasons.length === 0);
    const { eligible, ...details } = properties;
    const item = {
      element_id: id, element_type: tag, ...boxFields(bbox), visible_bbox: coverage,
      visible, score_eligible: visible && eligible, zero_size: zeroSize(bbox),
      parent_id: parent?.element_id ?? null, depth: parent ? parent.depth + 1 : 0,
      paint_order: elements.length, status: "extracted", ...details,
    };
    elements.push(item);
    return item;
  }

  function styleState(node, style, inherited) {
    const svg = node.namespaceURI === svgNS;
    const tag = node.localName.toLowerCase();
    const overflow = !svg || tag === "svg";
    let clip = inherited.clip;
    if (clip && overflow && node !== document.body && node !== document.documentElement) {
      const box = docBox(rectBox(node.getBoundingClientRect()));
      const clipping = ["hidden", "clip", "auto", "scroll"];
      if (clipping.includes(style.overflowX)) clip = intersect(clip, [box[0], clip[1], box[2], clip[3]]);
      if (clip && clipping.includes(style.overflowY)) clip = intersect(clip, [clip[0], box[1], clip[2], box[3]]);
    }
    return {
      clip, opacity: inherited.opacity * cssNumber(style.opacity),
      suppressed: inherited.suppressed || style.display === "none" || style.contentVisibility === "hidden" ||
        (svg && definitions.has(tag)),
      approximate: inherited.approximate || style.clipPath !== "none" || style.maskImage !== "none" || style.filter !== "none",
    };
  }

  function visit(node, parent, inherited, svgId = null) {
    const tag = node.localName.toLowerCase();
    const svg = node.namespaceURI === svgNS;
    const style = getComputedStyle(node);
    const state = styleState(node, style, inherited);
    const screen = rectBox(node.getBoundingClientRect());
    const matrix = svg && typeof node.getScreenCTM === "function" ? node.getScreenCTM() : null;
    let geometry = {};
    if (!state.suppressed && matrix) {
      try {
        geometry = localGeometry(node, tag, matrix);
      } catch (error) {
        issues.push({ status: "partial", feature: "svg_geometry", dom_id: node.id || null, detail: String(error) });
      }
    }
    const bbox = docBox(screen);
    const fill = svg ? style.fill : style.backgroundColor;
    const stroke = svg ? style.stroke : style.borderTopColor;
    const fillColor = color(fill);
    const strokeColor = color(stroke);
    const strokeWidth = cssNumber(svg ? style.strokeWidth : style.borderTopWidth);
    const paintedStroke = stroke !== "none" && strokeWidth > 0 &&
      (strokeColor === null || strokeColor[3] > 0) && (!svg || cssNumber(style.strokeOpacity) > 0);
    const paintedFill = fill !== "none" && (fillColor === null || fillColor[3] > 0) &&
      (!svg || cssNumber(style.fillOpacity) > 0);
    const isSvgText = svg && tag === "text";
    const isImage = svg ? tag === "image" : ["img", "canvas", "video"].includes(tag);
    const anyBorder = !svg && ["Top", "Right", "Bottom", "Left"].some(side =>
      cssNumber(style["border" + side + "Width"]) > 0 && color(style["border" + side + "Color"])?.[3] > 0);
    const svgPaint = svgGeometry.has(tag) && (paintedStroke || (tag !== "line" && paintedFill));
    const cssPaint = paintedFill || anyBorder || style.backgroundImage !== "none" || style.boxShadow !== "none";
    const eligible = svg ? svgPaint || isImage || isSvgText || tag === "use"
      : isImage || (node !== root && node !== document.body && cssPaint);
    const drawableLine = Boolean(geometry.paths?.length && paintedStroke);
    const commonReasons = [];
    if (state.suppressed) commonReasons.push("non_rendering_subtree");
    if (style.visibility !== "visible") commonReasons.push("visibility");
    if (state.opacity === 0) commonReasons.push("opacity");
    const reasons = [...commonReasons];
    if (zeroSize(bbox) && !drawableLine) reasons.push("zero_size");
    if (svgGeometry.has(tag) && !svgPaint) reasons.push("no_paint");
    if (tag === "img" && !node.naturalWidth) reasons.push("image_unavailable");
    if (isSvgText && !paintedFill && !paintedStroke) reasons.push("no_paint");
    const scale = matrix ? Math.hypot(matrix.c, matrix.d) : 1;
    const text = isSvgText ? node.textContent : [...node.childNodes]
      .filter(child => child.nodeType === Node.TEXT_NODE).map(child => child.textContent).join("");
    const approximateBox = !svg && cssPaint && style.transform === "none" &&
      !cssNumber(style.borderTopLeftRadius) && !cssNumber(style.borderTopRightRadius) &&
      !cssNumber(style.borderBottomLeftRadius) && !cssNumber(style.borderBottomRightRadius);
    const [x0, y0, x1, y1] = bbox;
    const hasBorder = strokeWidth > 0 && paintedStroke;
    const partial = state.approximate || ["use", "canvas", "video", "iframe"].includes(tag);
    const item = append(tag, bbox, parent, inherited, {
      namespace: svg ? "svg" : "html", text_content: text.trim(), screen_bbox: screen,
      fill, fill_rgba: fillColor, stroke: hasBorder ? stroke : null, stroke_rgba: hasBorder ? strokeColor : null,
      stroke_width: hasBorder ? strokeWidth : null, opacity: state.opacity,
      fill_opacity: svg ? cssNumber(style.fillOpacity) : 1, stroke_opacity: svg ? cssNumber(style.strokeOpacity) : 1,
      font_family: style.fontFamily, font_size: cssNumber(style.fontSize),
      rendered_font_size: cssNumber(style.fontSize) * scale,
      text_color_rgba: isSvgText ? fillColor : color(style.color),
      direction: style.direction, writing_mode: style.writingMode, font_weight: style.fontWeight,
      transform: matrixValues(matrix) ?? style.transform, css_transform: style.transform,
      dom_id: node.id || null, svg_id: svgId, visibility_reasons: reasons,
      attributes: Array.from(node.attributes, attr => [attr.name, attr.value]),
      path_data: svg ? node.getAttribute("d") : null,
      marker_start: svg ? style.markerStart : null, marker_end: svg ? style.markerEnd : null,
      stroke_dasharray: svg ? style.strokeDasharray : null,
      ...(isImage ? { image_width: node.naturalWidth ?? null, image_height: node.naturalHeight ?? null } : {}),
      source: { kind: "rendered_dom", tag, dom_id: node.id || null },
      eligible, status: partial ? "partial" : "extracted",
      paint_limitation: partial ? "complex paint, occlusion, or referenced content" : null,
      ...(approximateBox ? { paths: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]] } : {}),
      ...geometry,
    });
    if (svg && tag === "svg") {
      svgId = item.element_id;
      item.svg_id = svgId;
    }

    if (!svg && !["script", "style", "textarea"].includes(tag)) {
      for (const [index, child] of [...node.childNodes].entries()) {
        if (child.nodeType !== Node.TEXT_NODE || !child.textContent.trim()) continue;
        const range = document.createRange();
        range.selectNode(child);
        const textScreen = rectBox(range.getBoundingClientRect());
        const textBox = docBox(textScreen);
        const textColor = color(style.color);
        const textReasons = [...commonReasons];
        if (zeroSize(textBox)) textReasons.push("zero_size");
        if (!textColor?.[3]) textReasons.push("no_paint");
        append("text", textBox, item, state, {
          namespace: "html", text_content: child.textContent.trim(), screen_bbox: textScreen,
          fill: style.color, fill_rgba: textColor, stroke: null, stroke_width: null, opacity: state.opacity,
          font_family: style.fontFamily, font_size: cssNumber(style.fontSize),
          rendered_font_size: cssNumber(style.fontSize), text_color_rgba: textColor,
          font_weight: style.fontWeight, direction: style.direction, writing_mode: style.writingMode,
          transform: style.transform, svg_id: svgId, visibility_reasons: textReasons,
          source: { kind: "dom_text_range", text_node_index: index }, eligible: true,
        });
      }
    }

    for (const child of node.children) visit(child, item, state, svgId);
  }

  let inherited = { clip: figureBox, opacity: 1, suppressed: false, approximate: false };
  const ancestors = [];
  for (let node = root.parentElement; node; node = node.parentElement) ancestors.unshift(node);
  for (const ancestor of ancestors) inherited = styleState(ancestor, getComputedStyle(ancestor), inherited);
  visit(root, null, inherited);
  const rootIsSvg = root.namespaceURI === svgNS && root.localName === "svg";
  const svgCandidates = rootIsSvg ? [root] : [...root.querySelectorAll("svg")].filter(node =>
    !node.ownerSVGElement && node.getBoundingClientRect().width > 0 && node.getBoundingClientRect().height > 0
  );
  if (svgCandidates.length === 1) {
    const svg = svgCandidates[0];
    const viewBox = svg.viewBox.baseVal;
    figure.svg = {
      is_selected_root: rootIsSvg,
      viewbox: [viewBox.x, viewBox.y, viewBox.width, viewBox.height],
      viewport_bbox: docBox(rectBox(svg.getBoundingClientRect())),
      screen_ctm: matrixValues(svg.getScreenCTM()),
      preserve_aspect_ratio: svg.getAttribute("preserveAspectRatio") || "xMidYMid meet",
    };
  }
  if (figureBox[2] <= figureBox[0] || figureBox[3] <= figureBox[1]) {
    throw new Error("Figure has no visible layout area");
  }
  return {
    figure, elements, issues,
    coordinate_space: { viewport: [innerWidth, innerHeight], device_pixel_ratio: devicePixelRatio, scroll },
  };
}

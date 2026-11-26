// Measures the rendered HTML poster so build_pptx.py can rebuild it with native PowerPoint objects.
// Run in a page of exactly 4494 x 3179 CSS px (A0 landscape at 96 dpi) once fonts are loaded.
// Returns a JSON string: {page, boxes, texts, lists, table, svgs, images, charts, trace}.
(() => {
  const px = v => parseFloat(v) || 0;
  const cs = el => getComputedStyle(el);
  const R = r => [r.left + scrollX, r.top + scrollY, r.width, r.height].map(v => Math.round(v * 100) / 100);
  const rect = el => R(el.getBoundingClientRect());
  const content = el => {
    const r = el.getBoundingClientRect(), s = cs(el);
    return R({left: r.left + px(s.borderLeftWidth) + px(s.paddingLeft), top: r.top + px(s.borderTopWidth) + px(s.paddingTop),
              width: r.width - px(s.borderLeftWidth) - px(s.borderRightWidth) - px(s.paddingLeft) - px(s.paddingRight),
              height: r.height - px(s.borderTopWidth) - px(s.borderBottomWidth) - px(s.paddingTop) - px(s.paddingBottom)});
  };
  const textRect = (el, skip) => {           // bbox of the element's own text (skipping e.g. badges / swatches)
    const range = document.createRange(); let box = null;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const n = walker.currentNode;
      if (!n.textContent.trim() || (skip && n.parentElement.closest(skip))) continue;
      range.selectNodeContents(n);
      for (const r of range.getClientRects()) {
        box = box ? {left: Math.min(box.left, r.left), top: Math.min(box.top, r.top), right: Math.max(box.right, r.right), bottom: Math.max(box.bottom, r.bottom)}
                  : {left: r.left, top: r.top, right: r.right, bottom: r.bottom};
      }
    }
    return box ? R({left: box.left, top: box.top, width: box.right - box.left, height: box.bottom - box.top}) : null;
  };
  const font = el => {
    const s = cs(el);
    return {ff: s.fontFamily, fs: px(s.fontSize), fw: +s.fontWeight || 400, it: s.fontStyle === "italic", color: s.color,
            lh: s.lineHeight === "normal" ? null : px(s.lineHeight), ls: s.letterSpacing === "normal" ? 0 : px(s.letterSpacing),
            up: s.textTransform === "uppercase", ta: s.textAlign};
  };
  const isBlock = el => ["block", "list-item", "flex", "grid", "table"].includes(cs(el).display);
  // paragraphs of styled runs; <br> and block-level children start new paragraphs
  const paras = (el, skip) => {
    const out = [[]];
    const walk = node => {
      for (const ch of node.childNodes) {
        if (ch.nodeType === 3) {
          const t = ch.textContent.replace(/\s+/g, " ");
          if (!t) continue;
          const p = ch.parentElement, s = cs(p);
          const run = {t, ...font(p)};
          const bg = s.backgroundColor;
          if (p !== el && !isBlock(p) && bg && bg !== "rgba(0, 0, 0, 0)" && bg !== "transparent") run.hl = bg;
          if (/[؀-ۿ]/.test(t)) run.arabic = true;
          out[out.length - 1].push(run);
        } else if (ch.nodeType === 1) {
          if (skip && ch.matches(skip)) continue;
          if (ch.tagName === "BR") { out.push([]); continue; }
          const blk = isBlock(ch);
          if (blk && out[out.length - 1].length) out.push([]);
          walk(ch);
          if (blk) out.push([]);
        }
      }
    };
    walk(el);
    return out.map(p => {
      if (p.length) { p[0].t = p[0].t.replace(/^\s+/, ""); p[p.length - 1].t = p[p.length - 1].t.replace(/\s+$/, ""); }
      return p.filter(r => r.t.length);
    }).filter(p => p.length);
  };
  const boxStyle = el => {
    const s = cs(el);
    const side = k => ({w: px(s[`border${k}Width`]), c: s[`border${k}Color`], st: s[`border${k}Style`]});
    return {bg: s.backgroundColor, radius: px(s.borderTopLeftRadius), top: side("Top"), right: side("Right"), bottom: side("Bottom"), left: side("Left")};
  };

  const out = {page: [document.documentElement.scrollWidth, document.documentElement.scrollHeight], bg: cs(document.body).backgroundColor,
               boxes: [], texts: [], lists: [], table: null, svgs: [], images: [], charts: [], trace: [], fontsReady: document.fonts.status};
  const seen = new Set();
  const addBox = (el, kind) => { out.boxes.push({kind, rect: rect(el), ...boxStyle(el)}); };
  const addText = (el, kind, opts = {}) => {
    if (seen.has(el)) return; seen.add(el);
    const ps = paras(el, opts.skip);
    if (!ps.length) return;
    out.texts.push({kind, rect: opts.useTextRect ? textRect(el, opts.skip) : content(el), paras: ps, base: font(el)});
  };

  // ---------- backgrounds and boxes, in paint order
  addBox(document.querySelector("header"), "header");
  document.querySelectorAll("header .ring").forEach(el => addBox(el, "ring"));
  addBox(document.querySelector("header .qr"), "qr");
  document.querySelectorAll("main section").forEach(el => addBox(el, "section"));
  document.querySelectorAll("h2 .n").forEach(el => addBox(el, "badge"));
  document.querySelectorAll(".note, .tile, .kpi, .rulebox, .trio > div").forEach(el => addBox(el, "card"));
  document.querySelectorAll(".legend-row i").forEach(el => addBox(el, "swatch"));
  document.querySelectorAll(".funnel .bar").forEach(el => addBox(el, "bar"));
  document.querySelectorAll(".role").forEach(el => addBox(el, "role"));

  // ---------- text blocks
  const T = (sel, kind, opts) => document.querySelectorAll(sel).forEach(el => addText(el, kind, opts));
  T("header h1", "h1"); T("header .sub", "sub"); T("header .who", "who"); T("header .qr div", "qrtext");
  T("h2", "h2", {skip: ".n", useTextRect: true});
  T("h2 .n", "badge");
  T(".note", "note");
  T(".legend-row > span", "legend", {skip: "i", useTextRect: true});
  T(".funnel > span", "funnel");
  T(".tile .big", "tilebig"); T(".tile > div", "tiletext");
  T("p.lead, p.question, section > p", "para");
  T("h3", "h3");
  T(".role", "role");
  T(".trio > div", "trio");
  T(".rulebox", "rule");
  T(".chartcap", "chartcap"); T(".chartsub", "chartsub");
  T(".kpi .lab", "kpilab"); T(".kpi .val", "kpival"); T(".kpi > div:last-child", "kpitext");
  T("section .small p", "para");
  T("footer > div", "footer");
  // small/muted description divs that hold text directly (not containers already handled)
  document.querySelectorAll("section div.small").forEach(el => { if (!el.querySelector("p") && !seen.has(el)) addText(el, "para"); });

  // ---------- bullet lists
  document.querySelectorAll("ul.tight").forEach(ul => {
    const s = cs(ul);
    out.lists.push({rect: content(ul), padLeft: px(s.paddingLeft), base: font(ul),
                    items: [...ul.children].map(li => ({rect: rect(li), paras: paras(li), mb: px(cs(li).marginBottom)}))});
    ul.querySelectorAll("*").forEach(e => seen.add(e));
  });

  // ---------- numbered trace (circles are CSS pseudo-elements, measured from their styles)
  document.querySelectorAll("ol.trace li").forEach((li, i, all) => {
    const r = li.getBoundingClientRect(), b = getComputedStyle(li, "::before"), a = getComputedStyle(li, "::after");
    out.trace.push({rect: rect(li), text: {rect: content(li), paras: paras(li), base: font(li)},
                    circle: {x: r.left + px(b.left), y: r.top + px(b.top), d: px(b.width), bg: b.backgroundColor, color: b.color,
                             font: {ff: b.fontFamily, fs: px(b.fontSize)}, n: i + 1},
                    line: i < all.length - 1 ? {x: r.left + px(a.left), y1: r.top + px(a.top), y2: r.bottom - px(a.bottom), w: px(a.width), c: a.backgroundColor} : null});
  });

  // ---------- stakeholder table
  const stk = document.querySelector(".stk");
  if (stk) {
    const s = cs(stk);
    out.table = {rect: rect(stk), topBorder: {w: px(s.borderTopWidth), c: s.borderTopColor}, cells: [...stk.children].map(c => {
      const cs2 = cs(c);
      return {rect: rect(c), cls: c.className, paras: paras(c), base: font(c), span: cs2.gridColumnStart === "2" && cs2.gridColumnEnd.includes("span") ? 2 : 1,
              pad: [px(cs2.paddingTop), px(cs2.paddingRight), px(cs2.paddingBottom), px(cs2.paddingLeft)],
              bottom: {w: px(cs2.borderBottomWidth), c: cs2.borderBottomColor}};
    })};
  }

  // ---------- images
  document.querySelectorAll("img").forEach(im => out.images.push({src: im.getAttribute("src"), rect: rect(im), radius: px(cs(im).borderTopLeftRadius),
                                                                  border: {w: px(cs(im).borderTopWidth), c: cs(im).borderTopColor}}));

  // ---------- SVGs: diagrams become shapes; charts are rebuilt as native charts from their data
  document.querySelectorAll("section svg").forEach((svg, idx) => {
    const label = svg.getAttribute("aria-label") || "";
    const isChart = /Line chart|Paired bars/.test(label);
    const entry = {idx, rect: rect(svg), label, chart: isChart, prims: []};
    {   // charts are converted to shapes too (Google Slides turns PowerPoint charts into pictures)
      for (const el of svg.querySelectorAll("rect, circle, path, line, polyline, text")) {
        if (el.closest("defs") || el.closest("marker")) continue;
        if (el.tagName === "text" && el.closest("text") !== el) continue;
        const s = cs(el), m = el.getScreenCTM();
        const sc = Math.hypot(m.a, m.b);
        const P = (x, y) => [m.a * x + m.c * y + m.e + scrollX, m.b * x + m.d * y + m.f + scrollY];
        const base = {tag: el.tagName, fill: s.fill, stroke: s.stroke, sw: px(s.strokeWidth) * sc, dash: s.strokeDasharray,
                      marker: el.getAttribute("marker-end") || "", cap: s.strokeLinecap, scale: sc};
        const A = k => parseFloat(el.getAttribute(k) || "0");
        if (el.tagName === "rect") {
          const [x, y] = P(A("x"), A("y"));
          entry.prims.push({...base, x, y, w: A("width") * sc, h: A("height") * sc, rx: A("rx") * sc});
        } else if (el.tagName === "circle") {
          const [cx, cy] = P(A("cx"), A("cy"));
          entry.prims.push({...base, cx, cy, r: A("r") * sc});
        } else if (el.tagName === "path" && /[a-z]/.test(el.getAttribute("d"))) {
          // relative commands with arcs: the rounded bars of the bar chart -> a rounded rectangle from the bbox
          const bb = el.getBBox(); const [x, y] = P(bb.x, bb.y);
          entry.prims.push({...base, tag: "rect", x, y, w: bb.width * sc, h: bb.height * sc, rx: 6 * sc});
        } else if (el.tagName === "path" || el.tagName === "line" || el.tagName === "polyline") {
          let pts = [];
          if (el.tagName === "line") pts = [P(A("x1"), A("y1")), P(A("x2"), A("y2"))];
          else if (el.tagName === "polyline") pts = el.getAttribute("points").trim().split(/\s+/).map(p => P(...p.split(",").map(Number)));
          else {
            const toks = el.getAttribute("d").match(/[MLHVZ]|-?\d*\.?\d+/gi); let cmd = "", x = 0, y = 0, i = 0;
            while (i < toks.length) {
              if (/[MLHVZ]/i.test(toks[i])) { cmd = toks[i++]; if (cmd.toUpperCase() === "Z") { pts.push(pts[0]); continue; } }
              if (cmd === "M" || cmd === "L") { x = +toks[i++]; y = +toks[i++]; }
              else if (cmd === "H") { x = +toks[i++]; } else if (cmd === "V") { y = +toks[i++]; } else { i++; continue; }
              pts.push(P(x, y));
            }
          }
          if (pts.length >= 2) entry.prims.push({...base, pts});
        } else if (el.tagName === "text") {
          const tp = el.querySelector("textPath");
          const angle = Math.round(Math.atan2(m.b, m.a) * 180 / Math.PI);
          const f = font(el);
          if (tp) {
            const ring = svg.querySelector(tp.getAttribute("href"));
            const c = ring.getAttribute("d").match(/M\s*([\d.]+)\s+([\d.]+)\s*m\s*-([\d.]+)/);
            const [cx, cy] = P(+c[1], +c[2]);
            entry.prims.push({tag: "ringtext", cx, cy, r: +c[3] * sc, text: tp.textContent.trim(), font: f, ls: px(cs(el).letterSpacing) || 0, fill: s.fill});
          } else {
            // runs from tspans; bbox from the renderer; unrotated size from the text's own box
            const runs = [];
            el.childNodes.forEach(n => {
              const t = n.textContent; if (!t) return;
              const fe = n.nodeType === 1 ? n : el;
              const fs2 = cs(fe);
              runs.push({t, ff: fs2.fontFamily, fs: px(fs2.fontSize) * sc, fw: +fs2.fontWeight || 400, color: fs2.fill, ls: (px(fs2.letterSpacing) || 0) * sc});
            });
            const bb = el.getBBox();
            const [ox, oy] = P(A("x"), A("y"));
            entry.prims.push({tag: "text", anchor: s.textAnchor, angle, x: ox, y: oy, bbox: rect(el), w: bb.width * sc, h: bb.height * sc,
                              runs, font: {...f, fs: f.fs * sc}});
          }
        }
      }
    }
    out.svgs.push(entry);
  });
  return JSON.stringify(out);
})()

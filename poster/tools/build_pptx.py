"""Builds poster/Bawaba_poster.pptx: an editable PowerPoint / Google Slides version of poster.html.

Every object is native and editable: text boxes with the poster's fonts, a real table for
"Who gets what", and the two diagrams and the two results charts as grouped shapes (Google
Slides turns PowerPoint charts into pictures; --native-charts builds real PowerPoint charts
instead). The text around the gateway ring is a picture, because Google Slides has no curved
text. Positions and styles come from the rendered HTML, so the slide matches the PDF poster:

    python tools/extract_layout.py     # measures poster.html in headless Chrome -> tools/layout.json
    python tools/ring_text_png.py      # ring text -> tools/ring_text.png and tools/ring_text.json
    python tools/build_pptx.py         # writes Bawaba_poster.pptx next to poster.html

tools/qr_github.png is the QR code of qr_github.svg as a PNG (segno, scale 24, no border).

Fonts used: Archivo Black, Mulish (Regular/SemiBold/Bold/ExtraBold/Black/Italic), IBM Plex Mono
(Regular/SemiBold); all free from Google Fonts. Install them before editing in PowerPoint;
Google Slides has them built in.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

HERE = Path(__file__).resolve().parent.parent          # poster/
PX = 9525                                              # EMU per CSS px (96 dpi)
WIDEN = 1.025                                          # slack so PowerPoint never wraps earlier than Chrome
LINE_BASE = 1.2                                        # line spacing is stored as a multiple of 1.2 x font size: Google Slides
                                                       # renders that exactly; exact point spacing comes out 1.2x too large there
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def E(v):
    return Emu(int(round(v * PX)))


def color(c):
    """CSS color -> (RGBColor, alpha 0..1) or (None, 0) for none/transparent."""
    if not c or c in ("none", "transparent") or c.startswith("rgba(0, 0, 0, 0)"):
        return None, 0
    m = re.match(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)", c)
    if m:
        r, g, b = (int(float(x)) for x in m.groups()[:3])
        return RGBColor(r, g, b), float(m.group(4)) if m.group(4) is not None else 1.0
    if c.startswith("#"):
        h = c[1:]
        h = "".join(ch * 2 for ch in h) if len(h) == 3 else h
        return RGBColor.from_string(h.upper()), 1.0
    return None, 0


def face(ff, fw, it=False):
    """CSS family/weight -> (PowerPoint typeface, bold, italic)."""
    f = (ff or "").lower()
    if "archivo" in f:
        return "Archivo Black", False, False
    if "plex mono" in f or "monospace" in f:
        return ("IBM Plex Mono SemiBold" if fw >= 600 else "IBM Plex Mono"), False, False
    if fw >= 900:
        return "Mulish Black", False, bool(it)
    if fw >= 700:   # 700 and 800 -> Mulish + bold: Google Slides mis-measures a run in a separate "ExtraBold" family
        return "Mulish", True, bool(it)
    if fw >= 600:
        return "Mulish SemiBold", False, bool(it)
    return "Mulish", False, bool(it)


def _sub(parent, tag, **attrs):
    el = etree.SubElement(parent, qn(tag))
    for k, v in attrs.items():
        el.set(k, str(v))
    return el


def _insert_before(parent, el, successors):
    for s in successors:
        found = parent.find(qn(s))
        if found is not None:
            found.addprevious(el)
            return el
    parent.append(el)
    return el


def _srgb(parent, rgb, alpha=1.0):
    c = _sub(parent, "a:srgbClr", val=str(rgb))
    if alpha < 1:
        _sub(c, "a:alpha", val=int(round(alpha * 100000)))
    return c


def no_style(shape):
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def fill(shape, css):
    rgb, alpha = color(css)
    if rgb is None:
        shape.fill.background()
        return
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb
    if alpha < 1:
        clr = shape.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
        _sub(clr, "a:alpha", val=int(round(alpha * 100000)))


def outline(shape, css=None, width=0, dash=False, cap=None):
    rgb, alpha = color(css)
    if rgb is None or width <= 0:
        shape.line.fill.background()
        return
    ln = shape._element.spPr.get_or_add_ln()
    ln.set("w", str(int(round(width * PX))))
    if cap == "round":
        ln.set("cap", "rnd")
    for ch in list(ln):
        ln.remove(ch)
    sf = _sub(ln, "a:solidFill")
    _srgb(sf, rgb, alpha)
    if dash:
        _sub(ln, "a:prstDash", val="dash")
    return ln


def arrow_end(ln):
    _sub(ln, "a:tailEnd", type="triangle", w="med", len="med")


# ------------------------------------------------------------------ text
def add_run(p, r, scale=1.0):
    run = p.add_run()
    run.text = r["t"]
    name, bold, it = face(r.get("ff"), r.get("fw", 400), r.get("it"))
    f = run.font
    f.name, f.bold, f.italic = name, bold, it
    f.size = Pt(max(1, round(r["fs"] * 0.75 * scale * 2) / 2))
    rgb, _ = color(r.get("color"))
    if rgb is not None:
        f.color.rgb = rgb
    rPr = run._r.get_or_add_rPr()
    rPr.set("kern", "100")
    if r.get("ls"):
        rPr.set("spc", str(int(round(r["ls"] * 0.75 * 100))))
    if r.get("up"):
        rPr.set("cap", "all")
    if r.get("hl"):
        hrgb, _ = color(r["hl"])
        if hrgb is not None:
            hl = etree.Element(qn("a:highlight"))
            _srgb(hl, hrgb)
            _insert_before(rPr, hl, ["a:uLnTx", "a:uLn", "a:uFillTx", "a:uFill", "a:latin", "a:ea", "a:cs", "a:sym"])
    if r.get("arabic"):
        cs = rPr.find(qn("a:cs"))
        if cs is None:
            cs = etree.Element(qn("a:cs"))
            _insert_before(rPr, cs, ["a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl", "a:extLst"])
        cs.set("typeface", "Geeza Pro")
    return run


ALIGN = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "end": PP_ALIGN.RIGHT}


def fill_paras(tf, paras, base, align=None, scale=1.0, line=True):
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align if align is not None else ALIGN.get(base.get("ta"), PP_ALIGN.LEFT)
        lh = max((r.get("lh") or 0) for r in para) or base.get("lh")
        if line and lh:
            fs = max((r.get("fs") or 0) for r in para) or base.get("fs") or lh
            p.line_spacing = round(lh / (fs * LINE_BASE), 3)
        for r in para:
            add_run(p, r, scale)


def textbox(shapes, rect, paras, base, name, wrap=True, align=None, anchor=MSO_ANCHOR.TOP, widen=None):
    x, y, w, h = rect
    w2 = w * (widen if widen is not None else (WIDEN if wrap else 1.0))
    if align == PP_ALIGN.CENTER:
        x -= (w2 - w) / 2
    tb = shapes.add_textbox(E(x), E(y), E(w2), E(h))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    fill_paras(tf, paras, base, align)
    return tb


def plain(text, size_px, ff="Mulish", fw=400, col="#161D6F"):
    return [[{"t": text, "ff": ff, "fs": size_px, "fw": fw, "color": col}]]


# ------------------------------------------------------------------ shapes
def box(shapes, x, y, w, h, bg=None, radius=0, line=None, lw=0, dash=False, name="", shape=None):
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius > 0 else MSO_SHAPE.RECTANGLE)
    s = shapes.add_shape(kind, E(x), E(y), E(w), E(h))
    no_style(s)
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = max(0.0, min(0.5, radius / max(1e-6, min(w, h))))
    fill(s, bg)
    outline(s, line, lw, dash)
    if name:
        s.name = name
    return s


def oval(shapes, cx, cy, r, bg=None, line=None, lw=0, name=""):
    s = shapes.add_shape(MSO_SHAPE.OVAL, E(cx - r), E(cy - r), E(2 * r), E(2 * r))
    no_style(s)
    fill(s, bg)
    outline(s, line, lw)
    if name:
        s.name = name
    return s


def polyline(shapes, pts, stroke, width, dash=False, arrow=False, cap=None, name=""):
    fb = shapes.build_freeform(round(pts[0][0] * 100), round(pts[0][1] * 100), scale=PX / 100)
    fb.add_line_segments([(round(x * 100), round(y * 100)) for x, y in pts[1:]], close=False)
    s = fb.convert_to_shape()
    no_style(s)
    s.fill.background()
    ln = outline(s, stroke, width, dash, cap)
    if arrow and ln is not None:
        arrow_end(ln)
    if name:
        s.name = name
    return s


def ring_text(shapes, prim, name):
    """Text set on a circle: a square text box with PowerPoint's 'Circle' text warp."""
    r = prim["r"] + 2
    tb = shapes.add_textbox(E(prim["cx"] - r), E(prim["cy"] - r), E(2 * r), E(2 * r))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    f = prim["font"]
    fill_paras(tf, [[{"t": prim["text"], "ff": f["ff"], "fs": f["fs"] * 1.0, "fw": f["fw"], "color": prim["fill"],
                      "ls": prim.get("ls", 0)}]], {"ta": "center"}, PP_ALIGN.CENTER, line=False)
    bodyPr = tf._txBody.find(qn("a:bodyPr"))
    for ch in list(bodyPr):
        bodyPr.remove(ch)
    bodyPr.set("wrap", "none")
    bodyPr.set("fromWordArt", "1")
    warp = _sub(bodyPr, "a:prstTxWarp", prst="textCircle")
    av = _sub(warp, "a:avLst")
    _sub(av, "a:gd", name="adj", fmla="val 10800000")
    _sub(bodyPr, "a:normAutofit")
    return tb


def svg_text(shapes, p, name):
    runs = [{"t": r["t"], "ff": r["ff"], "fs": r["fs"], "fw": r["fw"], "color": r["color"], "ls": r.get("ls", 0)} for r in p["runs"]]
    bx, by, bw, bh = p["bbox"]
    anchor = {"middle": PP_ALIGN.CENTER, "end": PP_ALIGN.RIGHT}.get(p["anchor"], PP_ALIGN.LEFT)
    rot = p["angle"] % 360
    if rot in (90, 270):
        w, h = p["w"] * 1.12, p["h"]
        cx, cy = bx + bw / 2, by + bh / 2
        x, y = cx - w / 2, cy - h / 2
        anchor = PP_ALIGN.CENTER
    else:
        w, h = bw * 1.12, bh
        x, y = bx, by
        if anchor == PP_ALIGN.CENTER:
            x = bx - (w - bw) / 2
        elif anchor == PP_ALIGN.RIGHT:
            x = bx - (w - bw)
    tb = shapes.add_textbox(E(x), E(y), E(w), E(h))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    fill_paras(tf, [runs], {"ta": "start"}, anchor, line=False)
    if rot in (90, 270):
        tb.rotation = rot
    return tb


def diagram(slide, svg, title):
    grp = slide.shapes.add_group_shape()
    grp.name = f"Diagram · {title}"
    n = 0
    for p in svg["prims"]:
        n += 1
        tag = p["tag"]
        if tag == "rect":
            box(grp.shapes, p["x"], p["y"], p["w"], p["h"], bg=p["fill"], radius=p["rx"], line=p["stroke"],
                lw=p["sw"] if color(p["stroke"])[0] is not None else 0, dash=p["dash"] not in ("none", ""), name=f"box {n}")
        elif tag == "circle":
            oval(grp.shapes, p["cx"], p["cy"], p["r"], bg=p["fill"], line=p["stroke"],
                 lw=p["sw"] if color(p["stroke"])[0] is not None else 0, name=f"circle {n}")
        elif tag in ("path", "line", "polyline"):
            if color(p["stroke"])[0] is None or p["sw"] <= 0:
                continue
            polyline(grp.shapes, p["pts"], p["stroke"], p["sw"], dash=p["dash"] not in ("none", ""),
                     arrow=bool(p.get("marker")), cap=p.get("cap"), name=f"arrow {n}" if p.get("marker") else f"line {n}")
        elif tag == "text":
            svg_text(grp.shapes, p, f"label {n}: {''.join(r['t'] for r in p['runs'])[:40]}")
        elif tag == "ringtext":
            png, place = HERE / "tools" / "ring_text.png", HERE / "tools" / "ring_text.json"
            if png.exists() and place.exists():
                x, y, w, h = json.loads(place.read_text())["rect"]
                pic = grp.shapes.add_picture(str(png), E(x), E(y), E(w), E(h))
                pic.name = "Gateway ring text (picture: Google Slides has no curved text)"
            else:
                ring_text(grp.shapes, p, "Gateway ring text")
    return grp


# ------------------------------------------------------------------ charts
def style_axis_text(axis, size_pt, rgb):
    axis.tick_labels.font.size = Pt(size_pt)
    axis.tick_labels.font.color.rgb = rgb
    axis.tick_labels.font.name = "Mulish"


def manual_plot_layout(chart, x, y, w, h):
    plotArea = chart._chartSpace.find(qn("c:chart")).find(qn("c:plotArea"))
    lay = plotArea.find(qn("c:layout"))
    if lay is None:
        lay = etree.Element(qn("c:layout"))
        plotArea.insert(0, lay)
    for ch in list(lay):
        lay.remove(ch)
    ml = _sub(lay, "c:manualLayout")
    _sub(ml, "c:layoutTarget", val="inner")
    _sub(ml, "c:xMode", val="edge")
    _sub(ml, "c:yMode", val="edge")
    for k, v in (("c:x", x), ("c:y", y), ("c:w", w), ("c:h", h)):
        _sub(ml, k, val=v)


def label(point, lines, pos):
    dl = point.data_label
    dl.position = pos
    tf = dl.text_frame
    for i, (text, size, bold, rgb) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = text
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, "Mulish"
        r.font.color.rgb = rgb


def chart_e2(slide, rect):
    x, y, w, h = rect
    cd = CategoryChartData(number_format='0"%"')
    cd.categories = ["L0 full", "L1 IDs out", "L2 general", "L3 minimal"]
    cd.add_series("correct top diagnosis", (97.5, 98.3, 97.5, 96.7))
    cd.add_series("unique in the directory", (100, 87.5, 27.5, 0))
    cd.add_series("LLM attacker re-identifies", (None, 85.7, 32.7, 0))
    gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, E(x), E(y), E(w), E(h), cd)
    gf.name = "Chart · E2 privacy vs diagnosis (edit data: right-click → Edit Data)"
    ch = gf.chart
    ch.font.name, ch.font.size = "Mulish", Pt(15.5)
    ch.font.color.rgb = RGBColor(0x16, 0x1D, 0x6F)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(15.5)
    ch.legend.font.bold = True
    va, ca = ch.value_axis, ch.category_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = 0, 100, 25
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = '0"%"', False
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = RGBColor(0xE1, 0xE4, 0xEE)
    va.major_gridlines.format.line.width = Pt(1.5)
    va.format.line.fill.background()
    ca.format.line.color.rgb = RGBColor(0x9A, 0xA1, 0xBB)
    ca.format.line.width = Pt(1.5)
    style_axis_text(va, 15.5, RGBColor(0x6A, 0x70, 0x94))
    style_axis_text(ca, 15.5, RGBColor(0x6A, 0x70, 0x94))
    cols = [RGBColor(0x00, 0x92, 0x9F), RGBColor(0x40, 0x58, 0xD6), RGBColor(0xE0, 0x60, 0x1A)]
    plot = ch.plots[0]
    for s, c in zip(plot.series, cols):
        s.smooth = False
        s.format.line.color.rgb = c
        s.format.line.width = Pt(3.75)
        s.marker.style = XL_MARKER_STYLE.CIRCLE
        s.marker.size = 14
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb = c
        s.marker.format.line.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        s.marker.format.line.width = Pt(2.5)
    navy, grey = RGBColor(0x16, 0x1D, 0x6F), RGBColor(0x3D, 0x44, 0x70)
    label(plot.series[0].points[3], [("96.7% correct", 16.5, True, navy), ("top-3: 100% at every level", 15, False, grey)], XL_LABEL_POSITION.RIGHT)
    label(plot.series[2].points[1], [("86%", 16, True, navy)], XL_LABEL_POSITION.LEFT)
    label(plot.series[2].points[3], [("0% found,", 16.5, True, navy), ("0% unique", 15, False, grey)], XL_LABEL_POSITION.RIGHT)
    manual_plot_layout(ch, 0.10, 0.05, 0.66, 0.68)
    return gf


def chart_e7(slide, rect):
    x, y, w, h = rect
    cd = CategoryChartData(number_format='0"%"')
    cd.categories = ["Clinical context kept (released notes)", "Context kept where the diagnosis needs it",
                     "Patients released (both tests passed)", "Diagnosis kept (released notes)"]
    cd.add_series("oversight agent", (99.2, 98.3, 100, 100))
    cd.add_series("fixed ladder", (42.9, 40.4, 99.2, 100))
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, E(x), E(y), E(w), E(h), cd)
    gf.name = "Chart · E7 agent vs fixed ladder (edit data: right-click → Edit Data)"
    ch = gf.chart
    ch.font.name, ch.font.size = "Mulish", Pt(15.5)
    ch.font.color.rgb = RGBColor(0x16, 0x1D, 0x6F)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(15.5)
    ch.legend.font.bold = True
    va, ca = ch.value_axis, ch.category_axis
    va.minimum_scale, va.maximum_scale = 0, 100
    va.visible = False
    va.has_major_gridlines = False
    ca.reverse_order = True
    ca.format.line.color.rgb = RGBColor(0x9A, 0xA1, 0xBB)
    ca.format.line.width = Pt(1.5)
    style_axis_text(ca, 16, RGBColor(0x16, 0x1D, 0x6F))
    ca.tick_labels.font.bold = True
    plot = ch.plots[0]
    plot.gap_width, plot.overlap = 45, -6
    plot.has_data_labels = True
    dls = plot.data_labels
    dls.number_format, dls.number_format_is_linked = '0"%"', False
    dls.position = XL_LABEL_POSITION.OUTSIDE_END
    dls.font.size, dls.font.bold = Pt(16), True
    dls.font.color.rgb = RGBColor(0x16, 0x1D, 0x6F)
    for s, c in zip(plot.series, [RGBColor(0x00, 0x92, 0x9F), RGBColor(0xE0, 0x60, 0x1A)]):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = c
    manual_plot_layout(ch, 0.34, 0.11, 0.56, 0.87)
    return gf


# ------------------------------------------------------------------ table
def table(slide, t):
    """The stakeholder grid as a native table: rows are filled by column span, so each
    stakeholder is one row (who / needs / never) plus an "On request" row merged across two columns."""
    rows, cur, width = [], [], 0
    for c in t["cells"]:
        cur.append(c)
        width += c.get("span", 1)
        if width >= 3:
            rows.append(cur)
            cur, width = [], 0
    x0, y0, _, _ = t["rect"]
    col_w = [c["rect"][2] for c in rows[0]]
    row_h = [max(c["rect"][3] for c in r) for r in rows]
    gf = slide.shapes.add_table(len(rows), 3, E(x0), E(y0), E(sum(col_w)), E(sum(row_h)))
    gf.name = "Table · Who gets what"
    tblPr = gf._element.graphic.graphicData.tbl.tblPr
    for k in ("firstRow", "bandRow", "firstCol", "lastRow", "lastCol", "bandCol"):
        tblPr.set(k, "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is None:
        sid = _sub(tblPr, "a:tableStyleId")
    sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"          # built-in "No Style, No Grid"
    tb = gf.table
    for j, w in enumerate(col_w):
        tb.columns[j].width = E(w)
    for i, h in enumerate(row_h):
        tb.rows[i].height = E(h)
    navy = "rgb(22, 29, 111)"

    def style_cell(cell, c, top_w, top_c=navy):
        pad = c["pad"]
        cell.margin_top, cell.margin_right, cell.margin_bottom, cell.margin_left = (E(pad[0]), E(pad[1]), E(pad[2]), E(pad[3]))
        cell.vertical_anchor = MSO_ANCHOR.TOP
        tcPr = cell._tc.get_or_add_tcPr()
        for ch in list(tcPr):
            tcPr.remove(ch)
        for tag, wpx, col in (("a:lnL", 0, None), ("a:lnR", 0, None), ("a:lnT", top_w, top_c),
                              ("a:lnB", c["bottom"]["w"], c["bottom"]["c"])):
            ln = _sub(tcPr, tag, w=int(round(wpx * PX)))
            rgb, _ = color(col)
            if wpx > 0 and rgb is not None:
                _srgb(_sub(ln, "a:solidFill"), rgb)
            else:
                _sub(ln, "a:noFill")
        _sub(tcPr, "a:noFill")

    for i, r in enumerate(rows):
        # each divider is set on both cells it separates (bottom of the row above, top of this row):
        # Google Slides keeps the top edge of the lower cell when the two disagree
        if i == 0:
            top_w, top_c = t["topBorder"]["w"], navy
        else:
            top_w, top_c = rows[i - 1][0]["bottom"]["w"], rows[i - 1][0]["bottom"]["c"]
        if len(r) == 2 and r[1].get("span") == 2:              # spacer + "On request" spanning columns 2-3
            style_cell(tb.cell(i, 0), r[0], top_w, top_c)
            a, b = tb.cell(i, 1), tb.cell(i, 2)
            style_cell(a, r[1], top_w, top_c)
            style_cell(b, r[1], top_w, top_c)
            a.merge(b)
            a.text_frame.word_wrap = True
            fill_paras(a.text_frame, r[1]["paras"], r[1]["base"])
            continue
        for j, c in enumerate(r[:3]):
            cell = tb.cell(i, j)
            style_cell(cell, c, top_w, top_c)
            cell.text_frame.word_wrap = True
            if c["paras"]:
                fill_paras(cell.text_frame, c["paras"], c["base"])
    return gf


# ------------------------------------------------------------------ build
def build(layout_path, out_path):
    d = json.loads(Path(layout_path).read_text())
    W, H = d["page"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = E(W), E(H)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = color(d["bg"])[0]
    S = slide.shapes
    paper = d["bg"]

    # --- header band, its decorative rings (clipped to the band), the QR card
    boxes = d["boxes"]
    hdr = next(b for b in boxes if b["kind"] == "header")
    hx, hy, hw, hh = hdr["rect"]
    box(S, hx, hy, hw, hh, bg=hdr["bg"], name="Header band")
    for i, b in enumerate(x for x in boxes if x["kind"] == "ring"):
        x, y, w, h = b["rect"]
        bw = b["top"]["w"]
        o = oval(S, x + w / 2, y + h / 2, w / 2 - bw / 2, bg=None, line=b["top"]["c"], lw=bw, name=f"Header ring {i + 1}")
    box(S, 0, hy + hh, W, 600, bg=paper, name="Body background (hides ring overflow)")
    qr = next(b for b in boxes if b["kind"] == "qr")
    box(S, *qr["rect"], bg=qr["bg"], radius=qr["radius"], name="QR card")

    # --- section cards, then everything inside them
    for i, b in enumerate(x for x in boxes if x["kind"] == "section"):
        box(S, *b["rect"], bg=b["bg"], radius=b["radius"], name=f"Section card {i + 1}")
    for b in boxes:
        if b["kind"] in ("badge",):
            x, y, w, h = b["rect"]
            oval(S, x + w / 2, y + h / 2, w / 2, bg=b["bg"], name="Section number badge")
        elif b["kind"] == "card":
            t = b["top"]
            box(S, *b["rect"], bg=b["bg"], radius=b["radius"], line=t["c"] if t["w"] else None, lw=t["w"],
                dash=t["st"] == "dashed", name="Card")
        elif b["kind"] == "swatch":
            box(S, *b["rect"], bg=b["bg"], radius=b["radius"], name="Legend swatch")
        elif b["kind"] == "bar":
            box(S, *b["rect"], bg=b["bg"], name="Funnel bar")
        elif b["kind"] == "role":
            x, y, w, h = b["rect"]
            box(S, x, y, b["left"]["w"], h, bg=b["left"]["c"], name="Role accent")

    # --- images
    for im in d["images"]:
        src = HERE / im["src"]
        if src.suffix == ".svg":
            src = HERE / "tools" / "qr_github.png"
        x, y, w, h = im["rect"]
        pic = S.add_picture(str(src), E(x), E(y), E(w), E(h))
        pic.name = "QR code → github.com/peidid/67341Bawaba" if "qr" in im["src"] else "Screenshot · control room"
        if im["border"]["w"]:
            pic.line.color.rgb = color(im["border"]["c"])[0]
            pic.line.width = E(im["border"]["w"])

    # --- text blocks
    sections = [b["rect"] for b in boxes if b["kind"] == "section"]

    def section_right(r):
        cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2
        for sx, sy, sw, sh in sections:
            if sx <= cx <= sx + sw and sy <= cy <= sy + sh:
                return sx + sw - 30
        return None

    for t in d["texts"]:
        kind = t["kind"]
        single = kind in ("h2", "badge", "legend", "funnel", "tilebig", "kpilab", "kpival", "footer") and len(t["paras"]) == 1
        if kind == "badge":
            textbox(S, t["rect"], t["paras"], t["base"], f"Badge {t['paras'][0][0]['t']}", wrap=False, align=PP_ALIGN.CENTER,
                    anchor=MSO_ANCHOR.MIDDLE, widen=1.0)
            continue
        label_txt = "".join(r["t"] for r in t["paras"][0])[:48]
        rect = list(t["rect"])
        if single:                       # Google Slides ignores "do not wrap": give one-line texts room to the card edge
            right = section_right(rect)
            rect[2] = max(rect[2] * 1.35, (right - rect[0]) if right else 0)
        textbox(S, rect, t["paras"], t["base"], f"{kind}: {label_txt}", wrap=not single,
                widen=1.0 if single else (1.12 if kind == "qrtext" else None))

    # --- bullet list(s)
    for li_block in d["lists"]:
        x, y, w, h = li_block["rect"]
        pad = li_block["padLeft"]
        tb = S.add_textbox(E(x - pad), E(y), E((w + pad) * WIDEN), E(h))
        tb.name = "List: " + "".join(r["t"] for r in li_block["items"][0]["paras"][0])[:40]
        tf = tb.text_frame
        tf.word_wrap, tf.auto_size = True, MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, item in enumerate(li_block["items"]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            runs = [r for para in item["paras"] for r in para]
            lh = max((r.get("lh") or 0) for r in runs)
            p.line_spacing = round(lh / (max(r["fs"] for r in runs) * LINE_BASE), 3)
            p.space_after = Pt(item["mb"] * 0.75)
            for r in runs:
                add_run(p, r)
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(round(pad * PX))))
            pPr.set("indent", str(int(round(-pad * 0.72 * PX))))
            for tag in ("a:buFont", "a:buChar"):
                el = pPr.find(qn(tag))
                if el is not None:
                    pPr.remove(el)
            bc = etree.SubElement(pPr, qn("a:buClr"))
            _srgb(bc, RGBColor(0x16, 0x1D, 0x6F))
            _sub(pPr, "a:buFont", typeface="Arial")
            _sub(pPr, "a:buChar", char="•")

    # --- numbered trace
    for i, st in enumerate(d["trace"]):
        c = st["circle"]
        if st["line"]:
            ln = st["line"]
            box(S, ln["x"], ln["y1"], ln["w"], ln["y2"] - ln["y1"], bg=ln["c"], name=f"Step line {i + 1}")
        oval(S, c["x"] + c["d"] / 2, c["y"] + c["d"] / 2, c["d"] / 2, bg=c["bg"], name=f"Step {c['n']} circle")
        textbox(S, [c["x"], c["y"], c["d"], c["d"]], plain(str(c["n"]), c["font"]["fs"], "Archivo Black", 400, c["color"]),
                {"ta": "center"}, f"Step {c['n']} number", wrap=False, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, widen=1.0)
        textbox(S, st["text"]["rect"], st["text"]["paras"], st["text"]["base"], f"Step {c['n']} text")

    # --- table
    if d["table"]:
        table(slide, d["table"])

    # --- diagrams and charts
    titles = {0: "The hospital boundary", 1: "The agentic system",
              2: "Chart E2 · privacy vs diagnosis (shapes)", 3: "Chart E7 · agent vs fixed ladder (shapes)"}
    for svg in d["svgs"]:
        if svg["chart"] and NATIVE_CHARTS:   # PowerPoint-only option: real charts with editable data
            (chart_e2 if "Line chart" in svg["label"] else chart_e7)(slide, svg["rect"])
        else:                                # default: shapes, identical in PowerPoint and Google Slides
            diagram(slide, svg, titles.get(svg["idx"], f"diagram {svg['idx']}"))

    cp = prs.core_properties                     # replace the python-pptx template's defaults
    cp.title = "Bawaba: An Agentic Privacy Gateway for Clinical Data (A0 poster)"
    cp.author = "Ray Hu, Peidi Dong, Shin Thant Phyu Sin"
    cp.last_modified_by = ""
    cp.comments = ""
    cp.created = cp.modified = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    cp.revision = 1
    prs.save(out_path)
    return out_path


NATIVE_CHARTS = False

if __name__ == "__main__":
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    NATIVE_CHARTS = "--native-charts" in sys.argv
    layout = argv[0] if argv else str(HERE / "tools" / "layout.json")
    out = argv[1] if len(argv) > 1 else str(HERE / "Bawaba_poster.pptx")
    print("wrote", build(layout, out))

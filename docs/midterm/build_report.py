#!/usr/bin/env python3
"""按学校中期报告模板（/home/zcyf/Downloads/中期报告.doc）生成本课题中期报告。

做法：以模板（先由 LibreOffice 转为 docx）为底，保留封面、信息表、导师意见表与全部版式，
清空正文单元格后按模板的段落格式（仿宋小四、1.5 倍行距、首行缩进 2 字符；图题/表题楷体居中，置于图表下方）
重新写入正文；对比数据一律使用三线表。正文内容见 report_content.py。
用法：/tmp/docxenv/bin/python docs/midterm/build_report.py <模板.docx> <输出.docx>
"""
import copy
import sys
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph
from docx.enum.text import WD_ALIGN_PARAGRAPH

sys.path.insert(0, str(Path(__file__).parent))
from report_content import COVER, INFO, BODY  # noqa: E402

FIG = Path(__file__).parent / "figures" / "v2"


def set_runs(par, text, highlight=False):
    """保留首个 run 的格式，替换段落文字。"""
    runs = par.runs
    if not runs:
        r = par.add_run(text)
    else:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
        r = runs[0]
    if highlight:
        rpr = r._r.get_or_add_rPr()
        h = OxmlElement("w:highlight")
        h.set(qn("w:val"), "yellow")
        rpr.append(h)


def fill_cell(cell, lines, highlight=False):
    pars = cell.paragraphs
    for i, p in enumerate(pars):
        set_runs(p, lines[i] if i < len(lines) else "", highlight and i < len(lines))


class Writer:
    def __init__(self, doc, cell):
        self.doc, self.cell, self.tc = doc, cell, cell._tc
        ps = cell.paragraphs
        self.proto = {"h1": ps[0]._p, "h2": ps[7]._p, "p": ps[8]._p, "cap": ps[10]._p, "plain": ps[40]._p}
        self.proto = {k: copy.deepcopy(v) for k, v in self.proto.items()}
        # 清空正文单元格（保留 tcPr）
        for child in list(self.tc):
            if child.tag != qn("w:tcPr"):
                self.tc.remove(child)
        self.h2_num = None

    # ---- 编号：每个一级标题下的二级标题重新从 1 开始
    def _new_num(self):
        numbering = self.doc.part.numbering_part.element
        ids = [int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))]
        nid = max(ids) + 1
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(nid))
        a = OxmlElement("w:abstractNumId")
        a.set(qn("w:val"), "2")
        num.append(a)
        ov = OxmlElement("w:lvlOverride")
        ov.set(qn("w:ilvl"), "0")
        st = OxmlElement("w:startOverride")
        st.set(qn("w:val"), "1")
        ov.append(st)
        num.append(ov)
        numbering.append(num)
        return nid

    def _par(self, kind, text=""):
        src = self.proto[kind]
        p = OxmlElement("w:p")
        ppr = copy.deepcopy(src.find(qn("w:pPr")))
        p.append(ppr)
        if kind == "h2":
            ppr.find(qn("w:numPr")).find(qn("w:numId")).set(qn("w:val"), str(self.h2_num))
        r0 = src.find(qn("w:r"))
        if text:
            r = OxmlElement("w:r")
            if r0 is not None and r0.find(qn("w:rPr")) is not None:
                r.append(copy.deepcopy(r0.find(qn("w:rPr"))))
            t = OxmlElement("w:t")
            t.text = text
            t.set(qn("xml:space"), "preserve")
            r.append(t)
            p.append(r)
        self.tc.append(p)
        return Paragraph(p, self.cell)

    def h1(self, text):
        self._par("h1", text)
        self.h2_num = self._new_num()

    def h2(self, text):
        self._par("h2", text)

    def p(self, text):
        self._par("p", text)

    def plain(self, text):
        self._par("plain", text)

    def blank(self):
        self._par("plain", "")

    def cap(self, text):
        self._par("cap", text)

    def img(self, name, width_cm):
        par = self._par("plain", "")
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.first_line_indent = 0
        par.add_run().add_picture(str(FIG / name), width=Cm(width_cm))

    def table(self, header, rows, widths):
        """三线表：顶线/底线 1.5 磅，栏目线 0.75 磅，无竖线；五号字，单倍行距。"""
        tbl = self.cell.add_table(rows=len(rows) + 1, cols=len(header))
        t = tbl._tbl
        tblPr = t.tblPr
        for tag in ("w:tblStyle",):
            e = tblPr.find(qn(tag))
            if e is not None:
                tblPr.remove(e)
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "center")
        tblPr.append(jc)
        tw = OxmlElement("w:tblW")
        scale = min(1.0, 8600 / sum(widths))
        widths = [int(x * scale) for x in widths]
        tw.set(qn("w:w"), str(sum(widths)))
        tw.set(qn("w:type"), "dxa")
        tblPr.append(tw)
        borders = OxmlElement("w:tblBorders")
        for side, sz in (("top", 12), ("left", 0), ("bottom", 12), ("right", 0), ("insideH", 0), ("insideV", 0)):
            e = OxmlElement(f"w:{side}")
            if sz:
                e.set(qn("w:val"), "single")
                e.set(qn("w:sz"), str(sz))
                e.set(qn("w:color"), "000000")
            else:
                e.set(qn("w:val"), "nil")
            borders.append(e)
        tblPr.append(borders)
        grid = t.find(qn("w:tblGrid"))
        for gc, w in zip(grid.findall(qn("w:gridCol")), widths):
            gc.set(qn("w:w"), str(w))
        data = [header] + rows
        for ri, row in enumerate(tbl.rows):
            trPr = row._tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            trPr.append(cs)
            if ri == 0:
                trPr.append(OxmlElement("w:tblHeader"))
            for ci, cell in enumerate(row.cells):
                tcPr = cell._tc.get_or_add_tcPr()
                w = OxmlElement("w:tcW")
                w.set(qn("w:w"), str(widths[ci]))
                w.set(qn("w:type"), "dxa")
                tcPr.append(w)
                va = OxmlElement("w:vAlign")
                va.set(qn("w:val"), "center")
                tcPr.append(va)
                if ri == 0:
                    b = OxmlElement("w:tcBorders")
                    e = OxmlElement("w:bottom")
                    e.set(qn("w:val"), "single")
                    e.set(qn("w:sz"), "6")
                    e.set(qn("w:color"), "000000")
                    b.append(e)
                    tcPr.append(b)
                par = cell.paragraphs[0]
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pf = par.paragraph_format
                pf.line_spacing = 1.0
                pf.space_before = Pt(1.5)
                pf.space_after = Pt(1.5)
                pf.keep_with_next = True
                run = par.add_run(str(data[ri][ci]))
                run.font.size = Pt(10.5)
                run.font.name = "Times New Roman"
                run._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "仿宋")
                if ri == 0:
                    run.bold = True


def main(tpl, out):
    doc = docx.Document(tpl)
    body = doc.element.body
    # 封面学号
    for el in body.iterchildren(qn("w:p")):
        par = Paragraph(el, doc)
        if par.text.startswith("学号"):
            set_runs(par, COVER["学号行"], highlight=True)
    # 封面信息表
    t0 = doc.tables[0]
    for row, val in zip(t0.rows, COVER["封面表"]):
        fill_cell(row.cells[1], [val], highlight=True)
    # 基本信息表
    t1 = doc.tables[1]
    for (r, c), val in INFO.items():
        fill_cell(t1.rows[r].cells[c], val if isinstance(val, list) else [val], highlight=True)
    # 导师意见表日期
    # 删除模板中遗留的他人签名/批注图片
    for dr in doc.tables[2]._tbl.xpath(".//w:drawing"):
        r = dr.getparent()
        r.getparent().remove(r)
    adv = doc.tables[2].rows[0].cells[1]
    for par in adv.paragraphs:
        if "年" in par.text and "月" in par.text:
            set_runs(par, "        年    月    日")

    w = Writer(doc, t1.rows[4].cells[0])
    for item in BODY:
        getattr(w, item[0])(*item[1:])
    doc.save(out)
    print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

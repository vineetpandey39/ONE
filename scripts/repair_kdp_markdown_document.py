"""Rebuild an existing manuscript without authoring or submitting a new book.

Run with the document runtime (python-docx) and markdown-it-py available.
Outputs go to a separate review directory until a human approves the render.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from markdown_it import MarkdownIt


def clean_wrappers(text: str) -> str:
    # Only factory frontmatter wrappers; do not strip XML in technical examples.
    return re.sub(r"</?(?:title|subtitle)>", "", text, flags=re.I)


def render(source: Path, output: Path, cover: Path | None = None) -> None:
    text = source.read_text(encoding="utf-8")
    front, separator, body = text.partition("# Introduction")
    text = clean_wrappers(front) + separator + body
    text = re.sub(r"# Contents\n.*?(?=\\newpage)", "# Contents\n\n", text, flags=re.S)
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(6), Inches(9)
    section.top_margin = section.bottom_margin = Inches(.65)
    section.left_margin = section.right_margin = Inches(.65)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.12
    for level, size in [(1, 21), (2, 16), (3, 13), (4, 11)]:
        style = doc.styles[f"Heading {level}"]
        style.font.name, style.font.size = "Calibri", Pt(size)
        style.font.color.rgb = RGBColor.from_string("173F59")
        style.paragraph_format.keep_with_next = True
    if cover:
        doc.add_picture(str(cover), width=Inches(4.6))
        doc.add_page_break()
    p = None
    lists = []
    item_first = []
    headings = [(i, tokens[i + 1].content) for i, t in enumerate(tokens)
                if t.type == "heading_open" and t.tag == "h1"
                and tokens[i + 1].content != "Contents"]
    heading_ids = {i: f"section_{i}" for i, _ in headings}
    def numbering(ordered, start=1):
        root = doc.part.numbering_part.element
        aid = max([int(x.get(qn('w:abstractNumId'))) for x in root.findall(qn('w:abstractNum'))] + [0]) + 1
        abstract = OxmlElement('w:abstractNum'); abstract.set(qn('w:abstractNumId'), str(aid))
        level = OxmlElement('w:lvl'); level.set(qn('w:ilvl'), '0')
        for tag, value in [('start', str(start)), ('numFmt', 'decimal' if ordered else 'bullet'), ('lvlText', '%1.' if ordered else '\u2022')]:
            child = OxmlElement('w:' + tag); child.set(qn('w:val'), value); level.append(child)
        abstract.append(level)
        existing_nums = root.findall(qn('w:num'))
        root.insert(list(root).index(existing_nums[0]) if existing_nums else len(root), abstract)
        return root.add_num(aid).numId
    bold = italic = False
    table = row = cell = None
    cell_index = 0
    pending_page_break = False
    for token_index, token in enumerate(tokens):
        kind = token.type
        if kind in ("bullet_list_open", "ordered_list_open"):
            lists.append(numbering(kind == 'ordered_list_open', token.attrGet('start') or 1))
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif kind == 'list_item_open':
            item_first.append(True)
        elif kind == 'list_item_close':
            item_first.pop()
        elif kind == "heading_open":
            p = doc.add_paragraph(style=f"Heading {token.tag[1:]}")
            if pending_page_break:
                p.paragraph_format.page_break_before = True
                pending_page_break = False
            if token_index in heading_ids:
                bookmark = OxmlElement('w:bookmarkStart')
                bookmark.set(qn('w:id'), str(token_index)); bookmark.set(qn('w:name'), heading_ids[token_index])
                p._p.append(bookmark)
                end = OxmlElement('w:bookmarkEnd'); end.set(qn('w:id'), str(token_index)); p._p.append(end)
        elif kind == 'heading_close' and tokens[token_index - 1].content == 'Contents':
            field = doc.add_paragraph()
            begin = OxmlElement('w:fldChar'); begin.set(qn('w:fldCharType'), 'begin')
            field.add_run()._r.append(begin)
            instruction = OxmlElement('w:instrText'); instruction.set(qn('xml:space'), 'preserve')
            instruction.text = ' TOC \\o "1-1" \\h \\z \\u '
            field.add_run()._r.append(instruction)
            separate = OxmlElement('w:fldChar'); separate.set(qn('w:fldCharType'), 'separate')
            field.add_run()._r.append(separate)
            for index, title in headings[1:]:
                target = doc.add_paragraph()
                link = OxmlElement('w:hyperlink'); link.set(qn('w:anchor'), heading_ids[index])
                run = OxmlElement('w:r'); content = OxmlElement('w:t'); content.text = title
                run.append(content); link.append(run); target._p.append(link)
            end = OxmlElement('w:fldChar'); end.set(qn('w:fldCharType'), 'end')
            target.add_run()._r.append(end)
        elif kind == "paragraph_open":
            if cell is not None:
                p = cell.paragraphs[0]
            else:
                p = doc.add_paragraph()
                if pending_page_break:
                    p.paragraph_format.page_break_before = True
                    pending_page_break = False
                if lists:
                    p.paragraph_format.left_indent = Inches(.2 * len(lists))
                    if item_first and item_first[-1]:
                        props = p._p.get_or_add_pPr().get_or_add_numPr()
                        props.get_or_add_ilvl().val = 0
                        props.get_or_add_numId().val = lists[-1]
                        p.paragraph_format.first_line_indent = Inches(-.15)
                        item_first[-1] = False
        elif kind == "table_open":
            table = None
        elif kind == "tr_open":
            cell_index = 0
            row = table.add_row() if table is not None else None
        elif kind in ("th_open", "td_open"):
            if table is None:
                # Column count comes from the parser's header cells, not pipes in code.
                start = tokens.index(token)
                count = 0
                for item in tokens[start:]:
                    if item.type == "tr_close":
                        break
                    count += item.type == "th_open"
                table = doc.add_table(rows=1, cols=max(1, count))
                table.style = "Table Grid"
                row = table.rows[0]
            cell = row.cells[cell_index]
            p = cell.paragraphs[0]
            cell_index += 1
        elif kind in ("th_close", "td_close"):
            cell = None
        elif kind in ("fence", "code_block"):
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = 1
            run = p.add_run(token.content.rstrip("\n"))
            run.font.name, run.font.size = "Consolas", Pt(8)
        elif kind == "inline":
            if token.content.strip() == "\\newpage":
                if p is not None:
                    p._element.getparent().remove(p._element)
                pending_page_break = True
                continue
            if p is None:
                p = doc.add_paragraph()
            for child in token.children or []:
                if child.type == "strong_open": bold = True
                elif child.type == "strong_close": bold = False
                elif child.type == "em_open": italic = True
                elif child.type == "em_close": italic = False
                elif child.type in ("softbreak", "hardbreak"):
                    p.add_run(" " if child.type == "softbreak" else "\n")
                elif child.type == "image":
                    image = (source.parent / child.attrGet("src")).resolve()
                    if not image.is_file():
                        raise ValueError(f"Missing manuscript image: {image}")
                    p.add_run().add_picture(str(image), width=Inches(4.6))
                elif child.type in ("text", "code_inline", "html_inline"):
                    run = p.add_run(child.content)
                    run.bold, run.italic = bold, italic
                    if child.type == "code_inline":
                        run.font.name, run.font.size = "Consolas", Pt(9)
        elif kind == "hr":
            doc.add_paragraph("* * *")
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cover", type=Path)
    args = parser.parse_args()
    render(args.source, args.output, args.cover)

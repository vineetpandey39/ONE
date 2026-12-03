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
from markdown_it import MarkdownIt


def clean_wrappers(text: str) -> str:
    # Only factory frontmatter wrappers; do not strip XML in technical examples.
    return re.sub(r"</?(?:title|subtitle)>", "", text, flags=re.I)


def render(source: Path, output: Path, cover: Path | None = None) -> None:
    text = source.read_text(encoding="utf-8")
    front, separator, body = text.partition("# Introduction")
    text = clean_wrappers(front) + separator + body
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
    bold = italic = False
    table = row = cell = None
    cell_index = 0
    for token in tokens:
        kind = token.type
        if kind in ("bullet_list_open", "ordered_list_open"):
            lists.append(kind)
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif kind == "heading_open":
            p = doc.add_paragraph(style=f"Heading {token.tag[1:]}")
        elif kind == "paragraph_open":
            if cell is not None:
                p = cell.paragraphs[0]
            else:
                style = ("List Number" if lists[-1] == "ordered_list_open" else "List Bullet") if lists else None
                p = doc.add_paragraph(style=style)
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
                doc.add_page_break()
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

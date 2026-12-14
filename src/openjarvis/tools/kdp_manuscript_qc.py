"""Block obvious factory markup leaks in the actual upload artifact."""
from pathlib import Path
from html import unescape
import json
import re
import zipfile
from xml.etree import ElementTree as ET


def assert_clean_manuscript(path: Path) -> None:
    # The cover pixels may contain the raw outline even when DOCX text is clean.
    for name in ("outline.json", "lao_result.json", "kdp_metadata.json"):
        source = path.parent / name
        if not source.exists():
            continue
        data = json.loads(source.read_text(encoding="utf-8-sig"))
        for key in ("title", "subtitle"):
            if re.search(r"<\s*/?\s*(?:title|subtitle)\b", unescape(str(data.get(key, ""))), re.I):
                raise ValueError(f"KDP cover QC: raw {key} wrapper in {name}; rebuild cover and manuscript")
    if path.suffix.lower() != ".docx":
        return
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    defects = []
    for index, paragraph in enumerate(root.findall(".//w:p", ns)):
        text = "".join(p.text or "" for p in paragraph.findall(".//w:t", ns))
        style = paragraph.find("w:pPr/w:pStyle", ns)
        style_name = style.get(f"{{{ns['w']}}}val", "") if style is not None else ""
        # Limit wrapper checks to frontmatter/headings: XML examples in the
        # technical body may legitimately contain a title element.
        if (index < 40 or style_name.lower().startswith("heading")) and re.search(
            r"</?(?:title|subtitle)>", text, re.I
        ):
            defects.append(f"paragraph {index + 1}: raw title/subtitle wrapper")
        if index < 40 and re.search(r"\*\*[^*\n]+\*\*", text):
            defects.append(f"paragraph {index + 1}: unrendered bold Markdown")
    if defects:
        raise ValueError("KDP manuscript formatting QC failed: " + "; ".join(defects[:8]))

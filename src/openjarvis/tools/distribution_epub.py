"""Create a separate, hash-bound EPUB from the reviewed Kindle DOCX."""
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from openjarvis.tools.kdp_manuscript_qc import assert_clean_manuscript
from openjarvis.tools.kdp_print_checkpoint import digest


def build(root, source, asin):
    import pypandoc

    root, source = Path(root), Path(source)
    state = json.loads((root / "kdp_publish_state.json").read_text(encoding="utf8"))
    doc = source / "KDP_Book_Professional.docx"
    art = source / "visual_assets" / "cover.jpg"
    meta = source / "kdp_metadata.json"
    data = json.loads(meta.read_text(encoding="utf8"))
    if (state.get("asin") != asin or state.get("title") != data["title"]
            or digest(meta) != state["checksums"]["metadata"]):
        raise ValueError("Distribution metadata does not match KDP")
    assert_clean_manuscript(doc)
    target = root / "distribution"
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        cover = stage / "cover.jpg"
        shutil.copyfile(art, cover)
        epub = stage / "KDP_Book_Professional.epub"
        media = stage / "assets"
        tree = json.loads(pypandoc.convert_file(str(doc), "json", extra_args=["--extract-media="+str(media)]))
        blocks = tree["blocks"]
        # Remove only a verified duplicate cover, never a chapter illustration.
        if blocks[0]["t"] == "Para" and len(blocks[0]["c"]) == 1 and blocks[0]["c"][0]["t"] == "Image":
            image = Path(blocks[0]["c"][0]["c"][2][0]).resolve()
            if not image.is_relative_to(media.resolve()) or digest(image) != digest(cover):
                raise ValueError("Embedded cover differs from distribution artwork")
            blocks.pop(0)
        pypandoc.convert_text(json.dumps(tree), "epub3", format="json", outputfile=str(epub),
            extra_args=["--toc", "--toc-depth=1", "--epub-title-page=false",
                        "--epub-cover-image="+str(cover), "--metadata=title:"+data["title"],
                        "--metadata=author:"+data["author"], "--metadata=lang:"+data["language"]])
        with ZipFile(epub) as z:
            pages = [n for n in z.namelist() if n.endswith(".xhtml")]
            if z.testzip() or len(pages) < 3 or not any(n.endswith("nav.xhtml") for n in pages):
                raise ValueError("Missing EPUB navigation or content")
            for page in pages:
                ET.fromstring(z.read(page))
            if not any(z.read(n) == cover.read_bytes() for n in z.namelist() if n.endswith(".jpg")):
                raise ValueError("Missing reviewed EPUB cover")
        shutil.rmtree(media)
        receipt = dict(asin=asin, title=data["title"], manuscript=digest(doc),
                       sha256={x.name:digest(x) for x in (epub,cover)})
        (stage / "release.json").write_text(json.dumps(receipt,indent=2),encoding="utf8")
        stage.rename(target)
    return receipt

"""Scoped ARES repair using the same Sonia LAO process as normal generation."""
import hashlib
import json
import shutil
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageDraw

from . import ares_thumbnail as ares


def request(source, folder, crop, instruction, *, tool, artifact_roots, timeout=780, upper_body=False):
    """Submit once per repair folder. A retry polls the existing job only."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        if not (0 <= crop[0] < crop[2] <= image.width and 0 <= crop[1] < crop[3] <= image.height):
            raise ValueError("Invalid detail crop")
        detail = image.convert("RGB").crop(crop)
    prompt = ("Edit the attached cropped photograph in place. This is an image editing request. "
              "Return exactly one photorealistic image of the SAME crop, same aspect ratio, same "
              "boundaries, lighting, colours and object positions. Do not extend or reframe. "
              "Only correct the hand and its immediate contact shadow. " + instruction +
              " Keep all non-hand details exactly as supplied. No text or new objects.")
    if upper_body:
        prompt = ("Edit the attached photograph in place. Return one photorealistic image with "
                  "identical boundaries, framing and aspect ratio. Correct the entire arm pose "
                  "from shoulder through upper arm, elbow, forearm and wrist as one connected "
                  "gesture. Preserve realistic hand-to-face scale for the camera depth and adjust "
                  "wrist width, cuff and forearm together. Never rotate just the hand. " + instruction +
                  " Preserve face, hair, expression, lighting, background and existing text exactly.")
    filename = "hand-detail.png"
    record = folder / "job.json"
    key = dict(source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),
               crop=list(crop), prompt=prompt)
    if record.exists():
        old = json.loads(record.read_text(encoding="utf8"))
        if old["key"] != key:
            raise ValueError("Repair request changed")
        job = old["job"]
    else:
        with (folder / "request.json").open("x", encoding="utf8") as stream:
            json.dump(key, stream)
        ref = folder / "original-detail.png"
        detail.save(ref)
        reply = tool.execute(action="start", mode="publish", process_name=ares.PROCESS,
                             scope="production", confirm_publish=True,
                             input_args=dict(prompt=prompt, portraitPath=str(ref.resolve()),
                                             filename=filename, chatgptCredentialAssetName="chatgptLogin"))
        job = ((reply.metadata or {}).get("job") or {}).get("id")
        if not reply.success or not job:
            raise RuntimeError("LAO submission unconfirmed. Inspect before retrying.")
        record.write_text(json.dumps(dict(job=job, key=key)), encoding="utf8")
    print("LAO", job, flush=True)
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        check = tool.execute(action="status", process_name=ares.PROCESS, scope="production", job_id=job)
        state = ((check.metadata or {}).get("job") or {}).get("status")
        if check.success and state in ares.TERMINAL:
            if state != "Successful":
                raise RuntimeError(str(state))
            found = ares._find_artifact(artifact_roots, job, filename)
            if not found:
                raise FileNotFoundError(filename)
            shutil.copyfile(found, folder / filename)
            return folder / filename
        time.sleep(12)
    raise TimeoutError(job)


def apply_detail(source, folder, polygon, *, offset=(0, 0), scale=1.0):
    """Keep original pixels everywhere outside a reviewed hand contour."""
    folder = Path(folder)
    receipt = json.loads((folder / "job.json").read_text(encoding="utf8"))
    if hashlib.sha256(Path(source).read_bytes()).hexdigest() != receipt["key"]["source_sha256"]:
        raise ValueError("Original image changed")
    original = Image.open(source).convert("RGB")
    box = receipt["key"]["crop"]
    detail = Image.open(folder / "hand-detail.png").convert("RGB")
    width, height = original.crop(box).size
    if abs(detail.width / detail.height / (width / height) - 1) > .05:
        raise ValueError("Detail aspect changed")
    if not 0.5 <= scale <= 2:
        raise ValueError("Invalid detail scale")
    detail = detail.resize((round(width*scale), round(height*scale)), Image.Resampling.LANCZOS)
    canvas = original.crop(box)
    canvas.paste(detail, offset)
    detail = canvas
    mask = Image.new("L", detail.size)
    ImageDraw.Draw(mask).polygon(polygon, fill=255)
    feather = ImageChops.darker(mask, mask.filter(ImageFilter.GaussianBlur(2)))
    layer = detail
    result = original.copy()
    result.paste(layer, tuple(box[:2]), feather)
    out = folder / "candidate.png"
    result.save(out, optimize=True)
    allowed = Image.new("L", original.size)
    allowed.paste(mask, tuple(box[:2]))
    diff = ImageChops.difference(original, Image.open(out).convert("RGB"))
    if not diff.getbbox() or Image.composite(Image.new("RGB", original.size), diff, allowed).getbbox():
        raise ValueError("Missing or out-of-bounds edit")
    evidence = dict(job=receipt["job"], polygon=polygon, offset=offset, scale=scale, changed_bounds=diff.getbbox(),
                    changed_outside_mask=0, original=receipt["key"]["source_sha256"],
                    output=hashlib.sha256(out.read_bytes()).hexdigest())
    (folder / "pixel-check.json").write_text(json.dumps(evidence), encoding="utf8")
    return out

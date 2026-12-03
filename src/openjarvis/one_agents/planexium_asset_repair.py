"""Versioned, local-only cinematic repairs; never fetch, enqueue or rewrite checkpoints."""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from pathlib import Path

from openjarvis.one_agents.youtube_production import resource_lease

SCHEMA = "planexium-local-assets-v1"
POINTER = "asset-repair.json"
AUTHORED_STILL = "authored_scientific_illustration"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def snapshot(root):
    root = Path(root)
    paths = [root / name for name in ("science-plan.json", "cinematic-plan.json",
             "media-manifest.json", "narration/narration.segments.json", "edit/cinematic-assets.json")]
    checkpoints = list((root / "checkpoints").glob("*.json"))
    paths += checkpoints
    for checkpoint in checkpoints:
        for name, expected in read(checkpoint).get("files", {}).items():
            path = (root / name).resolve()
            if not path.is_relative_to(root.resolve()) or digest(path) != expected:
                raise ValueError("Accepted upstream checkpoint artifact changed")
            paths.append(path)
    paths += list((root / "cinematic-assets").rglob("acquired/stock-*.json"))
    paths += list((root / "sources").rglob("source-receipt.json"))
    paths += list((root / "receipts/article-rights").glob("*.json"))
    paths += list((root / "receipts/video-rights").glob("*.json"))
    return {str(p.relative_to(root)).replace("\\", "/"): digest(p) for p in paths}


def video_asset_is_cleared(root, asset):
    """Bind an ESA motion replacement to an exact reviewed file and licence."""
    if asset.get("provider") != "ESA":
        return True
    if asset.get("rights_review_required") is not True:
        return False
    digest_value = str(asset.get("sha256") or "")
    if len(digest_value) != 64:
        return False
    receipt = Path(root) / "receipts/video-rights" / f"{digest_value}.json"
    try:
        review = read(receipt)
    except (OSError, ValueError):
        return False
    if (review.get("approved") is not True
            or review.get("asset_sha256") != digest_value
            or not str(review.get("grant") or "").strip()
            or not str(review.get("required_credit") or "").strip()
            or not str(review.get("required_disclosure") or "").strip()):
        return False
    asset["credit"] = review["required_credit"]
    asset["license"] = review.get("license")
    asset["license_url"] = review.get("license_url")
    asset["disclosure"] = review["required_disclosure"]
    return True


def _idle(root):
    from openjarvis.one_agents.planexium_render_job import child_alive
    if any((root / name).exists() for name in
           ("checkpoints/render.json", "edit/master.mp4", "edit/render-complete.json")):
        raise ValueError("Sealed or existing output requires separate governed review")
    owner = root / "edit/render-owner.json"
    if owner.exists() and child_alive(read(owner), root):
        raise RuntimeError("Existing renderer owns this mission")


def _asset(root, asset):
    path = Path(asset["path"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Repair asset must already exist inside its mission")
    if digest(path) != asset["sha256"]:
        raise ValueError("Repair asset hash mismatch")


def _validate_article_regions(root, articles, media):
    """Derived regions must be bounded, lossless crops of accepted evidence."""
    from PIL import Image, ImageChops

    parents = {asset.get("sha256"): asset for scene in media.values()
               for asset in scene.get("assets", []) if asset.get("sha256")}
    regions = {}
    for asset in articles:
        parent = asset.get("derived_from_sha256")
        if not parent:
            continue
        if parent not in parents:
            raise ValueError("Article detail parent is not accepted mission evidence")
        crop = asset.get("crop_coordinates") or {}
        try:
            rectangle = tuple(int(crop[key]) for key in ("x", "y", "width", "height"))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Article detail needs integer crop coordinates") from exc
        if min(rectangle) < 0 or rectangle[2] <= 0 or rectangle[3] <= 0:
            raise ValueError("Article detail crop coordinates are invalid")
        parent_path = Path(parents[parent]["path"]).resolve()
        child_path = Path(asset["path"]).resolve()
        if (not parent_path.is_relative_to(Path(root).resolve())
                or not child_path.is_relative_to(Path(root).resolve())):
            raise ValueError("Article detail derivation must stay inside its mission")
        try:
            with Image.open(parent_path) as parent_image, Image.open(child_path) as child_image:
                x, y, width, height = rectangle
                if x + width > parent_image.width or y + height > parent_image.height:
                    raise ValueError("Article detail crop exceeds parent bounds")
                expected = parent_image.convert("RGB").crop((x, y, x + width, y + height))
                actual = child_image.convert("RGB")
                if actual.size != expected.size or ImageChops.difference(actual, expected).getbbox():
                    raise ValueError("Article detail is not the declared lossless parent crop")
        except OSError as exc:
            raise ValueError("Article detail derivation image is unreadable") from exc
        rows = regions.setdefault(parent, [])
        if any(asset.get("source_panel") == other[0] for other in rows):
            raise ValueError("Article detail panel identity is duplicated")
        x, y, width, height = rectangle
        for _panel, (ox, oy, owidth, oheight) in rows:
            if x < ox + owidth and ox < x + width and y < oy + oheight and oy < y + height:
                raise ValueError("Article detail regions overlap")
        rows.append((asset.get("source_panel"), rectangle))
    return set(regions)


def _validate_authored_still(root, asset):
    """Accept only owner-commissioned, disclosed local illustrations."""
    if asset.get("asset_type") != AUTHORED_STILL:
        return False
    required = (asset.get("provider") == "OpenAI ImageGen"
                and asset.get("illustrative") is True
                and asset.get("rights_review_required") is False
                and asset.get("rights_basis") == "owner-commissioned-generation"
                and asset.get("disclosure") == "Illustrative reconstruction"
                and bool(str(asset.get("source_identity") or "").strip())
                and bool(str(asset.get("generation_prompt") or "").strip()))
    if not required:
        raise ValueError("Authored illustration provenance or disclosure is incomplete")
    path = Path(asset["path"]).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError("Authored illustration must stay inside its mission")
    return True


def _render_base_plan(root):
    """The plan the renderer would use: the sealed measured coverage plan when present.

    Coverage may append supplemental clips to scenes. A repair compared only
    against cinematic-plan.json silently dropped those clips, re-opening the
    density gaps that coverage had already closed.
    """
    plan = read(root / "cinematic-plan.json")
    coverage = root / "edit/cinematic-coverage-plan.json"
    if not coverage.is_file():
        return plan
    sealed = read(coverage)
    if (sealed.get("canonical_plan_sha256") != digest(root / "cinematic-plan.json")
            or sealed.get("narration_sha256") != digest(root / "narration/narration.segments.json")):
        raise ValueError("Measured coverage plan no longer matches sealed inputs")
    return sealed["plan"]


def validate_bundle(root, bundle):
    """All-scene preflight with existing gates, without network or output writes."""
    from openjarvis.one_agents.planexium_adapters import probe_stock, stock_context_matches
    from openjarvis.one_agents.planexium_cinematic import bind_illustrative_stock_requests, usable_start
    from openjarvis.one_agents.planexium_editorial import article_asset_is_cleared, build_scene_shots
    from openjarvis.one_agents.space_research import source_identity, nasa_subject_matches, validate_url, MEDIA_HOSTS

    from openjarvis.one_agents.planexium_authored_motion import SCHEMA as AUTHORED_SCHEMA, validate_accounting

    root = Path(root).resolve()
    if bundle.get("schema") not in {SCHEMA, AUTHORED_SCHEMA} or bundle.get("mission_id") != root.name:
        raise ValueError("Repair schema or mission mismatch")
    if not bundle.get("reason", "").strip() or bundle.get("base_hashes") != snapshot(root):
        raise ValueError("Repair base changed or reason missing")
    original_plan = _render_base_plan(root)
    original_assets = read(root / "edit/cinematic-assets.json")
    science = read(root / "science-plan.json")
    voice = read(root / "narration/narration.segments.json")
    plan = copy.deepcopy(bundle["plan"])
    assets = copy.deepcopy(bundle["assets"])
    scenes = bundle.get("scenes", [])
    render_options = bundle.get("render_options", {})
    if (not isinstance(render_options, dict)
            or set(render_options) - {"overlays_enabled"}
            or ("overlays_enabled" in render_options
                and type(render_options["overlays_enabled"]) is not bool)):
        raise ValueError("Repair render options are invalid")
    if not scenes or len(set(scenes)) != len(scenes) or any(
            type(n) is not int or not 1 <= n <= len(science["scenes"]) for n in scenes):
        raise ValueError("Repair must name distinct existing scenes")
    if plan.get("scene_shots") or len(plan["stock_requests"]) != len(original_plan["stock_requests"]):
        raise ValueError("Repair cannot bypass planning or change acquisition count")
    indexes = {i for n in scenes for i in original_plan["scene_assets"][str(n)]}
    comparison = copy.deepcopy(plan)
    for n in scenes:
        queries = plan["scene_visuals"][str(n)]
        if not isinstance(queries, list) or not 1 <= len(queries) <= 3 or any(
                not isinstance(q, str) or not q.strip() for q in queries):
            raise ValueError("Repair must retain the bounded one-to-three archive briefs")
        comparison["scene_visuals"][str(n)] = original_plan["scene_visuals"][str(n)]
    for i in indexes:
        if not set(original_plan["stock_requests"][i].get("blocked_keywords", [])).issubset(
                plan["stock_requests"][i].get("blocked_keywords", [])):
            raise ValueError("Repair cannot remove blocked stock subjects")
        comparison["stock_requests"][i] = original_plan["stock_requests"][i]
    if comparison != original_plan or assets.get("music") != original_assets.get("music"):
        raise ValueError("Repair changed unrelated plan or music")
    if len(assets["stock"]) != len(original_assets["stock"]):
        raise ValueError("Repair must retain stock slots")
    from openjarvis.one_agents.planexium_context import (bind_context, bind_archive_context,
                                                         bind_pipeline_context, validate_context_coverage)
    bound_plan = bind_illustrative_stock_requests(copy.deepcopy(plan), science)
    bind_pipeline_context(root, bound_plan, assets["stock"])
    context_records = bind_context(root, bundle, original_plan, assets)
    motions = validate_accounting(root, bundle, science)
    identities = set()
    referenced_indexes = {i for values in plan["scene_assets"].values() for i in values}
    for i, asset in enumerate(assets["stock"]):
        changed = asset != original_assets["stock"][i]
        if i not in indexes and changed:
            raise ValueError("Repair changed an unrelated asset")
        if str(i + 1) in motions:
            if asset != original_assets["stock"][i]:
                raise ValueError("Superseded stock evidence must remain unchanged")
            asset = motions[str(i + 1)]
        _asset(root, asset)
        if changed and asset.get("provider") == "ESA":
            validate_url(asset["source_url"], {"www.esa.int"})
            validate_url(asset["download_url"], {"media.esa.int"})
            if not video_asset_is_cleared(root, asset):
                raise ValueError("ESA motion replacement requires a hash-bound rights review")
        identity = source_identity(asset)
        if identity in identities:
            raise ValueError("Repeated stock source identity")
        identities.add(identity)
        if i >= len(plan["stock_requests"]):
            if i in referenced_indexes:
                raise ValueError("Referenced stock slot has no authored request")
        elif str(i + 1) not in motions and not stock_context_matches(plan["stock_requests"][i], asset):
            raise ValueError("Stock context is not relevant")
        asset.update(probe_stock(Path(asset["path"])))
        asset["usable_in"] = usable_start(asset)
        if str(i + 1) in motions and (asset["seconds"] < 20.1 or asset["usable_in"] != 0):
            raise ValueError("Authored illustration requires a complete finite twenty-second cut")
    _asset(root, assets["music"])
    archives = copy.deepcopy(bundle.get("archive_assets", {}))
    archive_records = bind_archive_context(root, bundle, archives)
    for key, asset in archives.items():
        n, index = (int(v) for v in key.split(":"))
        if n not in scenes or not 1 <= index <= len(plan["scene_visuals"][str(n)]):
            raise ValueError("Archive replacement is outside scoped scenes")
        _asset(root, asset)
        if asset.get("editorial_query") != plan["scene_visuals"][str(n)][index - 1]:
            raise ValueError("Archive replacement brief mismatch")
        if (asset.get("provider") != "NASA" or not asset.get("credit")
                or not nasa_subject_matches(asset["editorial_query"], asset.get("metadata", {}))):
            raise ValueError("Archive replacement lacks relevant NASA provenance")
        validate_url(asset["download_url"], MEDIA_HOSTS)
    articles = bundle.get("article_assets", [])
    media_manifest = read(root / "media-manifest.json")["scenes"]
    derived_parents = _validate_article_regions(root, articles, media_manifest)
    for asset in articles:
        _asset(root, asset)
        authored = _validate_authored_still(root, asset)
        if not authored:
            provider = asset.get("provider")
            if provider not in {"NASA", "ESA"} or not asset.get("credit"):
                raise ValueError("Article replacement lacks provenance")
            if provider == "ESA":
                validate_url(asset["source_url"], {"www.esa.int"})
                validate_url(asset["download_url"], {"www.esa.int", "media.esa.int"})
                if (asset.get("rights_review_required") is not True
                        or not article_asset_is_cleared(root, asset)):
                    raise ValueError("ESA article replacement requires a hash-bound rights review")
        if asset.get("editorial_scene") not in scenes:
            raise ValueError("Article replacement needs an explicit repaired-scene binding")
        if asset.get("timeline_position") not in (None, "open"):
            raise ValueError("Article replacement has an unsupported timeline position")
        if not authored:
            validate_url(asset["download_url"], MEDIA_HOSTS)
    # The placeholder is never selected: existing scene media owns no such hash.
    # It prevents the renderer from fetching an unrelated primary image.
    original = {"path": str(root / "unused-primary.jpg"), "sha256": "unused", "seconds": 0}
    shots = build_scene_shots(root, science, voice, assets, original,
        media_manifest, plan,
        archive_assets=archives, article_assets=articles, offline=True, write_outputs=False)
    if any(row["asset"].get("sha256") in derived_parents
           for scene in shots.values() for row in scene):
        raise ValueError("Full article source cannot repeat beside its derived detail regions")
    validate_context_coverage(context_records, shots)
    validate_context_coverage({k: {**v, "scene": 9} for k, v in archive_records.items() if k == "9:1"}, shots)
    return {"plan": plan, "assets": assets, "scene_shots": shots,
            "render_options": render_options}


def stage_repair(root, bundle):
    """Store a verified immutable candidate. Does not activate or resume it."""
    root = Path(root).resolve()
    with resource_lease(root.parent.parent / ".leases", "planexium-production"):
        _idle(root)
        validate_bundle(root, bundle)
        target = root / "repairs/local-assets" / uuid.uuid4().hex / "bundle.json"
        target.parent.mkdir(parents=True, exist_ok=False)
        target.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return {"bundle": str(target.relative_to(root)), "sha256": digest(target)}


def _bundle(root, pointer):
    path = (root / pointer["bundle"]).resolve()
    if not path.is_relative_to((root / "repairs/local-assets").resolve()) or digest(path) != pointer["sha256"]:
        raise ValueError("Repair bundle identity changed")
    return read(path)


def _switch(root, pointer, expected_pointer_hash):
    path = root / POINTER
    current = digest(path) if path.exists() else None
    if current != expected_pointer_hash:
        raise ValueError("Active repair changed; reconcile before switching")
    history = root / "repairs/local-assets" / (uuid.uuid4().hex + "-switch.json")
    history.parent.mkdir(parents=True, exist_ok=True)
    history.write_text(json.dumps({"before": read(path) if path.exists() else None,
                                   "after": pointer}), encoding="utf-8")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(pointer, indent=2), encoding="utf-8")
    temporary.replace(path)
    return {"pointer_sha256": digest(path), "history": str(history)}


def activate_repair(root, pointer, *, expected_pointer_hash=None):
    root = Path(root).resolve()
    with resource_lease(root.parent.parent / ".leases", "planexium-production"):
        _idle(root)
        validate_bundle(root, _bundle(root, pointer))
        return _switch(root, pointer, expected_pointer_hash)


def rollback_repair(root, *, expected_pointer_hash):
    """Disable the overlay, retaining bundle, switch history and original files."""
    root = Path(root).resolve()
    with resource_lease(root.parent.parent / ".leases", "planexium-production"):
        _idle(root)
        return _switch(root, {"bundle": None}, expected_pointer_hash)


def load_active(root):
    root = Path(root).resolve()
    path = root / POINTER
    if not path.exists() or not read(path).get("bundle"):
        return None
    return validate_bundle(root, _bundle(root, read(path)))

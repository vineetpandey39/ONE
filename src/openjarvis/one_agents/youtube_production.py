"""Channel-scoped production services using the existing tools, without runtime wiring.

Adapters receive explicit brand/root arguments; callers must not wrap a legacy
Sonia-only adapter and label it channel-aware. No adapter is invoked on import.
"""
from __future__ import annotations

import json
import os
import subprocess
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

from openjarvis.one_agents.youtube_channels import ProductionContext

Adapter = Callable[..., dict[str, Any]]


def _lao_robot_config() -> Path:
    """Return a durable LAO worker config, never a disposable agent-session copy."""
    explicit = os.environ.get("LAO_ROBOT_CONFIG", "").strip()
    candidates = [Path(explicit)] if explicit else []
    one_root = Path(__file__).resolve().parents[4]
    candidates.extend((one_root / "lao-robot" / "worker").glob("config*.json"))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            config = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if config.get("robot_token") and config.get("orchestrator_url"):
            return candidate
    raise RuntimeError("A durable LAO robot config was not found")


class ExistingPrivateUploader:
    """Reuse the installed uploader in a private module instance per channel.

    No copying its implementation, changing environment variables or mutating
    the module used by Sonia. Credential values are resolved only by the
    installed broker when an authorized upload is explicitly invoked.
    """

    def __init__(self, script: Path, *, credential_asset: str, channel_id: str, synthetic: str):
        import re

        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", credential_asset):
            raise ValueError("An explicit credential asset name is required")
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
            raise ValueError("A verified channel ID is required")
        if synthetic not in ("yes", "no"):
            raise ValueError("Synthetic-media disclosure requires an explicit yes/no decision")
        self.script = script
        self.credential_asset = credential_asset
        self.channel_id = channel_id
        self.synthetic = synthetic

    def __call__(self, *, package: dict, expected_channel_id: str, privacy: str, ledger: Path) -> dict:
        import hashlib
        import importlib.util
        from openjarvis.one_agents.planexium_seo import require_seo
        require_seo(package)

        if expected_channel_id != self.channel_id or package.get("channel_id") != self.channel_id:
            raise ValueError("Uploader binding and package identity disagree")
        if (privacy != "private" or package.get("upload", {}).get("privacyStatus") != "private"
                or package.get("upload", {}).get("publishAt") or package.get("public_publish_authorized")):
            raise PermissionError("Existing uploader adapter accepts private drafts only")
        ledger.parent.mkdir(parents=True, exist_ok=True)
        master = Path(package["master"])
        # A process can die after YouTube accepts the private draft but before
        # PLANEXIUM updates its health file.  Reconcile from the uploader's
        # durable master-hash ledger instead of calling YouTube again and
        # surfacing its duplicate refusal as a new production failure.
        master_sha256 = hashlib.sha256(master.read_bytes()).hexdigest()
        try:
            prior = json.loads(ledger.read_text(encoding="utf-8")).get(master_sha256) or {}
        except (OSError, ValueError):
            prior = {}
        if prior.get("video_id") and prior.get("privacy") == "private":
            return {"executed": False, "already_uploaded_as": prior["video_id"],
                    "video_id": prior["video_id"], "title": prior.get("title"),
                    "privacy": "private", "thumbnail_set": prior.get("thumbnail_set", False),
                    "studio_url": f"https://studio.youtube.com/video/{prior['video_id']}/edit",
                    "published": False, "reconciled_from_ledger": True}
        spec = importlib.util.spec_from_file_location(f"channel_uploader_{uuid.uuid4().hex}", self.script)
        if spec is None or spec.loader is None:
            raise RuntimeError("Installed YouTube uploader is unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # These bindings belong solely to this newly loaded module instance.
        module.ASSET = self.credential_asset
        module.EXPECTED_CHANNEL_ID = self.channel_id
        module.LEDGER = ledger
        # The installed Sonia uploader predates ONE's durable worker directory
        # and its default still points into a deleted Claude session. Bind this
        # isolated module instance to the active durable worker before it asks
        # LAO to resolve the channel credential. Sonia's module is untouched.
        module.ROBOT_CONFIG = _lao_robot_config()
        package_path = master.parent / "channel-upload-package.json"
        package_path.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
        result = module.run(
            package_path, video=master,
            thumbnail=Path(package["thumbnail_path"]) if package.get("thumbnail_path") else None,
            caption=Path(package["caption"]) if package.get("caption") else None,
            caption_language=package.get("upload", {}).get("defaultAudioLanguage", "en"),
            synthetic=self.synthetic, execute=True, post_comment=False,
        )
        video_id = str(result.get("video_id") or "")
        if not video_id:
            raise RuntimeError("Private uploader returned no video ID")
        # Resumable YouTube uploads retain the snippet from the session's first
        # request. If ARES changes the title before an interrupted upload is
        # resumed, the uploader can report the new package title while Studio
        # still shows the old one. Read the actual remote snippet, reconcile it,
        # then read it again before claiming success.
        credentials = module.load_credentials()
        access, _scopes = module.refresh_access(credentials)
        actual = module._own_video(access, video_id)
        expected_title = str(package.get("recommended_title") or "").strip()
        if actual.get("status", {}).get("privacyStatus") != "private":
            raise RuntimeError("Post-upload verification expected a private YouTube draft")
        if actual.get("snippet", {}).get("title") != expected_title:
            snippet = actual.get("snippet", {})
            allowed = ("description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
            updated = {key: snippet[key] for key in allowed if key in snippet}
            updated["title"] = expected_title
            module._json(
                "https://www.googleapis.com/youtube/v3/videos?part=snippet",
                headers={"Authorization": "Bearer " + access},
                data={"id": video_id, "snippet": updated}, method="PUT")
            actual = module._own_video(access, video_id)
        if actual.get("snippet", {}).get("title") != expected_title:
            raise RuntimeError("YouTube title read-back differs from the reviewed package")
        result.update(actual_title=expected_title, actual_privacy="private",
                      metadata_readback_verified=True)
        return result


@contextmanager
def resource_lease(directory: Path, resource: str) -> Iterator[None]:
    """A non-waiting lease shared by *resource*, never by output channel.

    All consumers must adopt the same directory/key before unattended use.
    This does not replace the legacy acquisition lock or delete stale locks.
    """
    import re

    if not re.fullmatch(r"[a-z][a-z0-9_-]*", resource):
        raise ValueError("Invalid resource name")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{resource}.lock"
    owner = f"{os.getpid()}:{uuid.uuid4().hex}"
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(owner)
    except FileExistsError as exc:
        raise RuntimeError(f"Shared production resource busy: {resource}") from exc
    try:
        yield
    finally:
        # Never remove a lease replaced by another owner.
        if path.is_file() and path.read_text(encoding="utf-8") == owner:
            path.unlink()


class ProductionServices:
    def __init__(self, context: ProductionContext):
        self.context = context

    def metadata(self, record: dict, *, llm=None, portrait_library: Path | None = None) -> dict:
        from openjarvis.one_agents.youtube_seo import build_package

        return build_package(
            record, master=self.context.artifact("edit/master.mp4"),
            plan_path=self.context.artifact("production-plan.json"), llm=llm,
            channel=self.context.channel, portrait_library=portrait_library,
        )

    def narration(self, texts: list[str], *, rate: int = -1, cloud_adapter: Adapter | None = None) -> dict:
        """Explicit voice policy; an original channel cannot inherit the host clone."""
        if self.context.channel.narration_backend=='suno':
            raise ValueError('Suno songs require the DIVYA music worker; TTS narration is not sung music')
        if self.context.channel.narration_backend.startswith("windows_"):
            if cloud_adapter is not None:
                raise ValueError("Local voice profiles cannot use a cloud narration adapter")
            from openjarvis.one_agents.windows_narration import synthesize

            return synthesize(self.context, texts, rate=rate)
        if cloud_adapter is None:
            raise ValueError("Host voice requires its explicitly bound existing narration adapter")
        return cloud_adapter(brand=self.context.channel.brand, texts=texts,
                             output_root=self.context.artifact("narration"))

    def thumbnail(self, package: dict, *, generate: Adapter, variant: int = 0) -> dict:
        """Reuse ChatGPT image transport and exact-text compositor, without a host portrait.

        ``generate`` is the existing image action adapter bound by the caller;
        its contract accepts prompt/output and returns a downloaded local path.
        Failure remains failure: no Sonia portrait or local portrait fallback.
        """
        from openjarvis.one_agents.thumbnail_compose import compose

        channel = self.context.channel
        channel.validate_record(package)
        if package.get("brand") != channel.brand:
            raise ValueError("Thumbnail package requires explicit channel identity")
        if channel.thumbnail_mode != "original":
            raise ValueError("Portrait channels retain their existing approved portrait workflow")
        spec = package["thumbnail"]
        if spec.get("portrait_library") or "portrait" in str(spec.get("generation_mode", "")).lower().replace("no portrait reference", ""):
            raise ValueError("Original thumbnail cannot carry portrait inputs")
        chosen = spec["variants"][variant]
        story_visual = str(chosen.get("left_usp") or "")
        if channel.brand == "planexium":
            from openjarvis.one_agents import planexium_thumbnail_bible
            if not planexium_thumbnail_bible.usable_story_visual(story_visual):
                story_visual = next((str(row.get("left_usp") or "") for row in spec["variants"]
                                     if planexium_thumbnail_bible.usable_story_visual(str(row.get("left_usp") or ""))),
                                    f"One recognisable large-scale scientific moment involving {package['destination']}")
        if channel.brand == "planexium":
            # Concepts may rotate hero composition, but the channel must still
            # look like one publication in the Home grid. Keep typography and
            # hierarchy stable; subject, crop, hero side and phenomenon palette supply variety.
            text_side = str(chosen.get("text_side") or (("left", "right", "left")[variant % 3]))
            typography = "minimal"
            vertical_anchor = "adaptive"
        else:
            text_side, typography, vertical_anchor = "left", "outline", "bottom"
        from openjarvis.one_agents.youtube_seo import ORIGINAL_THUMBNAIL_PROMPT, PLANEXIUM_THUMBNAIL_PROMPT

        # Use the trusted original-image template, never a package-supplied host template.
        template = PLANEXIUM_THUMBNAIL_PROMPT if channel.brand == "planexium" else ORIGINAL_THUMBNAIL_PROMPT
        prompt = template.format(
            video_title=package["recommended_title"], destination=package["destination"],
            left_usp=story_visual, thumbnail_text=chosen["text"],
        )
        if chosen.get("visual_direction"):
            direction = (planexium_thumbnail_bible.clean_visual_contract(chosen["visual_direction"])
                         if channel.brand == "planexium" else chosen["visual_direction"])
            prompt += "\nCreative direction: " + direction
        if chosen.get("composition"):
            composition = (planexium_thumbnail_bible.clean_visual_contract(chosen["composition"])
                           if channel.brand == "planexium" else chosen["composition"])
            prompt += "\nComposition: " + composition
        if channel.brand == "planexium":
            prompt += planexium_thumbnail_bible.IMAGE_DIRECTION
            prompt += ("\nCONCEPT ARCHETYPE: " + str(chosen.get("archetype") or chosen.get("name") or "phenomenon")
                       + ". This candidate must differ in subject and composition, not merely crop, colour, or style.")
            prompt += ("\nFINAL BACKGROUND-ONLY REQUIREMENT: Any text or headline mentioned in the creative "
                       "direction or composition is a placement note for a later compositor. Do not render "
                       "those words. Generate zero letters, words, numbers, captions, logos or watermarks. "
                       "Leave the headline lane empty; exact hook lettering is added once after generation.")
            prompt += (f"\nLAYOUT CONTRACT: reserve the {text_side.upper()} side as the empty low-detail headline "
                       f"lane. Use a {typography} editorial hierarchy with the story phenomenon occupying the "
                       "opposite side or centre. Do not default to a host-style travel thumbnail.")
            prompt += ("\nPLANEXIUM FAMILY CONTRACT: a dark low-detail headline lane, one dominant "
                       "factual science visual, clean cinematic contrast, and no boxed label, collage, random "
                       "typography, logo imitation or generic cosmic wallpaper. Let the phenomenon set the "
                       "palette (warm gold, amber, magenta, red, green or neutral); do not default to a "
                       "blue/cyan grade. The exact hook lettering is added once after generation.")
        rendered_fallback = None
        if (channel.brand == "planexium" and spec.get("render_text_in_image", True)
                and os.environ.get("ONE_PLANEXIUM_RENDERED_THUMBNAILS", "1") != "0"):
            # ChatGPT renders punchier, MrBeast-style typography than the local
            # compositor. Accept it only after OCR proves the exact hook, phone
            # size and safe lane; otherwise fall back to background + compositor
            # so a misspelt render never blocks production.
            try:
                rendered = self._rendered_thumbnail(chosen["text"], prompt, text_side, variant,
                                                    generate=generate)
            except Exception as exc:  # provider or OCR failure: use the proven path
                rendered, rendered_fallback = None, f"{type(exc).__name__}: {exc}"[:300]
            if rendered is not None and rendered["qc"]["ok"]:
                rendered.update(brand=channel.brand, mission_id=self.context.mission_id,
                                generator="chatgpt_image_generation", text_renderer="chatgpt",
                                portrait_used=False, typography="model_rendered", text_side=text_side,
                                vertical_anchor="model_rendered",
                                creative_bible=planexium_thumbnail_bible.VERSION, story_visual=story_visual)
                Path(rendered["path"]).with_name("receipt.json").write_text(
                    json.dumps(rendered, indent=2), encoding="utf-8")
                return rendered
            if rendered is not None:
                rendered_fallback = "OCR QC failed: " + json.dumps(
                    {k: rendered["qc"][k] for k in ("spelling_exact", "readable", "inside_text_zone",
                                                    "side", "ocr_tokens")})
        folder = self.context.artifact(f"thumbnail/variant-{variant + 1}")
        folder.mkdir(parents=True, exist_ok=True)
        generated = generate(prompt=prompt, output=folder / "base.png", brand=channel.brand)
        if not generated.get("ok"):
            raise RuntimeError("Original thumbnail generation failed; no portrait fallback")
        base = Path(generated["path"]).resolve()
        if not base.is_relative_to(folder.resolve()) or not base.is_file():
            raise ValueError("Image adapter must return the requested channel-local artifact")
        # PLANEXIUM has no host portrait lane, so its factual science terms may
        # use the compositor's full supported half-width.  Keeping the travel
        # channel's narrower portrait-safe lane here made ordinary terms such
        # as "METALLICITY" fail only after the expensive provider image had
        # completed.
        accent = tuple(chosen.get("accent_colour", [255, 214, 0]))
        if channel.brand == "planexium":
            # The bible lets the phenomenon, not a fixed brand cyan, set the
            # palette. Measure the generated image and penalise accents used
            # on recent PLANEXIUM thumbnails (including this mission's earlier
            # variants); legibility stays the primary criterion.
            from openjarvis.one_agents.thumbnail_compose import adaptive_science_accent
            accent = adaptive_science_accent(base, _recent_planexium_accents(folder),
                                             side=text_side if text_side in ("left", "right") else "left")
        receipt = compose(base, chosen["text"], folder / "final.png",
                          primary=tuple(chosen.get("primary_colour", [255, 255, 255])),
                          accent=accent,
                          text_zone=0.52 if channel.brand == "planexium" else 0.38,
                          min_font=84 if channel.brand == "planexium" else 96,
                          max_words=4 if channel.brand == "planexium" else 3,
                          side=text_side, vertical_anchor=vertical_anchor,
                          typography=typography)
        if not receipt.get("qc", {}).get("ok"):
            raise RuntimeError("Original thumbnail failed composition QC")
        receipt.update(brand=channel.brand, mission_id=self.context.mission_id,
                       generator="chatgpt_image_generation", portrait_used=False,
                       typography=typography, text_side=text_side,
                       vertical_anchor=vertical_anchor)
        if channel.brand == "planexium":
            receipt.update(creative_bible=planexium_thumbnail_bible.VERSION,
                           story_visual=story_visual, text_renderer="compositor",
                           rendered_fallback=rendered_fallback)
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        return receipt

    def _rendered_thumbnail(self, hook: str, background_prompt: str, side: str, variant: int,
                            *, generate: Adapter) -> dict:
        """One ChatGPT image with the hook rendered in it, normalised and OCR-verified."""
        from openjarvis.one_agents.thumbnail_text_qc import normalize_canvas, verify_rendered

        words = hook.split()
        lines = [words[0], " ".join(words[1:])] if len(words) > 1 else [hook]
        lettering = (f'line 1 "{lines[0]}" in white' + (f', line 2 "{lines[1]}" in a bright high-contrast '
                     "accent colour chosen to pop against this scene (e.g. bold yellow); not cyan by default"
                     if len(lines) > 1 else ""))
        # The background prompt forbids lettering; replace only that contract.
        prompt = background_prompt.split("\nFINAL BACKGROUND-ONLY REQUIREMENT:")[0]
        prompt += (f"\nTEXT RENDER CONTRACT (mandatory): render the thumbnail hook yourself on the {side.upper()} "
                   f"side, in the dark low-detail lane: {lettering}. Huge, heavy condensed sans-serif, all caps, "
                   "thick black outline and soft drop shadow, MrBeast-style punch, readable at phone size, "
                   f"occupying roughly the {side} 45 percent of the frame and never covering the hero subject. "
                   f'Spell it EXACTLY as "{hook}" and render NO other letters, words, numbers, captions, logos, '
                   "watermarks, YouTube UI or duration badge anywhere. Let the phenomenon set the palette; "
                   "do not default to a blue/cyan grade. 16:9 landscape.")
        folder = self.context.artifact(f"thumbnail/variant-{variant + 1}-rendered")
        folder.mkdir(parents=True, exist_ok=True)
        generated = generate(prompt=prompt, output=folder / "rendered.png", brand=self.context.channel.brand)
        if not generated.get("ok"):
            raise RuntimeError("Rendered-text thumbnail generation failed")
        source = Path(generated["path"]).resolve()
        if not source.is_relative_to(folder.resolve()) or not source.is_file():
            raise ValueError("Image adapter must return the requested channel-local artifact")
        final = normalize_canvas(source, folder / "final.jpg")
        return verify_rendered(final, hook, side=side)

    def thumbnail_experiment(self, package: dict, *, generate: Adapter, review: Adapter | None = None) -> dict:
        """Three original candidates; reuse ARES's measured pre-upload scoring."""
        import hashlib
        import shutil
        from openjarvis.one_agents.ares_thumbnail import score_thumbnail

        self.context.channel.validate_record(package)
        if package.get("brand") == "planexium":
            from openjarvis.one_agents.planexium_completed_thumbnail import render_selected
            selected = render_selected(self.context, package)
            if selected is not None:
                return selected
        supplied = package["thumbnail"].get("variants") or []
        if not supplied:
            raise ValueError("Thumbnail experiment requires an authored hook")
        authored = (package.get('brand') == 'planexium' and
                    package.get('thumbnail_strategy', {}).get('mode') == 'episode_specific_concepts')
        if authored:
            if len(supplied) != 3:
                raise ValueError('Episode-specific thumbnail experiment requires three authored concepts')
            variants = [dict(v) for v in supplied]
            if len({v.get('composition', '').casefold().strip() for v in variants}) != 3:
                raise ValueError('Thumbnail compositions must differ')
        else:
            directions = [
                ("cinematic", "Wide cinematic planetary establishing composition; clean warm rim lighting", [255, 214, 0], "left", "panel", "top"),
                ("comparison", "Dramatic close-up subject comparison; contrasting scale and distance; clearly illustrative, not a scale diagram", [80, 220, 255], "right", "minimal", "adaptive"),
                ("minimalist", "Minimalist cosmic intrigue; strong silhouette, restrained detail, orange and cyan contrast", [190, 150, 255], "left", "outline", "bottom"),
            ]
            variants = []
            for i, (name, direction, accent, side, typography, anchor) in enumerate(directions):
                source = supplied[i] if i < len(supplied) else supplied[0]
                variants.append({**source, "name": name, "visual_direction": direction,
                                 "accent_colour": accent, "text_side": side,
                                 "typography": typography, "vertical_anchor": anchor})
        package["thumbnail"]["variants"] = variants
        results = []

        def persist_checkpoint(path, request_hash, receipt):
            path.write_text(json.dumps({"request_hash": request_hash, "result": receipt,
                "sha256": hashlib.sha256(Path(receipt["path"]).read_bytes()).hexdigest()}, indent=2),
                encoding="utf-8")

        def bind_verified_science_reference(verdict):
            """Let a failed pixel review repair against sealed first-party evidence.

            The image model cannot infer an instrument-specific observation from
            prose reliably.  When the independent review says the scientific
            relationship is false, bind the next attempt to the mission's sole
            verified NASA image.  Multiple candidates remain fail-closed because
            choosing among them would require new editorial judgment.
            """
            if verdict.get("scientific_relationship_truthful") is not False:
                return
            manifest_path = self.context.artifact("media-manifest.json")
            if not manifest_path.is_file():
                return
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            official = [asset for scene in manifest.get("scenes", {}).values()
                        for asset in scene.get("assets", [])
                        if asset.get("provider") == "NASA" and Path(asset.get("path", "")).is_file()]
            if len(official) != 1:
                return
            reference = Path(official[0]["path"])
            reference_sha256 = hashlib.sha256(reference.read_bytes()).hexdigest()
            if reference_sha256 != official[0].get("sha256"):
                raise ValueError("Official thumbnail repair reference changed after evidence sealing")
            repair = {
                "scope": "mission_thumbnail_variants",
                "finding": "semantic_review_reference_required",
                "policy": "chatgpt-pixel-review-reference-v1",
                "reference_sha256": reference_sha256,
                "review_image_sha256": verdict.get("image_sha256"),
                "repair_instruction": verdict.get("repair_instruction"),
            }
            repair_path = self.context.artifact("thumbnail-reference-repair.json")
            repair_path.write_text(json.dumps(repair, indent=2, sort_keys=True), encoding="utf-8")

        def exact_official_reference_fallback(variant, verdict, index):
            """Build a truthful story-first candidate from sealed source pixels.

            Two image-model repairs are enough.  If both still turn an official
            false-colour observation into invented spectacle, retain the exact
            NASA pixels and change only their layout plus the authored hook.
            """
            if verdict.get("scientific_relationship_truthful") is not False:
                return None
            manifest_path = self.context.artifact("media-manifest.json")
            if not manifest_path.is_file():
                return None
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            official = [asset for scene in manifest.get("scenes", {}).values()
                        for asset in scene.get("assets", [])
                        if asset.get("provider") == "NASA" and Path(asset.get("path", "")).is_file()]
            if len(official) != 1:
                return None
            reference = Path(official[0]["path"])
            if hashlib.sha256(reference.read_bytes()).hexdigest() != official[0].get("sha256"):
                raise ValueError("Official thumbnail fallback reference changed after evidence sealing")
            from PIL import Image
            from openjarvis.one_agents.thumbnail_compose import compose
            folder = self.context.artifact(f"thumbnail/variant-{index + 1}-official-reference")
            folder.mkdir(parents=True, exist_ok=True)
            canvas = Image.new("RGB", (1280, 720), (2, 5, 10))
            with Image.open(reference) as source:
                source = source.convert("RGB")
                source.thumbnail((850, 650), Image.Resampling.LANCZOS)
                canvas.paste(source, (430 + (850 - source.width) // 2, (720 - source.height) // 2))
            base = folder / "base.png"
            canvas.save(base)
            receipt = compose(base, variant["text"], folder / "final.png",
                              primary=(255, 255, 255), accent=(255, 214, 0),
                              text_zone=.46, min_font=84, max_words=4,
                              side="left", vertical_anchor="adaptive", typography="minimal")
            if not receipt.get("qc", {}).get("ok"):
                raise RuntimeError("Exact official reference thumbnail failed composition QC")
            receipt.update(brand="planexium", mission_id=self.context.mission_id,
                           generator="sealed_official_reference_fallback", portrait_used=False,
                           typography="minimal", text_side="left", vertical_anchor="adaptive",
                           creative_bible="planexium-story-first-v2",
                           story_visual=variant.get("left_usp"), text_renderer="compositor",
                           official_reference_sha256=official[0]["sha256"])
            (folder / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            return receipt

        for index, variant in enumerate(variants):
            folder = self.context.artifact(f"thumbnail/variant-{index + 1}")
            checkpoint = folder / "experiment-checkpoint.json"
            request = hashlib.sha256(json.dumps({"brand": package["brand"], "title": package["recommended_title"],
                "subject": package["destination"], "variant": variant,
                "version": 2}, sort_keys=True).encode()).hexdigest()
            prior = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else None
            if prior:
                receipt = prior["result"]
                path = Path(receipt["path"])
                owned = (path.resolve().is_relative_to(folder.resolve())
                         or path.resolve().is_relative_to(folder.with_name(folder.name + "-rendered").resolve()))
                if (prior["request_hash"] != request or not owned
                        or not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != prior["sha256"]):
                    raise ValueError("Thumbnail variant changed; targeted repair required")
            else:
                receipt = self.thumbnail(package, generate=generate, variant=index)
                receipt.update(variant=variant["name"], text=variant["text"], creative=variant,
                    preupload_score=score_thumbnail(Path(receipt["path"]), receipt["qc"], variant, portrait=False))
                if authored and review is not None:
                    receipt['semantic_review'] = review(Path(receipt['path']), package, variant)
                if authored:
                    receipt['preupload_score'].update(scale='internal_design_readiness_0_100',score_purpose='design_readiness_only',not_actual_ctr=True)
                folder.mkdir(parents=True, exist_ok=True)
                persist_checkpoint(checkpoint, request, receipt)
            if authored and review is not None and not receipt.get('semantic_review'):
                receipt['semantic_review'] = review(Path(receipt['path']), package, variant)
                persist_checkpoint(checkpoint, request, receipt)
            # A rejected generated image is repair guidance, not a reason to
            # strand a completed production.  Retry a bounded two times using
            # the independent pixel review.  Checkpoints retain every review
            # hash and the image provider keeps versioned receipts.
            attempts = int(receipt.get('semantic_repair_attempt', 0))
            while (authored and review is not None
                   and receipt.get('semantic_review', {}).get('accepted') is not True
                   and attempts < 2):
                verdict = receipt['semantic_review']
                instruction = str(verdict.get('repair_instruction') or '').strip()
                if not instruction:
                    break
                bind_verified_science_reference(verdict)
                attempts += 1
                repaired_variant = dict(variant)
                repaired_variant['visual_direction'] = (
                    str(variant.get('visual_direction') or '').strip()
                    + " Independent pixel-review repair (mandatory): " + instruction
                    + " Use the attached verified official observation as the factual visual anchor when provided; "
                      "preserve the exact hook and one visual sentence."
                ).strip()
                repaired_variant['semantic_repair_attempt'] = attempts
                package['thumbnail']['variants'][index] = repaired_variant
                receipt = self.thumbnail(package, generate=generate, variant=index)
                receipt.update(variant=variant['name'], text=variant['text'], creative=repaired_variant,
                    semantic_repair_attempt=attempts,
                    preupload_score=score_thumbnail(Path(receipt['path']), receipt['qc'], repaired_variant,
                                                    portrait=False))
                receipt['semantic_review'] = review(Path(receipt['path']), package, repaired_variant)
                receipt['preupload_score'].update(scale='internal_design_readiness_0_100',
                    score_purpose='design_readiness_only', not_actual_ctr=True)
                persist_checkpoint(checkpoint, request, receipt)
            if (authored and review is not None and attempts >= 2
                    and receipt.get('semantic_review', {}).get('accepted') is not True):
                fallback = exact_official_reference_fallback(variant, receipt['semantic_review'], index)
                if fallback is not None:
                    receipt = fallback
                    receipt.update(variant=variant['name'], text=variant['text'], creative=variant,
                        semantic_repair_attempt=attempts,
                        semantic_fallback='sealed_official_reference_pixels',
                        preupload_score=score_thumbnail(Path(receipt['path']), receipt['qc'], variant,
                                                        portrait=False))
                    receipt['semantic_review'] = review(Path(receipt['path']), package, variant)
                    receipt['preupload_score'].update(scale='internal_design_readiness_0_100',
                        score_purpose='design_readiness_only', not_actual_ctr=True)
                    persist_checkpoint(checkpoint, request, receipt)
            results.append(receipt)
        if len(results) != 3 or not all(r["qc"]["ok"] for r in results):
            raise RuntimeError("All three original thumbnail variants must pass QC before selection")
        diversity=None
        if authored:
            from openjarvis.one_agents.planexium_packaging import check_thumbnail_diversity
            diversity=check_thumbnail_diversity([row['path'] for row in results])
            for row in results:
                row['preupload_score'].update(scale='internal_design_readiness_0_100',score_purpose='design_readiness_only',not_actual_ctr=True)
        # For authored PLANEXIUM concepts, the editorial first choice carries
        # the story promise.  A layout/readability score is a QC signal, not a
        # proxy for audience CTR, so it must not silently rewrite that choice.
        if authored:
            from openjarvis.one_agents.planexium_thumbnail_bible import hook_strength, usable_hook
            acceptable = [row for row in results if usable_hook(row.get("text", ""))
                          and (review is None or row.get('semantic_review', {}).get('accepted') is True)]
            if not acceptable:
                raise RuntimeError("No thumbnail carries a ChatGPT-verified grounded visual curiosity promise")
            first = results[0]
            winner = (first if first in acceptable and hook_strength(first.get("text", "")) >= 3
                      else max(acceptable, key=lambda row: (
                          hook_strength(row.get("text", "")),
                          row.get('semantic_review', {}).get('curiosity_score', 0),
                          row.get('semantic_review', {}).get('story_score', 0),
                          row["preupload_score"]["score"])))
        else:
            winner = max(results, key=lambda row: row["preupload_score"]["score"])
        final = self.context.artifact("thumbnail/final" + Path(winner["path"]).suffix)
        shutil.copy2(winner["path"], final)
        result = {"ok": True, "path": str(final), "brand": self.context.channel.brand,
                  "winner": winner["variant"], "winner_score": winner["preupload_score"], "variants": results,
                  "portrait_used": False, "generator": "chatgpt_image_generation",
                  "selection": "highest QC-passed transparent pre-upload score; stable variant-order tie-break; not actual CTR"}
        if authored:
            result.update(selection='strong editorial first choice, otherwise strongest grounded curiosity promise; provisional, not an audience winner',
                          winner_status='provisional_editorial_default', audience_winner=None,
                          internal_score_role='design_readiness_only', image_diversity=diversity,
                          measurement_plan=package['thumbnail_strategy']['measurement_plan'])
        self.context.artifact("thumbnail/thumbnail-experiment.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result

    def acquire(self, requests: list[dict], *, adapter: Adapter) -> dict:
        """Provider logic stays in the existing adapter, output identity stays explicit.

        The adapter must honor the existing shared provider/browser coordination.
        A separate media root is NOT a separate browser ownership namespace.
        """
        return adapter(brand=self.context.channel.brand, mission_id=self.context.mission_id,
                       output_root=self.context.root, requests=requests)

    def capture(self, scenes: list[dict], *, allowed_hosts: tuple[str, ...], adapter: Adapter) -> dict:
        """OBS is optional; exact allowlisted public hosts only, no travel recipe mutation."""
        if not scenes:
            return {"ok": True, "skipped": True, "reason": "No explanatory capture requested"}
        for scene in scenes:
            parsed = urlsplit(scene["url"])
            if (parsed.scheme != "https" or parsed.hostname not in allowed_hosts
                    or parsed.username or parsed.password or parsed.port not in (None, 443)):
                raise ValueError("Capture source is outside the channel allowlist")
        return adapter(brand=self.context.channel.brand, mission_id=self.context.mission_id,
                       output_root=self.context.artifact("captures"), scenes=scenes)

    def motion(self, stage: str, *, tools: Path, python: Path) -> subprocess.CompletedProcess:
        """Call the installed root-argument tools; never change process-wide env/globals.

        Travel-specific assembly/acquisition/QC scripts are intentionally not
        smuggled into this interface: their adapters require explicit contracts.
        """
        scripts = {
            "kinetic": "render_kinetic.py", "director_manifest": "compile_director.py",
            "motion_v3": "motion_v3/render_director_v3.py",
            "motion_v2": "motion_v2/render_director_v2.py",
        }
        if stage not in scripts:
            raise ValueError("Unknown shared motion stage")
        script = tools / scripts[stage]
        if not script.is_file() or not python.is_file():
            raise FileNotFoundError("Installed motion tool or interpreter is unavailable")
        args = [str(python), str(script), str(self.context.root)]
        if stage == "motion_v3":
            args += ["--history", str(self.context.artifact("direction-history"))]
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=14400)

    def upload_private(self, package: dict, *, expected_channel_id: str, adapter: Adapter,
                       authorized: bool = False) -> dict:
        """Private upload boundary. Adapter verifies authenticated identity before sending.

        No standing Sonia authority is inherited. Public release is outside this
        service and remains an explicit human action, including after a retry.
        """
        import re

        self.context.channel.validate_record(package)
        if package.get("brand") != self.context.channel.brand:
            raise ValueError("Upload package requires explicit channel identity")
        if not authorized:
            raise PermissionError("Private upload requires channel-specific authorization")
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", expected_channel_id):
            raise ValueError("A verified immutable YouTube channel ID is required")
        if package.get("channel_id") != expected_channel_id:
            raise ValueError("Package and authorized channel identity disagree")
        upload = package.get("upload", {})
        if (upload.get("privacyStatus") != "private" or upload.get("publishAt")
                or package.get("public_publish_authorized")):
            raise PermissionError("Shared uploader only accepts private drafts")
        # Validate file ownership before calling an external writer.
        for key in ("master", "thumbnail_path", "caption"):
            if key in package:
                path = Path(package[key]).resolve()
                if not path.is_relative_to(self.context.root.resolve()) or not path.is_file():
                    raise ValueError("Upload artifacts must exist inside the channel mission")
        if not package.get("master"):
            raise ValueError("A channel-local master is required")
        from openjarvis.one_agents.planexium_seo import require_seo
        require_seo(package)
        return adapter(package=package, expected_channel_id=expected_channel_id, privacy="private",
                       ledger=self.context.artifact("upload-ledger.json"))


def _recent_planexium_accents(folder: Path, limit: int = 6) -> list[tuple[int, int, int]]:
    """Accent colours of the most recent PLANEXIUM thumbnail receipts."""
    media_root = Path(folder).resolve().parent.parent.parent
    receipts = sorted(media_root.glob("daily-*/thumbnail/variant-*/receipt.json"),
                      key=lambda p: p.stat().st_mtime)
    accents = []
    for receipt in receipts[-limit:]:
        try:
            colour = json.loads(receipt.read_text(encoding="utf-8")).get("qc", {}).get("accent_colour")
        except (OSError, ValueError):
            continue
        if isinstance(colour, list) and len(colour) == 3:
            accents.append(tuple(int(c) for c in colour))
    return accents

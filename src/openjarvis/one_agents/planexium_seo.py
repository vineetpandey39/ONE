"""ARES-owned science metadata and a fail-closed PLANEXIUM upload boundary."""
import hashlib
import json
import re
from pathlib import Path
from datetime import datetime, timezone

from openjarvis.one_agents.youtube_channels import PLANEXIUM
from openjarvis.one_agents.planexium_thumbnail_bible import VERSION as THUMBNAIL_BIBLE_VERSION
from openjarvis.one_agents.youtube_seo import (
    description_audit, ollama_json, _query_seed, _valid_tags, _viewer_facing,
)


def _ares_chat_json(model, prompt, payload, **kwargs):
    """Keep bounded server failure evidence without logging the request or retrying."""
    import io
    import urllib.error
    from openjarvis.one_agents import local_llm
    try:
        return local_llm.chat_json(model, prompt, payload, **kwargs)
    except urllib.error.HTTPError as exc:
        # HTTPError.__str__ omits its response body. Runtime records that string,
        # which previously lost the distinction between allocation and parser
        # failures. Preserve a readable bounded body for classification too.
        body = exc.read(8192)
        detail = body.decode("utf-8", errors="replace")
        reason = f"ARES model {model}: {exc.reason}; server response: {detail[:1200]}"
        raise urllib.error.HTTPError(exc.url, exc.code, reason, exc.headers,
                                     io.BytesIO(body)) from exc


def ares_json(prompt, payload):
    """Use the stronger installed local model for scientific editorial wording."""
    from openjarvis.one_agents import local_llm
    available = local_llm.installed()
    last = None
    for model in ("qwen3:8b", "qwen3.5:9b"):
        if model in available:
            try:
                return _ares_chat_json(model, prompt, payload, temperature=0.1, num_ctx=8192, timeout=900)
            except Exception as exc:  # one unhealthy local model must not strand the finished video
                last = exc
                # Allocation failure is not improved by loading another larger
                # model. Try one installed smaller CPU model with less KV cache;
                # preserve the full input and all downstream factual/SEO gates.
                import urllib.error
                if isinstance(exc, urllib.error.HTTPError):
                    detail = exc.read().decode("utf-8", errors="replace").casefold()
                    allocation = any(term in detail for term in ("out of memory", "out-of-memory", "failed to allocate", "unable to allocate"))
                    if allocation:
                        size = len(prompt) + len(json.dumps(payload, ensure_ascii=False))
                        if "ministral-3:3b" not in available or size > 8000:
                            raise RuntimeError("ARES local memory allocation blocked; compact recovery cannot preserve this full request") from exc
                        return _ares_chat_json("ministral-3:3b", prompt, payload,
                                                   temperature=0.1, num_ctx=4096, timeout=900)
    # The ordinary SEO ladder can use another installed CPU model. Preserve
    # the final error only when no fallback model can produce valid JSON.
    try:
        return ollama_json(prompt, payload)
    except Exception:
        if last is not None:
            raise last
        raise


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def metadata_hash(package):
    return hashlib.sha256(json.dumps({k: package.get(k) for k in
        ("recommended_title", "description", "tags", "primary_query", "secondary_queries")},
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _strategy_fields(out, package, science):
    """Apply one grounded query/tag strategy to model and deterministic paths."""
    title = str(out.get("title") or package.get("recommended_title") or "").strip()
    primary = _query_seed(out.get("primary_query") or title)
    if not 2 <= len(primary.split()) <= 9:
        primary = _query_seed(title)
    supplied = [_query_seed(q) for q in out.get("secondary_queries", []) if str(q).strip()]
    seeds = [
        f"{primary} explained", f"{primary} science", f"{primary} research",
        f"{primary} documentary", _query_seed(science.get("video_title") or ""),
    ]
    secondary = [q for q in dict.fromkeys(supplied + seeds) if q and q != primary][:6]
    tags = out.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    words = re.findall(r"[a-z0-9]+", primary)
    compact = [" ".join(words[:2]), " ".join(words[-2:]), " ".join(words[:3]),
               " ".join(words[-3:]), "science explained", "science documentary",
               "research explained", "evidence review", "space science"]
    tags = _valid_tags([*tags, primary, *secondary, title, "the planexium",
                        f"{primary} facts", f"{primary} analysis", *compact], limit=450)[:25]
    opening = _viewer_facing(str(out.get("opening") or ""),
                             f"This video explains {primary} using the supplied source-grounded science.")
    if primary.casefold() not in opening[:200].casefold():
        opening = f"{primary}: {opening}"
    return title, primary, secondary, tags, opening


def _strategy_audit(package):
    tags = list(package.get("tags") or [])
    lead = str(package.get("description") or "").split("CHAPTERS\n", 1)[0]
    checks = {
        "natural_primary_query": 2 <= len(str(package.get("primary_query") or "").split()) <= 9,
        "four_secondary_queries": len(package.get("secondary_queries") or []) >= 4,
        "clean_tag_set": 15 <= len(tags) <= 25 and not any(
            re.search(r"(?:\s|^)(and|or|with|for|to|from|&)$", str(tag)) for tag in tags),
        "viewer_facing_copy": not bool(re.match(
            r"^(explain|show|cover|discuss|break down|compare|describe)\b", lead.strip(), re.I)),
    }
    return {"ok": all(checks.values()), "checks": checks}


def _deterministic_output(package, science):
    title = str(package.get("recommended_title") or science.get("video_title") or "Science Explained").strip()
    primary = _query_seed(title)
    topic = primary or "this science topic"
    words = re.findall(r"[A-Za-z0-9]+", title)[:3]
    topic_hash = "#" + "".join(word[:1].upper() + word[1:] for word in words)
    if not re.fullmatch(r"#[A-Za-z][A-Za-z0-9_]{1,29}", topic_hash):
        topic_hash = "#ScienceExplained"
    return {
        "title": title, "primary_query": primary,
        "secondary_queries": [], "tags": [],
        "opening": f"This video explains {topic} using the verified evidence and measured chapter plan.",
        "hashtags": list(dict.fromkeys([topic_hash, "#Science", "#ThePlanexium"]))[:3],
        "comment": f"Which part of {topic} should The Planexium explain next?",
    }


def require_seo(package):
    if package.get("brand") != "planexium":
        return
    audit = description_audit(package.get("description", ""),
                              package.get("primary_query", ""), package.get("tags", []), PLANEXIUM)
    audit["checks"]["valid_title"] = 1 <= len(package.get("recommended_title", "")) <= 100
    audit["checks"]["tag_budget_under_500"] = audit["tag_budget_chars"] <= 500
    audit["checks"]["ares_owned"] = package.get("seo_owner") == "ARES"
    strategy = _strategy_audit(package)
    audit["checks"]["shared_strategy_passed"] = strategy["ok"]
    audit["checks"]["strategy_receipt_current"] = package.get("seo_strategy_audit") == strategy
    audit["checks"]["metadata_unchanged_since_audit"] = (
        package.get("seo_metadata_sha256") == metadata_hash(package))
    thumbnail_strategy = package.get("thumbnail_strategy") or {}
    if thumbnail_strategy.get("mode") == "episode_specific_concepts":
        audit["checks"]["thumbnail_story_bible_current"] = (
            thumbnail_strategy.get("creative_bible") == THUMBNAIL_BIBLE_VERSION
            and (package.get("thumbnail") or {}).get("creative_bible") == THUMBNAIL_BIBLE_VERSION
        )
    audit["ok"] = all(audit["checks"].values())
    if not audit["ok"]:
        failed = [k for k, v in audit["checks"].items() if not v]
        raise ValueError("PLANEXIUM SEO audit failed: " + ", ".join(failed))
    return audit


def normalize_comment(value):
    """Keep the model's first complete viewer question, dropping CTA spillover."""
    comment = " ".join(str(value or "").split())
    if "?" in comment:
        comment = comment.split("?", 1)[0].strip() + "?"
    return comment


def grounded_entity_title(package, science, hook):
    """Bind a factual celestial noun-list hook without inventing a claim."""
    words = str(hook).casefold().split()
    entities = {'moon', 'saturn', 'jupiter', 'mars', 'venus', 'earth', 'sun', 'star', 'galaxy'}
    if not 2 <= len(words) <= 4 or len(set(words)) != len(words) or not set(words) <= entities:
        return None
    claims = ' '.join(str(row.get('statement', '')) for row in science.get('claims', []))
    if not all(re.search(r'\b' + re.escape(word) + r'\b', claims, re.I) for word in words):
        return None
    prefix = ', '.join(word.title() for word in words[:-1]) + ' & ' + words[-1].title()
    title = prefix + ': ' + str(package.get('recommended_title') or '').strip()
    return title if len(title) <= 100 and title_matches_thumbnail_promise(title, hook) else None


def grounded_reviewed_hook_title(package, hook):
    """Prefix a short non-numeric hook only when reviewed copy grounds every term."""
    hook_words = re.findall(r"[a-z]+", str(hook).casefold())
    if not 2 <= len(hook_words) <= 4 or re.search(r"\d", str(hook)):
        return None
    strategy = package.get("thumbnail_strategy", {})
    reviewed = " ".join([
        str(strategy.get("viewer_question") or ""),
        str(strategy.get("description_opening") or ""),
        " ".join(str(title) for title in strategy.get("titles", [])),
    ])
    topic_aliases = {"martian": "mars"}
    reviewed_tokens = {topic_aliases.get(word, word)
                       for word in re.findall(r"[a-z]+", reviewed.casefold())}
    grounded_words = {topic_aliases.get(word, word) for word in hook_words}
    if not grounded_words.issubset(reviewed_tokens):
        return None
    base = str(package.get("recommended_title") or "").strip()
    title = " ".join(word.title() for word in hook_words) + ": " + base
    return title if base and len(title) <= 100 and title_matches_thumbnail_promise(title, hook) else None


def generate(package, science, *, job_id, llm=ollama_json, editorial_feedback=None):
    prompt = (
        "You are ARES, the SEO agent for The Planexium science YouTube channel. "
        "Return JSON: title (string), primary_query (string), secondary_queries (array of 4-6 strings), opening (string), "
        "tags (JSON array of strings), hashtags (JSON array of exactly 3 strings). "
        "Use only the supplied science/script; distinguish simulated Mars on Earth from actual Mars. "
        "Title max 100 characters, compelling but factual, making the same promise as the thumbnail you choose. "
        "primary_query: a natural search phrase of 2-6 words. "
        "opening: 2 short useful paragraphs, include the exact natural primary_query and 'this video' "
        "within the first 200 characters. No fabricated keyword volumes, rankings, or trending claims. "
        "tags: 15-25 distinct relevant search phrases, total YouTube tag budget 200-450 characters "
        "(spaces/commas count); no isolated words such as days/crew/nears, no unrelated topics. "
        "hashtags: exactly 3 relevant hashtags. Keep all scientific quantities source-grounded. "
        "thumbnail (string): when `thumbnails` is supplied, the name of the one thumbnail whose on-image text "
        "and idea make the same promise as your title; the title and that thumbnail must be about the same "
        "thing (a distance title goes with the distance thumbnail, not with an airflow question). "
        "When `required_titles` is supplied, copy exactly one of those titles; do not combine quantities from "
        "different title candidates. "
        "comment (string): the channel's first comment under this video: one question to viewers about this "
        "video's own subject (name it), 30-220 characters, ending with '?', no links or hashtags. "
        "Do not claim the crew are physically on Mars. Return plain Unicode, no mojibake.")
    prompt += (
        " Research being conducted is not a proven result: do not write 'proves', 'proving', "
        "'findings show' or claim psychological effects unless the input explicitly reports results. "
        "Describe research aims as studying/testing/exploring. Avoid markdown asterisks in YouTube text. "
        "Use 'simulated Mars' rather than 'Mars Sim'. Prefer concrete mission/topic searches over "
        "generic or speculative psychological-effects keywords. Never invent comparisons, flight times, "
        "results or crew qualifications. Call analog participants 'crew members', not astronauts. "
        "Follow editorial_feedback when supplied.")
    # The rendered thumbnails ARES pairs its title with. Until 2026-10-22 ARES saw only concept 0's text as a "hook to
    # complement" and the thumbnail was picked by design score alone, so "...Could Fly 26 Times Farther" went out
    # over "DISTURB AIRFLOW?" while the "0.7 -> 18.7 KM" thumbnail sat unused.
    concepts = {str(c.get("name")): c for c in package.get("thumbnail_strategy", {}).get("concepts", [])}
    rendered = [v for v in package.get("thumbnail_experiment", {}).get("variants", [])
                if v.get("name") in concepts and v.get("path") and Path(v["path"]).is_file()]
    sealed_winner = str(package.get("thumbnail_experiment", {}).get("winner") or "").strip().casefold()
    preferred = next((row for row in rendered
                      if str(row.get("name") or "").strip().casefold() == sealed_winner), None)
    if preferred is None and rendered:
        preferred = max(rendered, key=lambda row: float((row.get('score') or {}).get('score', 0)))
    preferred_hook = str(concepts.get(preferred.get("name"), {}).get("text") or "") if preferred else ""
    required_titles = [str(t) for t in package.get("title_variants", [])
                       if title_matches_thumbnail_promise(str(t), preferred_hook)] if preferred_hook else []
    if preferred_hook and not required_titles:
        grounded = grounded_entity_title(package, science, preferred_hook)
        if not grounded:
            grounded = grounded_reviewed_hook_title(package, preferred_hook)
        if grounded:
            required_titles = [grounded]
    thumbnails = [{"name": v["name"], "text": concepts[v["name"]].get("text"),
                   "idea": concepts[v["name"]].get("left_usp")} for v in rendered]
    errors = None
    semantic_failure = False
    for attempt in range(2):
        out = llm(prompt, {"science": {"video_title": science.get("video_title"),
                                      "claims": science.get("claims", [])},
                          "current_title": package["recommended_title"],
                          "thumbnails": thumbnails or None,
                          "required_thumbnail": preferred["name"] if preferred else None,
                          "required_titles": required_titles or None,
                          "editorial_feedback": editorial_feedback,
                          "previous_validation_error": errors})
        try:
            result = dict(package)
            title, query, secondary_queries, tags, opening = _strategy_fields(out, package, science)
            # The packaging stage may already provide a small, factual title
            # set whose tokens exactly pay off the highest-scoring rendered
            # thumbnail. Once that set is non-empty, do not let a model drift
            # to a different otherwise-plausible title on a retry.
            if required_titles and not re.search(r"\d", preferred_hook):
                title = required_titles[0]
            # The hourly sweep posts this once the video is public; until 2026-10-22 every Planexium package carried
            # the same "Which part would you like us to explain next?".
            comment = normalize_comment(out.get("comment"))
            if not 30 <= len(comment) <= 220 or not comment.endswith("?") or re.search(r"https?://|#\w", comment):
                raise ValueError("comment must be one 30-220 character question about this video, no links or hashtags")
            result["pinned_comment_draft"] = comment
            if thumbnails:
                chosen = next((v for v in rendered
                               if v["name"].casefold() == str(out.get("thumbnail") or "").strip().casefold()), None)
                if chosen is None:
                    raise ValueError("thumbnail must be the name of one supplied thumbnail that matches the title")
                if preferred and chosen["name"] != preferred["name"]:
                    raise ValueError("title must match the highest-scoring QC-passed thumbnail")
                hook = str(concepts[chosen["name"]].get("text") or "")
                if not title_matches_thumbnail_promise(title, hook):
                    raise ValueError("title must state the winning thumbnail's numeric/topic promise")
                if required_titles and title.casefold() not in {t.casefold() for t in required_titles}:
                    raise ValueError("title must use the matching factual title candidate verbatim")
                result["thumbnail_path"] = chosen["path"]
                result["thumbnail_pairing"] = {"thumbnail": chosen["name"], "title": title, "chosen_by": "ARES"}
            if re.search(r"\b(proves?|proving|findings show)\b", opening, re.I):
                semantic_failure = True
                raise ValueError("Description must distinguish research aims from established results")
            opening = opening.replace("**", "")
            if not query or len(query) > 80:
                raise ValueError("Primary query must be a concise natural search phrase")
            if query.casefold() not in opening[:200].casefold():
                opening = query + ": " + opening
            hashtags = out["hashtags"]
            if isinstance(hashtags, str):
                hashtags = re.findall(r"#[A-Za-z][A-Za-z0-9_]+", hashtags)
            if isinstance(hashtags, list):
                hashtags = ["#"+re.sub(r"\s+", "", str(h).strip().lstrip("#"))
                            for h in hashtags]
            if (not isinstance(hashtags, list) or len(set(hashtags)) != 3
                    or any(not re.fullmatch(r"#[A-Za-z0-9_]{2,30}", h)
                           or not re.search(r"[A-Za-z]", h) for h in hashtags)):
                raise ValueError("Exactly three valid distinct hashtags required")
            if any(x in title+opening for x in ("â€", "\ufffd")):
                raise ValueError("Invalid text encoding")
            old = package["description"]
            if "CHAPTERS\n" not in old:
                raise ValueError("Measured chapters missing")
            tail = "CHAPTERS\n"+old.split("CHAPTERS\n", 1)[1]
            tail = re.sub(r"(?<!\w)#[A-Za-z0-9_]+", "", tail).strip()
            result.update(recommended_title=title, primary_query=query,
                          secondary_queries=secondary_queries,
                          description=opening+"\n\n"+tail+"\n\n"+" ".join(hashtags),
                          tags=tags, hashtags=hashtags, seo_owner="ARES",
                          seo_job_id=job_id, metadata_source="ares_model",
                          seo_schema_version="1.2",
                          public_publish_authorized=False)
            result.update(owner="ARES", handoff="PLANEXIUM -> ARES SEO audit -> human upload review")
            result["seo_strategy_audit"] = _strategy_audit(result)
            result["seo_metadata_sha256"] = metadata_hash(result)
            result["description_audit"] = require_seo(result)
            return result
        except (ValueError, KeyError, TypeError) as exc:
            errors = str(exc)
    # A model-format failure must not strand an otherwise reviewed video. If
    # both model attempts overclaim, prefer the sealed, code-authored packaging
    # opening when it is itself semantically clean. This preserves the strict
    # rejection for missions without reviewed fallback copy and keeps the
    # winning thumbnail/title pairing deterministic.
    trusted_opening = str(package.get("thumbnail_strategy", {}).get(
        "description_opening") or "").strip()
    if (semantic_failure and trusted_opening
            and not re.search(r"\b(proves?|proving|findings show)\b", trusted_opening, re.I)):
        deterministic = _deterministic_output(package, science)
        # Retain structurally useful model fields (queries/tags) while
        # replacing only the unsafe semantic opening with reviewed copy.
        out = dict(out) if isinstance(out, dict) else dict(deterministic)
        if required_titles:
            out["title"] = required_titles[0]
        out["opening"] = ("In this video, " + trusted_opening[0].lower()
                          + trusted_opening[1:] + "\n\nSee how that measured result "
                          "fits NASA's broader asteroid research.")
        hashtags = out.get("hashtags")
        if isinstance(hashtags, str):
            hashtags = re.findall(r"#[A-Za-z][A-Za-z0-9_]+", hashtags)
        if isinstance(hashtags, list):
            hashtags = ["#" + re.sub(r"\s+", "", str(h).strip().lstrip("#"))
                        for h in hashtags]
        if (not isinstance(hashtags, list) or len(set(hashtags)) != 3
                or any(not re.fullmatch(r"#[A-Za-z0-9_]{2,30}", h)
                       or not re.search(r"[A-Za-z]", h) for h in hashtags)):
            hashtags = deterministic["hashtags"]
        comment = normalize_comment(out.get("comment"))
        if not 30 <= len(comment) <= 220 or not comment.endswith("?"):
            comment = deterministic["comment"]
        result = dict(package)
        title, query, secondary_queries, tags, opening = _strategy_fields(out, package, science)
        if preferred:
            hook = str(concepts[preferred["name"]].get("text") or "")
            if not title_matches_thumbnail_promise(title, hook):
                raise ValueError("ARES could not produce passing SEO: trusted title does not match thumbnail")
            result["thumbnail_path"] = preferred["path"]
            result["thumbnail_pairing"] = {
                "thumbnail": preferred["name"], "title": title,
                "chosen_by": "ARES deterministic semantic fallback",
            }
        old = package["description"]
        if "CHAPTERS\n" not in old:
            raise ValueError("ARES could not produce passing SEO: Measured chapters missing")
        tail = "CHAPTERS\n" + old.split("CHAPTERS\n", 1)[1]
        tail = re.sub(r"(?<!\w)#[A-Za-z0-9_]+", "", tail).strip()
        result.update(recommended_title=title, primary_query=query,
                      secondary_queries=secondary_queries,
                      description=opening + "\n\n" + tail + "\n\n" + " ".join(hashtags),
                      tags=tags, hashtags=hashtags, seo_owner="ARES", seo_job_id=job_id,
                      metadata_source="ares_reviewed_semantic_fallback", seo_schema_version="1.2",
                      pinned_comment_draft=comment, public_publish_authorized=False,
                      owner="ARES", handoff="PLANEXIUM -> ARES SEO audit -> human upload review")
        result["seo_strategy_audit"] = _strategy_audit(result)
        result["seo_metadata_sha256"] = metadata_hash(result)
        result["description_audit"] = require_seo(result)
        return result
    # Thumbnail pairing and semantic failures without clean reviewed copy stay
    # fail-closed; only structural model output uses the generic fallback below.
    if thumbnails or semantic_failure:
        raise ValueError("ARES could not produce passing SEO: "+str(errors))
    out = _deterministic_output(package, science)
    result = dict(package)
    title, query, secondary_queries, tags, opening = _strategy_fields(out, package, science)
    old = package["description"]
    if "CHAPTERS\n" not in old:
        raise ValueError("ARES could not produce passing SEO: Measured chapters missing")
    tail = "CHAPTERS\n" + old.split("CHAPTERS\n", 1)[1]
    tail = re.sub(r"(?<!\w)#[A-Za-z0-9_]+", "", tail).strip()
    result.update(recommended_title=title, primary_query=query, secondary_queries=secondary_queries,
                  description=opening+"\n\n"+tail+"\n\n"+" ".join(out["hashtags"]),
                  tags=tags, hashtags=out["hashtags"], seo_owner="ARES", seo_job_id=job_id,
                  metadata_source="ares_deterministic_fallback", seo_schema_version="1.2",
                  pinned_comment_draft=out["comment"], public_publish_authorized=False,
                  owner="ARES", handoff="PLANEXIUM -> ARES SEO audit -> human upload review")
    result["seo_strategy_audit"] = _strategy_audit(result)
    result["seo_metadata_sha256"] = metadata_hash(result)
    result["description_audit"] = require_seo(result)
    return result


def run_job(job):
    try:
        return _run_job(job)
    except Exception as exc:
        from openjarvis.one_agents.planexium import load_config, context_for, _write
        payload = json.loads(job["task"])
        if payload.get("brand") == "planexium" and payload.get("stage") == "seo":
            ctx = context_for(payload["mission_id"], load_config())
            health_path = ctx.root/"production-health.json"
            health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.exists() else {}
            health.update(status="seo_failed", stage="seo", seo_owner="ARES", seo_job_id=job["id"],
                          seo_audit_passed=False, production_complete=False,
                          error_class=type(exc).__name__, updated_at=datetime.now(timezone.utc).isoformat())
            _write(health_path, health)
            ledger_path = ctx.root.parent/"production-ledger.json"
            if ledger_path.exists():
                ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
                if ctx.mission_id in ledger:
                    ledger[ctx.mission_id]["status"] = "seo_failed"
                    _write(ledger_path, ledger)
        raise


def _run_job(job):
    from openjarvis.one_agents.planexium import load_config, context_for, _write
    payload = json.loads(job["task"])
    if payload.get("brand") != "planexium" or payload.get("stage") != "seo":
        raise ValueError("ARES requires explicit PLANEXIUM SEO handoff")
    ctx = context_for(payload["mission_id"], load_config())
    root = ctx.root
    from openjarvis.one_agents.planexium_seo_revision import resolve as reviewed_input
    reviewed = reviewed_input(root)
    package_path = root/reviewed['package']['path'] if reviewed else root/"seo/youtube-seo-package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    gate_path = root/"review-gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    if digest(package["master"]) != gate["master_sha256"]:
        raise ValueError("Master differs from reviewed video")
    science_path = root/"science-plan.json"
    science = json.loads(science_path.read_text(encoding="utf-8"))
    reviewed_candidate = reviewed.get("candidate") if reviewed else None
    if reviewed and "candidate" in reviewed:
        if not isinstance(reviewed_candidate, dict) or reviewed.get("science_sha256") != digest(science_path):
            raise ValueError("Reviewed SEO candidate requires the original science plan")
    revision = reviewed['revision'] if reviewed else payload.get("revision", "")
    if revision and not re.fullmatch(r"[a-z0-9-]{1,40}", revision):
        raise ValueError("Invalid SEO revision")
    seo_dir = root/"seo"/revision if revision else root/"seo"
    target = seo_dir/"ares-seo-package.json"
    receipt_path = seo_dir/"ares-receipt.json"
    if target.exists() and receipt_path.exists():
        result = json.loads(target.read_text(encoding="utf-8"))
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt["master_sha256"] != digest(package["master"]) or receipt["package_sha256"] != digest(target):
            raise ValueError("Existing ARES receipt changed")
        require_seo(result)
    else:
        attempts = []
        def model_with_evidence(prompt, data):
            candidate = ares_json(prompt, data)
            attempts.append(candidate)
            _write(seo_dir/"ares-model-attempts.json", {"job_id": job["id"], "attempts": attempts})
            return candidate
        def reviewed_copy(_prompt, _inputs):
            return reviewed_candidate

        result = generate(package, science, job_id=job["id"],
                          editorial_feedback=payload.get("editorial_feedback"),
                          llm=reviewed_copy if reviewed_candidate is not None else model_with_evidence)
        if reviewed_candidate is not None:
            if digest(result["thumbnail_path"]) != gate["thumbnail_sha256"]:
                raise ValueError("Reviewed SEO candidate changed the sealed thumbnail")
            result["metadata_source"] = "ares_reviewed_candidate"
        _write(target, result)
        _write(receipt_path, {"agent": "ARES", "job_id": job["id"],
                             "master_sha256": digest(package["master"]),
                             "package_sha256": digest(target), "audit": require_seo(result)})
    gate.update(package=str(target), package_sha256=digest(target), seo_owner="ARES",
                seo_audit_passed=True, status="awaiting_human_review")
    if result.get("thumbnail_path"):
        # The reviewed and uploaded thumbnail is the one ARES paired with its title.
        gate["thumbnail_sha256"] = digest(result["thumbnail_path"])
    if reviewed:
        gate['independent_review_pending'] = True
        gate['reviewed_input_sha256'] = digest(root/'repairs/reviewed-seo-input-v1.json')
    _write(gate_path, gate)
    checkpoint = root/"checkpoints/package.json"
    if checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        saved["files"]["review-gate.json"] = digest(gate_path)
        saved["files"][target.relative_to(root).as_posix()] = digest(target)
        saved["result"].update(output=str(target), seo_job_id=job["id"])
        _write(checkpoint, saved)
    health_path = root/"production-health.json"
    health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.exists() else {}
    health.update(status="uploaded_private" if health.get("uploaded") else "awaiting_review",
                  seo_owner="ARES", seo_job_id=job["id"], seo_audit_passed=True,
                  public_publish_authorized=False, production_complete=True,
                  current_stage="seo", blocked_reason=None, error_class=None,
                  updated_at=datetime.now(timezone.utc).isoformat())
    _write(health_path, health)
    ledger_path = root.parent/"production-ledger.json"
    if ledger_path.exists():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if ctx.mission_id in ledger:
            ledger[ctx.mission_id]["status"] = health["status"] if health.get("uploaded") else "review_ready"
            _write(ledger_path, ledger)
    out = {"agent": "ARES", "mission_id": ctx.mission_id, "status": "seo_passed",
           "output": str(target), "published": False, "audit": require_seo(result)}
    # With the Chairman's standing approval (2026-10-22) the finished package goes straight to ECHO for a private
    # upload on Planexium's own channel; without it, nothing changes and the video waits for review.
    from openjarvis.one_agents.planexium import standing_private_approval
    if reviewed:
        out['independent_review_pending'] = True
        return out
    if standing_private_approval(load_config()) is not None:
        from openjarvis.one_agents.runtime import enqueue_job
        echo = enqueue_job("echo", json.dumps({"brand": "planexium", "stage": "private_upload",
                                               "mission_id": ctx.mission_id, "standing": True}),
                           mode="execute", tier="fast",
                           dedupe_key=f"planexium:{ctx.mission_id}:private-standing:{gate['package_sha256'][:16]}")
        out["handed_to"] = {"agent": "ECHO", "job_id": echo["id"]}
    return out

def title_matches_thumbnail_promise(title: str, hook: str) -> bool:
    """Require the selected title to state the winning thumbnail's concrete promise."""
    aliases = {"mins": "minute", "min": "minute", "minutes": "minute",
               "captured": "capture", "captures": "capture", "capturing": "capture",
               "stellar": "star", "stars": "star"}
    generic = {"the", "a", "an", "why", "how", "where", "what", "does", "do", "is",
               "to", "from", "with", "in", "of", "and"}

    def tokens(value: str) -> set[str]:
        found = set(re.findall(r"\d+(?:\.\d+)?|[a-z]+", value.casefold()))
        normalized = set()
        for word in found:
            word = aliases.get(word, word)
            if word not in generic and not re.fullmatch(r"\d+(?:\.\d+)?", word) and len(word) > 4:
                word = word.rstrip("s")
            normalized.add(word)
        return normalized - generic

    promise = tokens(hook)
    return bool(promise and promise.issubset(tokens(title)))


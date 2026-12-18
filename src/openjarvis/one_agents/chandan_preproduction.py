"""Generate and validate a sourced 15-chapter/75-shot Origin production pack."""
from __future__ import annotations

import json
import re
import shutil
from copy import deepcopy
from pathlib import Path

from . import origin_to_ovation as pipeline
from .planexium_adapters import LaoDraft, _marked_json
from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool


BEGIN = "BEGIN_OTO_PACK_JSON"
END = "END_OTO_PACK_JSON"
SHOT_TYPES = ("three_quarter_closeup", "side_action", "dynamic_action", "establishing_wide",
              "low_angle", "overhead", "equipment_macro", "environmental_pov",
              "crowd_reaction", "quiet_aftermath")
MOTIONS = ("slow_push", "slow_pullback", "lateral_drift", "focus_detail", "wide_hold", "vertical_reveal", "prime_ramp")
TRANSITIONS = ("hard_cut", "match_cut", "measured_dissolve", "dip_to_black", "whip_cut", "sound_bridge")
FACTUAL_EFFECTS = {"timeline", "map", "stat", "typography"}
ORIENTATION = {
    "three_quarter_closeup": "three_quarter", "side_action": "side_profile",
    "dynamic_action": "front", "establishing_wide": "environment", "low_angle": "three_quarter",
    "overhead": "overhead", "equipment_macro": "detail", "environmental_pov": "pov",
    "crowd_reaction": "environment", "quiet_aftermath": "side_profile",
}
RONALDO_ROADMAP = (
    "Record-pressure cold open and the question of reinvention",
    "Madeira childhood context without invented hardship or routines",
    "Sporting youth development and leaving home",
    "Manchester arrival in 2003 and the raw winger",
    "Technique, decision-making and the first major transformation",
    "2008 peak in Manchester and the move to Madrid",
    "Madrid expectations and immediate scoring pressure",
    "From touchline winger to penalty-box finisher",
    "Champions League accumulation and record scale",
    "Portugal responsibility, near misses and endurance",
    "Euro 2016 and a national-team breakthrough",
    "Leaving Madrid, Juventus and adapting again",
    "Later-career setbacks and another reinvention",
    "International longevity, six World Cups and 146 goals",
    "Verified records, meaning of longevity and natural CTA",
)

GENERIC_ROADMAP = (
    "Career-defining pressure cold open and the central question",
    "Childhood context without invented hardship or private routine",
    "First documented contact with the commissioned sport",
    "Youth development and the first verified breakthrough",
    "Technique, discipline and an early transformation",
    "First senior-stage test and rising expectations",
    "A documented setback without speculative private detail",
    "Adaptation and the work of returning",
    "A career-defining competitive breakthrough",
    "Record pressure and sustained excellence",
    "Leadership, responsibility and changing expectations",
    "Later-career adversity and reinvention",
    "A final major competitive chapter",
    "Verified record scale and sporting legacy",
    "Human meaning, open future and natural CTA",
)

PHELPS_ROADMAP = (
    "Comeback-pressure cold open: what remained after eight Beijing golds",
    "Baltimore childhood context and beginning swimming at seven",
    "Age-group development without invented training folklore",
    "Sydney 2000: the Olympics at fifteen",
    "The first world-level breakthrough and rising expectations",
    "Athens 2004: eight medals and unfinished ambition",
    "Beijing preparation without disputed diet or private-routine claims",
    "Beijing 2008: eight events, eight gold medals",
    "The burden of following a seemingly perfect Games",
    "London 2012 and the first retirement",
    "The documented decision to return",
    "Rebuilding for Rio without speculative private scenes",
    "Rio 2016 and the comeback resolution",
    "Twenty-eight Olympic medals and twenty-three golds",
    "Verified legacy, life beyond competition and natural CTA",
)

MESSI_ROADMAP = (
    "World Cup-pressure cold open and the unanswered international question",
    "Rosario childhood context without invented hardship or routines",
    "Newell's youth football and the move to Barcelona",
    "Barcelona academy development and the senior debut",
    "Early brilliance, physical resilience and the first transformation",
    "Club dominance, individual awards and rising expectations",
    "Argentina responsibility and the 2014 World Cup final",
    "Repeated international heartbreak and the burden of comparison",
    "Record scale at Barcelona and a changing role",
    "The 2021 Copa America breakthrough",
    "Leaving Barcelona and adapting in Paris",
    "Qatar 2022: pressure, leadership and the final campaign",
    "The World Cup final and the long-awaited resolution",
    "Later-career reinvention and sustained international longevity",
    "Verified records, legacy and a natural CTA",
)

SERENA_ROADMAP = (
    "Record-pressure cold open: twenty-four pursued, twenty-three earned",
    "Compton childhood context without invented hardship or private routine",
    "Tennis development, discipline and a game taking shape",
    "The 1999 first-major breakthrough at seventeen",
    "Expectation, scrutiny and the cost of sustained excellence",
    "The 2002–03 Serena Slam and a new level of dominance",
    "Competitive resistance and pressure at the top",
    "Documented setbacks without speculative medical or private detail",
    "Reinvention and the work of returning",
    "The 2012 Career Golden Slam",
    "The 2017 twenty-third major",
    "Motherhood, change and a new competitive chapter",
    "The comeback as repeated effort rather than a single moment",
    "The documented 2026 return and an unfinished future",
    "Verified records, human meaning and a natural CTA",
)

SPORT_PROFILES = {
    "nadia-comaneci": {
        "sport": "gymnastics",
        "mechanics": "artistic gymnastics anatomy, balance beam foot placement, uneven bars grip and release, and physically plausible landings",
        "equipment": "period-correct uneven bars, balance beam, floor exercise mats and vaulting apparatus",
    },
    "rafael-nadal": {
        "sport": "tennis",
        "mechanics": "tennis anatomy, hands, footwork, racket grip, left-handed serve and forehand, two-handed backhand and ball contact",
        "equipment": "racket and tennis-ball",
    },
    "serena-williams": {
        "sport": "tennis",
        "mechanics": "tennis anatomy, hands, footwork, racket grip, right-handed serve, two-handed backhand and ball contact",
        "equipment": "racket and tennis-ball",
    },
    "lionel-messi": {"sport": "football", "mechanics": "football anatomy, hands, feet, running, ball contact and kicking mechanics", "equipment": "football"},
    "cristiano-ronaldo": {"sport": "football", "mechanics": "football anatomy, hands, feet, running, ball contact and kicking mechanics", "equipment": "football"},
    "michael-phelps": {"sport": "swimming", "mechanics": "competitive-swimming anatomy, shoulder rotation, butterfly timing, freestyle recovery, starts, turns and physically correct water interaction", "equipment": "pool lanes, starting block, goggles and swim cap"},
    "yuzuru-hanyu": {
        "sport": "figure skating",
        "mechanics": "figure-skating anatomy, blade edges, forward outside-edge Axel takeoff, airborne rotation and landing consistent with the scored attempt",
        "equipment": "figure skates with competition blades and toe picks",
    },
}

SUPPORTED_SPORTS = (
    "swimming", "tennis", "badminton", "cricket", "basketball", "athletics",
    "football", "figure skating", "gymnastics",
)


def _roadmap(manifest: dict) -> tuple[str, ...]:
    subject = manifest.get("subject_id")
    if subject == "lionel-messi":
        return MESSI_ROADMAP
    if subject == "serena-williams":
        return SERENA_ROADMAP
    if subject == "cristiano-ronaldo":
        return RONALDO_ROADMAP
    if subject == "michael-phelps":
        return PHELPS_ROADMAP
    return GENERIC_ROADMAP


def _sport_profile(manifest: dict, brief: dict) -> dict:
    """Return commission-specific language; never silently turn another sport into football."""
    subject = str(manifest.get("subject_id") or "")
    explicit = str((brief.get("direction_requirements") or {}).get("sport") or "").strip().casefold()
    if explicit == "competitive freestyle swimming":
        explicit = "swimming"
    if explicit:
        if explicit not in SUPPORTED_SPORTS:
            raise ValueError("Unsupported commissioned sport")
        if subject in SPORT_PROFILES and SPORT_PROFILES[subject]["sport"] != explicit:
            raise ValueError("Commissioned sport conflicts with subject profile")
        if subject not in SPORT_PROFILES:
            return {"sport": explicit, "mechanics": f"physically correct {explicit} anatomy, equipment handling and action mechanics", "equipment": f"{explicit} equipment"}
    if subject in SPORT_PROFILES:
        return SPORT_PROFILES[subject]
    haystack = " ".join(
        str(value) for value in (
            brief.get("selection", ""),
            (brief.get("direction_requirements") or {}).get("animation_system", ""),
            brief.get("working_title", ""),
        )
    ).casefold()
    for sport in SUPPORTED_SPORTS:
        if sport in haystack:
            return {"sport": sport, "mechanics": f"physically correct {sport} anatomy, equipment handling and action mechanics", "equipment": f"{sport} equipment"}
    return {"sport": "the commissioned sport", "mechanics": "physically correct sport-specific anatomy, equipment handling and action mechanics", "equipment": "sport-specific equipment"}


def _effects_slots(master: Path) -> dict[str, dict]:
    """Read an optional, additive scene-effects board without changing checkpoints."""
    path = master / "effects-direction.json"
    if not path.is_file():
        return {}
    board = pipeline.read(path)
    scenes = board.get("scenes") or []
    slots = {str(scene.get("scene_id")): scene for scene in scenes}
    expected = {f"S{i:02d}" for i in range(1, 76)}
    if len(scenes) != 75 or set(slots) != expected:
        raise ValueError("Effects direction must contain exactly S01-S75")
    return slots


def _ensure_default_effects_board(master: Path, sport: str) -> Path:
    """Create a restrained 75-scene board when commissioning supplied none.

    Exactly 27 scenes (36%) receive genuine coded motion, distributed across
    statistics, timelines, typography and a sport-specific schematic. The
    remaining scenes stay clean so effects never become a blanket overlay.
    """
    path = master / "effects-direction.json"
    if path.is_file():
        return path
    scenes = []
    families = ("stat", "timeline", "typography", "sport_graphic")
    for number in range(1, 76):
        effects = []
        intent = "reflection"
        note = "Keep the scene visually clean; camera motion carries this beat."
        if number <= 27:
            kind = families[(number - 1) % len(families)]
            intent = "competition" if kind == "sport_graphic" else "record"
            effect = {"kind": kind, "start": 0.16, "end": 0.78}
            if kind in {"stat", "timeline", "typography"}:
                effect["text"] = "Verified career milestone"
            else:
                effect["sport"] = sport
            effects = [effect]
            note = ("Clarify a sourced milestone with restrained kinetic graphics."
                    if kind != "sport_graphic" else
                    f"Explain {sport}-specific competitive geometry without covering the athlete.")
        scenes.append({"scene_id": f"S{number:02d}", "scene_intent": intent,
                       "narrative_intent": note, "effects": effects})
    pipeline.write(path, {"schema": "one.chandan.effects-direction/v1", "scenes": scenes})
    return path


def _bind_effects(slot: dict | None, claim_ids: list[str]) -> dict:
    """Bind planned effects to the generated shot's real ledger claims."""
    if not slot:
        return {}
    effects = deepcopy(slot.get("effects") or [])
    for effect in effects:
        if effect.get("kind") in FACTUAL_EFFECTS:
            effect["claim_ids"] = list(claim_ids)
        if effect.get("kind") in {"map", "action_path"}:
            effect["schematic"] = True
    reason = str(slot.get("narrative_intent") or slot.get("edit_note") or "").strip()
    if effects and not reason:
        raise ValueError("Effects direction needs a narrative intent/effect reason for every coded-motion scene")
    return {
        "scene_intent": slot.get("scene_intent"),
        "effect_reason": reason,
        "effects": effects,
    }


def _prompt(manifest: dict, brief: dict) -> str:
    sources = brief.get("sources") or {}
    profile = _sport_profile(manifest, brief)
    return f"""Act as CHANDAN, a world-class factual sports-biography writer and director.
Create the complete English preproduction pack for {manifest['subject']} for Origin to Ovation.
Return JSON only between {BEGIN} and {END}.

Story contract: exactly 15 chronological chapters and exactly 5 shots per chapter. Each shot narration is 35-48 words, emotionally human, third-person, connected to the previous line, documentary-cinematic rather than a list of statistics. Begin with a high-stakes cold open, plant a clear question, use setbacks/reinvention/open loops, and end with verified records plus a natural CTA. Never invent dialogue, private thoughts, childhood routines, travel routes, poverty, injuries or match actions. Use only claims supported by the official sources below. If a detail is not supported, keep it atmospheric and non-specific.

Visual contract: photoreal cinematic CGI, recognisable age-appropriate editorial likeness without claiming archival authenticity. Front, three-quarter and true side angles dominate. Rear views are transitional only, maximum 15 percent and never consecutive. Every chapter includes an emotionally legible face angle. Use varied lenses and the supplied shot types. Plain era-correct kit; zero crests, logos, sponsors, maker marks or readable venue text. Preserve {profile['mechanics']}.

Direction contract: every shot needs a concise visual brief and one shot_type chosen from {list(SHOT_TYPES)}. Reserve whooshes for motivated high-energy transitions; use silence drops before major turning points and kinetic text only for verified prime facts.

Required JSON schema:
{{"title":"...","central_dramatic_question":"...","description_lead":"...","tags":["..."],"thumbnail":{{"headline":"2-4 words","prompt":"..."}},"chapters":[{{"title":"...","age":18,"era":"...","claim_id":"C01","source_key":"uefa_records","shots":[{{"narration":"35-48 words","visual":"...","shot_type":"three_quarter_closeup","kinetic_text":""}}]}}]}}
Exactly 15 chapter objects, exactly 5 shots each. Allowed source_key values and official URLs: {json.dumps(sources, ensure_ascii=False)}.
Documented anchors available in the commissioned brief: {brief.get('opening_hook')}; {brief.get('central_dramatic_question')}; prime facts {json.dumps((brief.get('direction_requirements') or {}).get('prime_kinetic_facts', []))}.
Do not output markdown fences. End with {END}."""


def _chunk_prompt(manifest: dict, brief: dict, start: int, end: int) -> tuple[str, str, str]:
    begin = f"BEGIN_OTO_PACK_{start:02d}_{end:02d}"
    finish = f"END_OTO_PACK_{start:02d}_{end:02d}"
    roadmap = "\n".join(f"{i + 1}. {title}" for i, title in enumerate(_roadmap(manifest)))
    sources = brief.get("sources") or {}
    profile = _sport_profile(manifest, brief)
    prompt = f"""Continue as CHANDAN, factual sports-biography writer and director for {manifest['subject']}.
Return ONLY valid JSON between {begin} and {finish}; no markdown fences or commentary.
Write chapters {start} through {end} from this locked 15-chapter roadmap:
{roadmap}

Schema: {{"chapters":[{{"chapter_number":{start},"title":"...","age":18,"era":"...","claim_id":"C{start:02d}","source_key":"one allowed key","shots":[{{"narration":"35-48 words","visual":"concise cinematic visual brief","shot_type":"one allowed type","kinetic_text":"verified fact or empty"}}]}}]}}
Return exactly {end-start+1} chapters and exactly five shots per chapter. Each narration must be 35-48 words, emotionally human, third-person English and connected end-to-end. No invented dialogue, thoughts, childhood routine, travel, hardship, injury or match action. Every factual sentence must remain within the official source represented by source_key.
Allowed source keys/URLs: {json.dumps(sources, ensure_ascii=False)}
Allowed shot types: {json.dumps(SHOT_TYPES)}. Use recognisable front, three-quarter and true side views; rear views only as rare transitions, never consecutive. Every chapter needs an emotionally legible face shot. Photoreal cinematic CGI, age/era accurate, plain kit, zero logos/crests/sponsors/maker marks/readable venue text; preserve {profile['mechanics']}. Use selective whoosh only through visual energy; kinetic_text only for a verified prime fact.
Commissioned hook: {brief.get('opening_hook')}
Central question: {brief.get('central_dramatic_question')}
Prime facts: {json.dumps((brief.get('direction_requirements') or {}).get('prime_kinetic_facts', []))}
Sourced editorial notes: {json.dumps(brief.get('source_notes', []), ensure_ascii=False)}
Close chapter {end} so the next numbered chapter follows naturally. End with {finish}."""
    return prompt, begin, finish


def _pack_chunk(text, begin, finish):
    """Recover only a complete three-chapter payload missing its outer closers."""
    try:
        return _marked_json(text, begin, finish)
    except json.JSONDecodeError:
        if begin not in text or finish not in text:
            raise
        body = text.rsplit(begin, 1)[1].split(finish, 1)[0].strip()
        # Do not repair strings, missing shots, or arbitrary malformed JSON.
        if not body.startswith('{"chapters":[') or not body.endswith('}]}'):
            raise
        recovered = json.loads(body + ']}')
        chapters = recovered.get('chapters', [])
        if len(chapters) != 3 or any(len(c.get('shots', [])) != 5 for c in chapters):
            raise ValueError('Incomplete preproduction chunk; outer closure repair refused')
        return recovered


def generate(path: Path) -> dict:
    manifest = pipeline.read(path / "mission.json")
    brief = pipeline.read(path / "research/commission-brief.json")
    addendum_path = path / "research/preproduction-source-addendum.json"
    if addendum_path.is_file():
        addendum = pipeline.read(addendum_path)
        if (addendum.get("commission_brief_sha256") != pipeline.digest(path / "research/commission-brief.json")
                or addendum["sources"].keys() & brief["sources"].keys()
                or not all(url.startswith("https://") for url in addendum["sources"].values())):
            raise ValueError("Preproduction source addendum does not match the commission")
        brief["sources"].update(addendum["sources"])
        brief["source_notes"] = addendum["notes"]
    profile = _sport_profile(manifest, brief)
    reference = Path(manifest["character_reference"])
    review = pipeline.read(path / "runtime/reference-review.json")
    if review.get("status") != "passed" or review.get("reference_sha256") != pipeline.digest(reference):
        raise ValueError("Approved hash-bound reference required before preproduction")
    steps = [
        {"action": "open_browser", "args": {"profile_dir": manifest["browser"]["profile_dir"], "cdp_url": manifest["browser"]["cdp_url"], "start_url": "https://chatgpt.com/"}},
        {"action": "open_tab", "args": {"url": "https://chatgpt.com/", "name": "episode_pack"}},
    ]
    chunks = []
    for start in range(1, 16, 3):
        end = start + 2
        prompt, begin, finish = _chunk_prompt(manifest, brief, start, end)
        key = f"pack_{start:02d}_{end:02d}"
        steps.append({"action": "ask_chatgpt", "args": {"prompt": prompt, "expected_markers": [begin, finish], "timeout_ms": 420000, "as": key}})
        chunks.append((key, begin, finish))
    config = pipeline.read(pipeline.ROOT / "runtime-config.json")
    provider = LaoDraft(LaoOrchestratorTool(), config.get("lao_folder_id"), tuple(Path(p) for p in config["artifact_roots"]))
    receipt = path / "runtime/providers/preproduction-pack-v2.json"
    outputs, provider_job = provider.run(f"Origin to Ovation - {manifest['subject']} - preproduction", steps, {}, receipt, timeout=900)
    chapters = []
    for key, begin, finish in chunks:
        chunk = _pack_chunk(outputs.get(key, ""), begin, finish)
        chapters.extend(chunk.get("chapters") or [])
    pack = {"title": brief.get("working_title") or f"{manifest['subject']}: The Full Journey",
            "central_dramatic_question": brief["central_dramatic_question"],
            "description_lead": f"{manifest['subject']} biography — a source-linked journey of reinvention, pressure, records and longevity.",
            "tags": [manifest['subject'], f"{manifest['subject']} biography", f"{profile['sport']} documentary", "sports biography", "Origin to Ovation"],
            "thumbnail": {"headline": "BUILT TO ADAPT", "prompt": f"Recognisable emotional three-quarter face, {profile['equipment']} foreground, origin-to-arena contrast, no logos or crests."},
            "chapters": chapters}
    if len(chapters) != 15 or any(len(ch.get("shots") or []) != 5 for ch in chapters):
        raise ValueError("CHANDAN pack must contain exactly 15 chapters and 75 shots")
    sources = brief.get("sources") or {}
    master = path / "production/master-v1"
    _ensure_default_effects_board(master, profile["sport"])
    effect_slots = _effects_slots(master)
    images = master / "images"
    images.mkdir(parents=True, exist_ok=True)
    plan = []
    ledger = ["| Claim | Supported topic | Source | Notes |", "|---|---|---|---|"]
    register = []
    narration_lines = []
    for chapter_index, chapter in enumerate(chapters, 1):
        source_key = str(chapter.get("source_key") or "")
        if source_key not in sources:
            raise ValueError(f"Unknown source key in chapter {chapter_index}: {source_key}")
        claim_id = f"C{chapter_index:02d}"
        register.append({"claim_id": claim_id, "url": sources[source_key]})
        ledger.append(f"| {claim_id} | {chapter['title']} | [official source]({sources[source_key]}) | Narration paraphrased; no private routine or dialogue claimed |")
        for offset, shot in enumerate(chapter["shots"], 1):
            number = (chapter_index - 1) * 5 + offset
            shot_id = f"P{number:02d}"
            narration = re.sub(r"\s+", " ", str(shot.get("narration") or "")).strip()
            if not 25 <= len(narration.split()) <= 60:
                raise ValueError(f"{shot_id} narration length outside governed range")
            # Deterministic balanced grammar: every chapter gets a distinct
            # five-shot sequence, no adjacent duplicates, and no dominant family.
            chapter_zero = chapter_index - 1
            step = 1 if chapter_zero < 10 else 3
            shot_type = SHOT_TYPES[(chapter_zero + (offset - 1) * step) % len(SHOT_TYPES)]
            visual = re.sub(r"\s+", " ", str(shot.get("visual") or "")).strip()
            prompt_text = (f"Create ONE full-frame 16:9 photoreal cinematic CGI biography scene, original illustrative reconstruction, not archival footage. {shot_id}: {visual}. "
                           f"Subject {manifest['subject']}, age {chapter['age']}, era {chapter['era']}. Preserve the approved canonical identity from the attached reference. "
                           "Use a recognisable front, three-quarter or true side-profile angle appropriate to the requested shot; rear view only when explicitly requested and never as the default. "
                           "Plain period-correct kit with zero logos, crests, sponsors, maker marks, signatures, watermarks, flags, scoreboards or readable venue text. "
                           f"{profile['mechanics'].capitalize()} must remain physically correct. Output one widescreen image.")
            director = {"shot_type": shot_type, "faceless": False, "transition": TRANSITIONS[(number - 1) % len(TRANSITIONS)],
                        "sound_cue": "whoosh" if shot_type in {"dynamic_action", "low_angle"} and number % 3 == 0 else ("silence_drop" if number in {1, 26, 46, 71} else "location_bed"),
                        "kinetic_text": str(shot.get("kinetic_text") or "")}
            director.update(_bind_effects(effect_slots.get(f"S{number:02d}"), [claim_id]))
            plan.append({"shot_id": shot_id, "chapter": chapter_index, "chapter_title": chapter["title"],
                         "narration": narration, "claim_ids": [claim_id], "age": chapter["age"], "era": chapter["era"],
                         "visual": visual, "shot_type": shot_type, "prompt": prompt_text, "reference": str(reference),
                         "image": str(images / f"{shot_id}.png"), "motion": MOTIONS[(number - 1) % len(MOTIONS)],
                         "director": director,
                         "camera_orientation": ORIENTATION[shot_type], "status": "planned", "story": {"role": "cold_open" if number <= 5 else "chronological_payoff",
                         "open_loop": number in {1, 6, 26, 46}, "must_pay_off_with_documented_fact": True,
                         "pattern_interrupt": "camera_or_sound_shift", "retention_checkpoint": round((number - 1) / 75, 3)}})
            narration_lines.append(narration)
    pipeline.write(master / "shot-plan.json", plan)
    (master / "narration.txt").write_text("\n\n".join(narration_lines), encoding="utf-8")
    metadata = {"title": pack["title"], "central_dramatic_question": pack["central_dramatic_question"],
                "description_lead": pack["description_lead"], "voice_name": brief["voice"]["name"],
                "voice_id": brief["voice"]["voice_id"], "chapter_titles": [c["title"] for c in chapters],
                "tags": pack.get("tags") or [], "thumbnail_concepts": [pack.get("thumbnail") or {}]}
    pipeline.write(master / "editorial-metadata.json", metadata)
    (path / "research/claim-ledger.md").write_text("\n".join(ledger) + "\n", encoding="utf-8")
    pipeline.write(path / "research/source-register.json", register)
    script = (
        "from pathlib import Path\n"
        "from openjarvis.one_agents.chandan_narration import generate\n"
        f"generate(Path(__file__).resolve().parent, voice_id={brief['voice']['voice_id']!r}, "
        f"voice_name={brief['voice']['name']!r}, title={pack['title']!r}, "
        f"mission_id={manifest['mission_id']!r})\n"
    )
    (master / "generate_narration.py").write_text(script, encoding="utf-8")
    manifest.update(production_phase="reference_then_produce", reference_review_required=True)
    pipeline.write(path / "mission.json", manifest)
    return {"status": "production_pack_ready", "shots": len(plan), "provider_job": provider_job,
            "shot_plan": str(master / "shot-plan.json")}


def tighten_narration(path: Path) -> dict:
    """Shorten a validated board to a real 10–12 minute voice contract."""
    manifest = pipeline.read(path / "mission.json")
    master = path / "production/master-v1"
    plan = pipeline.read(master / "shot-plan.json")
    if len(plan) != 75:
        raise ValueError("Narration tightening requires the complete 75-shot board")
    steps = [
        {"action": "open_browser", "args": {"profile_dir": manifest["browser"]["profile_dir"], "cdp_url": manifest["browser"]["cdp_url"], "start_url": "https://chatgpt.com/"}},
        {"action": "open_tab", "args": {"url": "https://chatgpt.com/", "name": "narration_tighten"}},
    ]
    chunks = []
    for start in range(0, 75, 15):
        subset = [{"shot_id": s["shot_id"], "narration": s["narration"]} for s in plan[start:start + 15]]
        begin, end = f"BEGIN_OTO_TIGHT_{start + 1:02d}", f"END_OTO_TIGHT_{start + 15:02d}"
        key = f"tight_{start + 1:02d}_{start + 15:02d}"
        prompt = (f"Rewrite these 15 connected sports-biography narration lines for a 10–12 minute film. Return JSON only between {begin} and {end}: "
                  '{"shots":[{"shot_id":"P01","narration":"16-20 words"}]}. '
                  "Keep every shot_id. Each narration must be 16–20 English words, third-person, human and cinematic. Preserve the supported meaning and chronology; add no facts, dialogue, thoughts, motives, statistics or claims. Avoid sentence fragments and repetitive openings. "
                  f"Input: {json.dumps(subset, ensure_ascii=False)} End with {end}.")
        steps.append({"action": "ask_chatgpt", "args": {"prompt": prompt, "expected_markers": [begin, end], "timeout_ms": 300000, "as": key}})
        chunks.append((key, begin, end))
    config = pipeline.read(pipeline.ROOT / "runtime-config.json")
    provider = LaoDraft(LaoOrchestratorTool(), config.get("lao_folder_id"), tuple(Path(p) for p in config["artifact_roots"]))
    outputs, provider_job = provider.run(f"Origin to Ovation - {manifest['subject']} - narration tighten", steps, {},
                                         path / "runtime/providers/narration-tighten-v1.json", timeout=900)
    revised = {}
    for key, begin, end in chunks:
        data = _marked_json(outputs.get(key, ""), begin, end)
        for row in data.get("shots") or []:
            words = str(row.get("narration") or "").split()
            if not 14 <= len(words) <= 22:
                raise ValueError(f"{row.get('shot_id')} tightened narration outside governed tolerance")
            revised[str(row.get("shot_id"))] = " ".join(words)
    if set(revised) != {s["shot_id"] for s in plan}:
        raise ValueError("Tightening response did not return all 75 unique shots")
    for shot in plan:
        shot["narration"] = revised[shot["shot_id"]]
    pipeline.write(master / "shot-plan.json", plan)
    (master / "narration.txt").write_text("\n\n".join(s["narration"] for s in plan), encoding="utf-8")
    return {"status": "narration_tightened", "words": sum(len(s["narration"].split()) for s in plan),
            "provider_job": provider_job}

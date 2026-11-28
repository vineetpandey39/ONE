from openjarvis.one_agents import origin_to_ovation as p
root=p.ROOT/"missions/yuvraj-singh-2026-11-28"
f=root/"runtime/visual-repair-request.json"
a=p.read(f)
p.write(root/"runtime/visual-repair-request-v3-preserved.json",a)
beats={
 "P32":"Wide generic airport departures concourse at dawn, empty seating and travel silhouettes very far away; no identifiable traveller. Symbolic travel for treatment, no claim of a particular airport or journey.",
 "P33":"Macro of a white cricket ball resting motionless in a dark open kit bag, narrow sidelight. Symbolic pause in competition. No medical imagery.",
 "P34":"Empty generic exercise room with one stationary cycle and two light dumbbells, soft window light; no people, no clinical equipment or identifiable real place. Illustrative training context.",
 "P35":"Close detail of rain on an empty cricket practice-net mesh, softly blurred crease beyond; cool restrained atmosphere.",
 "P36":"High overhead view of a deserted oval cricket ground with covered central pitch, early morning haze, visibly cricket geometry.",
 "P37":"Low angle closeup of plain cricket shoes resting unworn beside an empty dressing-room bench, bag in background, no people.",
 "P38":"Wide generic arrivals hall seen from behind a distant unidentifiable traveller wearing a plain navy cap, small wheeled bag; no signs, private interaction or named airport.",
 "P39":"Three-quarter medium shot of a small generic cricket-supporter crowd applauding respectfully outside a public ground, natural hands, faces varied, no logos or text.",
 "P40":"View from a dim generic cricket pavilion doorway onto bright empty practice nets, an unbranded bat leaning against the frame, no people."
}
for item in a["rejected"]:
 sid=item["shot_id"]
 if sid in beats:
  item["repair_prompt"]="Create ONE original full-frame 16:9 cinematic CGI illustration. "+beats[sid]+" No hospital, treatment, doctor, patient, medical records, trophies, logos or readable text. No kit-bag-on-boundary-bench composition. Use a distinct composition for this narrative beat: "+sid
 if sid=="P22":
  item["repair_prompt"]+=" IMPORTANT SHOT VARIATION: frame a TIGHT CROP of the left-handed grip and BOTH connected forearms from the attached exact pose; exclude legs and most of torso. Preserve image orientation, right hand nearest knob, left hand nearest blade."
 if sid=="P68":
  item["repair_prompt"]+=" Period cue: plain WHITE Test cricket shirt and trousers; RED cricket ball only if a ball appears."
p.write(f,a)
print("updated remaining scene briefs")

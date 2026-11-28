from openjarvis.one_agents import origin_to_ovation as p
root=p.ROOT/"missions/yuvraj-singh-2026-11-28"
f=root/"runtime/visual-repair-request.json"
a=p.read(f)
p.write(root/"runtime/visual-repair-request-v2-preserved.json",a)
a.update(conditioning_reference=str(root/"runtime/icc-batting-pose.webp"),staging_name="visual-repair-v3")
for x in a["rejected"]:
    if x["shot_id"] in {"P02","P12","P21","P22","P47","P53","P62","P68"}:
        x["repair_prompt"]=(
            "IMAGE-TO-IMAGE EDIT. Convert the ATTACHED PHOTO of left-handed Yuvraj Singh into cinematic CGI illustration. "
            "Do not compose a new pose. KEEP THE SAME ANATOMICAL POSE AND SAME IMAGE ORIENTATION as the attached photograph. "
            "His bat and both hands remain at the UPPER LEFT of the image. His face remains to the RIGHT of his hands. "
            "The bat blade extends toward the UPPER LEFT corner, never upper right. Preserve exactly which shoulder, "
            "elbow, wrist, knee and glove overlaps the other; copy the existing LEFT-HANDED grip faithfully. "
            "Change ONLY rendering to premium CGI, background to generic stadium and remove ALL lettering/crests/branding "
            "from clothing, bat, pads, gloves and helmet. Expand framing enough to see feet while retaining the pose. "
            "No extra limbs or mirrored pose. One 16:9 landscape frame. "
            f"Scene marker {x['shot_id']}.")
    else:
        # These do not need a batting photograph as conditioning.
        x["conditioning_reference"]=str(p.read(root/"mission.json")["character_reference"])
p.write(f,a)

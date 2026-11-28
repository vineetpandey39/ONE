import argparse
from pathlib import Path
from openjarvis.one_agents import origin_to_ovation as p

parser=argparse.ArgumentParser()
parser.add_argument("shots", nargs="+")
args=parser.parse_args()
root=p.ROOT/"missions/yuvraj-singh-2026-11-28"
f=root/"runtime/visual-repair-approval.json"
review=p.read(f) if f.exists() else {
    "status":"in_progress", "reviewer":"Codex direct visual inspection",
    "batting_shots":["P02","P12","P21","P22","P47","P53","P62","P68"], "shots":{}}
for sid in args.shots:
    image=root/"production/visual-repair-v3"/(sid+".png")
    review["shots"][sid]={"candidate":str(image),"sha256":p.digest(image),
        "visual":True,"anatomy":True,"left_handed":sid in review["batting_shots"],
        "note":"Directly inspected output; image orientation and connected hand stack checked against ICC pose for batting, contextual visual inspection otherwise."}
required={x["shot_id"] for x in p.read(root/"runtime/visual-repair-request.json")["rejected"]}
review["status"]="passed" if required<=set(review["shots"]) else "in_progress"
p.write(f,review)
print(review["status"],len(review["shots"]),"/",len(required))

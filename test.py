import json

with open("videos/camera_wide.frames.json", "r") as f:
    data = json.load(f)

print(len(data["frames"]))
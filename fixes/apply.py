"""Apply fixes/<list>.json to <list>: python3 fixes/apply.py MYTV.m3u"""
import json, os, re, sys

path = sys.argv[1]
rules = json.load(open(os.path.join("fixes", os.path.splitext(os.path.basename(path))[0] + ".json"), encoding="utf-8"))["rules"]
lines = open(path, encoding="utf-8").read().split("\n")
extinf = None
done = 0
for i, line in enumerate(lines):
    s = line.strip()
    if s.upper().startswith("#EXTINF"):
        extinf = i
    elif s and not s.startswith("#") and extinf is not None:
        for r in rules:
            if r["link_contains"] in s:
                head, _, name = lines[extinf].rpartition(",")
                for tag in ("tvg-id", "tvg-name"):
                    if tag in r:
                        if re.search(tag + r'="[^"]*"', head):
                            head = re.sub(tag + r'="[^"]*"', tag + '="' + r[tag] + '"', head)
                        else:
                            head = head.replace("#EXTINF:-1", '#EXTINF:-1 ' + tag + '="' + r[tag] + '"', 1)
                lines[extinf] = head + "," + r.get("name", name)
                done += 1
        extinf = None
open(path, "w", encoding="utf-8").write("\n".join(lines))
print(f"{path}: {done} fix(es) applied")

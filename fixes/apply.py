"""Apply fixes/<list>.json to <list>: python3 fixes/apply.py MYTV.m3u

Runs after every sync, on the freshly downloaded file:
  1. puts tags the source glued onto one line back on their own lines
       #KODIPROP:…license_key={…}#EXTVLCOPT:http-user-agent=…
  2. joins #EXTINF entries the source split over two lines
       #EXTINF:-1
       tvg-logo="…" group-title="KIDS",CBEEBIES ASIA
     back into one line, so the channel keeps its name, logo and group;
  3. applies the rules in fixes/<list>.json (name and tags by link).
"""
import json, os, re, sys

LINK = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
# a tag that starts part-way along a line (never at its start, never after another '#')
GLUED = re.compile(r"(?<=[^#\s])\s*(?=#(?:EXTINF|EXTVLCOPT|KODIPROP|EXTHTTP|EXTGRP):)")


def split_glued_tags(lines):
    """Moves tags glued onto the end of another line to lines of their own. -> count"""
    out, split = [], 0
    for line in lines:
        cr = line.endswith("\r")
        body = line[:-1] if cr else line
        parts = GLUED.split(body)
        if len(parts) > 1:
            split += len(parts) - 1
            out.extend(p.rstrip() + ("\r" if cr else "") for p in parts)
        else:
            out.append(line)
    lines[:] = out
    return split


def has_name(extinf):
    """Does this #EXTINF line carry a channel name (a comma outside quotes)?"""
    quoted = False
    for ch in extinf:
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            return True
    return False


def join_split_extinf(lines):
    """Joins #EXTINF lines with no name to the line(s) after them that hold the rest. -> count"""
    out, joined, i = [], 0, 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.upper().startswith("#EXTINF") and not has_name(s):
            j = i + 1
            merged = line.rstrip("\r")
            # the rest of the entry: lines that are neither a tag (#…) nor a link
            while j < len(lines):
                nxt = lines[j].strip()
                if not nxt or nxt.startswith("#") or LINK.match(nxt):
                    break
                merged = merged.rstrip() + " " + nxt
                j += 1
                if has_name(merged.strip()):
                    break
            if j > i + 1:
                if line.endswith("\r"):
                    merged += "\r"
                out.append(merged)
                joined += 1
                i = j
                continue
        out.append(line)
        i += 1
    lines[:] = out
    return joined


def apply_rules(lines, rules):
    """Sets name and tags of the channels whose link matches a rule. -> count"""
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
    return done


def main(path):
    rules = json.load(open(os.path.join("fixes", os.path.splitext(os.path.basename(path))[0] + ".json"),
                           encoding="utf-8"))["rules"]
    lines = open(path, encoding="utf-8").read().split("\n")
    split = split_glued_tags(lines)
    joined = join_split_extinf(lines)
    done = apply_rules(lines, rules)
    open(path, "w", encoding="utf-8").write("\n".join(lines))
    print(f"{path}: {split} glued tag(s) split, {joined} split entr{'y' if joined == 1 else 'ies'} joined, "
          f"{done} fix(es) applied")


if __name__ == "__main__":
    main(sys.argv[1])

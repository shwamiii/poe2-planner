"""Rebuild the passive tree data files from GGG's official PoE2 tree export.

Usage (from the repo root):
    python scripts/build_tree.py                 # downloads the latest export from GitHub
    python scripts/build_tree.py path/to/data.json 1.0.0   # a local copy, with its version

Writes:
    data/tree.json        the main passive tree for the Tree tab
    data/asclayout.json   ascendancy screens for the Ascendancies tab
    data/treenames.json   notable/keystone names and stats, used by Path of Building
                          imports and autocomplete (merged, so codes from older trees still resolve)

Source: https://github.com/grindinggear/poe2-skilltree-export
"""
import json, math, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://raw.githubusercontent.com/grindinggear/poe2-skilltree-export/main/data.json"
DATA = os.path.join(ROOT, "data")


def load(src):
    if src:
        return json.load(open(src, encoding="utf-8"))
    print("Downloading", URL)
    with urllib.request.urlopen(URL, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def clean(s):
    """GGG stat text marks keywords as [Id|Shown text] or [Text]; keep the shown text."""
    s = re.sub(r"\[([^\]|]*)\|([^\]]*)\]", r"\2", s)
    s = re.sub(r"\[([^\]]*)\]", r"\1", s)
    return " ".join(s.split())


def version_of(t, src):
    """The export has no version field; GGG names each commit after the patch (e.g. "0.5.5")."""
    if len(sys.argv) > 2:
        return sys.argv[2]
    v = t.get("version")
    if v:
        return str(v)
    if not src:
        try:
            req = urllib.request.Request("https://api.github.com/repos/grindinggear/poe2-skilltree-export/commits?per_page=1",
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "poe2-planner-build"})
            with urllib.request.urlopen(req, timeout=30) as r:
                msg = json.loads(r.read().decode("utf-8"))[0]["commit"]["message"].splitlines()[0]
            m = re.search(r"\d+\.\d+(?:\.\d+)?", msg)
            return m.group(0) if m else msg[:20]
        except Exception:
            pass
    return ""


def arcs(nodes, groups, ids, scale=1.0, ox=0.0, oy=0.0, P=None):
    """Edges between nodes in the same group and orbit follow the orbit circle, like the game draws them."""
    out, seen = [], set()
    for k in ids:
        for b in nodes[k].get("out", []) + nodes[k].get("in", []):
            b = str(b)
            if b not in ids or (b, k) in seen or (k, b) in seen:
                continue
            seen.add((k, b))
            na, nb = nodes[k], nodes[b]
            if na.get("group") == nb.get("group") and na.get("orbit", 0) == nb.get("orbit", 0) and na.get("orbit", 0) > 0:
                g = groups[str(na["group"])]
                r = math.hypot(na["x"] - g["x"], na["y"] - g["y"])
                a1 = math.atan2(na["x"] - g["x"], -(na["y"] - g["y"]))
                a2 = math.atan2(nb["x"] - g["x"], -(nb["y"] - g["y"]))
                d = (a2 - a1) % (2 * math.pi)
                out.append([k, b, round(r * scale, 1), 1 if d <= math.pi else 0])
            else:
                out.append([k, b])
    return out


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None
    t = load(src)
    nodes = {str(k): v for k, v in t["nodes"].items() if k != "root"}
    groups = {str(k): v for k, v in t["groups"].items()} if isinstance(t["groups"], dict) else {str(i + 1): g for i, g in enumerate(t["groups"]) if g}
    asc_names = {}
    for c in t.get("classes", []):
        for a in c.get("ascendancies", []) or []:
            if a and a.get("id") and a.get("name"):
                asc_names[a["id"]] = a["name"]
    ver = version_of(t, src)

    # ---------- main tree ----------
    def kind(n):
        if n.get("classStartIndex") is not None: return 4
        if n.get("isKeystone"): return 2
        if n.get("isJewelSocket"): return 3
        if n.get("isNotable"): return 1
        return 0

    main_ids = {k for k, n in nodes.items() if not n.get("ascendancyId") and not n.get("isMastery") and "x" in n and (n.get("name") or n.get("classStartIndex") is not None)}
    strings, sidx = [], {}

    def si(s):
        if s not in sidx:
            sidx[s] = len(strings); strings.append(s)
        return sidx[s]

    N = []
    for k in sorted(main_ids, key=int):
        n = nodes[k]
        name = n.get("name", "")
        if n.get("classStartIndex") is not None:
            idxs = n["classStartIndex"] if isinstance(n["classStartIndex"], list) else [n["classStartIndex"]]
            cls = [t["classes"][i]["name"] for i in idxs if i < len(t.get("classes", []))]
            name = " / ".join(cls) or name.title()
        N.append([k, round(n["x"]), round(n["y"]), kind(n), si(clean(name)), [si(clean(s)) for s in n.get("stats", [])]])
    tree = {"v": ver, "src": "GGG poe2-skilltree-export", "s": strings, "n": N, "e": arcs(nodes, groups, main_ids),
            "box": [t.get("min_x"), t.get("min_y"), t.get("max_x"), t.get("max_y")]}
    json.dump(tree, open(os.path.join(DATA, "tree.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("tree.json:", len(N), "nodes,", len(tree["e"]), "edges, version", ver or "?")

    # ---------- ascendancy screens ----------
    lay = {}
    by_asc = {}
    for k, n in nodes.items():
        a = asc_names.get(n.get("ascendancyId"))
        if a and "x" in n and n.get("name"):
            by_asc.setdefault(a, []).append(k)
    for a, ids in sorted(by_asc.items()):
        xs = [nodes[k]["x"] for k in ids]; ys = [nodes[k]["y"] for k in ids]
        W = (max(xs) - min(xs)) or 1
        s = 1000 / W
        ox, oy = min(xs), min(ys)
        L = []
        for k in ids:
            n = nodes[k]
            kd = "start" if n.get("isAscendancyStart") else "notable" if n.get("isNotable") else "small"
            L.append([k, round((n["x"] - ox) * s, 1), round((n["y"] - oy) * s, 1), clean(n.get("name", "")), kd, [clean(x) for x in n.get("stats", [])]])
        lay[a] = {"w": 1000.0, "h": round((max(ys) - oy) * s, 1), "n": L, "e": arcs(nodes, groups, set(ids), s)}
    json.dump(lay, open(os.path.join(DATA, "asclayout.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("asclayout.json:", len(lay), "ascendancies:", ", ".join(sorted(lay)))

    # ---------- names and stats for imports and autocomplete (merge so older codes keep working) ----------
    path = os.path.join(DATA, "treenames.json")
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"n": {}}
    names = old.get("n", {})
    added = 0
    for k, n in nodes.items():
        if not n.get("name") or n.get("isAscendancyStart") or n.get("classStartIndex") is not None:
            continue
        a = asc_names.get(n.get("ascendancyId"), "")
        ty = "k" if n.get("isKeystone") else ("a" if a else "n") if n.get("isNotable") else None
        if not ty:
            continue
        if k not in names: added += 1
        names[k] = [clean(n["name"]), ty, a, [clean(x) for x in n.get("stats", [])]]
    vs = [v for v in old.get("v", "").split(",") if v]
    if (ver or "latest") not in vs:
        vs.append(ver or "latest")
    json.dump({"v": ",".join(vs), "src": "GGG tree export and Path of Building TreeData", "n": names},
              open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("treenames.json:", len(names), "names,", added, "new")
    print("Now bump DV in index.html so browsers fetch the new files.")


if __name__ == "__main__":
    main()

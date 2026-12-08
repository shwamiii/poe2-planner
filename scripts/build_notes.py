"""Turn GGG's official patch notes post into data/notes.json.

    python scripts/build_notes.py                    # download post 683 from pathofexile2.com
    python scripts/build_notes.py 683                # another post id
    python scripts/build_notes.py path/to/post.json  # a saved copy of the post API answer

The post comes from https://pathofexile2.com/internal-api/community/posts/<id> as a ProseMirror
document. GGG's text has no bold names, so names are found from the game data the app already
ships (data/itemcards.json, data/treenames.json) plus the "New X: Name" lines in the notes.
Buff and nerf guesses come from "(previously ...)" numbers and are only guesses.
"""
import json
import os
import re
import sys
import urllib.request
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
API = "https://pathofexile2.com/internal-api/community/posts/{}"
PAGE = "https://pathofexile2.com/community/post/{}"

SECS = [  # (title match, category)
    (r"campaign", "campaign"), (r"conquerors|league$", "league"), (r"platforms", "general"),
    (r"new class", "new"), (r"other new skills", "new"), (r"unique", "uniques"), (r"player", "general"),
    (r"ascendancy", "ascendancy"), (r"passive", "passives"), (r"support", "supports"), (r"skill", "skills"),
    (r"item", "items"), (r"endgame", "endgame"), (r"league", "league"), (r"monster", "monsters"),
    (r"quest", "campaign"), (r"interface", "ui"), (r"microtransaction", "ui"), (r"general", "general"),
    (r"bug", "fixes"),
]
# single words that are also game mechanics: only treated as a name where the line is about it ("Name: ...")
MECHANIC = set("""Freeze Ignite Shock Chill Bleed Bleeding Poison Pierce Chain Fork Stun Parry Blind Maim Hinder Impale
Decay Momentum Rage Glory Barrier Spirit Leech Fortify Haste Onslaught Elemental Fire Cold Lightning Chaos Physical
Armour Evasion Life Mana Block Deflection Totem Minion Companion Infusion Flammability Recoup Endurance Frenzy Power
Sprint Heat Remnants Remnant Leylines Exposure Daze Electrocute Overgrown Unbound Thorns Corpse Volatility Precision
Clarity Vitality Discipline Purity Determination Grace Wrath Anger Hatred Zealotry Malevolence Conduit Ferocity
Execute Cull Overkill Brutality Ruthless Rally Fury Retreat Charge Charges Ward Runic Ancestral Persistent Herald
Concentrate Concentration Overcharge Lifetap Bloodlust Brink Unleash Intensity Magnetism Multishot Rupture""".split())
NEG = re.compile(r"\b(costs?|penalty|cooldown|taken|take|takes|less|reservation|reserves?|cast time|attack time|use time|"
                 r"delay|requires?|required|consumes?|heat|lose|loses|loss|slower|level requirement|threshold for)\b", re.I)


def load_post(arg):
    if arg and os.path.isfile(arg):
        with open(arg, encoding="utf-8") as f:
            return json.load(f)["data"], None
    pid = arg or "683"
    req = urllib.request.Request(API.format(pid), headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 poe2-planner-build"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))["data"], pid


def text(n):
    if n.get("type") == "text":
        return n["text"]
    if n.get("type") == "hardBreak":
        return " "
    return "".join(text(c) for c in n.get("content", []))


def lines(doc):
    """Flatten to (kind, depth, text): H1/H2/H3, P, LI with list depth."""
    out = []

    def walk(n, depth):
        t = n["type"]
        if t == "heading":
            out.append(("H%d" % n["attrs"]["level"], depth, text(n)))
        elif t == "paragraph":
            out.append(("P", depth, text(n)))
        elif t in ("bulletList", "orderedList"):
            for li in n.get("content", []):
                walk(li, depth + 1)
        elif t == "listItem":
            for c in n.get("content", []):
                if c["type"] == "paragraph":
                    out.append(("LI", depth, text(c)))
                else:
                    walk(c, depth)
        else:
            for c in n.get("content", []):
                walk(c, depth)

    for n in doc["content"]:
        walk(n, 0)
    return [(k, d, " ".join(x.replace(" ", " ").split())) for k, d, x in out if x.strip()]


def cat_of(sec):
    s = sec.lower()
    for pat, c in SECS:
        if re.search(pat, s):
            return c
    return "general"


def kind_of(t, c):
    if c == "fixes":
        return "fix"
    if re.match(r"(New|Added a new|Added two new|Added new|Introduced)\b", t) or re.match(r"Added (over )?\d+ new", t):
        return "new"
    if re.search(r"\brenamed\b", t, re.I):
        return "renamed"
    if re.search(r"\b(has|have) been removed\b|^Removed\b|can no longer be obtained|no longer obtainable|have been disabled", t, re.I):
        return "removed"
    if re.search(r"\breworked\b|^Reworked\b|completely recreated|completely redid|forged anew|redesigned", t, re.I):
        return "reworked"
    return "changed"


# ---------- names ----------
ALLTY = {}  # name -> every type it has (a support and a notable can share a name)
PREF = {"supports": "support", "skills": "skill", "uniques": "unique", "passives": "notable"}


def type_in(n, c, names):
    """The name's type, preferring the one the section is about."""
    want = PREF.get(c)
    if want and want in ALLTY.get(n, ()):
        return want
    return names[n][0]


def load_names():
    names = {}  # name -> (type, asc)

    def put(n, ty, asc=""):
        n = n.strip()
        if len(n) >= 4 and n[0].isupper():
            ALLTY.setdefault(n, set()).add(ty)
        if len(n) >= 4 and n[0].isupper() and n not in names:
            names[n] = (ty, asc)

    with open(os.path.join(DATA, "treenames.json"), encoding="utf-8") as f:
        for name, ty, asc, *_ in json.load(f)["n"].values():
            put(name, {"k": "keystone", "n": "notable", "a": "node"}.get(ty, "passive"), asc)
    with open(os.path.join(DATA, "itemcards.json"), encoding="utf-8") as f:
        cards = json.load(f)
    for n in cards["u"]:
        put(n, "unique")
    for n, g in cards["g"].items():
        put(n, "support" if g[0] == "Support" else "skill")
    for n in cards["b"]:
        put(n, "base")
    return names


NEW_RX = re.compile(r"^New (?:(?P<what>[\w' ]*?)\s)?(?P<kind>Skill|Support|Lineage Support|Unique [Ii]tem|Ascendancy|Keystone|Notable|Spirit Gem|Gem)s?:\s*(?:The\s)?(?P<name>[^.,;]+)")
REWORK_RX = re.compile(r"^(?:Reworked|Rebalanced|Changed|Updated) [Uu]nique [Ii]tem:\s*(?P<name>[^.,;]+)")
PREFIX_RX = re.compile(r"^(?P<names>[A-Z][\w'’\-]*(?:[ ,]+(?:and |of |the |to |a |an |in |on |for |&\s)?[A-Z0-9][\w'’\-]*)*):\s")
ASCNODE_RX = re.compile(r"(?:^|\b)[Tt]he (?P<name>[A-Z.][^.,;()]*?) (?:Ascendancy Passive Skill|Ascendancy Skill|Notable Passive Skill|Notable|Keystone)\b")
GRANTED_RX = re.compile(r"[Tt]he (?P<name>[A-Z][^.,;()]*?) [Ss]kill granted by (?:the )?(?P<by>[A-Z.][^.,;()]*?) (?:Ascendancy|Notable|Unique|Keystone|Passive)")
GRANTS_RX = re.compile(r"\b(?:grants?|has|have|gain) (?:the |a )?(?P<name>[A-Z][\w'’\-]*(?: (?:of |the )?[A-Z][\w'’\-]*){0,3}) (?:Skill|Buff)\b")
NEWASC_RX = re.compile(r"Added (?:a|two) new (?:multi-choice )?Ascendancy Passive Skills?,\s*(?P<name>[A-Z][^.,;]+)")


def mk_rx(names):
    ns = sorted(names, key=len, reverse=True)
    return re.compile(r"(?<![\w'’*])(" + "|".join(re.escape(n) for n in ns) + r")(?![\w'’*])")


# ---------- numbers ----------
NUM = r"[+\-]?\d[\d,]*(?:\.\d+)?"
RANGE = re.compile(r"(?:\(" + NUM + r"[–-]" + NUM + r"\)|" + NUM + r"(?:\s*(?:[–-]|to)\s*" + NUM + r")?)\s*(%|\s?seconds?|\s?metres?|\s?ms)?")


def nums_in(s):
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]


def prev_changes(t):
    """[[before, after, up|down|'', buff|nerf|'']] from 'X (previously Y)'."""
    out = []
    for m in re.finditer(r"\(?previously:?\s+([^)]*?)\)|\(([^)]*?)\s+previously\)", t):
        before = (m.group(1) or m.group(2) or "").strip().rstrip(".")
        head = t[:m.start()]
        cut = max(head.rfind("(previously"), head.rfind(". "), head.rfind("; "))
        clause = head[cut + 1:] if cut >= 0 else head
        after = ""
        bm = RANGE.search(before)
        if bm and re.match(r"^[^A-Za-z]*" + re.escape(bm.group(0).strip()), before.strip()) or (bm and len(before) < 25):
            cands = [x for x in RANGE.finditer(clause)]
            if cands:
                after = cands[-1].group(0).strip()
        d = g = ""
        if after:
            a, b = nums_in(after), nums_in(bm.group(0))
            if a and b:
                av, bv = max(a, key=abs), max(b, key=abs)
                if av != bv:
                    d = "up" if av > bv else "down"
                    neg = bool(NEG.search(clause[-90:]))
                    g = ("buff" if d == "up" else "nerf") if not neg else ("nerf" if d == "up" else "buff")
        out.append([before, after, d, g])
    return out


def overall(ps):
    gs = {p[3] for p in ps if p[3]}
    return "mixed" if len(gs) > 1 else (gs.pop() if gs else "")


def main():
    post, pid = load_post(sys.argv[1] if len(sys.argv) > 1 else None)
    rows = lines(post["content"])
    names = load_names()
    asc_names = sorted({v[1] for v in names.values() if v[1]})
    asc_key = {re.sub(r"\W", "", a).lower(): a for a in asc_names}

    # pass 1: names introduced or reworked by the notes themselves
    sec = sub = ""
    for k, d, t in rows:
        if k == "H2":
            sec, sub = t, ""
        elif k == "H3":
            sub = t
        elif k == "LI":
            m = NEW_RX.match(t)
            if m:
                kind = m.group("kind").lower()
                ty = {"skill": "skill", "spirit gem": "skill", "gem": "skill", "support": "support", "lineage support": "lineage",
                      "ascendancy": "ascendancy", "keystone": "keystone", "notable": "notable"}.get(kind, "unique" if "unique" in kind else "skill")
                names[m.group("name").strip()] = (ty, "")
            m = REWORK_RX.match(t)
            if m:
                names.setdefault(m.group("name").strip(), ("unique", ""))
            for m in GRANTS_RX.finditer(t):
                n = m.group("name").strip()
                if 3 < len(n) < 40 and n.split()[0] not in ("The", "Persistent", "Spirit", "Meta", "Fire", "Cold", "Lightning", "Chaos", "Physical"):
                    names.setdefault(n, ("skill", ""))
            if cat_of(sec) == "ascendancy":
                asc = asc_key.get(re.sub(r"\W", "", sub).lower(), sub)
                for m in NEWASC_RX.finditer(t):
                    names.setdefault(m.group("name").strip(), ("node", asc))
                for m in ASCNODE_RX.finditer(t):
                    n = m.group("name").strip()
                    if 3 < len(n) < 40:
                        names.setdefault(n, ("node", asc))
                for m in GRANTED_RX.finditer(t):
                    n = m.group("name").strip()
                    if 3 < len(n) < 40:
                        names.setdefault(n, ("skill", ""))
    for a in asc_names + ["Knight", "Master at Arms", "Assassin", "Infiltrator", "Abyssal Lich"]:
        names[a] = ("ascendancy", "")
    for c in ["Duelist", "Shadow", "Warrior", "Ranger", "Huntress", "Mercenary", "Monk", "Sorceress", "Witch", "Druid"]:
        names[c] = ("class", "")
    multi = {n for n in names if " " in n or n not in MECHANIC}
    rx_all = mk_rx(multi)

    def bold(s, extra=()):
        found = []

        def rep(m):
            n = m.group(1)
            if " " not in n:  # a one-word name inside a longer Capitalised Name is part of that name
                before = s[:m.start()].rstrip()
                after = s[m.end():]
                prev_cap = re.search(r"(?:^|[^.:!?])\s*\b[A-Z][\w'’\-]*$", before) and not re.search(r"(?:^|[.:!?])\s*[A-Z][\w'’\-]*$", before)
                if re.match(r"\s[A-Z][a-z]", after) and not re.match(r"\s(?:Skill|Support|Unique|Notable|Keystone|Ascendancy)\b", after) or prev_cap and not re.search(r"\b(?:The|the|and|or|of)$", before):
                    return n
            found.append(n)
            return "**" + n + "**"
        s2 = rx_all.sub(rep, s)
        for n in extra:  # a mechanic-like single word that is the subject of this line
            if n not in found and re.search(r"(?<![\w*])" + re.escape(n) + r"(?![\w*])", s2):
                s2 = re.sub(r"(?<![\w*])" + re.escape(n) + r"(?![\w*])", "**" + n + "**", s2, count=1)
                found.insert(0, n)
        return s2, found

    secs, entries = [], []
    sec = sub = ""
    i = 0
    while i < len(rows):
        k, d, t = rows[i]
        if k == "H1":
            i += 1
            continue
        if k == "H2":
            sec, sub = t, ""
            secs.append(t)
            i += 1
            continue
        if k == "H3":
            sub = t
            i += 1
            continue
        if not secs:
            secs.append("Overview")
            sec = "Overview"
        kids = []
        j = i + 1
        while k == "LI" and j < len(rows) and rows[j][0] == "LI" and rows[j][1] > d:
            kids.append(rows[j][2])
            j += 1
        c = cat_of(sec)
        subj, ty, co, it = None, None, [], None
        m = NEW_RX.match(t)
        if m:
            subj = m.group("name").strip()
            ty = names.get(subj, ("skill", ""))[0]
        m2 = REWORK_RX.match(t)
        if m2:
            subj = m2.group("name").strip()
            ty = "unique"
        pm = PREFIX_RX.match(t)
        if not subj and pm:
            parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", pm.group("names")) if p.strip()]
            known = [p for p in parts if p in names]
            if known:
                subj, co = known[0], known[1:]
                ty = type_in(subj, c, names)
        lm = re.match(r"The (?P<list>[A-Z][^()]*?,[^()]*?) (?:Ascendancy Passive Skills|Notables|Keystones|Skills|Supports)\b", t)
        if not subj and lm:
            parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", lm.group("list")) if p.strip()]
            if parts and all(p in names for p in parts):
                subj, co = parts[0], parts[1:]
                ty = type_in(subj, c, names)
        if not subj:  # "The X Skill granted by the Y Ascendancy Passive Skill ...", "The X Ascendancy Passive Skill ..."
            gm = GRANTED_RX.match(t)
            am = re.match(r"(?:The|Added a new (?:multi-choice )?Ascendancy Passive Skill,) ?(?P<name>[A-Z.][^,;()]*?)(?: (?:Ascendancy Passive Skill|Ascendancy Skill|Notable Passive Skill|Notable|Keystone|Skill|Support|Unique)\b|,|\.)", t)
            if gm and gm.group("name").strip() in names:
                subj, ty = gm.group("name").strip(), "skill"
                if gm.group("by").strip() in names:
                    co = [gm.group("by").strip()]
            elif am and am.group("name").strip() in names:
                subj = am.group("name").strip()
                ty = type_in(subj, c, names)
        b = bb = None
        if c == "ascendancy" and sub:
            b = asc_key.get(re.sub(r"\W", "", sub).lower(), sub)
        elif c == "fixes" and sub:
            b = re.split(r"\s+[—–-]\s+", sub)[-1]
        elif sub:
            b = re.sub(r"\s+Changes$", "", sub)
        # children that each start with their own name become their own lines
        split_kids = kids and sum(1 for x in kids if (PREFIX_RX.match(x) and any(p in names for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", PREFIX_RX.match(x).group("names"))))) >= max(2, len(kids) * 0.6)
        tb, found = bold(t, [subj] if subj and subj in MECHANIC else [])
        e = {"s": len(secs) - 1, "c": c, "k": kind_of(t, c), "t": tb}
        if c == "new" or (e["k"] == "new" and NEW_RX.match(t) and ty in ("skill", "support", "lineage", "unique")):
            e["c"] = "new" if NEW_RX.match(t) or c == "new" else c
        if b:
            e["b"] = b
        if subj and not split_kids:
            e["j"], e["y"] = subj, ty
            if co:
                e["co"] = co
        elif subj:
            e["j"], e["y"] = subj, ty
        allf = list(found)
        ps = prev_changes(t)
        if kids and not split_kids:
            xs = []
            for x in kids:
                xb, f2 = bold(x, [subj] if subj and subj in MECHANIC else [])
                xs.append(xb)
                allf += f2
                ps += prev_changes(x)
                if e["k"] == "changed":
                    kx = kind_of(x, c)
                    if kx in ("removed", "renamed", "reworked"):
                        e["k"] = "reworked" if kx == "removed" else kx
            e["x"] = xs
        if allf:
            e["n"] = list(dict.fromkeys(allf))
        if ps:
            e["p"] = ps
            g = overall(ps)
            if g:
                e["g"] = g
        entries.append(e)
        if split_kids:
            parent = subj or (found[0] if found else None)
            for x in kids:
                xm = PREFIX_RX.match(x)
                parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", xm.group("names"))] if xm else []
                known = [p for p in parts if p in names]
                xb, f2 = bold(x)
                ce = {"s": len(secs) - 1, "c": c, "k": kind_of(x, c), "t": xb}
                if b:
                    ce["b"] = b
                if known:
                    ce["j"], ce["y"] = known[0], type_in(known[0], c, names)
                    if known[1:]:
                        ce["co"] = known[1:]
                ce["it"] = t.rstrip(":").rstrip()
                if f2:
                    ce["n"] = list(dict.fromkeys(f2 + ([parent] if parent else [])))
                cps = prev_changes(x)
                if cps:
                    ce["p"] = cps
                    g = overall(cps)
                    if g:
                        ce["g"] = g
                entries.append(ce)
        i = j

    # ---------- entities ----------
    ents = {}
    rank = {"removed": 0, "reworked": 1, "renamed": 2, "new": 3, "changed": 4, "fix": 5, "note": 6}
    for idx, e in enumerate(entries):
        subj = [e["j"]] + e.get("co", []) if e.get("j") else []
        for n in subj:
            x = ents.setdefault(n, {"n": n})
            x.setdefault("so", []).append(idx)
        for n in e.get("n", []):
            if n not in subj:
                ents.setdefault(n, {"n": n}).setdefault("me", []).append(idx)
        if e["k"] == "renamed" and e.get("j"):
            for t in [e["t"]] + e.get("x", []):
                m = re.search(r"renamed to \*{0,2}[\"“]?([^\".”*]+?)[\"”]?\*{0,2}(?:[.,]|$)", t)
                if m:
                    al = ents[e["j"]].setdefault("al", [])
                    if m.group(1).strip() not in al:
                        al.append(m.group(1).strip())
    for n, x in ents.items():
        ty, asc = names.get(n, (None, ""))
        own = [entries[i]["y"] for i in x.get("so", []) if entries[i].get("j") == n and entries[i].get("y")]
        if own and ty not in (None, "class", "ascendancy"):
            ty = own[0]
        if ty in (None, "class", "ascendancy"):
            if "so" in x:
                x.pop("so")
                if not x.get("me"):
                    x["me"] = []
            continue
        x["ty"] = ty
        if asc:
            x["as"] = asc
        if x.get("so"):
            x["st"] = min((entries[i]["k"] for i in x["so"]), key=lambda k: rank.get(k, 9))
        else:
            x["st"] = "changed"
            x["so"] = []
    ent_list = sorted((x for x in ents.values() if x.get("so") or x.get("me")), key=lambda x: x["n"].lower())
    for x in ent_list:
        if not x.get("so"):
            x.pop("so", None)
            x.pop("st", None) if x.get("ty") is None else None
        if not x.get("me"):
            x.pop("me", None)

    counts = {}
    for e in entries:
        counts.setdefault(e["c"], {}).setdefault(e["k"], 0)
        counts[e["c"]][e["k"]] += 1
    created = (post.get("createTime") or "")[:10] or date.today().isoformat()
    meta = {"label": post.get("title") or "Official patch notes", "url": PAGE.format(post.get("id") or pid or "683"),
            "lines": len(entries), "status": "official", "date": created}
    out = {"meta": meta, "secs": secs, "entries": entries, "entities": ent_list, "counts": counts}
    with open(os.path.join(DATA, "notes.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"notes.json: {len(entries)} lines in {len(secs)} sections, {len(ent_list)} names, posted {created}")
    print("Now bump DV in index.html so browsers fetch the new file.")


if __name__ == "__main__":
    main()

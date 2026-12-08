#!/usr/bin/env python3
"""Slate judge v2 (Dec 8, 2026): decides which debated candidates get pitched. Replaces the old
"two Spark kill votes = dead" rule in debate.py.

Zack, Dec 7 2026 ("how do we have nothing tomorrow for fb cards"): the Dec 8 slate debate killed 11 of 11,
including a card that gated 10/10 and a real story qwen called fake. He asked for a gate that is more
robust and comprehensive, calibrates itself on real results every day, and only brings him a disagreement
when it is major (max 1 a day, folded into the normal pitch, never its own ping).

How a candidate is scored (0-10, higher = pitch):
  prior   what this KIND of card has actually earned on the page (archetype, stakes, topic, subject,
          emotion), from the 3:17am review's post history, as a multiple of the page median card.
          Fit by `calibrate` (leave-one-out shrunk means), stored in scan/debate/prior.json (multiples only,
          never dollars: this repo is public).
  gate    Voyager's pre-post gate score on the built card, when there is one.
  sparks  the debate round-2 survive scores (brain + qwen).
  final = weighted mean of what's available (weights in scan/debate/calib.json, re-tuned by calibrate).

Kills: a Spark kill vote only removes a card when it names a CONCRETE, checkable reason:
  fact     the story is false / fake / didn't happen. Overruled automatically when the candidate lists
           2+ sources on different outlet domains (Claude has read them). With fewer it stays a hard kill
           and, if the card is otherwise strong, becomes the day's major disagreement for Zack.
  stale    old news: only hard if the candidate's own age_h says > 72h.
  legal    defamation, private person, minors, politics bait.
  slot     double-booked slot / daily cap / video buffer.
Anything else ("niche", "no gaming hook", "CEO restating", "not an Intel/Nvidia bug") is TASTE: it lowers
the sparks score but never removes the card.

Floor: at least MIN_PITCH cards (default 5) are pitched whenever that many candidates are not hard-killed,
best final score first. Cards scoring >= PITCH_BAR are pitched even beyond the floor (up to MAX_PITCH).

  python3 tools/slatejudge.py verdict DEBATE_ID [--cands cands.json] [--gates gates.json] [--json]
        cands.json = the candidates file you debated, with optional "tags" {archetype, stakes, topic,
        subject_type, emotion} and "age_h"; gates.json = {"<n>": gate_score}
  python3 tools/slatejudge.py calibrate --posts ../voyager/perf/posts.jsonl     (3:17am review runs this)
  python3 tools/slatejudge.py backtest --posts ../voyager/perf/posts.jsonl [--days 14]
  python3 tools/slatejudge.py replay DEBATE_ID [...]   verdict for an old debate (no gates unless given)
"""
import argparse, json, math, os, re, statistics as S, sys
from collections import defaultdict
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEB = os.path.join(ROOT, "scan", "debate")
PRIOR = os.path.join(DEB, "prior.json")
CALIB = os.path.join(DEB, "calib.json")
LOG = os.path.join(DEB, "verdicts.jsonl")
TAG_KEYS = ("archetype", "stakes", "topic", "subject_type", "emotion")
DEFAULT_CALIB = {"w_prior": 0.35, "w_gate": 0.40, "w_sparks": 0.25, "min_pitch": 5, "max_pitch": 8,
                 "pitch_bar": 6.0, "shrink_k": 6, "stale_h": 72, "major_gate": 9.0}

FACT = re.compile(r"\b(fake|fabricat\w*|not real|made[- ]up|hoax|false|didn'?t happen|never happened|"
                  r"misinformation|hallucinat\w*|no evidence|unverified|doesn'?t exist|invented)\b", re.I)
STALE = re.compile(r"\b(stale|recirc\w*|old news|weeks? old|months? old|days? old|already (covered|posted)|"
                   r"duplicate|dupe)\b", re.I)
LEGAL = re.compile(r"\b(defam\w*|libel|lawsuit risk|private (person|individual)|minor|child|doxx\w*|"
                   r"politic\w*|partisan)\b", re.I)
SLOT = re.compile(r"\b(double[- ]book\w*|slot conflict|same slot|over (the )?cap|daily cap|video buffer)\b", re.I)


def jload(p, default):
    try:
        return json.load(open(p))
    except Exception:
        return default


def calib():
    return {**DEFAULT_CALIB, **jload(CALIB, {})}


# ------------------------------------------------------------------ prior (what this kind of card earns)
def earn(r):
    s = r.get("snaps") or {}
    for k in ("36", "24", "72"):
        if k in s and s[k].get("earn_usd") is not None:
            return s[k]["earn_usd"]
    n = r.get("now") or {}
    return n.get("earn_usd") if (r.get("age_h") or 0) >= 18 else None


def fb_cards(path):
    out = []
    for line in open(path):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("kind_class") == "fb-card" and r.get("tags") and earn(r) is not None:
            out.append(r)
    return out


def norm_tag(k, v):
    if v is None:
        return None
    v = str(v).lower().strip()
    if k == "topic":
        v = re.sub(r"[^a-z0-9 ]", "", v)
        for canon in ("gta 6", "nvidia", "intel", "amd", "steam", "valve", "xbox", "playstation", "ps5", "nintendo",
                      "switch", "windows", "microsoft", "ram", "ssd", "gpu", "fortnite", "epic", "call of duty",
                      "discord", "reddit", "meta", "ai"):
            if canon in v:
                return canon
    return v


def fit_prior(rows, k):
    """log-multiple vs page median per tag value, shrunk toward 0 with k pseudo-posts."""
    med = S.median([earn(r) for r in rows]) or 1.0
    lm = lambda r: math.log2(max(earn(r), 0.05) / med)
    eff = {}
    for key in TAG_KEYS:
        g = defaultdict(list)
        for r in rows:
            g[norm_tag(key, (r.get("tags") or {}).get(key))].append(lm(r))
        eff[key] = {str(v): round(sum(x) / (len(x) + k), 3) for v, x in g.items() if v is not None}
        eff[key]["_n"] = {str(v): len(x) for v, x in g.items() if v is not None}
    return {"effects": eff, "n": len(rows)}


def auto_tags(cand):
    """Fallback tags from the candidate text when Claude didn't tag it (tags beat this; always tag)."""
    t = " ".join(str(cand.get(k, "")) for k in ("headline", "story", "take"))
    tl = t.lower()
    arch = ("villain-quote" if re.search(r"[\"'‘“].{8,}[\"'’”]", cand.get("headline", "")) and
            re.search(r"\b(ceo|says|said|on the)\b", tl) else
            "psa-fix" if re.search(r"\b(fix|patch|update your|warning|exploit|malware|hack|breach|leak(ed)? your)\b", tl) else
            "price-data" if re.search(r"\$\d|\bprice", tl) else
            "leak-rumor" if re.search(r"\b(leak|rumou?r|reportedly)\b", tl) else
            "industry-business" if re.search(r"\b(earnings|stock|merger|layoff|revenue)\b", tl) else "company-vs-gamers")
    stakes = "direct" if re.search(r"\b(your|you)\b", tl) else "indirect"
    return {"archetype": arch, "stakes": stakes, "topic": norm_tag("topic", t)}


def prior_multiple(tags, prior):
    if not prior or not tags:
        return None
    s, used = 0.0, 0
    for key in TAG_KEYS:
        v = norm_tag(key, tags.get(key))
        e = prior["effects"].get(key, {})
        if v is not None and v in e:
            s += e[v]
            used += 1
    return 2 ** s if used else None


def prior10(mult):
    """multiple of median -> 0-10 (1x = 5, 4x = 10, 0.25x = 0)."""
    return None if mult is None else max(0.0, min(10.0, 5 + 2.5 * math.log2(mult)))


# ------------------------------------------------------------------ kills
def kill_reason(vote, cand, c):
    """-> (category, hard, note) for one Spark's kill vote."""
    text = " ".join(str(vote.get(f, "")) for f in ("why", "case_against_one_line", "against", "kill_reason", "evidence"))
    declared = str(vote.get("kill_reason") or "").lower()
    cat = declared if declared in ("fact", "stale", "legal", "slot", "taste") else None
    if not cat:
        cat = ("fact" if FACT.search(text) else "legal" if LEGAL.search(text) else
               "slot" if SLOT.search(text) else "stale" if STALE.search(text) else "taste")
    if cat == "fact":
        doms = {urlparse(u).netloc.replace("www.", "") for u in cand.get("sources") or [] if u.startswith("http")}
        doms = {d for d in doms if d and not d.endswith(("x.com", "twitter.com", "reddit.com", "facebook.com"))}
        if len(doms) >= 2:
            return "fact", False, f"fact claim overruled: {len(doms)} outlets ({', '.join(sorted(doms)[:3])})"
        return "fact", True, "fact claim stands: fewer than 2 outlet sources"
    if cat == "stale":
        age = cand.get("age_h")
        if age is not None and float(age) > c["stale_h"]:
            return "stale", True, f"story is {age}h old"
        return "stale", False, "stale claim without age evidence (age_h missing or fresh)"
    if cat in ("legal", "slot"):
        return cat, True, cat
    return "taste", False, "taste call, not a reason to drop"


# ------------------------------------------------------------------ verdict
def judge(cands, res, gates, c=None, prior=None):
    c = c or calib()
    prior = prior if prior is not None else jload(PRIOR, None)
    r1 = (res.get("rounds") or {}).get("1", {})
    r2 = (res.get("rounds") or {}).get("2", {})
    out = []
    for cand in cands:
        n = str(cand.get("n"))
        v2 = r2.get(n) or {}
        votes = [(w, v2.get(w)) for w in ("brain", "qwen") if isinstance(v2.get(w), dict)]
        if not votes:  # dropped before round 2 or round 2 never ran: use round-1 kill scores
            v1 = r1.get(n) or {}
            votes = [(w, {"verdict": "kill" if float(x.get("kill", 0) or 0) >= 8 else "keep",
                          "survive": 10 - float(x.get("kill", 5) or 5), "why": x.get("against", "")})
                     for w, x in ((w, v1.get(w)) for w in ("brain", "qwen")) if isinstance(x, dict)]
        sc, kills = [], []
        for who, x in votes:
            try:
                s = float(x.get("survive"))
            except (TypeError, ValueError):
                s = None
            if x.get("verdict") == "kill":
                cat, hard, note = kill_reason(x, cand, c)
                kills.append({"who": who, "cat": cat, "hard": hard, "note": note,
                              "line": x.get("case_against_one_line") or x.get("why") or ""})
                if not hard and s is not None:
                    s = max(s, 4.0)  # a taste kill can't sink the score below 4
            if s is not None:
                sc.append(s)
        sparks = sum(sc) / len(sc) if sc else None
        g = gates.get(n, cand.get("gate"))
        g = float(g) if g not in (None, "") else None
        pm = prior_multiple(cand.get("tags") or auto_tags(cand), prior)
        p = prior10(pm)
        parts = [(c["w_prior"], p), (c["w_gate"], g), (c["w_sparks"], sparks)]
        wsum = sum(w for w, x in parts if x is not None)
        final = round(sum(w * x for w, x in parts if x is not None) / wsum, 2) if wsum else 5.0
        hard = [k for k in kills if k["hard"]]
        out.append({"n": cand.get("n"), "headline": cand.get("headline", "")[:90], "final": final,
                    "prior_x": round(pm, 2) if pm else None, "prior10": round(p, 1) if p is not None else None,
                    "gate": g, "sparks": round(sparks, 1) if sparks is not None else None,
                    "kills": kills, "hard_killed": bool(hard), "against": (kills[0]["line"] if kills else
                    next((x.get("case_against_one_line") for _, x in votes if x.get("case_against_one_line")), ""))})
    alive = sorted([o for o in out if not o["hard_killed"]], key=lambda o: -o["final"])
    pitched = [o for o in alive if o["final"] >= c["pitch_bar"]][: c["max_pitch"]]
    for o in alive:
        if len(pitched) >= c["min_pitch"]:
            break
        if o not in pitched:
            pitched.append(o)
    for o in out:
        o["outcome"] = "pitch" if o in pitched else ("hard-kill" if o["hard_killed"] else "below-floor")
    # the ONE major disagreement worth Zack's eyes: strong card the Sparks hard-killed
    major = None
    for o in sorted(out, key=lambda o: -(o["gate"] or o["prior10"] or 0)):
        strong = (o["gate"] or 0) >= c["major_gate"] or (o["prior10"] or 0) >= 8
        if o["hard_killed"] and strong:
            k = next(k for k in o["kills"] if k["hard"])
            major = {"n": o["n"], "headline": o["headline"], "gate": o["gate"], "who": k["who"], "cat": k["cat"],
                     "line": k["line"], "ask": "Sparks hard-killed a strong card; your call: post or drop"}
            break
    return {"pitched": [o["n"] for o in pitched], "major_disagreement": major, "cands": out, "calib": c}


def load_debate(did):
    reqs = jload(os.path.join(DEB, "requests.json"), {"requests": []})["requests"]
    req = next((r for r in reqs if r["id"] == did), None)
    res = jload(os.path.join(DEB, "results", f"{did}.json"), {})
    return req, res


def cmd_verdict(a, log=True):
    req, res = load_debate(a.id)
    cands = jload(a.cands, None) if a.cands else None
    cands = cands or (req or {}).get("candidates", [])
    if a.cands and req:  # requests.json only keeps round-2 survivors; keep round-1 drops too
        pass
    gates = jload(a.gates, {}) if a.gates else {}
    v = judge(cands, res, {str(k): x for k, x in gates.items()})
    if a.json:
        print(json.dumps(v, indent=1))
    else:
        for o in sorted(v["cands"], key=lambda o: -o["final"]):
            ks = "; ".join(f"{k['who']} {k['cat']}{'(HARD)' if k['hard'] else ''}: {k['note']}" for k in o["kills"])
            print(f"#{o['n']} {o['outcome'].upper():11} final {o['final']:4} | prior {o['prior10']} ({o['prior_x']}x) "
                  f"gate {o['gate']} sparks {o['sparks']} | {o['headline'][:60]}" + (f"\n      kills: {ks}" if ks else "")
                  + (f"\n      against: {o['against']}" if o["against"] else ""))
        print(f"PITCH: {v['pitched']}")
        if v["major_disagreement"]:
            print("MAJOR DISAGREEMENT (fold into the pitch, max 1/day):", json.dumps(v["major_disagreement"]))
    if log and not getattr(a, "nolog", False):
        with open(LOG, "a") as f:
            f.write(json.dumps({"debate": a.id, "pitched": v["pitched"], "major": v["major_disagreement"],
                                "cands": [{k: o[k] for k in ("n", "final", "prior10", "gate", "sparks", "outcome")}
                                          for o in v["cands"]]}) + "\n")
    return v


# ------------------------------------------------------------------ calibration + backtest
def spearman(xs, ys):
    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for i, j in enumerate(o):
            r[j] = i
        return r
    if len(xs) < 3:
        return None
    rx, ry = rank(xs), rank(ys)
    n = len(xs)
    return 1 - 6 * sum((a - b) ** 2 for a, b in zip(rx, ry)) / (n * (n * n - 1))


def cmd_calibrate(a):
    c = calib()
    rows = fb_cards(a.posts)
    pr = fit_prior(rows, c["shrink_k"])
    pr["fit_on"] = f"{len(rows)} fb cards from perf/posts.jsonl"
    json.dump(pr, open(PRIOR, "w"), indent=1)
    # Spark weight: how well did the Sparks' survive score predict real results on cards that posted?
    log = [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
    pend = [json.loads(l) for l in open(os.path.join(ROOT, "scan", "pending-log.jsonl")) if l.strip()]
    by_id = {r["id"]: r for r in rows}
    pairs = []
    for p in pend:
        d = (p.get("vars") or {}).get("debate") or {}
        if p.get("platform") == "fb" and d.get("survive_avg") is not None and p.get("id") in by_id:
            pairs.append((float(d["survive_avg"]), earn(by_id[p["id"]])))
    if len(pairs) >= 8:
        rho = spearman([x for x, _ in pairs], [y for _, y in pairs]) or 0
        c["w_sparks"] = round(max(0.05, min(0.4, 0.25 + 0.5 * rho)), 2)  # Sparks earn weight by predicting results
    c["w_prior"] = round(1 - c["w_gate"] - c["w_sparks"], 2)
    c["last_calibrated"] = a.stamp or "manual"
    c["sparks_pairs"] = len(pairs)
    json.dump({k: v for k, v in c.items()}, open(CALIB, "w"), indent=1)
    print(f"prior fit on {len(rows)} cards; sparks pairs {len(pairs)}; weights prior {c['w_prior']} gate {c['w_gate']} sparks {c['w_sparks']}")


def cmd_backtest(a):
    """Leave-one-out: for each of the last N days, treat that day's posted FB cards as the slate
    candidates, score them with a prior fit WITHOUT that day, and check the real winners make the pitch."""
    c = calib()
    rows = fb_cards(a.posts)
    days = sorted({r["t"][:10] for r in rows})[-a.days:]
    med = S.median([earn(r) for r in rows])
    hits = total_w = 0
    rhos, lines = [], []
    for d in days:
        day = [r for r in rows if r["t"][:10] == d]
        if len(day) < 3:
            continue
        pr = fit_prior([r for r in rows if r["t"][:10] != d], c["shrink_k"])
        sc = [(prior10(prior_multiple(r["tags"], pr)) or 5, earn(r), r) for r in day]
        sc.sort(key=lambda x: -x[0])
        npitch = max(c["min_pitch"], sum(1 for s, _, _ in sc if s >= c["pitch_bar"]))
        pitched = {id(r) for _, _, r in sc[:npitch]}
        winners = [r for _, e, r in sc if e >= 2 * med]
        hit = sum(1 for r in winners if id(r) in pitched)
        hits += hit
        total_w += len(winners)
        rho = spearman([s for s, _, _ in sc], [e for _, e, _ in sc])
        if rho is not None:
            rhos.append(rho)
        lines.append(f"{d}: {len(day)} cards, pitch {min(npitch, len(day))}, winners(2x+) {len(winners)}, kept {hit}, rank rho {rho and round(rho, 2)}")
    print("\n".join(lines))
    print(f"WINNERS KEPT: {hits}/{total_w} ({(hits / total_w * 100 if total_w else 0):.0f}%), mean rank rho {S.mean(rhos):.2f}" if rhos else "no data")
    return hits, total_w


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("verdict", "replay"):
        p = sp.add_parser(name); p.add_argument("id"); p.add_argument("--cands"); p.add_argument("--gates")
        p.add_argument("--json", action="store_true"); p.add_argument("--nolog", action="store_true", default=(name == "replay"))
        p.set_defaults(f=cmd_verdict)
    p = sp.add_parser("calibrate"); p.add_argument("--posts", required=True); p.add_argument("--stamp"); p.set_defaults(f=cmd_calibrate)
    p = sp.add_parser("backtest"); p.add_argument("--posts", required=True); p.add_argument("--days", type=int, default=14); p.set_defaults(f=cmd_backtest)
    a = ap.parse_args()
    a.f(a)

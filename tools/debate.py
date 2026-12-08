#!/usr/bin/env python3
"""Slate debate: the Sparks argue AGAINST every candidate before Zack ever sees it.

Zack, Dec 6, 2026: "some of them it doesnt seem like they were well thought out and argued between the
sparks and claude". So the afternoon slate runs two rounds through Voyager's desk worker:

  Round 1  brain (Nemotron, Voyager-2) and qwen (Voyager-1) each make the strongest honest case against
           every candidate (kill 0-10, plus a better angle if they see one). All candidates run in parallel.
  Round 2  Claude answers each objection (or drops the story), then both Sparks judge the rebuttal and vote
           keep/kill with a survive score and a one-line case against.

  python3 tools/debate.py ask --file candidates.json [--dials perf-next-day.md]   -> prints debate id
        candidates.json = list of {n, platform, slot, headline, story, take, crowd, top_comments,
                                   sources, demand, saga, claude_case_for}
  python3 tools/debate.py wait ID [--timeout 900]          -> round-1 objections per candidate
  python3 tools/debate.py rebut ID --file rebuttals.json   -> rebuttals.json = {"<n>": "Claude's answer", ...}
                                                              (leave out candidates Claude dropped)
  python3 tools/debate.py wait ID                          -> round-2 votes + SURVIVES / DIES per candidate
  python3 tools/debate.py show ID                          -> both rounds, compact

WHO GETS PITCHED (v2, Dec 8 2026, after the Dec 8 slate died 11/11): NOT the Sparks' vote alone. Run
  python3 tools/slatejudge.py verdict ID --cands cands.json --gates gates.json
It blends what this kind of card has really earned (perf history prior), the gate score and the Sparks'
survive scores; a kill only removes a card with a concrete reason (fact claim that survives a 2-outlet
source check, story > 72h old, legal/politics, slot/cap clash); taste kills just lower the score; at least
5 cards are pitched when 5 aren't hard-killed; max 1 "major disagreement" a day goes to Zack inside the
pitch. Use the Sparks' Against lines as the Against line in the pitch. See slatejudge.py docstring.
If Voyager doesn't answer (timeout), don't block the slate: Claude argues both sides itself and the pitch
says "Sparks offline, Claude-only debate".
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deskq import ROOT, pull, now, new_id, load, find, save_push, wait_for  # noqa: E402

REQS = os.path.join(ROOT, "scan", "debate", "requests.json")
RES = os.path.join(ROOT, "scan", "debate", "results")


def ask(a):
    pull()
    cands = json.load(open(a.file))
    for i, c in enumerate(cands, 1):
        c.setdefault("n", i)
    dials = open(a.dials).read() if a.dials and os.path.exists(a.dials) else ""
    d = load(REQS)
    rid = new_id()
    d["requests"].append({"id": rid, "round": 1, "status": "open", "created": now(),
                          "dials": dials[:1500], "candidates": cands})
    save_push(REQS, d, f"debate {rid}: {len(cands)} candidates")
    print(rid)


def rebut(a):
    pull()
    reb = json.load(open(a.file))
    d = load(REQS)
    r = find(d, a.id)
    r["candidates"] = [dict(c, rebuttal=reb[str(c["n"])]) for c in r["candidates"] if str(c["n"]) in reb]
    r["round"] = 2
    save_push(REQS, d, f"debate {a.id}: round 2, {len(r['candidates'])} rebuttals")
    print(f"round 2 asked for {len(r['candidates'])} candidates")


def survives(v):
    """Info only since Dec 8 2026: the decision is slatejudge.py verdict (earnings prior + gate + Sparks,
    concrete-reason kills, pitch floor). Never drop a card on this line alone."""
    kills, avg = v.get("kills", 0), v.get("survive_avg")
    if avg is None:
        return "NO VOTE (Spark error)"
    return f"Sparks lean {'keep' if kills == 0 and avg >= 6 else 'against'}: run slatejudge.py verdict for the decision"


def show_round(res, rnd):
    for n, v in sorted((res.get("rounds", {}).get(str(rnd)) or {}).items(), key=lambda kv: int(kv[0])):
        print(f"#{n}")
        for who in ("brain", "qwen"):
            x = v.get(who) or {}
            if rnd == 1:
                print(f"  {who}: kill {x.get('kill')} | {x.get('against')} | risks {x.get('other_risks')} | angle: {x.get('better_angle')}")
            else:
                print(f"  {who}: {x.get('verdict')} {x.get('survive')} | {x.get('why')} | against: {x.get('case_against_one_line')}")
        if rnd == 2:
            print(f"  -> survive_avg {v.get('survive_avg')}, kill votes {v.get('kills')}: {survives(v)}")


def wait(a):
    r = find(load(REQS), a.id)
    res = wait_for(os.path.join(RES, f"{a.id}.json"), r["round"], a.timeout, f"debate {a.id}")
    show_round(res, r["round"])


def show(a):
    pull()
    p = os.path.join(RES, f"{a.id}.json")
    res = json.load(open(p)) if os.path.exists(p) else {}
    for rnd in (1, 2):
        if str(rnd) in res.get("rounds", {}):
            print(f"== round {rnd}")
            show_round(res, rnd)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ask"); p.add_argument("--file", required=True); p.add_argument("--dials"); p.set_defaults(f=ask)
    p = sp.add_parser("rebut"); p.add_argument("id"); p.add_argument("--file", required=True); p.set_defaults(f=rebut)
    p = sp.add_parser("wait"); p.add_argument("id"); p.add_argument("--timeout", type=int, default=900); p.set_defaults(f=wait)
    p = sp.add_parser("show"); p.add_argument("id"); p.set_defaults(f=show)
    a = ap.parse_args()
    a.f(a)

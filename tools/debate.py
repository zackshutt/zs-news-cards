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

SURVIVES = no Spark votes kill AND survive_avg >= 6, or one kill vote but survive_avg >= 7.5 and Claude
can say in one line why the kill vote is wrong (put that line in the pitch). Everything else dies.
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
    kills, avg = v.get("kills", 0), v.get("survive_avg")
    if avg is None:
        return "NO VOTE (Spark error): Claude decides alone, say so"
    if kills == 0 and avg >= 6:
        return "SURVIVES"
    if kills == 1 and avg >= 7.5:
        return "SURVIVES ONLY IF you can say in one line why the kill vote is wrong"
    return "DIES"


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

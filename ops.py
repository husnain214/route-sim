"""The shift: rider positions, orders and what each event changes."""
import contextlib, io, math, re
import networkx as nx
import simulator as sim
from connect import find_road, names

CAPACITY = 30

def load(w):                     # hand this shift's orders to the solver code
    sim.stops[:], sim.weights[:] = w["stops"], w["weights"]
    sim.windows[:] = [tuple(x) for x in w["windows"]]

def new_shift():
    with contextlib.redirect_stdout(io.StringIO()):
        plan = sim.solve(sim.G)
    return {"now": 0, "closed": [], "stops": list(sim.stops),
            "weights": list(sim.weights), "windows": [list(x) for x in sim.windows],
            "riders": [{"pos": sim.depot, "free": 0, "route": r, "broken": False} for r in plan],
            "done": [], "postponed": {}, "manual": [], "eta": {}}

def graph(w):
    g = sim.G.copy()
    g.remove_edges_from([(u, v, k) for u, v, k, d in sim.G.edges(keys=True, data=True)
                         if set(names(d)) & set(w["closed"])])
    return g

def advance(w, to):              # drive everyone forward to minute `to`
    g = graph(w)
    for r in w["riders"]:
        if r["broken"]:
            continue
        clock, here = r["free"], r["pos"]
        for s in list(r["route"]):
            try:
                path = nx.shortest_path(g, here, w["stops"][s], weight="minutes")
            except nx.NetworkXNoPath:
                break
            for a, b in zip(path, path[1:]):
                if clock >= to:
                    break
                clock += min(d["minutes"] for d in g[a][b].values())
                here = b
            start = max(clock, w["windows"][s][0])
            if here != w["stops"][s] or start >= to:
                break
            clock = start + sim.SERVICE
            r["route"].remove(s)
            w["done"].append(s)
        r["pos"], r["free"] = here, max(clock, to)
    w["now"] = to

def replan(w):                   # OR-Tools re-orders every working rider
    g, problems, w["eta"] = graph(w), [], {}
    for n, r in enumerate(w["riders"]):
        if r["broken"] or not r["route"]:
            continue
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            sim.replan(g, r["pos"], math.ceil(r["free"]), list(r["route"]))
        found = re.findall(r"S(\d+): ETA (\d+)", log.getvalue())
        order = [int(s) for s, _ in found]
        for s, eta in found:
            w["eta"][s] = int(eta)
            late = int(eta) - w["windows"][int(s)][1]
            if late > 0:
                problems.append({"kind": "late", "stop": int(s), "rider": n,
                                 "text": f"S{s} will be {late} min late"})
        for s in [x for x in r["route"] if x not in order]:
            problems.append({"kind": "unreachable", "stop": s, "rider": n,
                             "text": f"S{s} cannot be reached"})
        r["route"] = order + [s for s in r["route"] if s not in order]
    return problems

def note(text):
    return [{"kind": "info", "text": text}]

def apply_event(w, alert, minute):
    load(w)
    advance(w, max(minute, w["now"]))
    kind, target = (alert or {}).get("type"), (alert or {}).get("target") or ""
    number = re.search(r"\d+", target)
    n = int(number.group()) if number else 0
    if kind in ("road_blocked", "road_opened"):
        found = find_road(target)
        if len(found) != 1:
            return note(f"Which road is '{target}'? Matches: {found}")
        if kind == "road_blocked":
            w["closed"] = sorted(set(w["closed"]) | set(found))
        else:
            w["closed"] = [x for x in w["closed"] if x not in found]
            for s, rider in w["postponed"].items():   # try postponed orders again
                if not w["riders"][rider]["broken"]:
                    w["riders"][rider]["route"].append(int(s))
            w["postponed"] = {k: v for k, v in w["postponed"].items()
                              if w["riders"][v]["broken"]}
    elif kind == "vehicle_down" and 1 <= n <= len(w["riders"]):
        r = w["riders"][n - 1]
        r["broken"] = True
        stranded = [{"kind": "stranded", "stop": s, "rider": n - 1,
                     "text": f"S{s} is stuck on broken Rider {n}'s bike"} for s in r["route"]]
        return stranded + replan(w)
    elif kind == "rush_order" and any(n in r["route"] for r in w["riders"]):
        w["windows"][n] = [0, int(w["now"]) + (alert.get("duration_min") or 20)]
        load(w)
    else:
        return note("Please contact the sender: message unclear, or order not pending")
    return replan(w)

def decide(w, p, choice):        # the dispatcher's answer changes the plan
    if p["kind"] == "info":
        return
    load(w)
    s, r = p["stop"], w["riders"][p["rider"]]
    if choice in ("postpone", "manual"):
        if s in r["route"]:
            r["route"].remove(s)
        if choice == "postpone":
            w["postponed"][str(s)] = p["rider"]
        else:
            w["manual"].append(s)
    elif choice == "handover":   # nearest rider with room rides to the parcel
        g, options = graph(w), []
        for i, o in enumerate(w["riders"]):
            load_kg = sum(w["weights"][x] for x in o["route"])
            if not o["broken"] and load_kg + w["weights"][s] <= CAPACITY:
                with contextlib.suppress(nx.NetworkXNoPath):
                    options.append((nx.shortest_path_length(g, o["pos"], r["pos"], weight="minutes"), i))
        if not options:
            w["postponed"][str(s)] = p["rider"]
        else:
            minutes, i = min(options)
            o = w["riders"][i]
            o["pos"], o["free"] = r["pos"], o["free"] + minutes + sim.SERVICE
            o["route"].append(s)
        r["route"].remove(s)
        replan(w)

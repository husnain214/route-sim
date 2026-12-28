import math
import random
import networkx as nx
import osmnx as ox
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

random.seed(7)

G = ox.load_graphml("gulberg.graphml")
G = G.subgraph(max(nx.strongly_connected_components(G), key=len)).copy()
for u, v, k, d in G.edges(keys=True, data=True):
    d["minutes"] = d["travel_time"] / 60

depot = ox.distance.nearest_nodes(G, X=74.3441, Y=31.5102)
stops = [depot] + random.sample(sorted(n for n in G.nodes if n != depot), 12)
weights = [0] + [random.randint(2, 8) for _ in stops[1:]]  # kg
windows = [(0, 180)] + [
    random.choice([(0, 60), (30, 120), (60, 180)]) for _ in stops[1:]
]
CAPACITY = [30, 30, 30]
SERVICE = 3


def solve(graph):
    t = []
    for a in stops:
        d = nx.single_source_dijkstra_path_length(graph, a, weight="minutes")
        t.append([math.ceil(d.get(b, 10_000)) for b in stops])

    mgr = pywrapcp.RoutingIndexManager(len(stops), len(CAPACITY), 0)
    model = pywrapcp.RoutingModel(mgr)

    def travel(i, j):
        a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
        return t[a][b] + (SERVICE if a != 0 else 0)

    travel_id = model.RegisterTransitCallback(travel)
    model.SetArcCostEvaluatorOfAllVehicles(travel_id)

    load_id = model.RegisterUnaryTransitCallback(lambda i: weights[mgr.IndexToNode(i)])
    model.AddDimensionWithVehicleCapacity(load_id, 0, CAPACITY, True, "Load")

    model.AddDimension(travel_id, 180, 180, False, "Time")
    time = model.GetDimensionOrDie("Time")
    for node in range(1, len(stops)):
        idx = mgr.NodeToIndex(node)
        time.CumulVar(idx).SetRange(*windows[node])
        penalty = 5000 if node in (6, 9) else 1000
        model.AddDisjunction([idx], penalty)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.seconds = 2
    sol = model.SolveWithParameters(params)
    if sol is None:
        print("No solution found")
        return

    served, total, plan = set(), 0, []
    for v in range(len(CAPACITY)):
        i, route, load = model.Start(v), [], 0
        while not model.IsEnd(i):
            node, nxt = mgr.IndexToNode(i), sol.Value(model.NextVar(i))
            if node:
                served.add(node)
                load += weights[node]
                route.append(f"S{node}@{sol.Min(time.CumulVar(i))}min")
            total += t[node][mgr.IndexToNode(nxt)]
            i = nxt
        plan.append([int(r[1:].split("@")[0]) for r in route])
        print(f"  Rider {v + 1} ({load}kg): {' -> '.join(route) or 'idle'}")
    skipped = [f"S{n}" for n in range(1, len(stops)) if n not in served]
    print(f"  Travel: {total} min | Skipped: {skipped or 'none'}")
    urgent_missed = [s for s in ("S6", "S9") if s in skipped]
    if urgent_missed:
        print(f"  ESCALATE to dispatcher: cannot deliver {urgent_missed}")
    return plan


def simulate(graph, route, stop_at):
    clock, here, done = 0.0, depot, []
    for s in route:
        path = nx.shortest_path(graph, here, stops[s], weight="minutes")
        for a, b in zip(path, path[1:]):
            if clock >= stop_at:
                return clock, here, done
            clock += min(d["minutes"] for d in graph[a][b].values())
            here = b
        clock = max(clock, windows[s][0])
        if clock >= stop_at:
            return clock, here, done
        clock += SERVICE
        done.append(s)
    return clock, here, done


def replan(graph, start, now, left):
    nodes = [start] + [stops[s] for s in left]
    n = len(nodes)
    t = []
    for a in nodes:
        d = nx.single_source_dijkstra_path_length(graph, a, weight="minutes")
        t.append([math.ceil(d.get(b, 10_000)) for b in nodes] + [0])
    mgr = pywrapcp.RoutingIndexManager(n + 1, 1, [0], [n])
    model = pywrapcp.RoutingModel(mgr)

    def travel(i, j):
        a, b = mgr.IndexToNode(i), mgr.IndexToNode(j)
        return t[a][b] + (SERVICE if 0 < a < n else 0)

    cb = model.RegisterTransitCallback(travel)
    model.SetArcCostEvaluatorOfAllVehicles(cb)
    model.AddDimension(cb, 180, 1000, False, "Time")
    time = model.GetDimensionOrDie("Time")
    time.CumulVar(model.Start(0)).SetRange(now, now)
    for k, s in enumerate(left, start=1):
        idx = mgr.NodeToIndex(k)
        time.CumulVar(idx).SetMin(max(now, windows[s][0]))
        time.SetCumulVarSoftUpperBound(idx, windows[s][1], 100)
        model.AddDisjunction([idx], 1_000_000)
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    sol = model.SolveWithParameters(params)
    if sol is None:
        print("    ESCALATE: no new plan found")
        return [f"S{s}: no new plan found" for s in left]
    i = sol.Value(model.NextVar(model.Start(0)))
    visited, problems = [], []
    while not model.IsEnd(i):
        s = left[mgr.IndexToNode(i) - 1]
        visited.append(s)
        eta = sol.Min(time.CumulVar(i))
        late = eta - windows[s][1]
        print(
            f"    S{s}: ETA {eta}min"
            + (f"  LATE by {late} -> ESCALATE" if late > 0 else "  on time")
        )
        if late > 0:
            problems.append(f"S{s}: late by {late} min")
        i = sol.Value(model.NextVar(i))
    for s in left:
        if s not in visited:
            print(f"    S{s}: cannot be reached -> ESCALATE")
            problems.append(f"S{s}: cannot be reached")
    return problems


def run_day(closed=None):
    problems = []
    """closed: list of (u, v) road segments. None = pick one automatically."""
    print("MORNING PLAN")
    plan = solve(G)

    NOW = 20
    state = [simulate(G, route, NOW) for route in plan]

    blocked = G.copy()
    if closed is None:
        for route, (clock, here, done) in zip(plan, state):
            left = [s for s in route if s not in done]
            points = [here] + [stops[s] for s in left]
            legs = [(p, q, s) for p, q, s in zip(points, points[1:], left) if p != q]
            if legs:
                start, end, target = legs[0]
                path = nx.shortest_path(G, start, end, weight="minutes")
                u, v = path[len(path) // 2 - 1], path[len(path) // 2]
                for a, b in ((u, v), (v, u)):
                    while blocked.has_edge(a, b):
                        blocked.remove_edge(a, b)
                print(f"\nRoad closed on the way to S{target}")
                break
        else:
            print("\nNo road left to close")

    else:
        for a, b in closed:
            while blocked.has_edge(a, b):
                blocked.remove_edge(a, b)

    print(f"\nSTATE AT MINUTE {NOW}")
    for r, (route, (clock, here, done)) in enumerate(zip(plan, state), start=1):
        left = [s for s in route if s not in done]
        print(
            f"  Rider {r}: delivered {done}, remaining {left}, carrying {sum(weights[s] for s in left)}kg"
        )
        if left:
            problems += replan(blocked, here, max(NOW, math.ceil(clock)), left)
    return problems


if __name__ == "__main__":
    run_day()

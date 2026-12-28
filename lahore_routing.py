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
        t.append([round(d.get(b, 10_000)) for b in stops])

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

    served, total = set(), 0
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
        print(f"  Rider {v + 1} ({load}kg): {' -> '.join(route) or 'idle'}")
    skipped = [f"S{n}" for n in range(1, len(stops)) if n not in served]
    print(f"  Travel: {total} min | Skipped: {skipped or 'none'}")
    urgent_missed = [s for s in ("S6", "S9") if s in skipped]
    if urgent_missed:
        print(f"  ESCALATE to dispatcher: cannot deliver {urgent_missed}")


print("MORNING PLAN")
solve(G)

path = nx.shortest_path(G, depot, stops[1], weight="minutes")
mid = len(path) // 2
u, v = path[mid - 1], path[mid]
blocked = G.copy()
for a, b in ((u, v), (v, u)):
    while blocked.has_edge(a, b):
        blocked.remove_edge(a, b)
print("\nAFTER CLOSING ONE ROAD SEGMENT")
solve(blocked)

ids = list(G.nodes)
colors = [
    (
        "green"
        if n == depot
        else "blue" if n in stops else "red" if n in (u, v) else "gray"
    )
    for n in ids
]
sizes = [60 if c != "gray" else 0 for c in colors]
ox.plot_graph(G, node_color=colors, node_size=sizes, bgcolor="white")

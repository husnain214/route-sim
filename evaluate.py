import contextlib, csv, io, random, re
import networkx as nx
import simulator as sim

NOW, METHODS = 20, ["static", "greedy", "routesim"]


def quiet(fn, *args):
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        result = fn(*args)
    return result, log.getvalue()


def new_scenario(rng):
    others = sorted(n for n in sim.G.nodes if n != sim.depot)
    sim.stops[:] = [sim.depot] + rng.sample(others, 12)
    sim.weights[:] = [0] + [rng.randint(2, 8) for _ in range(12)]
    sim.windows[:] = [(0, 180)] + [
        rng.choice([(0, 60), (30, 120), (60, 180)]) for _ in range(12)
    ]


def close_roads(rng, plan, state):
    blocked = sim.G.copy()
    for route, (_, here, done) in zip(plan, state):
        points = [here] + [sim.stops[s] for s in route if s not in done]
        edges = [
            e
            for a, b in zip(points, points[1:])
            for e in nx.utils.pairwise(nx.shortest_path(sim.G, a, b, weight="minutes"))
        ]
        if edges:
            u, v = rng.choice(edges)
            for a, b in ((u, v), (v, u)):
                while blocked.has_edge(a, b):
                    blocked.remove_edge(a, b)
    return blocked


def distances(graph, node):
    return nx.single_source_dijkstra_path_length(graph, node, weight="minutes")


def drive(graph, here, clock, order):
    late = failed = 0
    driving = 0.0
    for s in order:
        d = distances(graph, here).get(sim.stops[s])
        if d is None:
            failed += 1
            continue
        arrive = max(clock + d, sim.windows[s][0])
        late += arrive > sim.windows[s][1]
        driving += d
        clock, here = arrive + sim.SERVICE, sim.stops[s]
    return late, failed, driving


def greedy(graph, here, left):
    order, left = [], list(left)
    while left:
        d = distances(graph, here)
        s = min(left, key=lambda x: d.get(sim.stops[x], 10_000))
        order.append(s)
        left.remove(s)
        if sim.stops[s] in d:
            here = sim.stops[s]
    return order


def routesim(graph, here, clock, left):
    _, log = quiet(sim.replan, graph, here, int(-(-clock // 1)), left)
    order = [int(x) for x in re.findall(r"S(\d+): ETA", log)]
    return order + [s for s in left if s not in order]


rows = []
for seed in range(20):
    rng = random.Random(seed)
    new_scenario(rng)
    plan, _ = quiet(sim.solve, sim.G)
    state = [sim.simulate(sim.G, route, NOW) for route in plan]
    blocked = close_roads(rng, plan, state)
    total = {m: [0, 0, 0.0] for m in METHODS}
    for route, (clock, here, done) in zip(plan, state):
        left = [s for s in route if s not in done]
        clock = max(NOW, clock)
        orders = {
            "static": left,
            "greedy": greedy(blocked, here, left),
            "routesim": routesim(blocked, here, clock, left) if left else [],
        }
        for m in METHODS:
            result = drive(blocked, here, clock, orders[m])
            total[m] = [a + b for a, b in zip(total[m], result)]
    for m in METHODS:
        rows.append([seed, m, total[m][0], total[m][1], round(total[m][2], 1)])
    print(f"scenario {seed + 1}/20 done")

with open("results.csv", "w", newline="") as f:
    csv.writer(f).writerows(
        [["seed", "method", "late", "unreachable", "drive_min"]] + rows
    )
print("\nAverage per scenario:")
for m in METHODS:
    mine = [r for r in rows if r[1] == m]
    late, failed, driving = (sum(r[i] for r in mine) / len(mine) for i in (2, 3, 4))
    print(
        f"  {m:9} late {late:.2f} | unreachable {failed:.2f} | driving {driving:.1f} min"
    )

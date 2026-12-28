import sys
from google import genai
from parser import parse
from simulator import G, run_day

ALIASES = {
    "فیروزپور روڈ": "Ferozepur Road",
    "ایم ایم عالم روڈ": "MM Alam Road",
    "علی زیب روڈ": "Ali Zaib Road",
}


def names(data):
    n = data.get("name", [])
    return [ALIASES.get(x, x) for x in (n if isinstance(n, list) else [n])]


def words(name):
    return set(name.lower().replace(".", " ").split()) - {"road", "rd"}


def find_road(target):
    """Return the map's road names that could be what the sender meant."""
    every = {n for *_, d in G.edges(data=True) for n in names(d)}
    exact = [n for n in every if n.lower() == target.lower()]
    return sorted(
        exact or [n for n in every if words(target) and words(target) <= words(n)]
    )


if __name__ == "__main__":
    alert = parse(genai.Client(), sys.argv[1])
    print("PARSED:", alert)
    if alert is None or alert["type"] == "unclear" or not alert["target"]:
        print("ESCALATE: ask the sender to clarify")
    elif alert["type"] != "road_blocked":
        print(f"{alert['type']} is understood but not handled yet: tell the dispatcher")
    else:
        found = find_road(alert["target"])
        if not found:
            print(f"ESCALATE: '{alert['target']}' is not on this map")
        elif len(found) > 1:
            print(f"ESCALATE: which road do you mean? {found}")
        else:
            edges = [(u, v) for u, v, d in G.edges(data=True) if found[0] in names(d)]
            print(f"Closing {len(edges)} segments of: {found[0]}\n")
            run_day(edges)

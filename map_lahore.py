import osmnx as ox

GULBERG = (31.5102, 74.3441)

G = ox.graph_from_point(GULBERG, dist=1500, network_type="drive")

G = ox.add_edge_speeds(G)
G = ox.add_edge_travel_times(G)

print("Junctions:", len(G.nodes))
print("Road segments:", len(G.edges))

ox.save_graphml(G, "gulberg.graphml")
ox.plot_graph(G)

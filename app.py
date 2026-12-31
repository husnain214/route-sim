"""RouteSim console.   Run: streamlit run app.py"""
import contextlib, sqlite3, uuid
from typing import TypedDict
import matplotlib
matplotlib.use("Agg")
import networkx as nx
import osmnx as ox
import streamlit as st
from google import genai
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
import ops
from parser import parse

class State(TypedDict, total=False):
    message: str
    minute: int
    world: dict
    alert: dict
    pending: list

def read(s):
    return {"alert": parse(genai.Client(), s["message"])}

def act(s):
    pending = ops.apply_event(s["world"], s["alert"], s["minute"])
    return {"world": s["world"], "pending": pending}

def ask(s):
    choice = interrupt(s["pending"][0])       # pause for the dispatcher
    ops.decide(s["world"], s["pending"][0], choice)
    return {"world": s["world"], "pending": s["pending"][1:]}

def route_next(s):
    return "ask" if s["pending"] else END

@st.cache_resource
def agent():
    g = StateGraph(State)
    for f in (read, act, ask):
        g.add_node(f.__name__, f)
    g.add_edge(START, "read")
    g.add_edge("read", "act")
    g.add_conditional_edges("act", route_next)
    g.add_conditional_edges("ask", route_next)
    return g.compile(checkpointer=InMemorySaver())

def log(what, detail):
    with contextlib.closing(sqlite3.connect("routesim.db")) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS log(time TEXT DEFAULT CURRENT_TIMESTAMP,"
                    " shift TEXT, what TEXT, detail TEXT)")
        con.execute("INSERT INTO log(shift, what, detail) VALUES (?,?,?)",
                    (st.session_state.shift, what, detail))

def draw(w):
    G = ops.sim.G
    edge_colors = ["red" if set(ops.names(d)) & set(w["closed"]) else "lightgray"
                   for *_, d in G.edges(data=True)]
    fig, ax = ox.plot_graph(G, node_size=0, edge_color=edge_colors, bgcolor="white",
                            figsize=(9, 9), show=False, close=True)
    g = ops.graph(w)
    for n, (r, color) in enumerate(zip(w["riders"], ["blue", "green", "orange"]), 1):
        here = r["pos"]
        ax.scatter(G.nodes[here]["x"], G.nodes[here]["y"], s=120, c=color,
                   marker="X" if r["broken"] else "s", zorder=5, label=f"Rider {n}")
        for s in r["route"]:
            stop = w["stops"][s]
            with contextlib.suppress(nx.NetworkXNoPath):
                if not r["broken"]:
                    path = nx.shortest_path(g, here, stop, weight="minutes")
                    ax.plot([G.nodes[x]["x"] for x in path], [G.nodes[x]["y"] for x in path],
                            c=color, lw=2, alpha=0.7)
                    here = stop
            ax.scatter(G.nodes[stop]["x"], G.nodes[stop]["y"], s=40, c=color, zorder=4)
            ax.annotate(f"S{s}", (G.nodes[stop]["x"], G.nodes[stop]["y"]), fontsize=9)
    ax.legend()
    return fig

st.set_page_config(page_title="RouteSim", layout="wide")
st.title("RouteSim dispatch console")
if "world" not in st.session_state or st.sidebar.button("Start new shift"):
    st.session_state.update(world=ops.new_shift(), shift=str(uuid.uuid4())[:8], config=None)
S = st.session_state

result = agent().get_state(S.config) if S.config else None
waiting = [i.value for t in result.tasks for i in t.interrupts] if result else []
w = result.values["world"] if result else S.world

minute = st.sidebar.number_input("Shift minute of this message", int(w["now"]), 180, int(w["now"]))
message = st.sidebar.text_area("Rider message", "Main Boulevard Gulberg band hai")
if st.sidebar.button("Send", disabled=bool(waiting)):
    S.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    log("message", message)
    with st.spinner("Re-planning..."):
        agent().invoke({"message": message, "minute": int(minute), "world": w}, S.config)
    st.rerun()

cols = st.columns(5)
for col, (label, value) in zip(cols, [
        ("Minute", int(w["now"])), ("Delivered", len(w["done"])),
        ("Pending", sum(len(r["route"]) for r in w["riders"])),
        ("Postponed", len(w["postponed"])), ("Manual", len(w["manual"]))]):
    col.metric(label, value)

if waiting:
    p = waiting[0]
    st.error(f"Dispatcher needed: {p['text']}")
    choices = {"late": ["accept", "postpone", "manual"], "info": ["ok"],
               "unreachable": ["postpone", "manual"], "stranded": ["handover", "postpone", "manual"]}
    for col, choice in zip(st.columns(4), choices[p["kind"]]):
        if col.button(choice):
            log("decision", f"{p['text']}: {choice}")
            agent().invoke(Command(resume=choice), S.config)
            st.rerun()

left, right = st.columns([3, 2])
left.pyplot(draw(w))
right.subheader("Riders")
for n, r in enumerate(w["riders"], 1):
    plan = " → ".join(f"S{s}" + (f" ({w['eta'][str(s)]}m)" if str(s) in w["eta"] else "")
                      for s in r["route"])
    right.write(f"**Rider {n}**{' (broken down)' if r['broken'] else ''}: {plan or 'no pending orders'}")
right.write(f"**Closed roads:** {', '.join(w['closed']) or 'none'}")
right.subheader("Shift log")
if "shift" in S:
    with contextlib.closing(sqlite3.connect("routesim.db")) as con:
        with contextlib.suppress(sqlite3.OperationalError):
            for what, detail in con.execute("SELECT what, detail FROM log WHERE shift=? ORDER BY rowid DESC", (S.shift,)):
                right.caption(f"{what}: {detail}")

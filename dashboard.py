import contextlib, io, sqlite3, uuid
import matplotlib

matplotlib.use("Agg")
import osmnx as ox
import streamlit as st
from langgraph.types import Command
from agent import app
from simulator import G, depot, stops


def db(sql, args=()):
    with contextlib.closing(sqlite3.connect("routesim.db")) as con, con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS decisions"
            "(time TEXT DEFAULT CURRENT_TIMESTAMP, run TEXT,"
            " message TEXT, road TEXT, problem TEXT, decision TEXT)"
        )
        return con.execute(sql, args).fetchall()


def step(value):
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        result = app.invoke(value, st.session_state.config)
    st.session_state.result = result
    st.session_state.log += log.getvalue()


st.title("RouteSim dispatcher")
message = st.text_input("Rider message", "Main Boulevard Gulberg band hai")
if st.button("Process message"):
    st.session_state.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    st.session_state.log = ""
    with st.spinner("Working..."):
        step({"message": message})

if "result" in st.session_state:
    result = st.session_state.result
    waiting = result.get("__interrupt__")
    if waiting:
        problem = waiting[0].value
        st.error(f"Dispatcher needed: {problem}")
        for col, choice in zip(st.columns(3), ["postpone", "manual", "call"]):
            if col.button(choice):
                db(
                    "INSERT INTO decisions(run, message, road, problem, decision)"
                    " VALUES (?,?,?,?,?)",
                    (
                        st.session_state.config["configurable"]["thread_id"],
                        result["message"],
                        result.get("road"),
                        problem,
                        choice,
                    ),
                )
                step(Command(resume=choice))
                st.rerun()
    else:
        st.success("Nothing waiting for a decision")

    road = result.get("road")
    if road:
        colors = [
            (
                "red"
                if road
                in (d["name"] if isinstance(d.get("name"), list) else [d.get("name")])
                else "lightgray"
            )
            for *_, d in G.edges(data=True)
        ]
        dots = [n == depot or n in stops for n in G.nodes]
        fig, _ = ox.plot_graph(
            G,
            edge_color=colors,
            bgcolor="white",
            show=False,
            close=True,
            node_size=[40 if x else 0 for x in dots],
            node_color=["green" if n == depot else "blue" for n in G.nodes],
        )
        st.pyplot(fig)
    st.subheader("Plan and ETAs")
    st.code(st.session_state.log)

st.subheader("Decision history")
rows = db("SELECT time, message, problem, decision FROM decisions ORDER BY time DESC")
st.table([dict(zip(["time (UTC)", "message", "problem", "decision"], r)) for r in rows])

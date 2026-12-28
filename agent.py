import json, sys
from typing import TypedDict
from google import genai
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from parser import parse
from connect import G, find_road, names
from simulator import run_day


class State(TypedDict, total=False):
    message: str
    alert: dict
    road: str
    problems: list
    decisions: list


def read_message(state):
    alert = parse(genai.Client(), state["message"])
    print("PARSED:", alert)
    return {"alert": alert, "decisions": []}


def match_road(state):
    a = state["alert"]
    if not a or a["type"] != "road_blocked" or not a["target"]:
        return {"problems": [f"Message needs a person: {state['message']}"]}
    found = find_road(a["target"])
    if len(found) != 1:
        return {"problems": [f"Road unclear '{a['target']}', matches: {found}"]}
    return {"road": found[0]}


def plan(state):
    edges = [(u, v) for u, v, d in G.edges(data=True) if state["road"] in names(d)]
    return {"problems": run_day(edges)}


def ask_dispatcher(state):
    first, *rest = state["problems"]
    answer = interrupt(first)
    return {
        "problems": rest,
        "decisions": state["decisions"] + [{"problem": first, "decision": answer}],
    }


def report(state):
    with open("decisions.json", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    print("\nDecisions saved:", state["decisions"])
    return {}


def more(state):
    return "ask_dispatcher" if state.get("problems") else "report"


g = StateGraph(State)
for fn in (read_message, match_road, plan, ask_dispatcher, report):
    g.add_node(fn.__name__, fn)
g.add_edge(START, "read_message")
g.add_edge("read_message", "match_road")
g.add_conditional_edges(
    "match_road", lambda s: "plan" if s.get("road") else "ask_dispatcher"
)
g.add_conditional_edges("plan", more)
g.add_conditional_edges("ask_dispatcher", more)
g.add_edge("report", END)
app = g.compile(checkpointer=InMemorySaver())

if __name__ == "__main__":
    config = {"configurable": {"thread_id": "shift-1"}}
    result = app.invoke({"message": sys.argv[1]}, config)
    while "__interrupt__" in result:
        print("\nDISPATCHER NEEDED:", result["__interrupt__"][0].value)
        answer = input("Type your decision (postpone / manual / call): ")
        result = app.invoke(Command(resume=answer), config)

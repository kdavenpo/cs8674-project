"""The C3 tool (Nov 12 milestone): C1 and C2 side by side, moves for C3, and the service view.

Every view draws the nodes in the same fixed places (analysis.explore.positions). Nothing is
saved until "Save C3", which writes the moves file and saves and scores C3 in the database.

Run from the repository root, after the pilot (cluster, metrics, runtime):
    streamlit run app/app.py
"""
import json
from collections import defaultdict
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # the repository root

import altair as alt
import pandas as pd
import streamlit as st

from analysis import service_view as sv
from analysis.explore import BETTER, Study, goals_served, latest_run, moves_file, spanning
from analysis.guidance import suggestions
from analysis.metrics import score_all, within
from analysis.reconcile import build, read_moves, reconcile, write_moves
from analysis.runtime import estimate_all, estimate_latency

GREEN, RED = "#cdebd3", "#f6d5d5"            # better and worse, in every table
def key_html(moved=False):
    """How to read the graphs: a small drawn sample of each mark, then what has no mark of its own."""
    mark = {
        "square": '<span style="display:inline-block;width:11px;height:11px;background:#8c8c8c;"></span>',
        "circle": '<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:#8c8c8c;"></span>',
        "red": '<span style="display:inline-block;width:26px;height:0;border-top:2px solid #d62728;vertical-align:middle;"></span>',
        "grey": '<span style="display:inline-block;width:26px;height:0;border-top:2px solid #b0b0b0;vertical-align:middle;"></span>',
        "ring": '<span style="display:inline-block;width:11px;height:11px;border-radius:50%;border:2px solid black;"></span>',
    }
    rows = [("square", "an endpoint"), ("circle", "a class"), ("red", "an edge that crosses services"),
            ("grey", "an edge inside one service")]
    if moved:
        rows.append(("ring", "a node you have moved, with its name; it keeps its place and takes its new service's color"))
    lines = "".join(f'<div><span style="display:inline-block;width:34px;">{mark[k]}</span>{text}</div>' for k, text in rows)
    return (f'<div style="font-size:0.9rem;line-height:1.8;margin-bottom:1rem;"><b>Reading the graphs</b>{lines}'
            f'<div>A darker edge is a heavier one, and a node\'s color is its service (see the legend under each graph). '
            f'Hover over a node to see its name.</div></div>')
GUIDANCE_TEXT = """
**Fixed rules** (freeze memo §1, as refined by DECISIONS 17 and 39)

1. *Starting parent.* C3 starts as a copy of the parent, C1 or C2, with the higher structural modularity,
   averaged over the code and the traffic (a tie goes to C1), unless the expert chooses the other (DECISIONS 43).
2. *Unit of change.* C3 changes only by moving an endpoint or a class to another service. Nothing is re-clustered.
3. *What the judgment may use:* the two parents and the static, dynamic and domain data. Not any runtime
   result: no p95, throughput or error rate from a deployment.
4. *Every move is recorded* with its reason and whether it followed the guidance below.
5. *Clean-up.* A service with no endpoint merges into the service that persists its classes most; a
   one-class service is flagged as an outlier.

**Guidance for each endpoint that C1 and C2 place differently**

1. *Keep writes local.* Prefer the placement that keeps every table the endpoint writes inside one service.
2. *Traffic decides hot paths.* Otherwise, for an endpoint with above-median load, prefer C2's placement.
3. *Otherwise,* keep the starting parent's placement.

Work from the highest-traffic endpoint to the lowest. For a shared class, the default owner is the service
with the highest traffic share, except that an entity goes to the service that writes its table.
"""
HOW_TO_READ = (
    "#### How to read the metrics\n\n"
    "Each decomposition is measured against both graphs: *code* (static) and *traffic* (dynamic). A "
    "decomposition usually scores better against the graph it was built from, so the more telling value is "
    "the one against the other graph (C1 against traffic, C2 against code). A move can "
    "improve one graph's score and worsen the other's, because they measure different costs: *code* counts "
    "every dependency, whether or not it runs, so it is about change (how many services must change or "
    "coordinate when a class does); *traffic* weights dependencies by the calls made under load, so it is "
    "about runtime. When they disagree, weigh the one that fits your goal (below), and read the size of a "
    "change, not just its color. The better value in each row is shaded.\n\n"
    "- **Structural modularity (SM):** cohesion within services minus coupling between them. The values "
    "are small, so compare the columns.\n"
    "- **Inter-call percentage (ICP):** the share of the graph's weight that crosses services.\n"
    "- **Remote calls per request** (runtime): calls between services per request, averaged over the "
    "traffic.\n"
    "- **Estimated p95 latency** (runtime): each endpoint's measured p95 plus its remote calls at the "
    "measured cost of one call, averaged over the traffic.\n"
    "- **Controllers split:** controllers whose endpoints are in different services; neither better nor "
    "worse.\n"
    "- **Services spanning more than 1 team:** services holding both teams' code.\n\n"
    "#### Which metrics fit your goal\n\n"
    "- **Independent teams:** services spanning more than 1 team, then SM and ICP against "
    "code. A service shared by two teams makes them coordinate every change.\n"
    "- **Independent releases** (changing and releasing one service without the others): SM and ICP against code. Every code "
    "dependency that crosses services is an interface that has to stay compatible.\n"
    "- **Fast responses:** remote calls per request and the estimated p95 latency. Each remote call adds "
    "network time to the request that makes it.\n"
    "- **Scaling busy parts** on their own: SM and ICP against traffic. The busiest requests should "
    "stay inside one service, so it can be given more copies without the rest.\n"
    "- **Containing failures:** remote calls per request. A request that calls other services fails or "
    "slows when any of them does.\n"
    "- **Each service owning its data:** no single row; in the Service view's Data table, the \"shared with\" column "
    "shows each table another service also uses, and how (the guidance's \"keep writes local\").\n"
    "- **Fewer moving parts:** the number of services. Each one is another thing to build, deploy and "
    "monitor.")

def latest(pattern):
    found = sorted(Path("data/dynamic").glob(pattern))
    return str(found[-1]) if found else None


# 20 distinct colors (Tableau 20), so C2's 18 services each get their own; more than 20 would repeat
PALETTE = ["#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948", "#b07aa1", "#ff9da7", "#9c755f",
           "#bab0ac", "#a0cbe8", "#ffbe7d", "#ff9d9a", "#86bcb6", "#8cd17d", "#f1ce63", "#d4a6c8", "#fabfd2",
           "#d7b5a6", "#79706e"]


def legend_html(title, colors):
    """The legend as HTML under the graph: it wraps to the graph's width and never squeezes the plot."""
    items = "".join(f'<span style="white-space:nowrap;margin-right:18px;"><span style="display:inline-block;width:11px;'
                    f'height:11px;border-radius:50%;background:{c};margin-right:6px;vertical-align:middle;"></span>'
                    f'{short(name)}</span>' for name, c in colors.items())
    return (f'<div style="font-size:0.9rem;line-height:1.9;margin-bottom:1.2rem;"><b>{title}</b><br>{items}</div>')


def short(name):
    """A legend label without the word "service", which the title already gives: "service 3 (Cargo)" -> "3 – Cargo"."""
    found = re.fullmatch(r"service (\S+) \((.*)\)", name)
    return f"{found[1]} – {found[2]}" if found else name


def by_number(service):
    """Sort key: services in number order (2 before 10), then any named service."""
    return (0, int(service), "") if str(service).isdigit() else (1, 0, str(service))


def across_teams(study, decomps):
    """Markdown naming, for each decomposition, the services that hold more than one team's code
    (over the nodes the run reached, as the metric is), or saying there are none."""
    lines = []
    for d, m in decomps.items():
        found = spanning(within(study.reached, m), study.teams)
        names = [f"{sv.service_name(study.con, d.split()[0], s, m, study.name_of)} ({', '.join(t)})"
                 for s, t in sorted(found.items(), key=lambda x: by_number(x[0]))]
        lines.append(f"- **{d}:** " + ("; ".join(names) if names else "none; every service holds one team's code"))
    return "**Services that cut across teams** (the starting services own the code):\n" + "\n".join(lines)


def chart(study, m, edges, color_by, title, spot=None, decomp_id=None, moved=()):
    """The graph on the fixed layout: nodes colored by service or team, an edge red where it
    crosses services and grey inside one, darker the heavier it is. spot ({node, label, into})
    rings one node in black, with its label, and the nodes of the service it would move into.
    moved: the nodes the moves have moved, outlined in black and named, since a node keeps its
    place and only its color changes.
    Services are named as everywhere else in the app (service_view.service_name)."""
    names = {s: sv.service_name(study.con, decomp_id, s, m, study.name_of) for s in set(m.values())}
    pos, top = study.positions, max(edges.values())
    # services in number order; Leiden numbers them by size, largest first (all nodes counted)
    order = [names[s] for s in sorted(names, key=by_number)] if color_by == "service" else sorted(set(study.teams[n] for n in m))
    colors = {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(order)}
    legend = ("Service (numbered by size, largest first)" if decomp_id in ("C1", "C2") else "Service") \
        if color_by == "service" else "Starting system (team)"
    near = defaultdict(list)                     # each node's neighbours in the graph shown, heaviest first
    for (a, b), w in edges.items():
        near[a].append((w, b))
        near[b].append((w, a))

    def linked(n, most=8):
        found = [f"{study.name_of[x]} ({m[x]})" for _, x in sorted(near[n], key=lambda p: (-p[0], study.name_of[p[1]]))]
        return ", ".join(found[:most]) + (f", and {len(found) - most} more" if len(found) > most else "") or "nothing"

    nodes = pd.DataFrame([{"x": pos[n][0], "y": pos[n][1], "name": study.name_of[n], "service": names[m[n]],
                           "team": study.teams[n], "kind": "endpoint" if n.startswith("endpoint:") else "class",
                           "connected to (service)": linked(n)}
                           for n in m])
    lines = pd.DataFrame([{"x": pos[a][0], "y": pos[a][1], "x2": pos[b][0], "y2": pos[b][1],
                           "weight": w / top, "crosses": m[a] != m[b]} for (a, b), w in edges.items()])
    axis = alt.Axis(labels=False, ticks=False, grid=False, domain=False, title=None)
    edge = alt.Chart(lines).mark_rule().encode(
        x=alt.X("x:Q", axis=axis), y=alt.Y("y:Q", axis=axis), x2="x2:Q", y2="y2:Q",
        color=alt.condition("datum.crosses", alt.value("#d62728"), alt.value("#b0b0b0")),
        opacity=alt.Opacity("weight:Q", legend=None, scale=alt.Scale(range=[0.15, 0.9])),
        tooltip=alt.value(None))          # Streamlit would otherwise show the edge's x, y, x2, y2
    node = alt.Chart(nodes).mark_point(filled=True, size=140, opacity=1).encode(
        x="x:Q", y="y:Q", color=alt.Color(f"{color_by}:N", legend=None,
                         scale=alt.Scale(domain=list(colors), range=list(colors.values()))),
        shape=alt.Shape("kind:N", scale=alt.Scale(domain=["endpoint", "class"], range=["square", "circle"]),
                        legend=None),
        tooltip=["name", "service", "team", "connected to (service)"])
    layers = edge + node
    ring = lambda ns, **kw: alt.Chart(pd.DataFrame([{"x": pos[n][0], "y": pos[n][1]} for n in ns])).mark_point(
        filled=False, color="black", **kw).encode(x="x:Q", y="y:Q", tooltip=alt.value(None))
    if moved:
        names = pd.DataFrame([{"x": pos[n][0], "y": pos[n][1], "label": study.name_of[n]} for n in moved])
        layers += ring(moved, size=260, strokeWidth=2.5)
        layers += alt.Chart(names).mark_text(align="left", dx=12, fontSize=11).encode(
            x="x:Q", y="y:Q", text="label", tooltip=alt.value(None))
    if spot:
        here = pd.DataFrame([{"x": pos[spot["node"]][0], "y": pos[spot["node"]][1], "label": spot["label"]}])
        layers += ring([spot["node"]], size=700, strokeWidth=3)
        if spot["into"]:
            layers += ring(spot["into"], size=350, strokeWidth=1.5, strokeDash=[3, 2])
        layers += alt.Chart(here).mark_text(dy=-24, fontSize=14, fontWeight="bold").encode(x="x:Q", y="y:Q", text="label",
                                                                                   tooltip=alt.value(None))
    # the title is part of the chart, so it stays when the chart is expanded to full screen
    figure = layers.properties(height=380, title=alt.TitleParams(title, fontSize=18, anchor="start"))
    return figure, legend_html(legend, colors)


def graph(where, key, drawn):
    """Show a chart, from chart(), with a Zoom button at its top right and its legend below. Zoomed
    in, it fills the page, and the button reads Back."""
    figure, legend = drawn
    zoomed = st.session_state.get("zoom") == key
    if where.columns([6, 1])[1].button("← Back" if zoomed else "Zoom", key=f"zoom-{key}", width="stretch"):
        st.session_state.zoom = None if zoomed else key
        st.rerun()
    where.altair_chart(figure.properties(height=700 if zoomed else 380), width="stretch")
    where.markdown(legend, unsafe_allow_html=True)


def scores(study, decomps, start=None):
    """The headline metrics, one column per decomposition and a "better" column; in each row
    the better value is shaded (none when they tie, or for a row given only for context).
    With start (the parent C3 starts from), a column of C3's change from it: green when the
    change is in the better direction, red when not."""
    found = {d: study.score(m) for d, m in decomps.items()}
    rows = [k for k in BETTER if k in found[next(iter(found))]]
    table = pd.DataFrame({"Better": [BETTER[k][1] or "—" for k in rows]} |
                         {d: [found[d][k] for k in rows] for d in decomps}, index=[BETTER[k][0] for k in rows])
    if start is not None:
        now, then = found[list(decomps)[-1]], study.score(start)
        table["Change from start"] = [round(now[k] - then[k], 3) for k in rows]

    def shade(row):
        better, values = row["Better"], row[list(decomps)]
        best = None if better == "—" or values.nunique() == 1 else (values.max() if better == "higher" else values.min())
        out = [f"background-color: {GREEN}" if c in decomps and row[c] == best else "" for c in row.index]
        if "Change from start" in row and better != "—" and row["Change from start"]:
            good = (row["Change from start"] > 0) == (better == "higher")
            out[-1] = f"background-color: {GREEN if good else RED}"
        return out

    number = lambda v: f"{v:.0f}" if float(v).is_integer() else f"{v:.3f}"
    styled = table.style.apply(shade, axis=1).format(number, subset=list(decomps))
    if start is not None:
        styled = styled.format(lambda v: f"{v:+g}" if v else "", subset=["Change from start"])
    return styled.set_table_styles([{"selector": "th, td", "props": "font-size: 1.05rem; padding: 6px 12px;"}])


# ---- page -----------------------------------------------------------------------
st.set_page_config(page_title="C3 tool", layout="wide")
st.title("Decompositions of the starting system")
def switch_system():
    """A new database starts afresh: the moves, the starting parent and every view's state belong
    to one system, so nothing carries over from the other."""
    for key in list(st.session_state):
        if key not in ("db", "view"):
            del st.session_state[key]


with st.sidebar:
    databases = sorted(str(p.as_posix()) for p in Path("data").glob("*.db"))
    DB = st.selectbox("Database", databases, key="db", on_change=switch_system,
                      index=databases.index("data/project.db") if "data/project.db" in databases else 0,
                      help="One database per system: project.db is PetClinic, cargo.db is Cargo Tracking.")
    MOVES = moves_file(DB)
    run = st.text_input("Load-test run", latest_run(DB) or Path(latest("*-run*") or "").name, key=f"run:{DB}")
    cost = st.text_input("Cost of one remote call (summary.json)", latest("*-remote-call/summary.json") or "")
    color_by = st.radio("Color nodes by", ["service", "team"], horizontal=True,
                        format_func={"service": "service", "team": "starting system (team)"}.get,
                        help="Starting system (team): the starting service that owns the code, which is C0 "
                             "(DECISIONS 41). Edges stay red where the decomposition shown cuts them.")

study = Study(DB, run, cost or None)
if "moves" not in st.session_state:
    st.session_state.moves = read_moves(MOVES) if MOVES.exists() else []

rule = build(study.con, [])[0]
if "start" not in st.session_state:             # the saved C3's starting parent, else the rule's
    # (kept apart from the radio's own key, which Streamlit forgets while the C3 view is not shown)
    found = study.con.execute("SELECT params_json FROM decomposition WHERE decomp_id = 'C3'").fetchone()
    st.session_state.start = json.loads(found[0])["starting_parent"] if found else rule

# a radio rather than st.tabs: it keeps its place when a button (Zoom, Back, Show) reruns the page
SCREENS = {"C1 and C2": "1 · C1 and C2: split by code vs. by traffic",
           "C3": "2 · C3: adjust the boundaries to fit your goals",
           "Service view": "3 · Service view: what it takes to build each service"}
view = st.radio("Switch screen", list(SCREENS), format_func=SCREENS.get, key="view", horizontal=True)
came_from, st.session_state.last_view = st.session_state.get("last_view"), view

if view == "C1 and C2":
    resolution = st.columns([1, 2])[0].select_slider("Leiden resolution", [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0], 1.0,
                                  help="For comparison only: C3 and the service view always use the C1 and C2 "
                                       "saved at 1.0, the setting fixed in advance (memo §3).")
    saved = resolution == 1.0
    c1 = study.saved("C1") if saved else study.leiden("static", resolution)
    c2 = study.saved("C2") if saved else study.leiden("dynamic", resolution)
    if not saved:
        st.info(f"Leiden at resolution {resolution}, for comparison only; the saved C1 and C2 are at 1.0.")
    panels = {"C1": (c1, study.static, "C1, from the code"), "C2": (c2, study.dynamic, "C2, from the traffic")}
    shown = [st.session_state.zoom] if st.session_state.get("zoom") in panels else list(panels)
    for col, key in zip(st.columns(len(shown)), shown):       # both side by side, or the zoomed one
        m, edges, title = panels[key]
        graph(col.container(border=True), key, chart(study, m, edges, color_by, title, decomp_id=key))
    st.markdown(key_html(), unsafe_allow_html=True)
    st.subheader("Decomposition Metrics")
    st.table(scores(study, {"C1": c1, "C2": c2}))
    j = study.jaccard(c1, c2)
    st.markdown(f"**Jaccard C1–C2:** {j:.3f} "
                f"({'different: below 0.35' if j < 0.35 else 'similar: 0.35 or above'})")
    st.markdown(across_teams(study, {"C1": c1, "C2": c2}))
    st.markdown(HOW_TO_READ)

def same(move, r):
    """True for the move a suggestion's switch adds (its reason is "Guidance <rule>")."""
    return move["node"] == r["node"] and move["reason"] == f"Guidance {r['rule']}"


def as_move(r):
    return {"node": r["node"], "to": r["to"], "reason": f"Guidance {r['rule']}", "guidance": "followed"}


def flip(r):
    """A suggestion's switch: add its move, or take it out."""
    mine = [m for m in st.session_state.moves if same(m, r)]
    moves = st.session_state.moves
    moves.remove(mine[0]) if mine else moves.append(as_move(r))


def restart():
    """A new starting parent: the service numbers change, so the moves start again."""
    st.session_state.start = st.session_state.start_choice
    st.session_state.moves = []
    st.session_state.highlight = None


def show(node):
    st.session_state.highlight = None if st.session_state.get("highlight") == node else node


def effects(study, own, todo, start):
    """Each suggestion's change to every metric on its own: the start plus your own moves, with and
    without it, so it stays put as other suggestions are switched on and off. {number: {name: change}}."""
    off = study.score(build(study.con, own, start)[2])
    found = {}
    for i, r in enumerate(todo, 1):
        try:
            on = study.score(build(study.con, own + [as_move(r)], start)[2])
        except ValueError:
            continue
        found[i] = {k: round(on[k] - off[k], 3) for k in on}
    return found


def impact(study, moves, todo, changes):
    """The suggestions' changes as a table: one column per suggestion, numbered as listed (✓ when
    on); better shaded green, worse red."""
    columns = {f"{i} ✓" if any(same(m, todo[i - 1]) for m in moves) else str(i): [c[k] for k in BETTER if k in c]
               for i, c in changes.items()}
    rows = [k for k in BETTER if k in study.score(study.saved("C1"))]
    table = pd.DataFrame(columns, index=[BETTER[k][0] for k in rows])
    direction = {BETTER[k][0]: BETTER[k][1] for k in rows}

    def shade(row):
        better = direction[row.name]
        return ["" if not better or not v else
                f"background-color: {GREEN if (v > 0) == (better == 'higher') else RED}" for v in row]

    return (table.style.apply(shade, axis=1).format(lambda v: f"{v:+g}" if v else "")
            .set_table_styles([{"selector": "th, td", "props": "font-size: 1.0rem; padding: 6px 10px;"}]))


if view == "C3":
    moves = st.session_state.moves
    st.session_state.start_choice = start = st.session_state.start
    try:
        _, average, c3, _, merged, flagged = build(study.con, moves, start)
    except ValueError as e:
        st.error(f"{e}. Undo the last move.")
        _, average, c3, _, merged, flagged = build(study.con, [], start)
    # out of the way, since switching clears every move (DECISIONS 43 lets the expert choose)
    with st.expander(f"Starting parent: {start}" + (" (the default: higher average SM)" if start == rule else " (your choice)")):
        st.radio("Start C3 from", ("C1", "C2"), key="start_choice", horizontal=True, on_change=restart,
                 format_func=lambda d: f"{d} (higher average SM, the default)" if d == rule else d,
                 help=f"Average SM: C1 {average['C1']:.3f}, C2 {average['C2']:.3f} (saved at resolution 1.0). Start "
                      "from the other if, say, ICP matters more to you.")
        st.warning("Switching the starting parent clears every move, including any loaded from the moves file.")

    # the suggestions, worked out from your own moves so they stay put as you switch them on and off
    own = [m for m in moves if not m["reason"].startswith("Guidance ")]
    try:
        base = build(study.con, own, start)[2]
    except ValueError:
        base = c3
    rows = suggestions(study.con, base, start, study.load)
    todo = [r for r in rows if r["status"] == "suggested"]
    names = {s: sv.service_name(study.con, "C3", s, base, study.name_of) for s in set(base.values())}
    node_of = {name: n for n, name in study.name_of.items()}
    where = lambda r: "a new service" if r["to"] == "new" else names.get(r["to"], f"service {r['to']}")

    spot = None
    for i, r in enumerate(todo, 1):
        if st.session_state.get("highlight") == r["node"]:
            spot = {"node": node_of[r["node"]], "label": f"{i}. {r['node']} → {where(r)}",
                    "into": [n for n, s in base.items() if s == r["to"]]}
    service_name = {s: sv.service_name(study.con, "C3", s, c3, study.name_of) for s in set(c3.values())}

    # where C3 stands: the graph across the full width, its metrics below it
    picture, numbers = st.container(), st.container()
    moved = list(dict.fromkeys(node_of[m["node"]] for m in moves))
    edges_from = picture.radio("Edges from", ["code", "traffic"], horizontal=True, key="c3_edges",
                               help="The same C3 drawn over either graph; hover over a node to see what it is "
                                    "connected to in that graph. A class no request reached has no traffic edges.")
    graph(picture, "C3", chart(study, c3, study.static if edges_from == "code" else study.dynamic, color_by,
                               f"C3, reconciled (current moves), edges from the {edges_from}", spot, "C3", moved))
    picture.markdown(key_html(moved=True), unsafe_allow_html=True)
    with numbers:
        st.subheader("Decomposition Metrics")
        c1, c2 = study.saved("C1"), study.saved("C2")
        st.table(scores(study, {"C1": c1, "C2": c2, "C3": c3}, c1 if start == "C1" else c2))
        st.markdown(f"**Jaccard** C3–C1 {study.jaccard(c1, c3):.3f}, C3–C2 {study.jaccard(c2, c3):.3f}")
        st.markdown(across_teams(study, {"C1": c1, "C2": c2, "C3 (current moves)": c3}))
        st.caption(f"Change from start: C3 now vs. {start}, with all moves together.")
        with st.expander("How to read the metrics"):
            st.markdown(HOW_TO_READ.split("\n\n", 1)[1])     # without its heading, which the expander gives

    # the options: each suggestion's effect, then the moves themselves
    st.subheader("Suggested moves")
    st.caption("Each column is one suggested move on its own (numbered as listed below; ✓ when applied). "
               "Moves interact, so their combined effect is the Change from start column. Green is better, red worse. "
               "Below, each move lists the goals (see How to read the metrics) whose metrics it moves all the better "
               "way (helps) or all the worse way (hurts).")
    changes = effects(study, own, todo, start)
    if changes:
        st.table(impact(study, moves, todo, changes))
    suggested, own_move = st.columns([1, 1])

    with suggested:
        st.subheader("Apply suggestions")
        with st.expander("The memo's rules and guidance for moves"):
            st.markdown(GUIDANCE_TEXT)
        for i, r in enumerate(todo, 1):
            text, switch, button = st.columns([4, 1, 1])
            helps, hurts = goals_served(changes.get(i, {}))
            text.markdown(f"**{i}. {r['node']}** → {where(r)}  \n*Guidance {r['rule']}*  \n"
                          f"Helps: {', '.join(helps) or '—'}  \nHurts: {', '.join(hurts) or '—'}")
            key = f"apply-{r['node']}"
            st.session_state[key] = any(same(m, r) for m in moves)
            switch.toggle("Apply", key=key, on_change=flip, args=(r,))
            button.button("Hide" if st.session_state.get("highlight") == r["node"] else "Show",
                          key=f"show-{r['node']}", on_click=show, args=(r["node"],))
        with st.expander(f"{len(rows) - len(todo)} nodes already placed as the guidance suggests"):
            st.table(pd.DataFrame([{"node": r["node"], "requests": r["requests"] or "", "guidance": r["rule"]}
                                   for r in rows if r["status"] != "suggested"]))

    with own_move:
        st.subheader("Your own move")
        st.caption("Any node into any service, with your reason. It is recorded as departing from the "
                   "guidance; following a suggestion is what Apply records.")
        with st.form("move", clear_on_submit=True):
            a, b = st.columns(2)
            node = a.selectbox("Move", sorted(study.name_of[n] for n in c3),
                               format_func=lambda x: f"{x} ({c3[node_of[x]]})",
                               help="Its current service in parentheses. Type to narrow the list.")
            to = b.selectbox("Into service", sorted(service_name, key=lambda s: (len(s), s)) + ["new"],
                             format_func=lambda s: "a new service" if s == "new" else service_name[s])
            reason = st.text_input("Reason")
            if st.form_submit_button("Add move"):
                # a move of your own departs from the guidance: following it is what Apply records
                move = {"node": node, "to": to, "reason": reason.strip(), "guidance": "departed"}
                try:
                    if not move["reason"]:
                        raise ValueError("give a reason for the move (memo §1 rule 4)")
                    build(study.con, moves + [move], start)
                    moves.append(move)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        st.subheader(f"Moves ({len(moves)})")
        if moves:
            st.caption("Change a move's service or reason in the table. A suggestion's move that you change "
                       "becomes your own (departing from the guidance).")
            targets = [str(s) for s in sorted(service_name, key=by_number)] + ["new"]
            columns = ["node", "to", "reason", "guidance"]
            table = pd.DataFrame([{k: str(m.get(k, "")) for k in columns} for m in moves])
            # a fresh editor whenever the moves change, so an edit is applied once
            edited = st.data_editor(
                table, key=f"moves-{hash(json.dumps(moves, sort_keys=True, default=str))}", hide_index=True,
                num_rows="fixed", width="stretch", disabled=["node", "guidance"],
                column_config={"to": st.column_config.SelectboxColumn("to", options=targets, required=True),
                               "reason": st.column_config.TextColumn("reason", required=True)})
            changed = [dict(m) for m in moves]
            for m, row in zip(changed, edited.to_dict("records")):
                if str(m["to"]) != row["to"] or m["reason"] != row["reason"]:
                    m["to"], m["reason"] = row["to"], (row["reason"] or "").strip()
                    m["guidance"] = "departed"
            if changed != moves:
                try:
                    if not all(m["reason"] for m in changed):
                        raise ValueError("give a reason for the move (memo §1 rule 4)")
                    build(study.con, changed, start)
                    moves[:] = changed
                    st.rerun()
                except ValueError as e:
                    st.error(f"{e}. The change was not made.")
        undo, save = st.columns(2)
        if moves and undo.button("Undo last move", width="stretch"):
            moves.pop()
            st.rerun()
        if save.button("Save C3", type="primary", width="stretch"):
            MOVES.parent.mkdir(exist_ok=True)
            write_moves(MOVES, moves)
            reconcile(study.con, MOVES, start)
            score_all(study.con, run)
            estimate_all(study.con, run)
            if cost:
                estimate_latency(study.con, run, study.call_ms)
            st.success(f"Saved {MOVES} and C3 (starting from {start}), with its metrics, in {DB}.")
        notes = {}
        for service, into in merged:
            notes.setdefault(service, []).append(f"had no endpoint, so it was merged into service {into}")
        for service, why in flagged:
            notes.setdefault(service, []).append(why)
        if notes:
            st.markdown("**Warnings and flags** (clean-up, fixed rule 5): nothing is moved for a flag; "
                        "move a node yourself, with a reason, if the flag should not stand.")
        for service, why in sorted(notes.items(), key=lambda x: by_number(x[0])):
            st.warning(f"**Service {service}:** {', '.join(why)}.")

if view == "Service view":
    options = [d for d in ("C0", "C1", "C2", "C3") if study.saved(d)] + ["C3, current moves"]
    if came_from == "C3":
        st.session_state.decomposition = "C3, current moves"
    d = st.selectbox("Decomposition", options, key="decomposition")
    if d == "C3, current moves":
        try:
            m = build(study.con, st.session_state.moves, st.session_state.start)[2]
        except ValueError:
            m = build(study.con, [], st.session_state.start)[2]
    else:
        m = study.saved(d)
    decomp_id = "C3" if d.startswith("C3") else d
    name = {s: sv.service_name(study.con, decomp_id, s, m, study.name_of) for s in set(m.values())}
    pick, download = st.columns([3, 1])
    service = pick.selectbox("Service", sorted(name, key=lambda s: (len(str(s)), str(s))), format_func=name.get)
    download.download_button("Download build spec", sv.build_spec(study.con, decomp_id, m,
                                                                  " (current moves, not saved)" if d == "C3, current moves" else ""),
                             file_name=f"build_spec_{decomp_id}.md", mime="text/markdown", width="stretch",
                             help="Every service of this decomposition, with fixed conventions for splitting the "
                                  "code (DECISIONS 46): instructions a developer, or Claude, can follow.")
    short = lambda n: sv.short(n, study.name_of)

    endpoints, classes = sv.members(study.con, m, service)
    calls_in, calls_out = sv.api(study.con, m, service), sv.clients(study.con, m, service)
    tables = sv.data(study.con, m, service)
    shared = [t for t, use in tables.items() if len(use) > 1]
    callers, callees = {s for s, *_ in calls_in}, {s for _, s, *_ in calls_out}
    st.markdown(f"**{name[service]}**: {len(endpoints)} endpoints ({sum(n for _, n in endpoints):,} requests), "
                f"{len(classes)} classes · called by {len(callers)} other services · calls {len(callees)} · "
                f"shares {len(shared)} of its {len(tables)} tables or queues")
    if not calls_in and not calls_out:
        st.success("Self-contained: no other service calls it and it calls none. "
                   + ("It still shares data with another service (see Data)." if shared else
                      "It shares no data either, so it can be built and run on its own."))

    def table(rows, empty):
        if rows:
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        else:
            st.caption(empty)

    st.subheader("Members")
    st.caption("Its endpoints, which users call (with their requests in the load test), and its classes.")
    table([{"member": study.name_of[e], "requests": n} for e, n in endpoints] +
          [{"member": study.name_of[c], "requests": None} for c in classes], "None.")
    st.subheader("Called by other services")
    st.caption("Methods other services would call over the network: the API it must offer them. "
               "Its endpoints for users are under Members.")
    table([{"method": short(callee), "called by": short(caller), "from": name[s], "call sites": sites}
           for s, _, caller, callee, sites in calls_in], "None: no other service calls it.")
    st.subheader("Calls to other services")
    st.caption("Methods in other services it would call over the network: the clients it needs.")
    table([{"method": short(callee), "in": name[s], "called by": short(caller)}
           for _, s, caller, callee, _ in calls_out], "None: it calls no other service.")
    st.subheader("Data")
    st.caption("The tables and queues it uses. One used by another service too couples them through the "
               "data, even without calls.")
    table([{"table or queue": t.split(":", 1)[1],
            "here": "; ".join(f"{how} by {', '.join(short(x) for x in sorted(xs))}"
                              for how, xs in sorted(use[service].items())),
            "shared with": "; ".join(f"{name[s]} ({', '.join(sorted(u))})" for s, u in use.items() if s != service)}
           for t, use in tables.items()], "None.")

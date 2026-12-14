"""Ecosystem-scale network analysis of battery passports (simulated).

The study network (6 actors, 9 passports) is too small for most social network
measures. This module simulates the passport events of a regional EV battery
ecosystem in India and analyses the resulting actor network at scale.

Simulation
----------
Actors have a role and a home region. Each simulated battery follows a lifecycle
and every change of custody is a signed hand-off, exactly as in a passport:

    cell maker -> vehicle maker (OEM) -> fleet operator -> service centre (0-2 visits)
      -> [first life ends] -> assessor -> repurposer -> assessor -> recycler      (formal route)
                           -> informal collector                                  (leakage)

Which actor receives a battery is drawn from market shares (a few large firms,
many small ones) and a strong preference for partners in the same region.
One national AI assessment platform serves any region, so it can bridge regions.
Rates and shares are assumptions chosen to be plausible, not measured data.

Analysis (NetworkX)
-------------------
- size, density, reciprocity, clustering, path lengths
- strength (weighted degree) distribution: CCDF, Gini, share held by the top 10%
- centrality: in/out strength, betweenness, closeness, PageRank, HITS hubs and
  authorities, Burt's constraint and effective size (structural holes)
- communities: Louvain and greedy modularity, compared with regions (NMI)
- homophily: assortativity by region and by role, role-to-role mixing matrix
- resilience: share of fleets that can still reach a formal recycler, and size
  of the largest connected part, as actors are removed at random or by attack
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict

import networkx as nx
import numpy as np

from ..config import RESULTS_DIR

OUT = RESULTS_DIR / "ecosystem.json"

REGIONS = ["Karnataka", "Tamil Nadu", "Maharashtra", "Gujarat", "Delhi NCR"]
ROLES = {                     # role: (count per region or national, label)
    "cellmaker": "Cell manufacturer",
    "oem": "Vehicle maker (OEM)",
    "fleet": "Fleet operator",
    "service": "Service centre",
    "ai": "AI assessment platform",
    "lab": "Test lab (assessor)",
    "repurposer": "Repurposer",
    "recycler": "Recycler",
    "informal": "Informal collector",
}
ROLE_ORDER = list(ROLES)
FORMAL_END = "recycler"

DEFAULTS = dict(
    batteries=3000, seed=7,
    p_same_region=0.85,       # chance a hand-off stays inside the region
    p_service=0.6,            # chance of at least one service visit
    p_informal=0.15,          # first-life batteries lost to the informal channel
    p_ai=0.45,                # assessments done by the national AI platform
    p_second_life=0.75,       # assessed batteries that get a second life
    p_warranty=0.08,          # service visits that send the battery back to the OEM under warranty
    p_material=0.5,           # recycled batteries whose recovered material goes back to a cell maker
)


# ---------------------------------------------------------------- actors
def make_actors(rng: np.random.Generator) -> list[dict]:
    """Regional actors per role, plus a few national ones."""
    plan = {  # role: actors per region (national actors listed separately)
        "oem": 2, "fleet": 5, "service": 3, "lab": 1, "repurposer": 2, "recycler": 1, "informal": 1,
    }
    actors = []

    def add(role, region, k):
        aid = f"{role.upper()[:3]}-{region[:3].upper().replace(' ', '')}-{k}" if region != "National" else f"{role.upper()[:3]}-NAT-{k}"
        actors.append({"id": aid, "role": role, "region": region, "label": ROLES[role]})

    for k in range(1, 5):                     # four cell makers, two of them national
        add("cellmaker", REGIONS[k % len(REGIONS)] if k > 2 else "National", k)
    add("ai", "National", 1)
    add("recycler", "National", 1)            # one large national recycler
    for region in REGIONS:
        for role, n in plan.items():
            for k in range(1, n + 1):
                add(role, region, k)
    for a in actors:                          # market share: a few large firms, many small (Zipf-like)
        a["share"] = float(rng.pareto(1.6) + 1.0)
    return actors


def _pick(rng, pool: list[dict], region: str | None, p_same: float) -> dict:
    if region and region != "National":
        local = [a for a in pool if a["region"] == region]
        if local and rng.random() < p_same:
            pool = local
    w = np.array([a["share"] for a in pool])
    return pool[rng.choice(len(pool), p=w / w.sum())]


# ---------------------------------------------------------------- simulation
def simulate(batteries: int = DEFAULTS["batteries"], seed: int = DEFAULTS["seed"], **kw) -> dict:
    p = {**DEFAULTS, **kw, "batteries": batteries, "seed": seed}
    rng = np.random.default_rng(seed)
    actors = make_actors(rng)
    by_role = defaultdict(list)
    for a in actors:
        by_role[a["role"]].append(a)
    region_of = {a["id"]: a["region"] for a in actors}

    lifecycles, outcome = [], Counter()
    for _ in range(batteries):
        maker = _pick(rng, by_role["cellmaker"], None, 0)
        oem = _pick(rng, by_role["oem"], maker["region"], 0.5)
        fleet = _pick(rng, by_role["fleet"], oem["region"], p["p_same_region"])
        region = fleet["region"]
        chain = [maker, oem, fleet]
        if rng.random() < p["p_service"]:
            for _ in range(1 + int(rng.random() < 0.35)):
                svc = _pick(rng, by_role["service"], region, p["p_same_region"])
                chain.append(svc)
                if rng.random() < p["p_warranty"]:          # warranty claim: back to the OEM, then to the fleet
                    chain.append(oem)
                chain.append(fleet)
        if rng.random() < p["p_informal"]:
            chain.append(_pick(rng, by_role["informal"], region, 0.95))
            outcome["informal"] += 1
        else:
            first = by_role["ai"][0] if rng.random() < p["p_ai"] else _pick(rng, by_role["lab"], region, p["p_same_region"])
            chain.append(first)
            if rng.random() < p["p_second_life"]:
                rep = _pick(rng, by_role["repurposer"], region, p["p_same_region"])
                again = by_role["ai"][0] if rng.random() < p["p_ai"] else _pick(rng, by_role["lab"], rep["region"], p["p_same_region"])
                chain += [rep, again]
                outcome["second_life_then_recycled"] += 1
            else:
                outcome["recycled_directly"] += 1
            chain.append(_pick(rng, by_role["recycler"], region, 0.7))
            if rng.random() < p["p_material"]:              # recovered material back to a cell maker: the loop closes
                chain.append(_pick(rng, by_role["cellmaker"], None, 0))
        lifecycles.append([a["id"] for a in chain])

    g = nx.DiGraph()
    for a in actors:
        g.add_node(a["id"], **{k: a[k] for k in ("role", "region", "label")})
    for life in lifecycles:
        for u, v in zip(life, life[1:]):
            if u != v:
                w = g.get_edge_data(u, v, {"weight": 0})["weight"]
                g.add_edge(u, v, weight=w + 1)
    fleet_batteries = Counter(life[2] for life in lifecycles)
    nx.set_node_attributes(g, {n: fleet_batteries.get(n, 0) for n in g}, "batteries")
    return {"graph": g, "params": p, "outcome": dict(outcome), "lifecycles": lifecycles,
            "events": int(sum(len(x) for x in lifecycles)), "region_of": region_of}


# ---------------------------------------------------------------- measures
def gini(x) -> float:
    x = np.sort(np.asarray(x, float))
    if x.sum() == 0:
        return 0.0
    n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def _ccdf(values) -> list[dict]:
    v = np.sort(np.asarray([x for x in values if x > 0], float))
    n = len(v)
    pts, seen = [], set()
    for i, x in enumerate(v):
        if x not in seen:
            seen.add(x)
            pts.append({"k": float(x), "p": round((n - i) / n, 4)})
    return pts


def _nmi(a: list, b: list) -> float:
    """Normalised mutual information between two labelings (arithmetic mean)."""
    n = len(a)
    ca, cb, cab = Counter(a), Counter(b), Counter(zip(a, b))
    mi = sum(c / n * math.log((c / n) / ((ca[x] / n) * (cb[y] / n))) for (x, y), c in cab.items())
    ha = -sum(c / n * math.log(c / n) for c in ca.values())
    hb = -sum(c / n * math.log(c / n) for c in cb.values())
    return float(2 * mi / (ha + hb)) if ha + hb > 0 else 1.0


def closed_loop_reach(g: nx.DiGraph, total: int | None = None) -> float:
    """Share of batteries whose fleet operator is still in the network and still has a
    directed path, through the actors that remain, to a formal recycler.

    total is the number of batteries in the intact network; fleets that were removed
    count as batteries lost to the formal system.
    """
    fleets = {n: d.get("batteries", 1) for n, d in g.nodes(data=True) if d["role"] == "fleet"}
    total = total if total is not None else sum(fleets.values())
    ends = {n for n, d in g.nodes(data=True) if d["role"] == FORMAL_END}
    if not total or not ends:
        return 0.0
    rev = g.reverse(copy=False)
    can = set()
    for e in ends:
        can |= nx.descendants(rev, e) | {e}
    return round(sum(b for f, b in fleets.items() if f in can) / total, 4)


def largest_part(g: nx.DiGraph, n0: int) -> float:
    if g.number_of_nodes() == 0:
        return 0.0
    return round(max(len(c) for c in nx.weakly_connected_components(g)) / n0, 4)


def resilience(g: nx.DiGraph, seed: int = 7, steps: int = 12, runs: int = 30) -> dict:
    """Remove actors one fraction at a time and track two measures."""
    n0 = g.number_of_nodes()
    total = sum(d.get("batteries", 0) for _, d in g.nodes(data=True))
    removable = [n for n, d in g.nodes(data=True)]
    ks = sorted({round(n0 * f) for f in np.linspace(0, 0.3, steps + 1)})
    btw = nx.betweenness_centrality(g)
    order = {
        "Highest strength first": sorted(removable, key=lambda n: -(g.in_degree(n, weight="weight") + g.out_degree(n, weight="weight"))),
        "Highest betweenness first": sorted(removable, key=lambda n: -btw[n]),
    }

    out = {"fraction": [round(k / n0, 3) for k in ks], "curves": {}}
    for name, seq in order.items():
        reach, lp = [], []
        for k in ks:
            h = g.copy()
            h.remove_nodes_from(seq[:k])
            reach.append(closed_loop_reach(h, total))
            lp.append(largest_part(h, n0))
        out["curves"][name] = {"reach": reach, "largest": lp}
    rng = np.random.default_rng(seed)
    R, L = np.zeros(len(ks)), np.zeros(len(ks))
    for _ in range(runs):
        seq = list(rng.permutation(removable))
        for i, k in enumerate(ks):
            h = g.copy()
            h.remove_nodes_from(seq[:k])
            R[i] += closed_loop_reach(h, total)
            L[i] += largest_part(h, n0)
    out["curves"]["Random failure"] = {"reach": [round(float(x) / runs, 4) for x in R], "largest": [round(float(x) / runs, 4) for x in L]}
    return out


def _layout(u: nx.Graph, communities: list, seed: int) -> dict:
    """Communities on a ring, the most cross-region community in the middle, spring layout inside each."""
    def spread(c):
        regions = Counter(u.nodes[n]["region"] for n in c)
        return regions.most_common(1)[0][1] / len(c)
    order = sorted(range(len(communities)), key=lambda i: spread(communities[i]))
    centre, ring = order[0], order[1:]
    pos = {}
    for k, i in enumerate([centre] + ring):
        c = communities[i]
        sub = u.subgraph(c)
        p = nx.spring_layout(sub, weight="weight", seed=seed, k=1.2 / math.sqrt(max(len(c), 1)), iterations=150)
        if k == 0:
            cx = cy = 0.0
            scale = 0.42
        else:
            a = 2 * math.pi * (k - 1) / len(ring)
            cx, cy, scale = 1.25 * math.cos(a), 1.25 * math.sin(a), 0.36
        for n, (x, y) in p.items():
            pos[n] = (cx + scale * x, cy + scale * y)
    return pos


def analyse(sim: dict) -> dict:
    g: nx.DiGraph = sim["graph"]
    u = nx.Graph()
    for a, b, d in g.edges(data=True):
        w = u.get_edge_data(a, b, {"weight": 0})["weight"]
        u.add_edge(a, b, weight=w + d["weight"])
    u.add_nodes_from(g.nodes(data=True))
    for a, b, d in u.edges(data=True):
        d["distance"] = 1.0 / d["weight"]
    gd = g.copy()
    for a, b, d in gd.edges(data=True):
        d["distance"] = 1.0 / d["weight"]

    strength_in = dict(g.in_degree(weight="weight"))
    strength_out = dict(g.out_degree(weight="weight"))
    strength = {n: strength_in[n] + strength_out[n] for n in g}
    btw = nx.betweenness_centrality(gd, weight="distance", normalized=True)
    btw_hops = nx.betweenness_centrality(g, normalized=True)
    clo = nx.closeness_centrality(u)                    # in steps, 0 to 1
    pr = nx.pagerank(g, weight="weight")
    hubs, auths = nx.hits(g, max_iter=1000, normalized=True)
    constraint = nx.constraint(u, weight="weight")
    eff = nx.effective_size(u, weight="weight")

    seed = sim["params"]["seed"]
    louvain = nx.community.louvain_communities(u, weight="weight", seed=seed, resolution=1.0)
    greedy = nx.community.greedy_modularity_communities(u, weight="weight")
    q_l = nx.community.modularity(u, louvain, weight="weight")
    q_g = nx.community.modularity(u, greedy, weight="weight")
    louvain = sorted(louvain, key=lambda c: -sum(strength[n] for n in c))
    comm_of = {n: i for i, c in enumerate(louvain) for n in c}
    nodes = sorted(g)
    nmi_region = _nmi([comm_of[n] for n in nodes], [g.nodes[n]["region"] for n in nodes])
    nmi_role = _nmi([comm_of[n] for n in nodes], [g.nodes[n]["role"] for n in nodes])

    communities = []
    for i, c in enumerate(louvain):
        regions = Counter(g.nodes[n]["region"] for n in c)
        roles = Counter(g.nodes[n]["role"] for n in c)
        internal = sum(d["weight"] for a, b, d in u.edges(c, data=True) if a in c and b in c)
        total = sum(strength[n] for n in c) / 2 or 1
        communities.append({"id": i, "size": len(c), "main_region": regions.most_common(1)[0][0],
                            "region_share": round(regions.most_common(1)[0][1] / len(c), 3),
                            "regions": dict(regions), "roles": dict(roles),
                            "internal_share": round(internal / total, 3),
                            "top": max(c, key=lambda n: strength[n])})

    # bridges between communities: who carries hand-offs that cross community lines
    cross = Counter()
    for a, b, d in g.edges(data=True):
        if comm_of[a] != comm_of[b]:
            cross[a] += d["weight"]; cross[b] += d["weight"]
    total_cross = sum(d["weight"] for a, b, d in g.edges(data=True) if comm_of[a] != comm_of[b])

    # homophily
    assort_region = nx.attribute_assortativity_coefficient(g, "region")
    assort_role = nx.attribute_assortativity_coefficient(g, "role")
    mix = defaultdict(Counter)
    for a, b, d in g.edges(data=True):
        mix[g.nodes[a]["role"]][g.nodes[b]["role"]] += d["weight"]
    mixing = {"roles": [r for r in ROLE_ORDER if r in mix or any(r in m for m in mix.values())]}
    mixing["matrix"] = [[mix[a][b] for b in mixing["roles"]] for a in mixing["roles"]]

    # strength distribution
    s = np.array(list(strength.values()), float)
    top = max(1, round(0.1 * len(s)))
    top_share = float(np.sort(s)[-top:].sum() / s.sum())

    pos = _layout(u, louvain, seed)
    node_rows = []
    for n in nodes:
        d = g.nodes[n]
        node_rows.append({
            "id": n, "role": d["role"], "label": d["label"], "region": d["region"], "community": comm_of[n],
            "x": round(float(pos[n][0]), 4), "y": round(float(pos[n][1]), 4),
            "in": int(strength_in[n]), "out": int(strength_out[n]), "strength": int(strength[n]),
            "degree": int(u.degree(n)), "betweenness": round(btw[n], 4), "betweenness_hops": round(btw_hops[n], 4),
            "closeness": round(clo[n], 4), "pagerank": round(pr[n], 4),
            "hub": round(hubs[n], 4), "authority": round(auths[n], 4),
            "constraint": round(constraint[n], 4) if not math.isnan(constraint[n]) else None,
            "effective_size": round(eff[n], 3) if not math.isnan(eff[n]) else None,
            "cross_community": int(cross[n]),
        })
    by = {r["id"]: r for r in node_rows}
    broker = max(node_rows, key=lambda r: r["betweenness"])
    holes = min((r for r in node_rows if r["constraint"] is not None and r["degree"] >= 3), key=lambda r: r["constraint"])
    bridge = max(node_rows, key=lambda r: r["cross_community"])

    res = resilience(g, seed=seed)
    closed_total = sum(d.get("batteries", 0) for _, d in g.nodes(data=True))
    h = g.copy(); h.remove_node(broker["id"])
    without_broker = {"removed": broker["id"], "reach": closed_loop_reach(h, closed_total),
                      "largest": largest_part(h, g.number_of_nodes())}
    assessors = [n for n, d in g.nodes(data=True) if d["role"] in ("ai", "lab")]
    h = g.copy(); h.remove_nodes_from(assessors)
    without_assessors = {"removed": len(assessors), "share_of_actors": round(len(assessors) / g.number_of_nodes(), 3),
                         "reach": closed_loop_reach(h, closed_total)}
    und_l = u.subgraph(max(nx.connected_components(u), key=len))

    stats = {
        "actors": g.number_of_nodes(), "links": g.number_of_edges(),
        "handoffs": int(sum(d["weight"] for *_, d in g.edges(data=True))),
        "batteries": sim["params"]["batteries"], "events": sim["events"],
        "density": round(nx.density(g), 4), "reciprocity": round(nx.reciprocity(g), 4),
        "clustering": round(nx.average_clustering(u), 4),
        "transitivity": round(nx.transitivity(u), 4),
        "avg_path": round(nx.average_shortest_path_length(und_l), 3), "diameter": nx.diameter(und_l),
        "components": nx.number_weakly_connected_components(g),
        "strength_gini": round(gini(s), 3), "top10_share": round(top_share, 3),
        "max_strength": int(s.max()), "mean_strength": round(float(s.mean()), 1),
        "communities": len(louvain), "modularity_louvain": round(q_l, 3), "modularity_greedy": round(q_g, 3),
        "communities_greedy": len(greedy),
        "nmi_region": round(nmi_region, 3), "nmi_role": round(nmi_role, 3),
        "assortativity_region": round(assort_region, 3), "assortativity_role": round(assort_role, 3),
        "closed_loop_reach": closed_loop_reach(g),
    }
    outcome = sim["outcome"]
    findings = {
        "broker": broker["id"], "broker_role": broker["label"], "broker_betweenness": broker["betweenness"],
        "broker_pagerank_rank": sorted(node_rows, key=lambda r: -r["pagerank"]).index(broker) + 1,
        "structural_hole": holes["id"], "structural_hole_role": holes["label"], "structural_hole_constraint": holes["constraint"],
        "bridge": bridge["id"], "bridge_role": bridge["label"],
        "bridge_share": round(bridge["cross_community"] / (2 * total_cross), 3) if total_cross else 0.0,
        "cross_community_share": round(total_cross / stats["handoffs"], 3),
        "leakage_share": round(outcome.get("informal", 0) / sim["params"]["batteries"], 3),
        "without_broker": without_broker,
        "without_assessors": without_assessors,
    }
    def at(curve, frac):
        i = min(range(len(res["fraction"])), key=lambda j: abs(res["fraction"][j] - frac))
        return curve[i]
    findings["reach_after_10pct"] = {k: at(v["reach"], 0.1) for k, v in res["curves"].items()}

    return {
        "simulated": True, "params": sim["params"], "outcome": outcome, "stats": stats, "findings": findings,
        "roles": ROLES, "regions": REGIONS,
        "nodes": node_rows,
        "edges": [{"source": a, "target": b, "weight": int(d["weight"])} for a, b, d in g.edges(data=True)],
        "communities": communities,
        "distribution": {"in": _ccdf(strength_in.values()), "out": _ccdf(strength_out.values()),
                         "total": _ccdf(strength.values())},
        "mixing": mixing, "resilience": res,
        "top": {k: [r["id"] for r in sorted(node_rows, key=lambda r: -r[k])[:8]]
                for k in ("betweenness", "pagerank", "closeness", "hub", "authority", "strength")},
    }


def run(batteries: int = DEFAULTS["batteries"], seed: int = DEFAULTS["seed"], save: bool = True, **kw) -> dict:
    result = analyse(simulate(batteries, seed, **kw))
    if save:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, indent=1))
    return result


def load() -> dict:
    """Saved result, or a fresh run if there is none."""
    if OUT.exists():
        return json.loads(OUT.read_text())
    return run()

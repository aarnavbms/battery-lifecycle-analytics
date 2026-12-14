"""Ecosystem-scale network: simulation and social network measures."""
import networkx as nx
import pytest

from batterylife.service import ecosystem


@pytest.fixture(scope="module")
def result():
    return ecosystem.run(1500, seed=11, save=False)


def test_simulation_is_reproducible():
    a = ecosystem.simulate(400, seed=3)["graph"]
    b = ecosystem.simulate(400, seed=3)["graph"]
    assert sorted(a.edges(data="weight")) == sorted(b.edges(data="weight"))


def test_every_battery_ends_formally_or_leaks():
    sim = ecosystem.simulate(800, seed=5)
    assert sum(sim["outcome"].values()) == 800
    ends = {life[-1] for life in sim["lifecycles"]}
    roles = {sim["graph"].nodes[n]["role"] for n in ends}
    assert roles <= {"recycler", "informal", "cellmaker"}       # cell maker when recovered material returns


def test_graph_measures_are_consistent(result):
    s = result["stats"]
    assert s["actors"] == len(result["nodes"]) and s["links"] == len(result["edges"])
    assert s["handoffs"] == sum(e["weight"] for e in result["edges"])
    assert 0 < s["density"] < 1 and s["components"] == 1
    assert sum(n["in"] for n in result["nodes"]) == s["handoffs"] == sum(n["out"] for n in result["nodes"])


def test_communities_follow_regions(result):
    s = result["stats"]
    assert s["modularity_louvain"] > 0.3                          # clear community structure
    assert s["nmi_region"] > s["nmi_role"]                        # geography matters more than job
    assert sum(c["size"] for c in result["communities"]) == s["actors"]


def test_ai_platform_is_the_broker(result):
    f = result["findings"]
    assert f["broker"] == "AI-NAT-1"
    assert f["structural_hole"] == "AI-NAT-1"                     # lowest Burt constraint
    assert result["stats"]["assortativity_role"] < 0               # hand-offs cross roles


def test_targeted_attack_hurts_more_than_random(result):
    c = result["resilience"]["curves"]
    assert min(c["Highest betweenness first"]["reach"]) < min(c["Random failure"]["reach"])
    assert result["findings"]["without_assessors"]["reach"] == 0.0  # the assessment layer is a cut set
    assert result["findings"]["without_broker"]["reach"] > 0.9      # but no single actor is


def test_gini_and_ccdf():
    assert ecosystem.gini([1, 1, 1, 1]) == pytest.approx(0.0)
    assert ecosystem.gini([0, 0, 0, 10]) == pytest.approx(0.75)
    pts = ecosystem._ccdf([1, 2, 2, 5])
    assert pts[0] == {"k": 1.0, "p": 1.0} and pts[-1]["p"] == 0.25


def test_closed_loop_reach_counts_removed_fleets():
    g = nx.DiGraph()
    g.add_node("F1", role="fleet", batteries=3); g.add_node("F2", role="fleet", batteries=1)
    g.add_node("A", role="lab"); g.add_node("R", role="recycler")
    g.add_edges_from([("F1", "A"), ("F2", "A"), ("A", "R")])
    assert ecosystem.closed_loop_reach(g) == 1.0
    h = g.copy(); h.remove_node("F1")
    assert ecosystem.closed_loop_reach(h, total=4) == 0.25
    h = g.copy(); h.remove_node("A")
    assert ecosystem.closed_loop_reach(h, total=4) == 0.0


def test_api_endpoint():
    from dashboard.app import app
    c = app.test_client()
    r = c.get("/api/v1/network/ecosystem?batteries=500&seed=2")
    assert r.status_code == 200
    j = r.get_json()
    assert j["params"]["batteries"] == 500 and j["simulated"] is True
    assert c.get("/api/v1/network/ecosystem?seed=x").status_code == 400

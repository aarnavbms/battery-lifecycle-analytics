(async () => {
  const $ = (id) => document.getElementById(id);
  const SLOTS = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6", "--muted", "--gA", "--gC"];
  const ROLE_SLOT = { cellmaker: "--s4", oem: "--s2", fleet: "--s1", service: "--muted", ai: "--s6", lab: "--s5",
                      repurposer: "--s3", recycler: "--gA", informal: "--critical" };
  const pct = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
  const fmt = (x) => Number(x).toLocaleString("en-IN");
  let E = null;

  async function load(params) {
    const q = params ? `?batteries=${params.batteries}&seed=${params.seed}` : "";
    E = await UI.get(`/api/v1/network/ecosystem${q}`);
    render();
  }

  function colourOf(n, by) {
    if (by === "role") return UI.css(ROLE_SLOT[n.role] || "--muted");
    if (by === "region") {
      const i = n.region === "National" ? 6 : E.regions.indexOf(n.region);
      return UI.css(SLOTS[i]);
    }
    return UI.css(SLOTS[n.community % SLOTS.length]);
  }

  function legend(by) {
    let items;
    if (by === "role") items = Object.entries(E.roles).map(([k, v]) => [UI.css(ROLE_SLOT[k] || "--muted"), v]);
    else if (by === "region") items = [...E.regions.map((r, i) => [UI.css(SLOTS[i]), r]), [UI.css(SLOTS[6]), "National"]];
    else items = E.communities.map((c) => [UI.css(SLOTS[c.id % SLOTS.length]),
      `${c.id + 1}: ${c.region_share >= 0.6 ? c.main_region : "cross-region"} (${c.size})`]);
    $("ecoLegend").innerHTML = items.map(([c, t]) => `<span><i style="background:${c}"></i>${UI.esc(t)}</span>`).join("");
  }

  function drawNet() {
    const by = $("ecoColour").value;
    const pos = Object.fromEntries(E.nodes.map((n) => [n.id, n]));
    const maxW = Math.max(...E.edges.map((e) => e.weight));
    const xs = [], ys = [];
    const heavy = { x: [], y: [] };
    for (const e of E.edges) {
      const a = pos[e.source], b = pos[e.target], t = e.weight > maxW * 0.15 ? heavy : null;
      (t ? t.x : xs).push(a.x, b.x, null); (t ? t.y : ys).push(a.y, b.y, null);
    }
    const ink = UI.css("--ink-2");
    const maxS = Math.max(...E.nodes.map((n) => n.strength));
    const traces = [
      { x: xs, y: ys, mode: "lines", line: { color: ink, width: 0.6 }, opacity: 0.18, hoverinfo: "skip", showlegend: false },
      { x: heavy.x, y: heavy.y, mode: "lines", line: { color: ink, width: 1.8 }, opacity: 0.4, hoverinfo: "skip", showlegend: false },
      { x: E.nodes.map((n) => n.x), y: E.nodes.map((n) => n.y), mode: "markers", showlegend: false,
        marker: { size: E.nodes.map((n) => 7 + 30 * Math.sqrt(n.strength / maxS)), color: E.nodes.map((n) => colourOf(n, by)),
                  line: { color: UI.css("--surface"), width: 1.2 } },
        customdata: E.nodes.map((n) => `<b>${UI.esc(n.id)}</b> · ${UI.esc(n.label)}, ${UI.esc(n.region)}<br>community ${n.community + 1}` +
          `<br>${fmt(n.strength)} hand-offs (in ${fmt(n.in)}, out ${fmt(n.out)})<br>betweenness ${n.betweenness.toFixed(3)}, PageRank ${n.pagerank.toFixed(3)}` +
          `<br>constraint ${n.constraint == null ? "n/a" : n.constraint.toFixed(3)}`),
        hovertemplate: "%{customdata}<extra></extra>" },
    ];
    const top = E.nodes.slice().sort((a, b) => b.betweenness - a.betweenness).slice(0, 4);
    traces.push({ x: top.map((n) => n.x), y: top.map((n) => n.y), mode: "text", text: top.map((n) => n.id), textposition: "top center",
      textfont: { color: UI.css("--ink"), size: 12 }, hoverinfo: "skip", showlegend: false, cliponaxis: false });
    UI.plot("ecoNet", traces, { margin: { l: 6, r: 6, t: 6, b: 6 }, xaxis: { visible: false, fixedrange: true },
      yaxis: { visible: false, fixedrange: true, scaleanchor: "x" } });
    legend(by);
  }

  function render() {
    const s = E.stats, f = E.findings;
    $("ecoBatteries").value = E.params.batteries; $("ecoSeed").value = E.params.seed;
    $("ecoFigures").innerHTML = [
      [s.actors, "Actors", `${fmt(s.links)} directed links, density ${s.density.toFixed(2)}`],
      [fmt(s.handoffs), "Hand-offs", `from ${fmt(s.batteries)} batteries, ${fmt(s.events)} events`],
      [s.modularity_louvain.toFixed(2), "Modularity", `${s.communities} communities; NMI with regions ${s.nmi_region.toFixed(2)}`],
      [`${pct(s.top10_share)}`, "Held by the top 10%", `of all hand-offs; Gini ${s.strength_gini.toFixed(2)}`],
    ].map(([v, k, d]) => `<div class="fig"><div class="v">${v}</div><div class="k">${k}</div><div class="d">${d}</div></div>`).join("");
    const cross = E.communities.filter((c) => c.region_share < 0.6);
    $("ecoFinding").innerHTML = `<b>${UI.esc(f.broker)}, the ${UI.esc(f.broker_role.toLowerCase())}, is the broker of the ecosystem</b>: ` +
      `betweenness ${f.broker_betweenness.toFixed(2)}, ranked ${f.broker_pagerank_rank} by PageRank, and the lowest constraint (${f.structural_hole_constraint.toFixed(2)}), so it spans the structural holes between regions. ` +
      `First-life supply chains form regional communities${cross.length ? `, while the second-life market (assessors, repurposers and recyclers) forms ${cross.length === 1 ? "one cross-region community" : cross.length + " cross-region communities"} around it` : ""}. ` +
      `Removing the AI platform alone still leaves ${pct(f.without_broker.reach)} of batteries a route to formal recycling, because test labs give redundancy; ` +
      `removing all ${f.without_assessors.removed} assessors (${pct(f.without_assessors.share_of_actors)} of actors) leaves ${pct(f.without_assessors.reach)}. ` +
      `${pct(f.leakage_share, 1)} of batteries leak to informal collectors and never reach a recycler.`;

    $("ecoRows").innerHTML = E.nodes.slice().sort((a, b) => b.betweenness - a.betweenness).slice(0, 12).map((n) => `
      <tr><td><b>${UI.esc(n.id)}</b><br><span class="sub">${UI.esc(n.label)}, ${UI.esc(n.region)}</span></td>
        <td class="num">${fmt(n.strength)}</td><td class="num">${n.betweenness.toFixed(3)}</td><td class="num">${n.closeness.toFixed(3)}</td>
        <td class="num">${n.pagerank.toFixed(3)}</td><td class="num">${n.constraint == null ? "–" : n.constraint.toFixed(3)}</td></tr>`).join("");

    drawNet();

    const D = E.distribution, lines = [["total", "All hand-offs", "--s1"], ["in", "Received", "--s3"], ["out", "Passed on", "--s2"]];
    UI.plot("ecoDist", lines.map(([k, name, c]) => ({ x: D[k].map((p) => p.k), y: D[k].map((p) => p.p), name, mode: "lines+markers",
      line: { color: UI.css(c), width: 2, shape: "hv" }, marker: { size: 4, color: UI.css(c) },
      hovertemplate: `${name}: %{y:.0%} of actors have ≥ %{x:,} hand-offs<extra></extra>` })),
      { xaxis: { type: "log", title: { text: "Hand-offs handled (strength)" } }, yaxis: { type: "log", title: { text: "Share of actors" } } });
    $("ecoDistNote").textContent = `The busiest actor handles ${fmt(s.max_strength)} hand-offs, ${(s.max_strength / s.mean_strength).toFixed(1)} times the average of ${fmt(Math.round(s.mean_strength))}.`;

    const R = E.resilience, rc = { "Random failure": "--muted", "Highest strength first": "--s2", "Highest betweenness first": "--critical" };
    UI.plot("ecoRes", Object.entries(R.curves).map(([name, c]) => ({ x: R.fraction, y: c.reach, name, mode: "lines+markers",
      line: { color: UI.css(rc[name] || "--s1"), width: 2.2, dash: name === "Random failure" ? "dot" : "solid" }, marker: { size: 5 },
      hovertemplate: `${name}<br>%{x:.0%} of actors removed: %{y:.0%} of batteries reach a recycler<extra></extra>` })),
      { xaxis: { title: { text: "Share of actors removed" }, tickformat: ".0%" }, yaxis: { title: { text: "Batteries that can reach a recycler" }, tickformat: ".0%", range: [-0.03, 1.05] } });
    const r10 = f.reach_after_10pct;
    $("ecoResNote").textContent = `With 10% of actors removed: ${Object.entries(r10).map(([k, v]) => `${k.toLowerCase()} ${pct(v)}`).join(", ")}.`;

    $("ecoComms").innerHTML = E.communities.map((c) => `<tr><td>${c.id + 1}</td><td class="num">${c.size}</td>
      <td>${c.region_share >= 0.6 ? UI.esc(c.main_region) : "Cross-region"}<br><span class="sub">${pct(c.region_share)} from ${UI.esc(c.main_region)}</span></td>
      <td class="num">${pct(c.internal_share)}</td>
      <td><div class="chips">${Object.entries(c.roles).sort((a, b) => b[1] - a[1]).map(([r, k]) => `<span>${k} ${UI.esc(E.roles[r].toLowerCase())}</span>`).join("")}</div></td></tr>`).join("");
    $("ecoCommNote").textContent = `Louvain finds ${s.communities} communities (modularity ${s.modularity_louvain}); greedy modularity finds ${s.communities_greedy} (modularity ${s.modularity_greedy}). ` +
      `NMI with regions is ${s.nmi_region} and with roles ${s.nmi_role}: communities follow geography more than job. "Inside" is the share of a community's hand-offs that stay inside it.`;

    const M = E.mixing, lab = M.roles.map((r) => E.roles[r]);
    UI.plot("ecoMix", [{ type: "heatmap", z: M.matrix.map((row) => row.map((v) => (v ? Math.log10(v) : null))), x: lab, y: lab,
      customdata: M.matrix, hovertemplate: "%{y} → %{x}<br>%{customdata:,} hand-offs<extra></extra>", showscale: false,
      colorscale: [[0, UI.css("--surface-2")], [1, UI.css("--accent")]] }],
      { margin: { l: 150, r: 10, t: 10, b: 120 }, xaxis: { tickangle: -40, gridcolor: "rgba(0,0,0,0)" },
        yaxis: { autorange: "reversed", gridcolor: "rgba(0,0,0,0)" } });
    $("ecoMixNote").textContent = `Assortativity by role is ${s.assortativity_role} (actors hand batteries to other roles, as a supply chain should) and by region ${s.assortativity_region}. Clustering ${s.clustering}, average path ${s.avg_path} steps, diameter ${s.diameter}.`;
  }

  $("ecoColour").addEventListener("change", drawNet);
  $("ecoForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const batteries = Number($("ecoBatteries").value), seed = Number($("ecoSeed").value);
    $("ecoRun").disabled = true; $("ecoMsg").textContent = "Simulating…";
    try { await load({ batteries, seed }); $("ecoMsg").textContent = `New run: ${fmt(batteries)} batteries, seed ${seed}.`; }
    catch (e) { $("ecoMsg").textContent = /fetch|404|not available|No data/i.test(String(e.message || e)) ? "Running a new simulation needs the local server (python dashboard/app.py)." : String(e.message || e); }
    finally { $("ecoRun").disabled = false; }
  });
  await load();
  UI.onTheme(() => E && render());
})();

// The store manager's day, store tasks, team and access, files and builds, activity, and the router.
"use strict";

// ---------- store manager ----------
async function store() {
  shell("store", `<div class="phone"><div class="kicker">Loading…</div></div>`);
  const s = await api("/api/store/today");
  const open = s.tasks.filter(t => t.status === "open"), done = s.tasks.filter(t => t.status !== "open");
  const LABEL = { shelf_check: "SHELF CHECK · 30 SEC", receive: "ARRIVING", send: "SEND TO ANOTHER STORE", send_file: "STOCK FILE" };
  const ANS = { shelf_check: [["Yes, about right", "primary"], ["Fewer"], ["None on the shelf"]], receive: [["Yes, all arrived", "primary"], ["Report a problem"]], send: [["Packed and sent", "primary"], ["Can't send"]], send_file: [["Sent it", "primary"], ["Can't today"]] };
  const card = (t) => `<div class="task ${t.status === "open" ? "" : "done"}"><div class="k">${LABEL[t.kind] || t.kind.toUpperCase()}</div><div class="t">${esc(t.title)}</div>
    ${t.detail ? `<div class="muted" style="line-height:20px">${esc(t.detail)}</div>` : ""}
    ${t.status === "open" ? `<div class="opts">${(ANS[t.kind] || [["Done", "primary"]]).map(([a, c]) => `<button class="btn ${c || ""}" data-t="${t.task_id}" data-a="${esc(a)}">${esc(a)}</button>`).join("")}</div>`
      : `<div class="row small"><span class="tick">${icon("check", 14, "currentColor", 3)}${esc(t.answer || "Done")}</span><span class="muted">${when(t.done_at)}</span></div>`}</div>`;
  shell("store", `<div class="phone">
    <div class="row"><div class="mark">${MARK()}</div><b style="color:var(--navy)">Pitot</b><span class="muted small" style="margin-left:auto">${esc(ME.name)}</span><button class="btn sm" id="logout">Sign out</button></div>
    <div class="phonehead"><div class="k">${esc(s.store_name)} · ${longDay(ME.as_of)}</div><div class="t">${open.length ? `${plural(open.length, "quick check")} for today` : "All done for today. Thank you!"}</div>
      <div class="k" style="margin-top:6px">Shelves stocked this week: ${pct(s.shelves)}</div></div>
    ${open.map(card).join("")}
    <div class="task"><div class="t">Did a customer ask for something we didn't have?</div><div class="muted">Tell Pitot in one tap. It counts as demand, even with no sale.</div>
      <form id="cf" class="row"><input type="text" id="ct" placeholder="e.g. Baby wipes 72s" style="flex:1 1 200px" maxlength="200"><button class="btn primary" type="submit">Tell Pitot</button></form></div>
    ${s.running_low.length ? `<div class="task"><div class="k">RUNNING LOW BEFORE THE NEXT DELIVERY</div>${s.running_low.map(r => `<div class="row"><span>${esc(r.product)}</span><b style="margin-left:auto" class="short">${num(r.days, 1)} days left</b></div>`).join("")}<div class="small muted">Your planner sees these too. Nothing to do unless the shelf is already empty.</div></div>` : ""}
    ${done.length ? `<div class="kicker" style="margin-top:6px">Done recently</div>${done.slice(0, 8).map(card).join("")}` : ""}</div>`);
  wireOut();
  on("[data-t]", "click", async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { await post(`/api/tasks/${b.dataset.t}`, { answer: b.dataset.a }); toast("Thanks. Pitot updated it."); store(); } catch (x) { toast(x.message); b.disabled = false; }
  });
  $("#cf").onsubmit = async (e) => { e.preventDefault(); try { await post("/api/store/customer-asked", { text: $("#ct").value }); toast("Thanks. Logged as demand."); $("#ct").value = ""; } catch (x) { toast(x.message); } };
}

// ---------- store tasks, for planners ----------
async function tasksView() {
  loading("tasks");
  const ts = await api("/api/tasks");
  const open = ts.filter(t => t.status === "open");
  shell("tasks", `<div><div class="kicker">Store tasks${demoTag()}</div><h1>What stores are doing for Pitot</h1>
      <p class="lead">Shelf checks where the stock figure looks wrong, and the send and receive steps of approved moves. Store managers answer on their phone.</p></div>
    <div class="tiles"><div class="tile"><div class="l">Open</div><div class="v">${open.length}</div><div class="s">in ${new Set(open.map(t => t.store_code)).size} stores</div></div>
      <div class="tile"><div class="l">Done</div><div class="v">${ts.length - open.length}</div><div class="s">recently</div></div></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>Store</th><th>Task</th><th>Status</th><th>Answer</th><th></th></tr></thead><tbody>
      ${ts.map(t => `<tr><td><b>${esc(t.store_name || t.store_code)}</b></td><td>${esc(t.title)}<div class="sub">${esc(t.detail || "")}</div></td>
        <td><span class="chip s-${t.status === "open" ? "proposed" : "done"}">${t.status === "open" ? "Open" : "Done"}</span></td><td>${esc(t.answer || "")}${t.done_name ? `<div class="sub">${esc(t.done_name)} · ${when(t.done_at)}</div>` : ""}</td>
        <td>${t.play_id ? `<a class="btn sm" href="#/play/${t.play_id}">Play</a>` : ""}</td></tr>`).join("") || `<tr><td colspan="5">No store tasks.</td></tr>`}</tbody></table></div>`);
}

// ---------- team and access ----------
async function team(flash = "") {
  loading("team");
  const t = await api("/api/team");
  const roles = Object.entries(t.roles).map(([k, l]) => `<option value="${k}" ${k === "planner" ? "selected" : ""}>${esc(l)}</option>`).join("");
  shell("team", `<div><div class="kicker">Team and data</div><h1>${t.can_manage ? "Team and access" : "Team and limits"}</h1><p class="lead">Who can sign in, what they can approve, and what they've done.</p></div>
    ${flash}
    <div class="card scroll"><table class="tbl"><thead><tr><th>Person</th><th>Role</th><th class="r">Can approve up to</th><th>Store</th><th class="r">Approved</th><th class="r">Sent up</th><th>Last sign-in</th>${t.can_manage ? "<th></th>" : ""}</tr></thead><tbody>
      ${t.people.map(u => `<tr style="${u.active ? "" : "opacity:.5"}"><td><div class="row" style="gap:10px;flex-wrap:nowrap"><div class="avatar">${esc(initials(u.name))}</div><div><b>${esc(u.name)}</b><div class="sub">${esc(u.email)}</div></div></div></td>
        <td>${esc(u.role)}${u.active ? "" : " · turned off"}</td><td class="r">${u.approve_limit ? money(u.approve_limit) : "<span class='muted'>Can't approve</span>"}</td><td>${esc(u.store || "All")}</td>
        <td class="r">${u.approved}</td><td class="r">${u.escalated}</td><td>${when(u.last_login) || "<span class='muted'>Never</span>"}</td>
        ${t.can_manage ? `<td>${u.email === ME.email ? "" : `<div class="row" style="flex-wrap:nowrap"><button class="btn sm" data-m="reset" data-id="${u.id}">New password</button><button class="btn sm" data-m="${u.active ? "deactivate" : "activate"}" data-id="${u.id}">${u.active ? "Turn off" : "Turn on"}</button></div>`}</td>` : ""}</tr>`).join("")}</tbody></table></div>
    ${t.can_manage ? `<div class="card pad"><h2>Add a person</h2><p class="muted" style="margin:4px 0 12px">They get a temporary password to sign in with, and choose their own the first time.</p>
      <form id="addp" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;align-items:end">
        <label class="f">Work email<input type="email" id="ae" required></label><label class="f">Name<input type="text" id="an" required></label>
        <label class="f">Role<select id="ar">${roles}</select></label><label class="f">Store code<input type="text" id="as" placeholder="for store managers"></label>
        <button class="btn primary" type="submit">Add</button></form><div class="err" id="aerr" style="margin-top:8px"></div></div>` : ""}`);
  const show = (r) => team(`<div class="banner warn"><div><b>Temporary password for ${esc(r.email)}:</b> <code style="font-size:17px;margin-left:6px">${esc(r.temporary_password)}</code>
    <div class="small muted" style="margin-top:6px">Shown only once. Send it in a different message from the app's link, so one leaked message isn't enough to sign in.</div></div></div>`);
  on("[data-m]", "click", async (e) => { const b = e.currentTarget;
    try { const r = await post(`/api/team/${b.dataset.id}/${b.dataset.m}`); if (r.temporary_password) show(r); else { toast("Saved"); team(); } } catch (x) { toast(x.message); } });
  const f = $("#addp");
  if (f) f.onsubmit = async (e) => { e.preventDefault();
    try { show(await post("/api/team", { email: $("#ae").value, name: $("#an").value, role: $("#ar").value, store: $("#as").value })); } catch (x) { $("#aerr").textContent = x.message; } };
}

// ---------- files and builds ----------
async function dataView() {
  loading("data");
  const d = await api("/api/data");
  const running = d.jobs.some(j => ["queued", "running"].includes(j.status));
  const JOB = { queued: "Waiting", running: "Running", done: "Done", failed: "Failed" };
  shell("data", `<div class="spread"><div style="flex:1 1 520px"><div class="kicker">Team and data</div><h1>Files and builds</h1>
      <p class="lead">Upload ${esc(ME.company)}'s Excel files, then run a build. The build checks every file, rebuilds the numbers and writes today's plays. Decisions already made are kept. A build also runs every night by itself.</p></div>
      <button class="btn primary" id="build" ${running ? "disabled" : ""}>${running ? "Build running…" : "Run a build now"}</button></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>File</th><th>Columns it needs</th><th>Last upload</th><th></th></tr></thead><tbody>
      ${d.files.map(f => `<tr><td><b>${esc(f.file)}</b>${f.present ? "" : `<div class="err">Missing</div>`}</td><td class="muted small" style="max-width:380px">${f.columns.map(esc).join(", ")}</td>
        <td>${f.uploaded_at ? `${when(f.uploaded_at)}<div class="sub">${esc(f.uploaded_by)} · ${num((f.bytes || 0) / 1e6, 1)} MB</div>` : "–"}</td>
        <td><label class="btn sm" style="cursor:pointer">Replace<input type="file" accept=".xlsx" data-up="${esc(f.file)}" hidden></label></td></tr>`).join("")}</tbody></table></div>
    <p class="small muted">Files must be named as above, ${d.max_mb} MB at most. The app keeps showing the last good numbers while a build runs.</p>
    <div class="card scroll"><div class="cardhead"><h2>Recent builds</h2></div><table class="tbl"><thead><tr><th>When</th><th>Why</th><th>By</th><th>Status</th><th class="r">Took</th><th></th></tr></thead><tbody>
      ${d.jobs.map(j => `<tr><td>${when(j.created_at)}</td><td>${esc(j.reason)}</td><td>${esc(j.requested_name || "")}</td><td><span class="chip s-${j.status}">${JOB[j.status]}</span></td>
        <td class="r">${j.finished_at && j.started_at ? `${Math.round((new Date(j.finished_at) - new Date(j.started_at)) / 1000)}s` : ""}</td><td>${j.log ? `<button class="btn sm" data-log="${j.id}">Log</button>` : ""}</td></tr>
        <tr id="log-${j.id}" hidden><td colspan="6"><pre>${esc(j.log || "")}</pre></td></tr>`).join("") || `<tr><td colspan="6">No builds yet.</td></tr>`}</tbody></table></div>`);
  on("[data-log]", "click", (e) => { const r = $(`#log-${e.currentTarget.dataset.log}`); r.hidden = !r.hidden; });
  on("[data-up]", "change", async (e) => {
    const inp = e.target, file = inp.files[0]; if (!file) return;
    if (file.name.toLowerCase() !== inp.dataset.up) { toast(`Rename it to ${inp.dataset.up} first`); return; }
    const fd = new FormData(); fd.append("file", file);
    try { toast("Uploading…"); await api("/api/data/upload", { method: "POST", body: fd }); toast("Uploaded. Run a build to use it."); dataView(); } catch (x) { toast(x.message); }
  });
  $("#build").onclick = async () => { try { await post("/api/data/build"); toast("Build queued"); dataView(); } catch (x) { toast(x.message); } };
  if (running) setTimeout(() => { if (location.hash.startsWith("#/data")) api("/api/me").then(m => { ME = m; dataView(); }); }, 4000);
}

// ---------- activity ----------
async function activity() {
  loading("activity");
  const a = await api("/api/audit");
  shell("activity", `<div><div class="kicker">Team and data</div><h1>${can("view_all_audit") ? "Activity log" : "My activity"}</h1>
      <p class="lead">Every decision, every refused attempt, every upload and sign-in problem, with who and when. Nothing here can be edited.</p></div>
    <div class="card scroll"><table class="tbl"><thead><tr><th>When</th><th>Who</th><th>What</th><th>Play</th><th>Detail</th></tr></thead><tbody>
      ${a.map(x => `<tr><td class="nowrap">${when(x.logged_at)}</td><td><b>${esc(x.user_name)}</b><div class="sub">${esc(x.role)}</div></td>
        <td><span class="chip ${x.action.startsWith("refused") || x.action.includes("failed") ? "s-rejected" : x.action === "approve" ? "s-approved" : "s-proposed"}">${esc(x.action.replace(/_/g, " "))}</span></td>
        <td>${x.play_id ? `<a href="#/play/${x.play_id}">${esc(x.play_title || x.play_id)}</a>` : ""}</td><td class="muted">${esc(x.detail || "")}</td></tr>`).join("") || `<tr><td colspan="5">Nothing yet.</td></tr>`}</tbody></table></div>`);
}

// ---------- router ----------
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-href]");
  if (el && !e.target.closest("a,button,input,label")) location.hash = el.dataset.href;
});
async function render() {
  if (!ME) { try { ME = await api("/api/me"); } catch { return loginView(); } }
  if (ME.must_change_password) return passwordView();
  const [route, arg] = (location.hash.replace(/^#\//, "") || home()).split("/").map(decodeURIComponent);
  if (ME.role === "store_manager") return ({ crew: crewStore, compass: compassStore }[APP] || store)().catch(x => shell("store", `<div class="phone"><div class="card pad err">${esc(x.message)}</div></div>`));
  const views = { today, approvals, routine, play: () => playDetail(arg), network: () => network(), products: () => arg ? productDetail(arg) : products(),
    orders, results, whatif: () => arg ? whatifItem(arg === "one" ? null : arg) : whatif(), rules, forecast: () => forecastReview(), suppliers: () => suppliers(arg), promotions: () => promotions(), health, eido,
    tasks: tasksView, team: () => team(), data: dataView, activity,
    crew: crewToday, "crew-coverage": () => crewCoverage(), "crew-roster": () => crewRoster(arg), "crew-decision": () => crewDecision(arg),
    "crew-people": crewPeople, "crew-whatif": crewWhatif, "crew-rules": crewRules,
    compass: compassToday, "compass-plan": () => compassPlan(arg), "compass-map": () => compassMap(arg), "compass-stores": () => compassStores(arg),
    "compass-groups": compassGroups, "compass-builder": () => compassBuilder(arg), "compass-results": compassResults, "compass-rules": compassRules };
  if (!["data", "team", "activity"].includes(route) && !ME.has_data) return noData();
  // each app keeps to its own screens; the team, files and activity pages are in both
  const shared = ["team", "data", "activity"].includes(route);
  const appOf = route.startsWith("crew") ? "crew" : route.startsWith("compass") ? "compass" : "pitot";
  if (!shared && appOf !== APP) { location.replace(`#/${home()}`); return; }
  if (ME.role === "manager" && COUNTS.approvals === undefined) api("/api/plays?view=approvals").then(p => { COUNTS.approvals = p.length || null; }).catch(() => { });
  try { await (views[route] || views[home()])(); }
  catch (x) { if (ME) shell(route, `<div class="card pad"><h2>Couldn't load this page</h2><p class="err" style="margin-top:6px">${esc(x.message)}</p></div>`); }
}
window.addEventListener("hashchange", render);
render();

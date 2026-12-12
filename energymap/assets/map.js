export default function ({ parentElement: root, data, setTriggerValue }) {
  const { frames, regions, title, unit } = data;
  const $ = selector => root.querySelector(selector);
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [attr, value] of Object.entries(attrs)) node.setAttribute(attr, value);
    return node;
  };
  const format = new Intl.NumberFormat("fr-FR", {
    maximumFractionDigits: 1,
    minimumFractionDigits: unit === "%" ? 1 : 0,
    useGrouping: "always"
  });
  const fmt = value => value === null ? "—" : format.format(value);
  const map = $("#france"), slider = $("#hour"), play = $("#play");
  map.setAttribute("aria-label", title + " des douze régions le " + data.day);
  const last = frames.length - 1;
  const span = Math.max(1, last);
  let index = data.latest ? last : Math.max(0, frames.findIndex(f => f.hour === "14:00"));
  let timer = null;
  let paused = false;
  let hovered = null;
  const parts = new Map();

  // Le domaine est calculé une seule fois pour les 12 régions et toute la journée.
  const values = frames.flatMap(f => Object.values(f.values)).filter(v => v !== null);
  const lo = values.length ? Math.min(0, ...values) : 0;
  const hi = values.length ? Math.max(...values) : 0;
  const colors = ["#d8f3e9", "#8edec9", "#38bcab", "#108786", "#125f73", "#123853"];
  const rgb = colors.map(c => c.match(/\w\w/g).map(x => parseInt(x, 16)));
  const level = v => (v - lo) / (hi - lo || 1);
  function color(value) {
    if (value === null) return "#dce3e6";
    const t = level(value) * (rgb.length - 1);
    const i = Math.min(Math.floor(t), rgb.length - 2);
    const pixels = rgb[i].map((c, j) => Math.round(c + (rgb[i+1][j] - c) * (t-i)));
    return "rgb(" + pixels.join(",") + ")";
  }
  $("#title").textContent = title;
  root.querySelectorAll(".unit").forEach(el => { el.textContent = unit; });
  $("#scope").textContent = unit === "%" ? "Ratio des 12 régions" : "Total des 12 régions";
  $("#min").textContent = fmt(lo);
  $("#max").textContent = fmt(hi) + " " + unit;
  $(".gradient").style.background = hi === lo ? color(lo) : "linear-gradient(90deg," + colors.join(",") + ")";
  $(".na").hidden = values.length === frames.length * regions.length;
  slider.max = last;
  slider.disabled = play.disabled = last === 0;
  $("#ticks").replaceChildren();
  frames.forEach((frame, i) => {
    if (i === 0 || i === last || (["06:00", "12:00", "18:00"].includes(frame.hour) && last - i > span / 10)) {
      const tick = make("span", "", frame.hour);
      tick.style.left = (100*i/span) + "%";
      $("#ticks").append(tick);
    }
  });

  // La mini-courbe est interrompue en cas d'observation absente.
  const totals = frames.map(f => f.total).filter(x => x !== null);
  const low = Math.min(...totals), high = Math.max(...totals);
  const x = i => 5 + 136 * i / span;
  const y = i => high === low ? 30 : 52 - 43 * (frames[i].total - low) / (high - low);
  const curves = $("#curves");
  curves.replaceChildren();
  for (let start = 0; start <= last; start++) {
    if (frames[start].total === null) continue;
    let end = start, d = "M" + x(start) + "," + y(start);
    while (end < last && frames[end+1].total !== null) {
      end++;
      d += " L" + x(end) + "," + y(end);
    }
    curves.append(svg("path", {d: d + " V60 H" + x(start) + " Z", fill: "url(#fill)"}));
    curves.append(svg("path", {d, fill: "none", stroke: "#61e1c5", "stroke-width": 2.2, "stroke-linejoin": "round"}));
    start = end;
  }

  function highlight(code) {
    hovered = code;
    for (const [id, part] of parts) {
      part.path.classList.toggle("active", code === id);
      part.row.classList.toggle("active", code === id);
    }
    if (code === null) $("#tooltip").hidden = true;
  }
  function tooltip(event, region) {
    const tip = $("#tooltip"), box = $(".geography").getBoundingClientRect();
    tip.textContent = parts.get(region.code).row.title;
    tip.hidden = false;
    tip.style.left = Math.max(0, Math.min(event.clientX - box.left + 12, box.width - tip.offsetWidth)) + "px";
    tip.style.top = Math.max(0, event.clientY - box.top - 43) + "px";
  }

  map.replaceChildren();
  $("#list").replaceChildren();
  for (const region of regions) {
    const { code, name, path: d, anchor } = region;
    const path = svg("path", { d, role: "button", "data-code": code, tabindex: 0 });
    const label = svg("text", { x: anchor[0], y: anchor[1] });
    const row = make("button", "row");
    const rank = make("span", "rank");
    const value = make("b", "");
    const bar = make("span", "bar"), fill = make("i", "");
    bar.append(fill);
    row.append(rank, make("span", "name", name), bar, value);
    const open = () => setTriggerValue("region", code);
    row.onclick = path.onclick = open;
    path.onkeydown = e => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    };
    for (const item of [path, row]) {
      item.onpointerenter = item.onfocus = () => highlight(code);
      item.onpointerleave = item.onblur = () => highlight(null);
    }
    path.onpointermove = e => tooltip(e, region);
    parts.set(code, { path, label, row, rank, fill, value });
    map.append(path);
    $("#list").append(row);
  }
  const bounds = map.getBBox();
  map.setAttribute("viewBox", [bounds.x-15, bounds.y-18, bounds.width+30, bounds.height+36].join(" "));
  for (const {label} of parts.values()) map.append(label);

  function show(i) {
    index = i;
    const frame = frames[i];
    $("#time").textContent = frame.hour;
    $("#total").textContent = fmt(frame.total);
    $("#prev").disabled = i === 0;
    $("#next").disabled = i === last;
    slider.value = i;
    slider.setAttribute("aria-valuetext", frame.hour);
    slider.style.setProperty("--progress", (i*100/span) + "%");
    $("#point").setAttribute("visibility", frame.total === null ? "hidden" : "visible");
    $("#point").setAttribute("cx", x(i));
    $("#point").setAttribute("cy", y(i));
    const sorted = [...regions].sort((a,b) =>
      (frame.values[b.code] ?? -Infinity) - (frame.values[a.code] ?? -Infinity));
    sorted.forEach(({code, name}, j) => {
      const v = frame.values[code];
      const { path, label, row, rank, fill, value } = parts.get(code);
      path.setAttribute("fill", color(v));
      label.setAttribute("fill", v !== null && level(v) > .54 ? "white" : "#103844");
      label.textContent = value.textContent = fmt(v);
      row.title = name + " · " + (v === null ? "Indisponible" : fmt(v) + " " + unit);
      path.setAttribute("aria-label", row.title);
      row.style.order = j;
      rank.textContent = v === null ? "–" : String(j + 1).padStart(2,"0");
      fill.style.width = (v === null ? 0 : 100 * level(v)) + "%";
      fill.style.background = color(v);
      if (hovered === code) $("#tooltip").textContent = row.title;
    });
  }
  function stop(resume) {
    clearInterval(timer);
    timer = null;
    paused = resume;
    $("#play span").textContent = paused ? "Reprendre" : "Rejouer la journée";
    $("#play path").setAttribute("d", "M5 3 V17 L17 10Z");
  }
  play.onclick = () => {
    if (timer !== null) { stop(true); return; }
    if (!paused) show(0);
    $("#play span").textContent = "Pause";
    $("#play path").setAttribute("d", "M4 3 H8 V17 H4Z M12 3 H16 V17 H12Z");
    timer = setInterval(() => {
      show(index + 1);
      if (index === last) stop(false);
    }, 480);
  };
  function seek(i) { stop(false); show(i); }
  slider.oninput = () => seek(Number(slider.value));
  $("#prev").onclick = () => seek(index - 1);
  $("#next").onclick = () => seek(index + 1);
  stop(false);
  show(index);
  return () => clearInterval(timer);
}

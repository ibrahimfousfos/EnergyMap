export default function ({ parentElement: root, data, setTriggerValue }) {
  const { frames, regions, title, unit, cities } = data;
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
    maximumFractionDigits: unit === "mm" ? 2 : 1,
    minimumFractionDigits: unit === "mm" ? 2 : ["%", "°C", "km/h"].includes(unit) ? 1 : 0,
    useGrouping: "always"
  });
  const fmt = value => value === null ? "—" : format.format(value);
  const map = $("#france"), slider = $("#hour"), play = $("#play");
  map.setAttribute("aria-label", title + (cities ? " des douze villes le " : " des douze régions le ") + data.day);
  $("#prev").setAttribute("aria-label", cities ? "Heure précédente" : "Demi-heure précédente");
  $("#next").setAttribute("aria-label", cities ? "Heure suivante" : "Demi-heure suivante");
  const last = frames.length - 1;
  const span = Math.max(1, last);
  let index = data.latest ? last : Math.max(0, frames.findIndex(f => f.hour === "14:00"));
  let timer = null;
  let paused = false;
  let hovered = null;
  const parts = new Map();

  // Le domaine est calculé une seule fois pour les 12 régions et toute la journée.
  const values = frames.flatMap(f => Object.values(f.values)).filter(v => v !== null);
  const lo = values.length ? (unit === "°C" ? Math.min(...values) : Math.min(0, ...values)) : 0;
  const hi = data.coverage ? Math.max(100, ...values) : values.length ? Math.max(...values) : 0;
  const palettes = {
    "°C": ["#315fa4", "#70b5d7", "#d4e9e9", "#ffdf97", "#ed8853", "#ac3746"],
    "km/h": ["#e6f4f3", "#96d9d5", "#48b2cb", "#3775af", "#3f4086"],
    "W/m²": ["#fff4d8", "#fbd576", "#f4a037", "#dc6227", "#9d3323"],
    "mm": ["#ecf5fb", "#a9d8f4", "#4dabe0", "#316cb9", "#293a87"]
  };
  const colors = data.deficit ? ["#fff4ef", "#f7b7ad", "#e97f79", "#ce5960", "#982644"] :
    data.coverage ? ["#c56124", "#ffdfac", "#96e3ca", "#0c8981", "#123853"] :
    palettes[unit] ?? ["#d8f3e9", "#8edec9", "#38bcab", "#108786", "#125f73", "#123853"];
  const rgb = colors.map(c => c.match(/\w\w/g).map(x => parseInt(x, 16)));
  const level = v => (v - lo) / (hi - lo || 1);
  function color(value) {
    if (value === null) return [220, 227, 230];
    // Changer de teinte au seuil de couverture, même si le maximum varie selon la date.
    const t = data.coverage
      ? (value < 100 ? (value - lo) / (100 - lo) : 2 + 2 * (value - 100) / (hi - 100 || 1))
      : level(value) * (rgb.length - 1);
    const i = Math.min(Math.floor(t), rgb.length - 2);
    return rgb[i].map((c, j) => Math.round(c + (rgb[i+1][j] - c) * (t-i)));
  }
  $("#title").textContent = title;
  root.querySelectorAll(".unit").forEach(el => { el.textContent = unit; });
  $("#scope").textContent = data.deficit ? "Somme des déficits locaux" :
    data.coverage ? "Couverture des 12 régions" : cities ? "Moyenne des 12 villes" :
    unit === "%" ? "Ratio des 12 régions" : "Total des 12 régions";
  $("#spark").setAttribute("aria-label", cities ? "Moyenne des 12 villes sur la journée" : "Évolution sur la journée");
  $(".ranking strong").textContent = cities ? "Classement des villes" : "Classement régional";
  $("#min").textContent = fmt(lo);
  $("#max").textContent = fmt(hi) + " " + unit;
  const stops = colors.slice();
  if (data.coverage) {
    stops[1] += " " + 100 * level(100) + "%";
    stops[2] += " " + 100 * level(100) + "%";
  }
  $(".gradient").style.background = hi === lo ? colors[0] : "linear-gradient(90deg," + stops.join(",") + ")";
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
    row.append(rank, make("span", "name", cities?.[code] ?? name), bar, value);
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
      const [r, g, b] = color(v);
      const shade = "rgb(" + [r, g, b].join(",") + ")";
      path.setAttribute("fill", shade);
      const dark = (0.299*r + 0.587*g + 0.114*b) < 132;
      label.setAttribute("fill", dark ? "white" : "#103844");
      label.textContent = value.textContent = fmt(v);
      const place = cities ? cities[code] + " (" + name + ")" : name;
      row.title = place + " · " + (v === null ? "Indisponible" : fmt(v) + " " + unit);
      path.setAttribute("aria-label", row.title);
      row.style.order = j;
      rank.textContent = v === null ? "–" : String(j + 1).padStart(2,"0");
      fill.style.width = (v === null ? 0 : 100 * level(v)) + "%";
      fill.style.background = shade;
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

export default function ({parentElement: root, data, setTriggerValue}) {
  const $ = selector => root.querySelector(selector);
  const input = $("#date"), picker = $("#picker"), months = $("#mois"), years = $("#annee");
  const fmt = new Intl.DateTimeFormat("fr-FR", {dateStyle: "short"});
  const fromISO = s => new Date(s + "T12:00:00");
  const iso = day => fmt.format(day).split("/").reverse().join("-");
  const current = fromISO(data.date), first = fromISO(data.min), today = fromISO(data.max);
  let page = new Date(current.getFullYear(), current.getMonth(), 1);
  input.value = fmt.format(current);
  months.replaceChildren();
  years.replaceChildren();
  for (let m = 0; m < 12; m++) {
    const label = new Date(2000, m, 1).toLocaleDateString("fr-FR", {month:"long"});
    months.add(new Option(label[0].toUpperCase() + label.slice(1), m));
  }
  for (let y=today.getFullYear(); y>=first.getFullYear(); y--) years.add(new Option(y, y));

  function choose(day) {
    if (picker.matches(":popover-open")) picker.hidePopover();
    input.value = fmt.format(day);
    if (iso(day) !== data.date) setTriggerValue("selected", iso(day));
  }
  input.onchange = () => {
    const [d, m, y] = input.value.split("/").map(Number);
    const day = new Date(y, m-1, d);
    if (day.getDate() === d && day.getMonth() === m-1 && iso(day) >= data.min && iso(day) <= data.max) choose(day);
    else input.value = fmt.format(current);
  };
  input.onkeydown = e => {
    if (e.key === "Escape") input.value = fmt.format(current);
    if (e.key === "Enter") input.blur();
    if (e.key === "ArrowDown") picker.showPopover();
  };
  $(".today").onclick = () => choose(today);

  function render() {
    const minMonth = new Date(first.getFullYear(), first.getMonth(), 1);
    const maxMonth = new Date(today.getFullYear(), today.getMonth(), 1);
    page = new Date(Math.min(maxMonth, Math.max(minMonth, page)));
    const year = page.getFullYear(), month = page.getMonth();
    years.value = year;
    months.value = month;
    for (const opt of months.options) {
      const dt = new Date(year, Number(opt.value), 1);
      opt.disabled = dt < minMonth || dt > maxMonth;
    }
    $("#prev").disabled = page <= minMonth;
    $("#next").disabled = page >= maxMonth;
    const grid = $(".days");
    grid.replaceChildren();
    const length = new Date(year, month + 1, 0).getDate();
    for (let i=1; i<=length; i++) {
      const day = new Date(year, month, i), value = iso(day);
      const button = document.createElement("button");
      button.textContent = i;
      button.disabled = value < data.min || value > data.max;
      button.setAttribute("aria-label", day.toLocaleDateString("fr-FR", {dateStyle:"long"}));
      button.setAttribute("aria-pressed", value === data.date);
      if (i === 1) button.style.gridColumnStart = 1 + (day.getDay() + 6) % 7;
      button.onclick = () => choose(day);
      grid.append(button);
    }
    const field = $(".field").getBoundingClientRect();
    picker.style.left = Math.max(4, Math.min(field.left, innerWidth - picker.offsetWidth - 8)) + "px";
    const below = field.bottom + 5, above = field.top - picker.offsetHeight - 5;
    picker.style.top = (below + picker.offsetHeight > innerHeight && above > 0 ? above : below) + "px";
  }
  picker.ontoggle = e => { if (e.newState === "open") render(); };
  months.onchange = years.onchange = () => { page = new Date(+years.value, +months.value, 1); render(); };
  $("#prev").onclick = () => { page.setMonth(page.getMonth()-1); render(); };
  $("#next").onclick = () => { page.setMonth(page.getMonth()+1); render(); };
}

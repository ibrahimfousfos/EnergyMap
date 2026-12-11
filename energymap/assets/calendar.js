export default function ({parentElement: root, data, setTriggerValue}) {
  const $ = selector => root.querySelector(selector);
  const input = $("#date"), picker = $("#picker"), months = $("select");
  const fmt = new Intl.DateTimeFormat("fr-FR", {dateStyle: "short"});
  const current = new Date(data.date + "T12:00:00");
  let month = current.getMonth();
  input.value = fmt.format(current);
  months.replaceChildren();
  for (let m = 0; m < 12; m++) {
    const label = new Date(2025, m, 1).toLocaleDateString("fr-FR", {month:"long", year:"numeric"});
    months.add(new Option(label[0].toUpperCase() + label.slice(1), m));
  }

  function choose(day) {
    if (picker.matches(":popover-open")) picker.hidePopover();
    input.value = fmt.format(day);
    const value = input.value.split("/").reverse().join("-");
    if (value !== data.date) setTriggerValue("selected", value);
  }
  input.onchange = () => {
    const [d, m, y] = input.value.split("/").map(Number);
    const day = new Date(y, m-1, d);
    if (y === 2025 && day.getDate() === d && day.getMonth() === m-1) choose(day);
    else input.value = fmt.format(current);
  };
  input.onkeydown = e => {
    if (e.key === "Escape") input.value = fmt.format(current);
    if (e.key === "Enter") input.blur();
    if (e.key === "ArrowDown") picker.showPopover();
  };

  function render() {
    months.value = month;
    $("#prev").disabled = month === 0;
    $("#next").disabled = month === 11;
    const grid = $(".days");
    grid.replaceChildren();
    const length = new Date(2025, month + 1, 0).getDate();
    for (let i = 1; i <= length; i++) {
      const day = new Date(2025, month, i);
      const button = document.createElement("button");
      button.textContent = i;
      button.setAttribute("aria-label", day.toLocaleDateString("fr-FR", {dateStyle:"long"}));
      button.setAttribute("aria-pressed", fmt.format(day) === fmt.format(current));
      if (i === 1) button.style.gridColumnStart = 1 + (day.getDay() + 6) % 7;
      button.onclick = () => choose(day);
      grid.append(button);
    }
    const field = $(".field").getBoundingClientRect();
    picker.style.left = Math.max(4, Math.min(field.left, innerWidth - picker.offsetWidth - 8)) + "px";
    const below = field.bottom + 5;
    const above = field.top - picker.offsetHeight - 5;
    picker.style.top = (below + picker.offsetHeight > innerHeight && above > 0 ? above : below) + "px";
  }
  picker.ontoggle = e => { if (e.newState === "open") render(); };
  months.onchange = () => { month = Number(months.value); render(); };
  $("#prev").onclick = () => { month--; render(); };
  $("#next").onclick = () => { month++; render(); };
}

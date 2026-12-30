// The value under the pointer or the keyboard focus. Every value is also in the table below it.
const tip = document.getElementById("tip");
function show(mark) {
  const box = mark.getBoundingClientRect();
  tip.replaceChildren();
  const value = document.createElement("b");
  value.textContent = mark.dataset.value;
  tip.append(value, mark.dataset.day);
  tip.style.display = "block";
  const left = box.left + box.width / 2 - tip.offsetWidth / 2;
  tip.style.left = Math.max(4, Math.min(left, innerWidth - tip.offsetWidth - 4)) + "px";
  tip.style.top = Math.max(4, box.top - tip.offsetHeight - 6) + "px";
}
const hide = () => { tip.style.display = "none"; };
for (const mark of document.querySelectorAll(".hit")) {
  mark.addEventListener("pointerenter", () => show(mark));
  mark.addEventListener("focus", () => show(mark));
  mark.addEventListener("pointerleave", hide);
  mark.addEventListener("blur", hide);
}
// A page that nobody renews must not look like today's.
const days = (Date.now() - Date.parse(document.body.dataset.written)) / 86400000;
if (days > 4) {
  const old = document.getElementById("old");
  old.textContent = `This page was written ${Math.floor(days)} days ago. The daily run may have stopped.`;
  old.hidden = false;
}

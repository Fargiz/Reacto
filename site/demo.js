// The try-it chat on the front page. Nothing typed here leaves the browser.
const log = document.getElementById("log"), form = document.querySelector("#demo form"), box = document.getElementById("msg");
const picks = [...document.querySelectorAll(".pick button")];
const chosen = () => picks.filter(b => b.getAttribute("aria-pressed") === "true");
for (const b of picks) b.addEventListener("click", () => {
  const on = b.getAttribute("aria-pressed") === "true";
  if (!on && chosen().length === 3) chosen()[0].setAttribute("aria-pressed", "false");  // up to 3, like the bot
  b.setAttribute("aria-pressed", String(!on));
});
const make = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
form.addEventListener("submit", event => {
  event.preventDefault();
  const text = box.value.trim();
  if (!text) return box.focus();
  const row = document.createElement("li"), body = document.createElement("div"), who = make("em", "Y"), re = make("span", "");
  who.className = "y"; re.className = "re";
  body.append(make("b", "You"), make("p", text), re);
  row.append(who, body);
  log.append(row);
  while (log.children.length > 3) log.firstElementChild.remove();
  box.value = "";
  chosen().forEach((b, i) => setTimeout(() => { const s = make("span", b.textContent + " 1"); s.className = "r new"; re.append(s); }, 450 + i * 350));
});

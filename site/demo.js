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

// Tap a command to copy it.
const commands = document.querySelectorAll(".cmds dt code");
const said = Object.assign(make("p", "Tap a command to copy it."), { className: "tip" });
said.setAttribute("aria-live", "polite");
document.querySelector(".cmds h2").after(said);
async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* older browsers: below */ }
  const area = Object.assign(make("textarea", text), { className: "hide", readOnly: true });
  document.body.append(area); area.select();
  const ok = document.execCommand("copy"); area.remove(); return ok;
}
for (const code of commands) {
  const text = code.textContent, button = make("button", ""), label = make("span", text);
  button.type = "button"; button.className = "copy"; button.setAttribute("aria-label", "Copy " + text);
  button.append(label);
  button.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2.500"/><path d="M15 9V6.500A2.500 2.500 0 0 0 12.500 4h-6A2.500 2.500 0 0 0 4 6.500v6A2.500 2.500 0 0 0 6.500 15H9"/></svg>');
  let timer;
  button.addEventListener("click", async () => {
    const ok = await copy(text);
    label.textContent = ok ? "Copied" : text;
    said.textContent = ok ? text + " is copied. Paste it in Discord." : "Copying didn't work here. Type " + text + " in Discord.";
    button.classList.toggle("done", ok);
    clearTimeout(timer);
    timer = setTimeout(() => { label.textContent = text; button.classList.remove("done"); }, 1600);
  });
  code.replaceWith(button);
}

// Camada de layout: abas da sessão, menu da conta e modo escuro. Não altera a lógica do app.js.
(() => {
  const root = document.documentElement;
  const toggle = document.getElementById("theme-toggle");
  const syncTheme = () => { toggle.textContent = root.dataset.theme === "escuro" ? "☀️" : "🌙"; };
  toggle.addEventListener("click", () => {
    const dark = root.dataset.theme !== "escuro";
    if (dark) root.dataset.theme = "escuro"; else delete root.dataset.theme;
    try { localStorage.setItem("tema", dark ? "escuro" : "claro"); } catch {}
    syncTheme();
  });
  syncTheme();

  const menu = document.getElementById("user-menu");
  const menuList = menu.querySelector(".user-menu-list");
  const syncMenu = () => {
    const hide = ![...menuList.children].some((el) => !el.hidden);
    if (menu.hidden !== hide) menu.hidden = hide;
  };
  new MutationObserver(syncMenu).observe(menuList, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
  syncMenu();
  document.addEventListener("click", (e) => {
    if (!menu.contains(e.target) || e.target.closest(".user-menu-list a, .user-menu-list button")) menu.open = false;
  });

  const lesson = document.querySelector(".lesson");
  const player = document.getElementById("player-panel");
  if (!lesson || !player) return;
  const tabs = [["ouvir", "Ouvir"], ["ler", "Ler"], ["questoes", "Questões"], ["reforco", "Reforço"]];
  const bar = document.createElement("div");
  bar.className = "lesson-tabs";
  bar.setAttribute("role", "tablist");
  bar.setAttribute("aria-label", "Partes da sessão");
  const select = (id) => {
    lesson.dataset.tab = id;
    bar.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === id)));
    if (id === "ler") document.getElementById("transcript-panel").open = true;
    if (id === "reforco") document.getElementById("reinforcement-panel").open = true;
  };
  for (const [id, label] of tabs) {
    const b = document.createElement("button");
    b.type = "button"; b.dataset.tab = id; b.textContent = label; b.setAttribute("role", "tab");
    b.addEventListener("click", () => select(id));
    bar.append(b);
  }
  player.before(bar);
  select("ouvir");
  // Ao trocar de sessão, volta para "Ouvir"; links para as questões abrem a aba certa.
  document.getElementById("lessons")?.addEventListener("click", () => select("ouvir"));
  document.getElementById("topics")?.addEventListener("click", () => select("ouvir"));
  document.getElementById("quiz-open-full")?.addEventListener("click", () => select("questoes"));
})();

// Home page. The chat box: Enter sends, Shift+Enter adds a line, and a suggestion fills the
// box so the person sees a complete request before sending it. Without this script the box
// is a plain form and each suggestion a link that sends its request.
const chat = document.querySelector("form.chat");
if (chat) {
  const input = chat.querySelector("textarea");
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (input.value.trim()) chat.requestSubmit();
    }
  });
  for (const chip of chat.querySelectorAll("a[data-ask]")) {
    chip.addEventListener("click", (e) => {
      e.preventDefault();
      input.value = chip.dataset.ask;
      input.style.height = "auto";
      input.style.height = `${input.scrollHeight + 2}px`;
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    });
  }
}

// The model menu, shown only when the server offers more than one model (GET /models). The
// choice is kept in localStorage ("heipy.model"), where the Playground reads it for the
// requests that call the model.
const pick = document.getElementById("model-pick");
if (pick) {
  const select = pick.querySelector("select");
  fetch("/models")
    .then((res) => (res.ok ? res.json() : null))
    .then((models) => {
      if (!models || models.choices.length < 2) return;
      let saved = null;
      try {
        saved = localStorage.getItem("heipy.model");
      } catch {
        /* storage blocked: the default model is used */
      }
      const current = models.choices.some((c) => c.id === saved) ? saved : models.default;
      for (const c of models.choices) {
        const option = document.createElement("option");
        option.value = c.id;
        option.textContent = c.label;
        option.selected = c.id === current;
        select.append(option);
      }
      select.addEventListener("change", () => {
        try {
          if (select.value === models.default) localStorage.removeItem("heipy.model");
          else localStorage.setItem("heipy.model", select.value);
        } catch {
          /* storage blocked */
        }
      });
      pick.hidden = false;
    })
    .catch(() => {});
}

// The examples slider: arrows. Without them the list still scrolls.
const list = document.querySelector(".ex-grid");
const nav = document.querySelector(".ex-nav");

if (list && nav) {
  const prev = nav.querySelector(".ex-prev");
  const next = nav.querySelector(".ex-next");
  const step = () => {
    const card = list.querySelector("li");
    return card ? (card.getBoundingClientRect().width + 20) * Math.max(1, Math.floor(list.clientWidth / card.getBoundingClientRect().width)) : list.clientWidth;
  };
  const update = () => {
    const max = list.scrollWidth - list.clientWidth - 2;
    nav.hidden = max <= 0;
    prev.disabled = list.scrollLeft <= 2;
    next.disabled = list.scrollLeft >= max;
  };
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  const go = (dir) => list.scrollBy({ left: dir * step(), behavior: reduce.matches ? "auto" : "smooth" });
  prev.addEventListener("click", () => go(-1));
  next.addEventListener("click", () => go(1));
  list.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
  update();
}

// Home page: filter the calculator list as you type. The list works without it.
const box = document.querySelector(".filter");
const input = document.getElementById("filter-input");
const none = document.getElementById("filter-none");
const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

if (box && input) {
  box.hidden = false;
  const items = [...document.querySelectorAll(".picks > li")].map((li) => ({ li, text: fold(li.textContent) }));
  input.addEventListener("input", () => {
    const words = fold(input.value).split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const { li, text } of items) {
      const hit = words.every((w) => text.includes(w));
      li.hidden = !hit;
      if (hit) shown += 1;
    }
    for (const el of document.querySelectorAll(".group, .audience")) {
      el.hidden = !el.querySelector(".picks > li:not([hidden])");
    }
    none.hidden = shown > 0;
  });
}

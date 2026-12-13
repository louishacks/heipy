// Home page: arrows for the examples slider. Without it the list still scrolls.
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

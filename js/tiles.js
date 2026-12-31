// Glass tiles: adds the controls for carousels and indexes (css/tiles.css).

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const wide = matchMedia("(min-width: 56rem)"); // matches css/tiles.css

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

const titleOf = (tile) => tile.querySelector("h2, h3").textContent;

function setCurrent(items, index) {
  items.forEach((item, i) => {
    if (i === index) item.setAttribute("aria-current", "true");
    else item.removeAttribute("aria-current");
  });
}

// Text too long for its tile scrolls: say when there is more, and let the
// keyboard reach it.
function scrollable(text, label) {
  const update = () => {
    const hidden = text.scrollHeight - text.clientHeight;
    text.classList.toggle("has-more", hidden - text.scrollTop > 2);
    if (hidden > 2) {
      text.tabIndex = 0;
      text.role = "group";
      text.ariaLabel = label;
    } else {
      for (const name of ["tabindex", "role", "aria-label"]) text.removeAttribute(name);
    }
  };
  text.addEventListener("scroll", update, { passive: true });
  new ResizeObserver(update).observe(text);
  document.fonts.ready.then(update);
}

function carousel(root) {
  const track = root.querySelector(".tiles");
  const tiles = [...track.children];
  let current = -1;
  let target = null; // the tile being scrolled to by a button or key

  const back = element("button", { type: "button", className: "step back", ariaLabel: "Previous" });
  const forward = element("button", { type: "button", className: "step", ariaLabel: "Next" });
  const dots = tiles.map((tile) => element("button", { type: "button", ariaLabel: titleOf(tile) }));
  if (tiles.length > 1) root.append(element("div", { className: "controls" }, back, element("div", { className: "dots" }, ...dots), forward));

  const offCentre = (tile) => {
    const a = tile.getBoundingClientRect(), b = track.getBoundingClientRect();
    return a.left + a.width / 2 - (b.left + b.width / 2);
  };
  const nearest = () => {
    const distances = tiles.map((tile) => Math.abs(offCentre(tile)));
    return distances.indexOf(Math.min(...distances));
  };
  const mark = (index) => {
    if (index === current) return;
    current = index;
    tiles.forEach((tile, i) => tile.classList.toggle("is-current", i === index));
    setCurrent(dots, index);
    back.setAttribute("aria-disabled", index === 0);
    forward.setAttribute("aria-disabled", index === tiles.length - 1);
  };
  const go = (index, behavior = reducedMotion.matches ? "instant" : "smooth") => {
    if (index < 0 || index >= tiles.length) return;
    target = index;
    mark(index);
    track.scrollTo({ left: tiles[index].offsetLeft - tiles[0].offsetLeft, behavior });
  };

  back.addEventListener("click", () => go(current - 1));
  forward.addEventListener("click", () => go(current + 1));
  dots.forEach((dot, i) => dot.addEventListener("click", () => go(i)));
  tiles.forEach((tile, i) => tile.addEventListener("click", () => i !== current && go(i)));
  track.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    go(current + step);
  });

  // Follow swipes, but not the tiles passed on the way to a target.
  track.addEventListener("scroll", () => {
    if (target === null) mark(nearest());
    else if (Math.abs(offCentre(tiles[target])) < 2) target = null;
  }, { passive: true });
  for (const type of ["pointerdown", "touchstart", "wheel"]) {
    track.addEventListener(type, () => { target = null; }, { passive: true });
  }
  new ResizeObserver(() => go(current, "instant")).observe(track);
  tiles.forEach((tile) => scrollable(tile.querySelector(".summary"), titleOf(tile)));

  mark(0);
  root.classList.add("is-live");
}

function index(root) {
  const track = root.querySelector(".tiles");
  const tiles = [...track.children];
  let current = 0;

  const links = tiles.map((tile) => element("button", { type: "button" },
    titleOf(tile), element("small", {}, tile.querySelector(".when").textContent)));
  const list = element("ul", { className: "index-list" }, ...links.map((link) => element("li", {}, link)));
  root.prepend(list);

  const headings = tiles.map((tile) => tile.querySelector("h2, h3"));
  const toggles = tiles.map((tile, i) => {
    const body = tile.querySelector(".tile-body");
    body.id = `${root.id}-${i + 1}`;
    const toggle = element("button", { type: "button", className: "toggle" }, titleOf(tile));
    toggle.setAttribute("aria-controls", body.id);
    return toggle;
  });

  const show = (i) => { // -1 closes every tile, on small screens only
    if (i >= 0) current = i;
    tiles.forEach((tile, k) => {
      tile.classList.toggle("is-current", k === i);
      toggles[k].setAttribute("aria-expanded", k === i);
    });
    setCurrent(links, i);
  };
  // Titles are buttons only while the tiles open and close.
  const arrange = () => {
    headings.forEach((heading, i) => heading.replaceChildren(wide.matches ? toggles[i].textContent : toggles[i]));
    show(current);
  };

  links.forEach((link, i) => link.addEventListener("click", () => show(i)));
  toggles.forEach((toggle, i) => toggle.addEventListener("click", () => {
    const before = toggle.getBoundingClientRect().top;
    show(tiles[i].classList.contains("is-current") ? -1 : i);
    // Closing a tile above moves the page, so keep the tapped title still.
    window.scrollBy({ top: toggle.getBoundingClientRect().top - before, behavior: "instant" });
  }));
  wide.addEventListener("change", arrange);

  arrange();
  root.classList.add("is-live");
}

document.querySelectorAll(".carousel").forEach(carousel);
document.querySelectorAll(".index").forEach(index);

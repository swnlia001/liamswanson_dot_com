// Widening the window swaps the burger for links, so close its panel.
matchMedia("(min-width: 64rem)").addEventListener("change", () => {
  const menu = document.getElementById("menu");
  if (menu.matches(":popover-open")) menu.hidePopover();
});

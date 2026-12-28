// Widening the window swaps the burger for links, so close its panel.
window.matchMedia('(min-width: 64rem)').addEventListener('change', function () {
  var menu = document.getElementById('menu');
  if (menu.matches(':popover-open')) menu.hidePopover();
});

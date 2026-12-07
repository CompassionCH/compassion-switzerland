Reorganizes the stat buttons of the partner form and makes the number of
visible buttons depend on the width available in the control panel.

- The most important buttons (communications, interaction resume,
  sponsorships, donations, letters) stay first.
- Buttons that are rarely useful are hidden when their counter is 0.
- Other buttons are moved at the end, so that they fall in the "More" menu.
- The core limit of buttons shown before the "More" menu is fixed per screen
  size. It is replaced by a limit computed from the width of the control
  panel, so that the breadcrumb is never squeezed (also with browser zoom).

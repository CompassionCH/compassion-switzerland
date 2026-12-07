import {
  onMounted,
  onWillRender,
  onWillUnmount,
  useRef,
  useState,
} from "@odoo/owl";
import { useBus, useService } from "@web/core/utils/hooks";
import { ButtonBox } from "@web/views/form/button_box/button_box";
import { SIZES } from "@web/core/ui/ui_service";
import { patch } from "@web/core/utils/patch";

// Average width of a stat button, in em (core sets a min-width of 7.5em, labels such as
// "Survival sponsorships" make most buttons wider).
const BUTTON_WIDTH_EM = 10;
// Minimum width kept for the breadcrumb when it shares the row of the button
// box (LG and above), in em.
const BREADCRUMB_EM = 20;
const MIN_SLOTS = 3;
const MAX_SLOTS = 10;
// Maximum number of slots, "More" included, for some screen sizes.
const MAX_SLOTS_BY_SIZE = { [SIZES.MD]: 6, [SIZES.XXL]: 6 };

/**
 * Core shows a fixed number of buttons per screen size before the "More"
 * menu (7 on MD, 4 on LG, 5 on XL, 8 on XXL). It ignores the real space, so
 * the breadcrumb ends up squeezed with a browser zoom or long labels. Here the
 * number of slots is computed from the width of the control panel.
 */
patch(ButtonBox.prototype, {
  setup() {
    this.adaptive = useState({ slots: 0 });
    // OWL runs the last registered onWillRender callback first. This one is
    // registered before the core setup so that it runs after the core split of
    // the buttons, and overrides it.
    onWillRender(() => {
      if (this.adaptive.slots) {
        this.splitButtons(this.adaptive.slots);
      }
    });
    super.setup();
    this.ui = useService("ui");
    this.rootRef = useRef("root");
    this.resizeObserver = new window.ResizeObserver(() => this.updateSlots());
    onMounted(() => {
      const panel = this.rootRef.el?.closest(".o_control_panel");
      if (panel) {
        this.resizeObserver.observe(panel);
        this.updateSlots();
      }
    });
    onWillUnmount(() => this.resizeObserver.disconnect());
    // The screen size of the ui service may change after the panel is resized.
    useBus(this.ui.bus, "resize", () => this.updateSlots());
  },

  updateSlots() {
    const panel = this.rootRef.el?.closest(".o_control_panel");
    if (!panel || this.ui.size <= SIZES.SM) {
      // Mobile layout: keep the core behavior.
      this.adaptive.slots = 0;
      return;
    }
    const style = window.getComputedStyle(panel);
    const em = parseFloat(style.fontSize) || 14;
    let available =
      panel.clientWidth -
      parseFloat(style.paddingLeft) -
      parseFloat(style.paddingRight);
    if (this.ui.size >= SIZES.LG) {
      // Breadcrumb and pager share the row of the button box.
      const navigation = panel.querySelector(".o_control_panel_navigation");
      available -= BREADCRUMB_EM * em + (navigation?.offsetWidth || 0);
    }
    const slots = Math.floor(available / (BUTTON_WIDTH_EM * em));
    const max = MAX_SLOTS_BY_SIZE[this.ui.size] ?? MAX_SLOTS;
    this.adaptive.slots = Math.min(Math.max(slots, MIN_SLOTS), max);
  },

  splitButtons(maxVisibleButtons) {
    const all = Object.entries(this.props.slots)
      .filter(([_, slot]) => this.isSlotVisible(slot))
      .map(([slotName]) => slotName);
    if (all.length <= maxVisibleButtons) {
      this.visibleButtons = all;
      this.additionalButtons = [];
      this.isFull = all.length === maxVisibleButtons;
    } else {
      // -1 for the "More" dropdown
      this.visibleButtons = all.slice(0, maxVisibleButtons - 1);
      this.additionalButtons = all.slice(maxVisibleButtons - 1);
      this.isFull = true;
    }
  },
});

/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import {
  Component,
  EventBus,
  onWillStart,
  status,
  toRaw,
  useEffect,
  useRef,
  useState,
} from "@odoo/owl";
import { PartnerDonations } from "./partner_donations.esm";
import { PartnerFollowup } from "./partner_followup.esm";
import { PartnerInvolvement } from "./partner_involvement.esm";
import { PartnerOverview } from "./partner_overview.esm";
import { PartnerSponsorship } from "./partner_sponsorship.esm";
import { browser } from "@web/core/browser/browser";
import { readOrReport } from "./reading.esm";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { useBus } from "@web/core/utils/hooks";

/**
 * Data of the contexts already read or being read (promises, so that the
 * widgets of a same context read it once), for each form: {form model: Map}, with
 * a bus for these widgets. A failed reading is kept as null until it is tried
 * again, so that its error shows once. The notebook only renders the open page, so
 * a context is built again each time it is opened: it takes its data from here
 * instead of reading it again. The cache lives as long as the form: coming back to
 * it (breadcrumbs) or reloading the page reads the data again.
 */
const contextCache = new WeakMap();

/** Event of the bus of a form: read a context again, given by its key. */
const READ_AGAIN = "READ_AGAIN";

/** The cache of the form of a record. Each widget gets its own reactive proxy of
 * the form model: the model behind it is the same for all. */
function cacheOf(record) {
  const model = toRaw(record.model);
  let cache = contextCache.get(model);
  if (!cache) {
    cache = Object.assign(new Map(), { bus: new EventBus() });
    contextCache.set(model, cache);
  }
  return cache;
}

/**
 * Key of the data of a context: the partner and the date of its last change,
 * so that the contexts read their data again after a save.
 */
function cacheKey(record, contextName) {
  const writeDate = record.data.write_date;
  return `${record.resId}|${writeDate ? writeDate.toMillis() : ""}|${contextName}`;
}

/**
 * Content of one context of the partner form by context. The notebook only
 * renders the open page, so each context loads its data when it is first
 * opened, then keeps it while the form stays open.
 *
 * The record keeps the same object when a new partner is saved or another one is
 * opened: the widget watches its id and last change (the key requested last, see
 * cacheKey) instead of its props. The resId of the state is the partner of the
 * data shown: after a save, the data stays shown until the new one is read. When
 * the reading fails, a message offers to try again.
 */
export class PartnerContext extends Component {
  static template = "partner_supporter_group_switzerland.PartnerContext";
  static props = {
    ...standardWidgetProps,
    contextName: String,
    part: { type: String, optional: true },
  };
  static components = {
    PartnerDonations,
    PartnerFollowup,
    PartnerInvolvement,
    PartnerOverview,
    PartnerSponsorship,
  };

  setup() {
    this.root = useRef("root");
    this.state = useState({
      resId: false,
      data: {},
      failed: false,
    });
    useBus(cacheOf(this.props.record).bus, READ_AGAIN, ({ detail }) => {
      if (detail === this.key) {
        this.load();
      }
    });
    onWillStart(() => this.load());
    useEffect(
      (key) => {
        if (key !== this.requestedKey) {
          this.load();
        }
      },
      () => [this.key],
    );
  }

  get key() {
    return cacheKey(this.props.record, this.props.contextName);
  }

  get loaded() {
    return this.state.resId === this.props.record.resId;
  }

  /** The follow-up shows in several parts of the form: only the first one tells
   * what is hidden or could not be read. */
  get tellsNotices() {
    const { part } = this.props;
    return !part || part === "summary";
  }

  /** What the user may not see in this context. */
  get hidden() {
    return this.props.record.resId && this.loaded && this.tellsNotices
      ? this.state.data.hidden || []
      : [];
  }

  async load() {
    const key = this.key;
    this.requestedKey = key;
    this.state.failed = false;
    this.show(
      key,
      await (cacheOf(this.props.record).get(key) || this.fetch(key)),
    );
  }

  /** After a failure: every widget of the context reads the new data. */
  retry() {
    const cache = cacheOf(this.props.record);
    cache.delete(this.key);
    cache.bus.trigger(READ_AGAIN, this.key);
  }

  /** Show the data read for a key, null when the reading failed: what was shown
   * for this partner stays. Another partner or tab may have been opened
   * meanwhile. */
  show(key, data) {
    if (status(this) === "destroyed" || key !== this.key) {
      return;
    }
    if (data) {
      Object.assign(this.state, { resId: this.props.record.resId, data });
    }
    this.state.failed = !data;
  }

  /** Read the data again, after a dialog opened from the context (the
   * child protection documents...) changed the partner. */
  async reload() {
    const key = this.key;
    this.show(key, await this.fetch(key));
  }

  /** Read the data of the context and keep it in the cache of the form. A
   * failed reading gives null. The service is used without useService, whose
   * answers never come once the widget is gone: another widget may wait for this
   * reading, when the tab is left then opened again. */
  async fetch(key) {
    const record = this.props.record;
    if (!record.resId) {
      return {};
    }
    const reading = readOrReport(
      this.env.services.orm.call("res.partner", "get_partner_context_data", [
        [record.resId],
        this.props.contextName,
      ]),
    );
    cacheOf(record).set(key, reading);
    return reading;
  }

  /**
   * Show a context, and put a field of the form in focus (scrolled into
   * view): pageName and fieldName are both optional.
   */
  openContext(pageName, fieldName) {
    const form = this.root.el && this.root.el.closest(".o_form_view");
    if (!form) {
      return;
    }
    const tab =
      pageName &&
      form.querySelector(`.o_notebook_headers a[name="${pageName}"]`);
    if (tab) {
      tab.click();
    }
    if (fieldName) {
      this.focusField(form, fieldName);
    }
  }

  /** The page of the field is rendered some time after the click on its
   * tab: try again for a second. */
  focusField(form, fieldName, tries = 20) {
    const field = [
      ...form.querySelectorAll(
        `.o_field_widget[name="${fieldName}"], [data-setting="${fieldName}"]`,
      ),
    ].find((el) => el.offsetParent);
    const input = field && field.querySelector("input, textarea, button");
    if (input) {
      input.scrollIntoView({ block: "center", behavior: "smooth" });
      input.focus({ preventScroll: true });
    } else if (tries > 0) {
      browser.setTimeout(() => this.focusField(form, fieldName, tries - 1), 50);
    }
  }
}

registry.category("view_widgets").add("partner_context", {
  component: PartnerContext,
  extractProps: ({ options }) => ({
    contextName: options.context_name,
    part: options.part,
  }),
});

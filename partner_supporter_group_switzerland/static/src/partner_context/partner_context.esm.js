/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onWillStart, useEffect, useRef, useState } from "@odoo/owl";
import { PartnerDonations } from "./partner_donations.esm";
import { PartnerFollowup } from "./partner_followup.esm";
import { PartnerInvolvement } from "./partner_involvement.esm";
import { PartnerOverview } from "./partner_overview.esm";
import { PartnerSponsorship } from "./partner_sponsorship.esm";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { useService } from "@web/core/utils/hooks";

/**
 * Data of the contexts already read or being read (promises, so that the
 * widgets of a same context read it once), for each form: {form model: Map}. The
 * notebook only renders the open page, so a context is built again each time
 * it is opened: it takes its data from here instead of reading it again. The
 * cache lives as long as the form: coming back to it (breadcrumbs) or
 * reloading the page reads the data again.
 */
const contextCache = new WeakMap();

function cacheOf(record) {
  let cache = contextCache.get(record.model);
  if (!cache) {
    cache = new Map();
    contextCache.set(record.model, cache);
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
 * opened: the widget watches its id and last change (the key of the state, see
 * cacheKey) instead of its props. The resId of the state is the partner of the
 * data shown: after a save, the data stays shown until the new one is read.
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
    this.orm = useService("orm");
    this.root = useRef("root");
    this.state = useState({ key: false, resId: false, data: {} });
    onWillStart(() => this.load());
    useEffect(
      (key) => {
        if (key !== this.state.key) {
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

  /** What the user may not see in this context. The follow-up shows in several
   * parts of the form: only the first one tells it. */
  get hidden() {
    const { part, record } = this.props;
    return record.resId && this.loaded && (!part || part === "summary")
      ? this.state.data.hidden || []
      : [];
  }

  async load() {
    const key = this.key;
    const data = await (cacheOf(this.props.record).get(key) || this.fetch(key));
    if (key === this.key) {
      Object.assign(this.state, { key, resId: this.props.record.resId, data });
    }
  }

  /** Read the data again, after a dialog opened from the context (the
   * child protection documents...) changed the partner. */
  async reload() {
    const key = this.key;
    const data = await this.fetch(key);
    if (key === this.key) {
      Object.assign(this.state, { key, resId: this.props.record.resId, data });
    }
  }

  /** Read the data of the context and keep it in the cache of the form. A
   * failed reading is not kept. */
  async fetch(key) {
    const record = this.props.record;
    if (!record.resId) {
      return {};
    }
    const cache = cacheOf(record);
    const reading = this.orm.call("res.partner", "get_partner_context_data", [
      [record.resId],
      this.props.contextName,
    ]);
    cache.set(key, reading);
    try {
      return await reading;
    } catch (error) {
      cache.delete(key);
      throw error;
    }
  }

  /** Open another context of the form (overview cards). */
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

/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onWillStart, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { useService } from "@web/core/utils/hooks";

/** Contexts summed up by the overview, with the same data as their page. */
const OVERVIEW_PARTS = ["sponsorship", "donations", "followup", "involvement"];

/**
 * Data of the contexts already loaded, for each form: {form model: Map}. The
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
 */
export class PartnerContext extends Component {
  static template = "partner_supporter_group_switzerland.PartnerContext";
  static props = { ...standardWidgetProps, contextName: String };

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.root = useRef("root");
    // Key: the data shown (see cacheKey). The record keeps the same object
    // when a new partner is saved or another one is opened, so the widget
    // watches its id and last change instead of its props.
    this.state = useState({ key: false, data: {} });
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
    return this.state.key === this.key;
  }

  async load() {
    const key = this.key;
    const data = cacheOf(this.props.record).get(key) || (await this.fetch(key));
    if (key === this.key) {
      Object.assign(this.state, { key, data });
    }
  }

  /** Read the data of the context and keep it in the cache of the form. */
  async fetch(key) {
    const record = this.props.record;
    if (!record.resId) {
      return {};
    }
    const contextName = this.props.contextName;
    const data = await this.orm.call(
      "res.partner",
      "get_partner_context_data",
      [[record.resId], contextName],
    );
    const cache = cacheOf(record);
    cache.set(key, data);
    if (contextName === "overview") {
      // The overview already read the other contexts
      for (const part of OVERVIEW_PARTS.filter((name) => data[name])) {
        cache.set(key.replace(/\|overview$/, `|${part}`), data[part]);
      }
    }
    return data;
  }

  get maxDonation() {
    const years = this.state.data.years || [];
    return Math.max(1, ...years.map((year) => year.amount));
  }

  barHeight(amount) {
    return `${Math.max(2, Math.round((100 * Math.max(amount, 0)) / this.maxDonation))}%`;
  }

  /** Run a button method of the partner, such as open_contracts. */
  async openPartnerAction(method) {
    const action = await this.orm.call("res.partner", method, [
      [this.props.record.resId],
    ]);
    return this.action.doAction(action);
  }

  /** Open a record in its usual form, with the breadcrumbs to come back. */
  openRecord(resModel, resId) {
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: resModel,
      res_id: resId,
      views: [[false, "form"]],
      target: "current",
    });
  }

  /** Open another context of the form (overview cards). */
  openContext(pageName) {
    const form = this.root.el && this.root.el.closest(".o_form_view");
    const tab =
      form && form.querySelector(`.o_notebook_headers a[name="${pageName}"]`);
    if (tab) {
      tab.click();
    }
  }
}

registry.category("view_widgets").add("partner_context", {
  component: PartnerContext,
  extractProps: ({ options }) => ({ contextName: options.context_name }),
});

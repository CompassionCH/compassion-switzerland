/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onWillStart, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { useService } from "@web/core/utils/hooks";

/**
 * Content of one context of the partner form by context. The notebook only
 * renders the open page, so each context loads its data when it is opened.
 */
export class PartnerContext extends Component {
  static template = "partner_supporter_group_switzerland.PartnerContext";
  static props = { ...standardWidgetProps, contextName: String };

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.root = useRef("root");
    // ResId: the partner whose data is loaded. The record keeps the same
    // object when a new partner is saved or another one is opened, so the
    // widget watches its id instead of its props.
    this.state = useState({ resId: false, data: {} });
    onWillStart(() => this.load(this.props.record.resId));
    useEffect(
      (resId) => {
        if (resId !== this.state.resId) {
          this.load(resId);
        }
      },
      () => [this.props.record.resId],
    );
  }

  get loaded() {
    return this.state.resId === this.props.record.resId;
  }

  async load(resId) {
    const data = resId
      ? await this.orm.call("res.partner", "get_partner_context_data", [
          [resId],
          this.props.contextName,
        ])
      : {};
    if (resId === this.props.record.resId) {
      Object.assign(this.state, { resId, data });
    }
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

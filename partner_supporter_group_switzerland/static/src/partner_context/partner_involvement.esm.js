/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/** Lines of the activity list shown before "Show all". */
const ACTIVITIES_SHOWN = 10;

/** Colours of the origins of the sponsorships brought. */
const ORIGIN_COLORS = ["#71639e", "#0d9488", "#e8890c", "#3b82f6", "#9ca3af"];

/**
 * Involvement and network context of the partner form (roadmap D8.2 item 4,
 * T3797): key figures, role cards, one activity list filtered by kind, then
 * the relationship (opportunities), the network, and for a company the
 * people to know and its members.
 */
export class PartnerInvolvement extends Component {
  static template = "partner_supporter_group_switzerland.PartnerInvolvement";
  static props = {
    data: Object,
    record: Object,
    reload: Function,
  };

  setup() {
    this.action = useService("action");
    this.state = useState({ filter: "all", showAll: false });
  }

  get data() {
    return this.props.data;
  }

  /** A part the user may not read comes as {no_access: true}. */
  part(name) {
    const value = this.data[name];
    return value && !value.no_access ? value : false;
  }

  get figures() {
    return Array.isArray(this.data.figures) ? this.data.figures : [];
  }

  get activities() {
    return this.part("activities") || { lines: [], kinds: [] };
  }

  get filteredLines() {
    const lines = this.activities.lines;
    return this.state.filter === "all"
      ? lines
      : lines.filter((line) => line.kind === this.state.filter);
  }

  get shownLines() {
    return this.state.showAll
      ? this.filteredLines
      : this.filteredLines.slice(0, ACTIVITIES_SHOWN);
  }

  get hiddenLines() {
    return this.filteredLines.length - this.shownLines.length;
  }

  showAllLines() {
    this.state.showAll = true;
  }

  setFilter(filter) {
    this.state.filter = filter;
    this.state.showAll = false;
  }

  get origins() {
    const origins = this.part("origins");
    return origins
      ? origins.origins.map((origin, index) => ({
          ...origin,
          color: ORIGIN_COLORS[index % ORIGIN_COLORS.length],
        }))
      : [];
  }

  get network() {
    return this.part("network") || { church: false, strong: [], weak: [] };
  }

  get networkEmpty() {
    const network = this.network;
    return !network.church && !network.strong.length && !network.weak.length;
  }

  get members() {
    const members = this.part("members");
    return members && members.total ? members : false;
  }

  /** Open a record in its form, with the breadcrumbs to come back. */
  open(target) {
    if (!target) {
      return;
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: target.res_model,
      res_id: target.res_id,
      views: [[false, "form"]],
      target: "current",
    });
  }

  openPartner(partnerId) {
    return this.open({ res_model: "res.partner", res_id: partnerId });
  }

  /** Run a button method of the partner; a dialog reads the data again
   * when it closes. */
  openPartnerAction(method) {
    return this.action.doActionButton({
      type: "object",
      name: method,
      resModel: "res.partner",
      resId: this.props.record.resId,
      onClose: () => this.props.reload(),
    });
  }

  openRelations() {
    return this.openPartnerAction("action_view_relations");
  }

  /** The relation in its form: the standard way to change or end it. */
  openRelation(relation) {
    return this.open({
      res_model: "res.partner.relation.all",
      res_id: relation.id,
    });
  }
}

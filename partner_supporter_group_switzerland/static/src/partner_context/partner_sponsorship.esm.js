/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, useState } from "@odoo/owl";
import { CopyButton } from "@web/core/copy_button/copy_button";
import { _t } from "@web/core/l10n/translation";
import { imageUrl } from "@web/core/utils/urls";
import { useService } from "@web/core/utils/hooks";

/** Letters and gifts shown before "Show more". */
const LINES_SHOWN = 8;

/**
 * Sponsorship context of the partner form (roadmap D8.9): key figures, the
 * sponsored children, their letters and gifts, then the children sponsored
 * before. A single child shows open; from two on, each child is a line that
 * opens.
 */
export class PartnerSponsorship extends Component {
  static template = "partner_supporter_group_switzerland.PartnerSponsorship";
  static components = { CopyButton };
  static props = {
    data: Object,
    record: Object,
    openContext: Function,
  };

  setup() {
    this.action = useService("action");
    this.state = useState({
      opened: {},
      filter: "all",
      childId: 0,
      showAll: false,
      giftChildId: 0,
      showAllGifts: false,
    });
  }

  get data() {
    return this.props.data;
  }

  /** A part the user may not read comes as {no_access: true}. */
  part(name) {
    const value = this.data[name];
    return value && !value.no_access ? value : false;
  }

  list(name) {
    return this.part(name) || [];
  }

  get children() {
    return this.part("children") || { lines: [], more: 0 };
  }

  get single() {
    return this.children.lines.length === 1;
  }

  isOpen(line) {
    return this.single || Boolean(this.state.opened[line.contract_id]);
  }

  toggle(line) {
    this.state.opened[line.contract_id] = !this.state.opened[line.contract_id];
  }

  /** The colour of the edge of a line: its most urgent alert. */
  edge(line) {
    const level = line.alerts.length && line.alerts[0].level;
    return ["danger", "warning"].includes(level)
      ? `o_partner_sponsorship_edge_${level}`
      : "";
  }

  get programmes() {
    return this.part("programmes") || { lines: [], more: 0 };
  }

  get copiedText() {
    return _t("Copied");
  }

  portraitUrl(line) {
    return imageUrl("compassion.child", line.child_id, "avatar_128");
  }

  get letters() {
    return this.part("letters") || { lines: [], children: [], total: 0 };
  }

  get allLettersLabel() {
    return _t("All %s letters →", this.letters.total);
  }

  get allGiftsLabel() {
    return _t("All %s gifts →", this.gifts.total);
  }

  get letterFilters() {
    const letters = this.letters;
    return [
      { key: "all", count: letters.received + letters.written },
      { key: "received", count: letters.received },
      { key: "written", count: letters.written },
      { key: "open", count: letters.open },
    ].filter((filter) => filter.key === "all" || filter.count);
  }

  get filteredLetters() {
    const { filter, childId } = this.state;
    return this.letters.lines.filter(
      (letter) =>
        (!childId || letter.child_id === childId) &&
        (filter === "all" ||
          (filter === "received" && letter.received) ||
          (filter === "written" && !letter.received) ||
          (filter === "open" && letter.open)),
    );
  }

  get shownLetters() {
    return this.state.showAll
      ? this.filteredLetters
      : this.filteredLetters.slice(0, LINES_SHOWN);
  }

  get hiddenLetters() {
    return this.filteredLetters.length - this.shownLetters.length;
  }

  /** Letters of the filter that the server didn't send: they are in the
   * list only. Unknown for one child. */
  get olderLetters() {
    const filter = this.letterFilters.find(
      ({ key }) => key === this.state.filter,
    );
    if (!filter || this.state.childId || this.hiddenLetters) {
      return 0;
    }
    return Math.max(filter.count - this.filteredLetters.length, 0);
  }

  setFilter(filter) {
    this.state.filter = filter;
    this.state.showAll = false;
  }

  setChild(ev) {
    this.state.childId = Number(ev.target.value);
    this.state.showAll = false;
  }

  showAllLetters() {
    this.state.showAll = true;
  }

  get gifts() {
    return (
      this.part("gifts") || { lines: [], children: [], yearly: [], total: 0 }
    );
  }

  get filteredGifts() {
    const childId = this.state.giftChildId;
    return this.gifts.lines.filter(
      (gift) => !childId || gift.child_id === childId,
    );
  }

  get shownGifts() {
    return this.state.showAllGifts
      ? this.filteredGifts
      : this.filteredGifts.slice(0, LINES_SHOWN);
  }

  get hiddenGifts() {
    return this.filteredGifts.length - this.shownGifts.length;
  }

  /** Gifts that the server didn't send: they are in the list only. */
  get olderGifts() {
    return this.state.giftChildId || this.hiddenGifts
      ? 0
      : this.gifts.total - this.gifts.lines.length;
  }

  setGiftChild(ev) {
    this.state.giftChildId = Number(ev.target.value);
    this.state.showAllGifts = false;
  }

  showAllGifts() {
    this.state.showAllGifts = true;
  }

  get former() {
    return this.part("former") || { series: [], more: 0 };
  }

  /** The way the child letters are sent, a field of the Preferences. */
  get letterPreference() {
    const { data, fields } = this.props.record;
    const field = fields.letter_delivery_preference;
    const option = field?.selection.find(
      ([value]) => value === data.letter_delivery_preference,
    );
    return option ? option[1] : "";
  }

  /** Open a record in its form, or several in their list, with the
   * breadcrumbs to come back. */
  open(target) {
    if (!target.res_id) {
      return this.action.doAction({
        type: "ir.actions.act_window",
        name: target.name,
        res_model: target.res_model,
        domain: target.domain,
        views: [
          [false, "list"],
          [false, "form"],
        ],
        target: "current",
      });
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: target.res_model,
      res_id: target.res_id,
      views: target.views || [[false, "form"]],
      target: "current",
    });
  }

  openSponsorship(contractId) {
    return this.open({ res_model: "recurring.contract", res_id: contractId });
  }

  openSub(contractId) {
    return this.open({
      res_model: "recurring.contract",
      res_id: contractId,
      views: [[this.data.sub_view_id, "form"]],
    });
  }

  openPartner(partnerId) {
    return this.open({ res_model: "res.partner", res_id: partnerId });
  }

  /** Run a button method of the partner. As an object button, so that the
   * server completes the action (its views). */
  openPartnerAction(method) {
    return this.action.doActionButton({
      type: "object",
      name: method,
      resModel: "res.partner",
      resId: this.props.record.resId,
    });
  }
}

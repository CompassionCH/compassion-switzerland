/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onWillUpdateProps, useState } from "@odoo/owl";
import { CopyButton } from "@web/core/copy_button/copy_button";
import { _t } from "@web/core/l10n/translation";
import { readOrReport } from "./reading.esm";
import { useService } from "@web/core/utils/hooks";

/** Donations of a year shown before "Show more". */
const ENTRIES_SHOWN = 10;

/**
 * Donations context of the partner form: key figures, what was
 * given per year, the donations of the year chosen, how the partner pays and
 * what is stuck.
 */
export class PartnerDonations extends Component {
  static template = "partner_supporter_group_switzerland.PartnerDonations";
  static components = { CopyButton };
  static props = {
    data: Object,
    record: Object,
    openContext: Function,
  };

  setup() {
    this.action = useService("action");
    this.orm = useService("orm");
    this.state = useState(this.firstState(this.props.data));
    onWillUpdateProps((nextProps) => {
      if (nextProps.data !== this.props.data) {
        Object.assign(this.state, this.firstState(nextProps.data));
      }
    });
  }

  /** The year chosen first is the last one with a donation: the server sends
   * its donations with the context. */
  firstState({ donations }) {
    const year = donations ? donations.year : false;
    return {
      year,
      donations: year ? { [year]: donations } : {},
      kind: "",
      opened: {},
      showAll: false,
      amounts: false,
      failed: false,
    };
  }

  get data() {
    return this.props.data;
  }

  /** A part the user may not read comes as {no_access: true}. */
  part(name) {
    const value = this.data[name];
    return value && !value.no_access ? value : false;
  }

  get years() {
    return this.data.years;
  }

  get highestYear() {
    return Math.max(1, ...this.years.lines.map((year) => year.amount));
  }

  /** The parts of the bar of a year, against the year with the most. */
  bar(year) {
    return year.parts
      .filter((part) => part.amount > 0)
      .map((part) => ({
        key: part.key,
        style: `width: ${(100 * part.amount) / this.highestYear}%`,
        title: `${part.label}, ${year.year}: ${part.amount_label}`,
      }));
  }

  amountOf(year, kind) {
    const part = year.parts.find(({ key }) => key === kind);
    return part ? part.amount_label : "–";
  }

  /** Show the donations of a year. When another year is chosen before the
   * answer, it stays: each year keeps its own donations. */
  async chooseYear(year) {
    Object.assign(this.state, {
      year,
      kind: "",
      opened: {},
      showAll: false,
      failed: false,
    });
    if (!this.state.donations[year]) {
      const donations = await readOrReport(
        this.orm.call("res.partner", "get_partner_donations", [
          [this.props.record.resId],
          year,
        ]),
      );
      if (donations) {
        this.state.donations[year] = donations;
      } else if (year === this.state.year) {
        this.state.failed = true;
      }
    }
  }

  get donations() {
    return this.state.donations[this.state.year];
  }

  get donationsTitle() {
    return _t("Donations in %s", this.state.year);
  }

  get entries() {
    const kind = this.state.kind;
    return this.donations.entries.filter(
      (entry) => !kind || entry.kind === kind,
    );
  }

  get shownEntries() {
    return this.state.showAll
      ? this.entries
      : this.entries.slice(0, ENTRIES_SHOWN);
  }

  get hiddenEntries() {
    return this.entries.length - this.shownEntries.length;
  }

  /** Donations that the server didn't send: they are in the list only. */
  get otherEntries() {
    const kind = this.state.kind;
    const count = this.donations.kinds
      .filter(({ key }) => !kind || key === kind)
      .reduce((total, found) => total + found.count, 0);
    return this.hiddenEntries ? 0 : count - this.entries.length;
  }

  setKind(kind) {
    this.state.kind = kind;
    this.state.showAll = false;
  }

  showAllEntries() {
    this.state.showAll = true;
  }

  toggleAmounts() {
    this.state.amounts = !this.state.amounts;
  }

  isFolded(entry) {
    return entry.payments.length > 0;
  }

  canOpen(entry) {
    return this.isFolded(entry) || this.data.can_open_invoices;
  }

  /** A contract opens to its payments, another donation to its invoice. */
  openEntry(entry) {
    if (this.isFolded(entry)) {
      this.state.opened[entry.key] = !this.state.opened[entry.key];
    } else {
      this.openInvoice(entry.move_id);
    }
  }

  openInvoice(moveId) {
    if (this.data.can_open_invoices) {
      this.openRecord("account.move", moveId);
    }
  }

  openThanks(thanks) {
    if (thanks.id && this.data.can_open_thanks) {
      this.openRecord("partner.communication.job", thanks.id);
    }
  }

  get highestCause() {
    return Math.max(1, ...this.data.once.causes.map((cause) => cause.amount));
  }

  causeStyle(cause) {
    return `width: ${(100 * cause.amount) / this.highestCause}%`;
  }

  paymentEdge(group) {
    if (group.late) {
      return "o_partner_donations_payment_danger";
    }
    return group.suspended ? "o_partner_donations_payment_warning" : "";
  }

  get copiedText() {
    return _t("Copied");
  }

  /** The value of a selection field of the Preferences, as the form shows
   * it. */
  preference(name) {
    const { data, fields } = this.props.record;
    const option = fields[name]?.selection.find(
      ([value]) => value === data[name],
    );
    return option ? option[1] : "";
  }

  openRecord(resModel, resId) {
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: resModel,
      res_id: resId,
      views: [[false, "form"]],
      target: "current",
    });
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

  /** Open a print window on records, as from the print menu of their form. */
  print(action, model, ids) {
    return this.action.doAction(action, {
      additionalContext: {
        active_model: model,
        active_id: ids[0],
        active_ids: ids,
      },
    });
  }

  printReceipt() {
    return this.print(
      "report_compassion.action_print_tax_receipt",
      "res.partner",
      [this.props.record.resId],
    );
  }

  printSlip() {
    return this.print(
      "report_compassion.action_print_sponsorship_bvr",
      "recurring.contract",
      this.data.payment.contract_ids,
    );
  }
}

/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

/** Prefix of the delivery preferences that are sent without a check. */
const AUTO = "auto_";

/** The channels with a choice between sending at once and checking first. */
const CHECKED_CHANNELS = ["digital", "digital_only"];

/** The settings that "No paper" changes (compute_inverse_no_physical_letter),
 * with their values without paper. The anniversary card, a yes or no, is checked
 * apart. */
const PAPERLESS = {
  global_communication_delivery_preference: /only|none|sms/,
  letter_delivery_preference: /only|none|sms/,
  photo_delivery_preference: /only|none|sms/,
  thankyou_preference: /only|none|sms/,
  tax_certificate: /only|no/,
  nbmag: /email|no_mag/,
};

/**
 * Preferences and follow-up context of the partner form. The
 * form shows it in several parts, around its regular fields: "summary" (key
 * figures and what to follow up), "settings", "email" and "history" (closed
 * requests, mailings and surveys). The settings are fields of the form, saved
 * with it: they show before the data of the server is read.
 */
export class PartnerFollowup extends Component {
  static template = "partner_supporter_group_switzerland.PartnerFollowup";
  static components = { Dropdown, DropdownItem };
  static props = {
    part: String,
    data: Object,
    loaded: Boolean,
    failed: { type: Boolean, optional: true },
    record: Object,
    readonly: { type: Boolean, optional: true },
  };

  setup() {
    this.action = useService("action");
    this.dialog = useService("dialog");
    this.orm = useService("orm");
  }

  get values() {
    return this.props.record.data;
  }

  /** A part the user may not read comes as {no_access: true}. */
  part(name) {
    const value = this.props.data[name];
    return value && !value.no_access ? value : false;
  }

  list(name) {
    return this.part(name) || [];
  }

  get communications() {
    return this.part("communications") || { lines: [], more: 0 };
  }

  get closed() {
    return this.part("closed_requests") || { lines: [], total: 0 };
  }

  get mailings() {
    return this.part("mailings") || { lines: [], total: 0 };
  }

  get surveys() {
    return this.part("surveys") || { lines: [], total: 0 };
  }

  get hasFollowup() {
    return this.list("requests").length || this.communications.lines.length;
  }

  get channels() {
    return [
      {
        key: "digital",
        icon: "fa-envelope-o",
        label: _t("E-mail"),
        help: _t("E-mail"),
      },
      {
        key: "digital_only",
        icon: "fa-envelope-o",
        label: _t("Only e-mail"),
        help: _t("Only e-mail, never paper"),
      },
      {
        key: "physical",
        icon: "fa-print",
        label: _t("Paper"),
        help: _t("Paper"),
      },
      {
        key: "both",
        icon: "fa-files-o",
        label: _t("E-mail and paper"),
        help: _t("E-mail and paper"),
      },
      { key: "sms", icon: "fa-mobile", label: _t("SMS"), help: _t("SMS") },
      {
        key: "none",
        icon: "fa-ban",
        label: _t("Nothing"),
        help: _t("Nothing"),
      },
    ];
  }

  get receipts() {
    return [
      {
        key: "default",
        icon: "fa-envelope-o",
        label: _t("E-mail, else paper"),
        help: _t("E-mail, else paper"),
      },
      {
        key: "only_email",
        icon: "fa-envelope-o",
        label: _t("Only e-mail"),
        help: _t("Only e-mail, never paper"),
      },
      {
        key: "paper",
        icon: "fa-print",
        label: _t("Paper"),
        help: _t("Paper"),
      },
      {
        key: "no",
        icon: "fa-ban",
        label: _t("No receipt"),
        help: _t("No receipt"),
      },
    ];
  }

  channelOf(value) {
    return (value || "none").replace(AUTO, "");
  }

  channelLabel(value) {
    const key = this.channelOf(value);
    return this.channels.find((channel) => channel.key === key)?.label || "";
  }

  /** The e-mails of this setting wait for our check before they are sent. */
  isChecked(value) {
    return CHECKED_CHANNELS.includes(value);
  }

  isDifferent(name) {
    const defaults = this.props.data.defaults || {};
    return name in defaults && defaults[name] !== this.values[name];
  }

  get deliverySettings() {
    const settings = [
      {
        name: "global_communication_delivery_preference",
        label: _t("Communications"),
      },
      { name: "letter_delivery_preference", label: _t("Child letters") },
      {
        name: "photo_delivery_preference",
        label: _t("Child photos"),
        detail: _t("new photo of the child"),
      },
      { name: "thankyou_preference", label: _t("Thank you letters") },
      {
        name: "tax_certificate",
        label: _t("Tax receipt"),
        options: this.receipts,
      },
    ];
    return settings.map((setting) => {
      const value = this.values[setting.name];
      const options = setting.options || this.channels;
      const key = setting.options ? value : this.channelOf(value);
      return {
        ...setting,
        options,
        option: options.find((option) => option.key === key) || options[0],
        canCheck: !setting.options && CHECKED_CHANNELS.includes(key),
        checked: !setting.options && this.isChecked(value),
        different: this.isDifferent(setting.name),
        unreachable: (value || "").includes("only") && !this.values.email,
      };
    });
  }

  get switchSettings() {
    return [
      {
        name: "birthday_reminder",
        label: _t("Birthday reminders"),
        detail: _t("of the children"),
      },
      {
        name: "sponsorship_anniversary_card",
        label: _t("Anniversary card"),
        detail: _t("of the sponsorship"),
      },
    ].map((setting) => ({
      ...setting,
      on: Boolean(this.values[setting.name]),
      different: this.isDifferent(setting.name),
    }));
  }

  get unsubscribed() {
    return this.part("unsubscribed");
  }

  get subscribed() {
    return !this.values.opt_out && !this.unsubscribed;
  }

  /** Nothing to change: every setting is already without paper. */
  get paperless() {
    return (
      !this.values.sponsorship_anniversary_card &&
      Object.entries(PAPERLESS).every(([name, pattern]) =>
        pattern.test(this.values[name] || ""),
      )
    );
  }

  update(name, value) {
    return this.props.record.update({ [name]: value });
  }

  /** Choose a channel, and keep the check before sending if there was one. */
  selectOption(setting, option) {
    let value = option.key;
    if (
      setting.name !== "tax_certificate" &&
      CHECKED_CHANNELS.includes(value) &&
      !setting.checked
    ) {
      value = AUTO + value;
    }
    return this.update(setting.name, value);
  }

  toggleCheck(setting) {
    const channel = setting.option.key;
    return this.update(
      setting.name,
      setting.checked ? AUTO + channel : channel,
    );
  }

  /** A partner who unsubscribed by itself is subscribed again only after a
   * confirmation, also when the user may not see whether it did. The dialog
   * shows its Cancel button only with a cancel callback, which does nothing
   * here. */
  toggleMailings() {
    const unsubscribed = this.unsubscribed;
    if (this.subscribed) {
      return this.update("opt_out", true);
    }
    const unknown = this.props.data.unsubscribed?.no_access;
    if (!unsubscribed && !unknown) {
      return this.update("opt_out", false);
    }
    this.dialog.add(ConfirmationDialog, {
      title: _t("Subscribe again?"),
      body: unknown
        ? _t(
            "You can't see whether this partner unsubscribed. Subscribe again only if the partner asked for it.",
          )
        : _t(
            "This partner unsubscribed from %s. Subscribe again only if the partner asked for it.",
            unsubscribed.list,
          ),
      confirmLabel: _t("Subscribe again"),
      confirm: () => this.callAndReload("action_resubscribe"),
      cancel: () => undefined,
    });
  }

  setNoPaper() {
    return this.callAndReload("compute_inverse_no_physical_letter", {
      no_physical_letters: true,
    });
  }

  /** Save the form, run a method of the partner, then read it again. */
  async callAndReload(method, context = {}) {
    const record = this.props.record;
    if (!(await record.save())) {
      return;
    }
    await this.orm.call("res.partner", method, [[record.resId]], { context });
    await record.load();
  }

  /** Icon and label of the way a communication waiting for us is sent. */
  sendModeLabel(mode) {
    return (
      {
        digital: _t("by e-mail"),
        physical: _t("on paper"),
        both: _t("by e-mail and on paper"),
        sms: _t("by SMS"),
      }[mode] || ""
    );
  }

  mailingLabel(status) {
    return {
      opened: _t("opened"),
      sent: _t("not opened"),
      bounce: _t("bounced"),
    }[status];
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

  newRequest() {
    return this.action.doAction({
      type: "ir.actions.act_window",
      res_model: "crm.claim",
      views: [[false, "form"]],
      target: "current",
      context: { default_partner_id: this.props.record.resId },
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
}

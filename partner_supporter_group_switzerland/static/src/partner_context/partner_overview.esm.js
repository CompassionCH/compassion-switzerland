/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

/** Selection values that mean "nothing is sent". */
const OFF_VALUES = ["none"];

/**
 * Overview context of the partner form: what to deal
 * with, the key figures, then one card per context. The preferences are the
 * fields of the form: a click on a tile switches the value and saves.
 */
export class PartnerOverview extends Component {
  static template = "partner_supporter_group_switzerland.PartnerOverview";
  static props = {
    data: Object,
    record: Object,
    readonly: { type: Boolean, optional: true },
    openContext: Function,
  };

  setup() {
    this.action = useService("action");
    this.notification = useService("notification");
    this.orm = useService("orm");
  }

  get attention() {
    return Array.isArray(this.props.data.attention)
      ? this.props.data.attention
      : [];
  }

  get figures() {
    return this.props.data.figures || {};
  }

  get sponsorship() {
    return this.props.data.sponsorship || {};
  }

  get donations() {
    return this.props.data.donations || {};
  }

  get followup() {
    return this.props.data.followup || {};
  }

  get involvement() {
    return this.props.data.involvement || {};
  }

  get sponsorshipEmpty() {
    const card = this.sponsorship;
    return (
      !card.no_access && !card.children?.length && !card.programmes?.length
    );
  }

  get donationsEmpty() {
    const card = this.donations;
    return !card.no_access && !card.parts?.length && !card.payment_mode;
  }

  get involvementEmpty() {
    const card = this.involvement;
    return (
      !card.no_access &&
      !card.advocate &&
      !card.events &&
      !card.brought &&
      !card.crowdfundings &&
      !card.translator &&
      !card.protection_due &&
      !card.church &&
      !card.church_members &&
      !card.opportunity &&
      !card.group &&
      !card.relations
    );
  }

  /** Open what an entry or a tile is about, with the breadcrumbs. */
  open(target) {
    if (!target) {
      return;
    }
    if (target.res_id) {
      return this.action.doAction({
        type: "ir.actions.act_window",
        res_model: target.res_model,
        res_id: target.res_id,
        views: target.views || [[false, "form"]],
        target: "current",
      });
    }
    return this.action.doAction({
      type: "ir.actions.act_window",
      name: target.name,
      res_model: target.res_model,
      domain: target.domain,
      views: target.views || [
        [false, "list"],
        [false, "form"],
      ],
      target: "current",
    });
  }

  /** Run a button method of the partner, such as open_contracts. As an
   * object button, so that the server completes the action (its views). */
  openPartnerAction(method) {
    return this.action.doActionButton({
      type: "object",
      name: method,
      resModel: "res.partner",
      resId: this.props.record.resId,
    });
  }

  /** The key figures open the sponsorships, the letters and the donations
   * ("Supporter since" opens nothing). */
  openFigure(name) {
    const method = {
      sponsorships: "action_view_sponsorships",
      letters: "action_view_sponsor_letters",
      given: "action_view_received_donations",
    }[name];
    return this.openPartnerAction(method);
  }

  portraitUrl(tile) {
    return `/web/image/compassion.child/${tile.child_id}/portrait/128x128`;
  }

  /** One bar split by kind of giving, each part as wide as its share. */
  get bar() {
    return (this.donations.parts || [])
      .filter((part) => part.amount > 0)
      .map((part) => ({
        key: part.key,
        share: part.amount,
        title: `${part.label}: ${part.amount_label}`,
      }));
  }

  /** The tiles of the preferences, from the fields of the form: only the
   * settings changed often. */
  get preferences() {
    const record = this.props.record;
    const tiles = [
      {
        name: "global_communication_delivery_preference",
        label: _t("Communications"),
        icon: "fa-paper-plane-o",
      },
      {
        name: "opt_out",
        label: _t("Mailings"),
        icon: "fa-bullhorn",
        on: _t("opted out"),
        off: _t("subscribed"),
        inverse: true,
      },
      {
        name: "thankyou_preference",
        label: _t("Thank you"),
        icon: "fa-heart-o",
      },
    ];
    return tiles
      .filter((tile) => tile.name in record.fields && tile.name in record.data)
      .map((tile) => ({ ...tile, ...this.preferenceValue(tile) }));
  }

  /** Unsubscribed from a mailing list, without being marked as opted out. */
  isUnsubscribed(tile) {
    return (
      tile.name === "opt_out" &&
      !this.props.record.data.opt_out &&
      Boolean(this.followup.unsubscribed)
    );
  }

  /** The user may not know whether the partner unsubscribed: this must not show
   * as subscribed. */
  isSubscriptionHidden(tile) {
    return (
      tile.name === "opt_out" &&
      !this.props.record.data.opt_out &&
      (this.followup.no_access || this.followup.unsubscribed === null)
    );
  }

  preferenceValue(tile) {
    const record = this.props.record;
    const field = record.fields[tile.name];
    const value = record.data[tile.name];
    const editable = !this.props.readonly && !field.readonly;
    if (this.isUnsubscribed(tile)) {
      return {
        value: _t("unsubscribed"),
        status: "off",
        editable,
        title: _t("See the preferences"),
      };
    }
    if (this.isSubscriptionHidden(tile)) {
      return {
        value: _t("No access"),
        status: "off",
        editable,
        title: editable ? _t("Click to change") : "",
      };
    }
    if (field.type === "boolean") {
      const good = tile.inverse ? !value : value;
      return {
        value: value ? tile.on : tile.off,
        status: good ? "on" : "off",
        editable,
        title: editable ? _t("Click to change") : "",
      };
    }
    const option = (field.selection || []).find(([key]) => key === value);
    return {
      value: option ? option[1] : "",
      status: OFF_VALUES.includes(value) || !value ? "off" : "set",
      editable,
      title: editable ? _t("Click to change") : "",
    };
  }

  /** The e-mail is shown as a status: it is changed in the header. */
  get emailStatus() {
    const data = this.props.record.data;
    if (!data.email) {
      return { value: _t("none"), status: "off" };
    }
    if (data.email_bounced) {
      return { value: _t("bounced"), status: "off" };
    }
    return { value: _t("valid"), status: "on" };
  }

  get subTitle() {
    return _t("Open the SUB procedure");
  }

  /** The sponsorship in the SUB procedure, in its form. */
  openSub(contractId) {
    return this.open({
      res_model: "recurring.contract",
      res_id: contractId,
      views: [[this.sponsorship.sub_view_id || false, "form"]],
    });
  }

  /** Tooltip of the tiles that lead to a missing value. */
  get addTitle() {
    return _t("Click to fill it in");
  }

  /** The number to call: the mobile, else the phone. */
  get phone() {
    const data = this.props.record.data;
    return data.mobile || data.phone || "";
  }

  get callTitle() {
    return _t("Dial phone");
  }

  /**
   * Call the partner with click2dial, as the dial button of the phone fields
   * (base_phone): the phone system module (such as asterisk_click2dial)
   * rings the phone of the user, then dials the number.
   */
  async dial() {
    const number = this.phone.replace(/\s+/g, "");
    const context = {
      phone_number: number,
      click2dial_model: "res.partner",
      click2dial_id: this.props.record.resId,
    };
    this.notification.add(_t("Unhook your ringing phone"), {
      title: _t("Click2dial to %s", number),
      type: "info",
    });
    let result = false;
    try {
      result = await this.orm.call("phone.common", "click2dial", [number], {
        context,
      });
    } catch {
      result = false;
    }
    if (result === false) {
      this.notification.add(_t("Click2dial failed"), { type: "danger" });
      return;
    }
    if (result && typeof result === "object") {
      this.notification.add(_t("Number dialed: %s", result.dialed_number), {
        title: _t("Click2dial successful"),
        type: "success",
      });
      if (result.action_model) {
        return this.action.doAction({
          name: result.action_name,
          type: "ir.actions.act_window",
          res_model: result.action_model,
          views: [[false, "form"]],
          target: "new",
          context,
        });
      }
    }
  }

  /** The age, from the birth date (0: the birth date is unknown). */
  get age() {
    const data = this.props.record.data;
    return data.birthdate_date ? data.age : 0;
  }

  /** Switch a preference: a boolean is inverted, a selection takes the next
   * value (after the last one, the first one again). Subscribing again a
   * partner who unsubscribed asks for a confirmation, in the preferences. */
  async togglePreference(tile) {
    if (!tile.editable) {
      return;
    }
    if (this.isUnsubscribed(tile)) {
      return this.props.openContext("ctx_followup", "opt_out");
    }
    const record = this.props.record;
    const field = record.fields[tile.name];
    let value = true;
    if (field.type === "boolean") {
      value = !record.data[tile.name];
    } else {
      const keys = (field.selection || []).map(([key]) => key);
      if (!keys.length) {
        return;
      }
      value = keys[(keys.indexOf(record.data[tile.name]) + 1) % keys.length];
    }
    await record.update({ [tile.name]: value }, { save: true });
  }
}

/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onWillStart, useEffect, useState } from "@odoo/owl";
import {
  Many2OneField,
  many2OneField,
} from "@web/views/fields/many2one/many2one_field";
import { readOrReport } from "./reading.esm";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { useService } from "@web/core/utils/hooks";

/** Colour of a band: the same as the partner kind badge of the list. */
function kindColour(kind) {
  return (
    {
      supporter_group: "warning",
      organisation: "info",
      foundation: "info",
      association: "info",
      church: "success",
    }[kind] || "secondary"
  );
}

function kindIcon(kind) {
  return (
    {
      supporter_group: "fa-home",
      church: "fa-bell",
      person: "fa-user",
    }[kind] || "fa-building"
  );
}

/** Open a partner in the partner form by context. */
function openPartner(action, viewId, resId) {
  return action.doAction({
    type: "ir.actions.act_window",
    res_model: "res.partner",
    res_id: resId,
    views: [[viewId || false, "form"]],
    target: "current",
  });
}

/**
 * Foyer or company of a person, shown as a band under the name: the parent,
 * the other members, and a link to change it with the usual field. Without a
 * parent, an empty band invites to link the person. When the parent can't be read,
 * the usual field shows.
 *
 * The record keeps the same object when the parent changes: the id is watched.
 */
export class PartnerMembershipField extends Component {
  static template =
    "partner_supporter_group_switzerland.PartnerMembershipField";
  static components = { Many2OneField };
  static props = { ...Many2OneField.props };

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.state = useState({ editing: false, data: {} });
    this.loadedId = this.parentId;
    onWillStart(() => this.load(this.parentId));
    useEffect(
      (parentId) => {
        if (parentId !== this.loadedId) {
          this.loadedId = parentId;
          this.state.editing = false;
          this.load(parentId);
        }
      },
      () => [this.parentId],
    );
  }

  get parentId() {
    const value = this.props.record.data[this.props.name];
    return value ? value[0] : false;
  }

  async load(parentId) {
    const data = parentId
      ? await readOrReport(
          this.orm.call("res.partner", "get_partner_membership", [parentId]),
        )
      : {};
    if (parentId === this.parentId) {
      this.state.data = data || {};
    }
  }

  /** Contact, e-mail alias or another address of the parent. */
  get addressType() {
    return this.props.record.data.type || "contact";
  }

  get colour() {
    return kindColour(this.state.data.kind);
  }

  get icon() {
    return kindIcon(this.state.data.kind);
  }

  /** The band is shown when there is a parent the user can read. */
  get showBand() {
    return !this.state.editing && Boolean(this.state.data.name);
  }

  get showEmpty() {
    return !this.state.editing && !this.parentId && !this.props.readonly;
  }

  edit() {
    this.state.editing = true;
  }

  stopEdit() {
    this.state.editing = false;
  }

  /** Open the parent or a member in the partner form by context. */
  open(resId) {
    return openPartner(this.action, this.state.data.view_id, resId);
  }
}

registry.category("fields").add("partner_membership", {
  ...many2OneField,
  component: PartnerMembershipField,
});

/**
 * Members of a supporter group, or contacts and other addresses of a company,
 * shown as a band in its header, like the membership band of a person.
 *
 * The record keeps the same object when a new partner is saved or another one is
 * opened: its id is watched.
 */
export class PartnerMembers extends Component {
  static template = "partner_supporter_group_switzerland.PartnerMembers";
  static props = { ...standardWidgetProps };

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.state = useState({ data: {}, failed: false });
    onWillStart(() => this.load(this.props.record.resId));
    useEffect(
      (resId) => {
        if (resId !== this.loadedId) {
          this.load(resId);
        }
      },
      () => [this.props.record.resId],
    );
  }

  async load(resId) {
    this.loadedId = resId;
    this.state.failed = false;
    const data = resId
      ? await readOrReport(
          this.orm.call("res.partner", "get_partner_members", [[resId]]),
        )
      : {};
    if (resId === this.props.record.resId) {
      Object.assign(this.state, { data: data || {}, failed: !data });
    }
  }

  /** The members shown are the ones of the open partner. */
  get loaded() {
    return (
      Boolean(this.state.data.id) &&
      this.state.data.id === this.props.record.resId
    );
  }

  get kind() {
    return this.props.record.data.partner_kind;
  }

  get colour() {
    return kindColour(this.kind);
  }

  get icon() {
    return this.kind === "person" ? "fa-envelope-o" : kindIcon(this.kind);
  }

  open(resId) {
    return openPartner(this.action, this.state.data.view_id, resId);
  }

  async openAll() {
    const action = await this.orm.call("res.partner", "action_view_members", [
      [this.props.record.resId],
    ]);
    return this.action.doAction(action);
  }

  async add() {
    const action = await this.orm.call("res.partner", "action_add_member", [
      [this.props.record.resId],
    ]);
    return this.action.doAction(action, {
      onClose: () => this.load(this.props.record.resId),
    });
  }
}

registry.category("view_widgets").add("partner_members", {
  component: PartnerMembers,
});

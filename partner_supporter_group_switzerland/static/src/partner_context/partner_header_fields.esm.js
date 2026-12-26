/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { CharField, charField } from "@web/views/fields/char/char_field";
import { Component, reactive, toRaw, useEffect, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

/** Lines of the street shown by the "+" buttons, per form record. The record
 * object is kept when the form moves to another partner: the lines are
 * shown again for each partner. */
const streetLines = new WeakMap();

/** Each field gets its own reactive wrapper of the record: the raw record is the
 * key. */
function getStreetLines(record) {
  const raw = toRaw(record);
  let lines = streetLines.get(raw);
  if (!lines) {
    lines = reactive({ resId: record.resId, shown: 1, focus: 0 });
    streetLines.set(raw, lines);
  }
  if (lines.resId !== record.resId) {
    Object.assign(lines, { resId: record.resId, shown: 1, focus: 0 });
  }
  return lines;
}

/**
 * Street lines of the address. Street 2 and street 3 are hidden while
 * empty: a "+" before the line above shows them, and the line shown takes the
 * focus.
 */
export class PartnerStreetField extends CharField {
  static template = "partner_supporter_group_switzerland.PartnerStreetField";
  static props = { ...CharField.props, line: { type: Number, optional: true } };
  static defaultProps = { ...CharField.defaultProps, line: 1 };

  setup() {
    super.setup();
    this.lines = useState(getStreetLines(this.props.record));
    useEffect(
      (focus) => {
        if (focus === this.props.line && this.input.el) {
          this.input.el.focus();
          this.lines.focus = 0;
        }
      },
      () => [this.lines.focus],
    );
  }

  static fieldOfLine(line) {
    return ["street", "street2", "street3"][line - 1];
  }

  isLineShown(line) {
    return (
      line === 1 ||
      this.lines.shown >= line ||
      Boolean(this.props.record.data[PartnerStreetField.fieldOfLine(line)])
    );
  }

  get isShown() {
    return this.isLineShown(this.props.line);
  }

  /** "+": the next line is hidden, and can be written. */
  get canAddLine() {
    return (
      !this.props.readonly &&
      this.props.line < 3 &&
      !this.isLineShown(this.props.line + 1)
    );
  }

  get addLineTitle() {
    return _t("Add an address line");
  }

  addLine() {
    const next = this.props.line + 1;
    this.lines.shown = Math.max(this.lines.shown, next);
    this.lines.focus = next;
  }
}

registry.category("fields").add("partner_street", {
  ...charField,
  component: PartnerStreetField,
  extractProps: (fieldInfo, dynamicInfo) => ({
    ...charField.extractProps(fieldInfo, dynamicInfo),
    line: fieldInfo.options.line || 1,
  }),
});

/** Colours of the kinds: the ones of the badges of the partner list. */
const KIND_CLASSES = {
  supporter_group: "text-bg-warning",
  organisation: "text-bg-info",
  foundation: "text-bg-info",
  association: "text-bg-info",
  church: "text-bg-success",
};

/**
 * Partner kind as a badge under the name. Changing it is rare: a click on
 * the badge opens the list of the kinds.
 */
export class PartnerKindField extends Component {
  static template = "partner_supporter_group_switzerland.PartnerKindField";
  static components = { Dropdown, DropdownItem };
  static props = {
    name: String,
    record: Object,
    readonly: { type: Boolean, optional: true },
    "*": true,
  };

  get value() {
    return this.props.record.data[this.props.name];
  }

  get options() {
    return this.props.record.fields[this.props.name].selection;
  }

  get label() {
    return (this.options.find(([key]) => key === this.value) || [])[1] || "";
  }

  kindClass(kind) {
    return KIND_CLASSES[kind] || "text-bg-300";
  }

  get changeTitle() {
    return _t("Change the kind of partner");
  }

  select(kind) {
    if (kind !== this.value) {
      this.props.record.update({ [this.props.name]: kind });
    }
  }
}

registry.category("fields").add("partner_kind_badge", {
  component: PartnerKindField,
  supportedTypes: ["selection"],
});

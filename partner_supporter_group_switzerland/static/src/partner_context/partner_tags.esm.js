/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import {
  Many2ManyTagsFieldColorEditable,
  many2ManyTagsFieldColorEditable,
} from "@web/views/fields/many2many_tags/many2many_tags_field";
import { registry } from "@web/core/registry";
import { useState } from "@odoo/owl";

/**
 * Tags of the partner header. Only the tags set by hand are shown, the
 * tags that warn before a sponsorship first. The smart tags, computed
 * selections for campaigns, mailing lists or technical markers, hide behind
 * a "segments" chip.
 */
export class PartnerTagsField extends Many2ManyTagsFieldColorEditable {
  static template = "partner_supporter_group_switzerland.PartnerTagsField";

  setup() {
    super.setup();
    this.segmentState = useState({ open: false });
  }

  get tagRecords() {
    return this.props.record.data[this.props.name].records;
  }

  /** Shown in the header: set by hand, or a warning. */
  isShown(record) {
    return !record.data.smart || record.data.warn_sponsorship;
  }

  get tags() {
    const shown = this.tagRecords.filter((record) => this.isShown(record));
    const warnings = shown.filter((record) => record.data.warn_sponsorship);
    const others = shown.filter((record) => !record.data.warn_sponsorship);
    return [
      ...warnings.map((record) => ({
        ...this.getTagProps(record),
        colorIndex: 1,
        icon: "fa-exclamation-triangle",
      })),
      ...others.map((record) => this.getTagProps(record)),
    ];
  }

  /** Smart tags: computed again by their filter, so they can't be removed. */
  get segments() {
    return this.tagRecords
      .filter((record) => !this.isShown(record))
      .map((record) => ({
        id: record.id,
        resId: record.resId,
        text: record.data.display_name,
        colorIndex: 0,
      }));
  }

  toggleSegments() {
    this.segmentState.open = !this.segmentState.open;
  }
}

registry.category("fields").add("partner_tags", {
  ...many2ManyTagsFieldColorEditable,
  component: PartnerTagsField,
  relatedFields: (fieldInfo) => [
    ...many2ManyTagsFieldColorEditable.relatedFields(fieldInfo),
    { name: "smart", type: "boolean" },
    { name: "warn_sponsorship", type: "boolean" },
  ],
});

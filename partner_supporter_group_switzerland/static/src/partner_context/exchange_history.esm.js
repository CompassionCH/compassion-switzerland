/* Copyright 2026 Compassion CH
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import { Component, onMounted, onWillUpdateProps, useState } from "@odoo/owl";
import { FormRenderer } from "@web/views/form/form_renderer";
import { _t } from "@web/core/l10n/translation";
import { formView } from "@web/views/form/form_view";
import { readOrReport } from "./reading.esm";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

/** Icon of each type of exchange (communication_type of the resume). */
const TYPE_ICONS = {
  Email: "fa-envelope-o",
  Paper: "fa-file-text-o",
  Phone: "fa-phone",
  SMS: "fa-mobile",
  Mass: "fa-bullhorn",
  Support: "fa-life-ring",
  Other: "fa-comment-o",
  Note: "fa-pencil",
  Message: "fa-envelope-o",
  Activity: "fa-check",
};

/**
 * Exchange history of the partner form by context. It takes
 * the place of the chatter of the form, with the same props, so that it goes
 * where the chatter would go (aside or below, see web_chatter_position).
 *
 * The first page shows the cache of the interaction resume at once; when the
 * cache is old, it is refreshed in the background and the list is reloaded.
 *
 * A supporter group shows the exchanges of its members with its own, a member the
 * ones of its supporter group: the contacts filter them by person.
 *
 * The props are the ones of mail.Chatter given by the form compiler. The load
 * token drops the answers for another partner than the one shown.
 */
export class ExchangeHistory extends Component {
  static template = "partner_supporter_group_switzerland.ExchangeHistory";
  static props = ["*"];

  setup() {
    this.orm = useService("orm");
    this.action = useService("action");
    this.state = useState(this.emptyState());
    this.loadToken = 0;
    onMounted(() => this.start(this.props.threadId));
    onWillUpdateProps((nextProps) => {
      if (nextProps.threadId !== this.props.threadId) {
        this.start(nextProps.threadId);
      }
    });
  }

  emptyState() {
    return {
      loading: true,
      updating: false,
      loadingOlder: false,
      filter: "all",
      filters: [],
      contactId: false,
      contacts: [],
      pages: [],
      hasOlder: false,
      activities: [],
      hidden: [],
      attachmentCount: 0,
      openLines: {},
      refreshFailed: false,
      loadFailed: false,
    };
  }

  get partnerId() {
    return this.props.webRecord && this.props.webRecord.resId;
  }

  get lines() {
    const seen = new Set();
    const lines = [];
    for (const page of this.state.pages) {
      for (const line of page) {
        if (!seen.has(line.key)) {
          seen.add(line.key);
          lines.push(line);
        }
      }
    }
    return lines;
  }

  get visibleLines() {
    const filter = this.state.filter;
    return this.lines.filter(
      (line) =>
        this.isOfContact(line) &&
        (filter === "all" ||
          line.contexts.includes(filter) ||
          line.contexts.includes("all")),
    );
  }

  get visibleActivities() {
    return this.state.activities.filter((activity) =>
      this.isOfContact(activity),
    );
  }

  /** Whether the entry is of the person chosen, or of anyone. */
  isOfContact(entry) {
    return !this.state.contactId || entry.contact_id === this.state.contactId;
  }

  /** Name shown on an entry: only when the entries of several people are
   * listed together. */
  contactName(entry) {
    if (this.state.contactId) {
      return "";
    }
    const contact = this.state.contacts.find(
      (item) => item.id === entry.contact_id,
    );
    return contact ? contact.name : "";
  }

  iconOf(line) {
    return TYPE_ICONS[line.type] || TYPE_ICONS.Other;
  }

  /** Read the first page. When it fails, the panel says so: an empty list would
   * look like a partner without exchanges. */
  async start(resId) {
    const token = ++this.loadToken;
    Object.assign(this.state, this.emptyState());
    if (!resId) {
      this.state.loading = false;
      return;
    }
    const data = await readOrReport(
      this.orm.call("res.partner", "get_exchange_history", [[resId]]),
    );
    if (token !== this.loadToken) {
      return;
    }
    Object.assign(this.state, { loading: false, loadFailed: !data });
    if (!data) {
      return;
    }
    this.applyFirstPage(data);
    if (data.stale) {
      await this.refresh();
    }
  }

  /** Read the first page again (cache, notes and activities). */
  async reload() {
    const token = this.loadToken;
    const data = await this.orm.call("res.partner", "get_exchange_history", [
      [this.partnerId],
    ]);
    if (token === this.loadToken) {
      this.applyFirstPage(data);
    }
  }

  /**
   * After a dialog of the panel: show the new note, message or activity at
   * once, then refresh the cache of the resume in the background.
   */
  async afterDialog() {
    await this.reload();
    await this.refresh();
  }

  applyFirstPage(data) {
    Object.assign(this.state, {
      loadFailed: false,
      filters: data.filters,
      contacts: data.contacts,
      activities: data.activities,
      hidden: data.hidden,
      attachmentCount: data.attachment_count,
    });
    if (!data.contacts.some((contact) => contact.id === this.state.contactId)) {
      this.state.contactId = false;
    }
    this.state.pages[0] = data.lines;
    if (this.state.pages.length === 1) {
      this.state.hasOlder = data.has_older;
    }
  }

  /** Refresh the cache of the last two years and reload the first page. It runs
   * in the background: when it fails, the cache stays shown with a warning. */
  async refresh() {
    const resId = this.partnerId;
    if (!resId) {
      return;
    }
    const token = this.loadToken;
    Object.assign(this.state, { updating: true, refreshFailed: false });
    try {
      const data = await this.orm.call(
        "res.partner",
        "refresh_exchange_history",
        [[resId]],
      );
      if (token === this.loadToken) {
        this.applyFirstPage(data);
      }
    } catch {
      if (token === this.loadToken) {
        this.state.refreshFailed = true;
      }
    } finally {
      if (token === this.loadToken) {
        this.state.updating = false;
      }
    }
  }

  /** Load the two years before the oldest page shown. */
  async loadOlder() {
    const token = this.loadToken;
    const page = this.state.pages.length;
    this.state.loadingOlder = true;
    try {
      const data = await this.orm.call(
        "res.partner",
        "get_exchange_history",
        [[this.partnerId]],
        { page },
      );
      if (token === this.loadToken && this.state.pages.length === page) {
        this.state.pages.push(data.lines);
        this.state.hasOlder = data.has_older;
      }
    } finally {
      if (token === this.loadToken) {
        this.state.loadingOlder = false;
      }
    }
  }

  setFilter(key) {
    this.state.filter = key;
  }

  setContact(contactId) {
    this.state.contactId = contactId;
  }

  /**
   * A note or a message posted on the partner opens in the panel; an entry of
   * the resume opens its record, with the breadcrumbs to come back.
   */
  onClickLine(line) {
    if (line.message_id) {
      this.state.openLines[line.key] = !this.state.openLines[line.key];
      return;
    }
    return this.action.doActionButton({
      type: "object",
      name: "open_related_action",
      resModel: "interaction.resume",
      resId: line.resume_id,
    });
  }

  /** Save a new partner first, as the chatter does. */
  async ensurePartner() {
    if (!this.partnerId && this.props.webRecord) {
      await (this.props.saveRecord
        ? this.props.saveRecord()
        : this.props.webRecord.save());
    }
    return this.partnerId;
  }

  /** Send a message: a communication of partner_communication, as for the
   * other supporters, with the partner as the only recipient. */
  async generateCommunication() {
    const resId = await this.ensurePartner();
    if (!resId) {
      return;
    }
    await this.action.doAction(
      "partner_communication.action_generate_communication",
      {
        additionalContext: {
          active_model: "res.partner",
          active_id: resId,
          active_ids: [resId],
        },
        onClose: () => this.afterDialog(),
      },
    );
  }

  /** Open the full mail composer, as the "expand" button of the chatter. Its
   * onClose gets no argument when it is closed with the X or Escape, and
   * {special: true} when it is discarded: nothing was posted. */
  async openComposer(isNote) {
    const resId = await this.ensurePartner();
    if (!resId) {
      return;
    }
    await this.action.doAction(
      {
        type: "ir.actions.act_window",
        name: isNote ? _t("Log a note") : _t("Send a message"),
        res_model: "mail.compose.message",
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
        context: {
          default_model: "res.partner",
          default_res_ids: [resId],
          default_partner_ids: isNote ? [] : [resId],
          default_subtype_xmlid: isNote ? "mail.mt_note" : "mail.mt_comment",
          default_composition_mode: "comment",
        },
      },
      {
        onClose: (...args) => {
          if (args.length && !args[0]?.special) {
            this.afterDialog();
          }
        },
      },
    );
  }

  /** Log a phone call: the call form of crm_compassion (log_call). */
  async logCall() {
    const resId = await this.ensurePartner();
    if (!resId) {
      return;
    }
    await this.action.doActionButton({
      type: "object",
      name: "log_call",
      resModel: "res.partner",
      resId,
      onClose: () => this.afterDialog(),
    });
  }

  /** Log another interaction (letter, visit...): the dialog of the
   * interaction resume (interaction_resume). */
  async logInteraction() {
    const resId = await this.ensurePartner();
    if (!resId) {
      return;
    }
    await this.action.doAction(
      {
        type: "ir.actions.act_window",
        name: _t("Log interaction"),
        res_model: "partner.log.other.interaction.wizard",
        views: [[false, "form"]],
        target: "new",
        context: {
          active_model: "res.partner",
          active_id: resId,
          active_ids: [resId],
          default_partner_id: resId,
        },
      },
      { onClose: () => this.afterDialog() },
    );
  }

  /** Open the standard dialog to schedule an activity. */
  async scheduleActivity() {
    const resId = await this.ensurePartner();
    if (!resId) {
      return;
    }
    await this.action.doAction(
      {
        type: "ir.actions.act_window",
        name: _t("Schedule Activity"),
        res_model: "mail.activity.schedule",
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
        context: {
          active_model: "res.partner",
          active_ids: [resId],
          active_id: resId,
        },
      },
      { onClose: () => this.afterDialog() },
    );
  }

  /** Open a planned activity in the standard dialog (edit, mark as done),
   * or a scheduled phone call in its form. */
  openActivity(activity) {
    if (activity.res_model === "crm.phonecall") {
      return this.action.doAction(
        {
          type: "ir.actions.act_window",
          name: activity.name,
          res_model: "crm.phonecall",
          views: [[false, "form"]],
          target: "new",
          res_id: activity.id,
        },
        { onClose: () => this.afterDialog() },
      );
    }
    return this.action.doAction(
      {
        type: "ir.actions.act_window",
        name: _t("Schedule Activity"),
        res_model: "mail.activity",
        view_mode: "form",
        views: [[false, "form"]],
        target: "new",
        res_id: activity.id,
        context: {
          default_res_model: "res.partner",
          default_res_id: this.partnerId,
        },
      },
      { onClose: () => this.afterDialog() },
    );
  }

  /** The attachments are managed in the usual form. */
  async openFullForm() {
    const action = await this.orm.call("res.partner", "action_open_full_form", [
      [this.partnerId],
    ]);
    return this.action.doAction(action);
  }
}

/**
 * Renderer of the partner form by context: the chatter is replaced by the
 * exchange history. The form compiler of mail (and web_chatter_position)
 * still decide where it goes; only this view uses this renderer.
 */
export class PartnerContextFormRenderer extends FormRenderer {
  setup() {
    super.setup();
    this.mailComponents = { ...this.mailComponents, Chatter: ExchangeHistory };
  }
}

registry.category("views").add("partner_context_form", {
  ...formView,
  Renderer: PartnerContextFormRenderer,
});

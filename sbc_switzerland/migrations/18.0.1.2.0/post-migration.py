from openupgradelib import openupgrade

# T3636: the rule "no child letter 1 year" now counts from the last child letter
# that reached the sponsor (or the start date), not from the start date only.
# The rule is noupdate and was configured in the database (responsible, active),
# so only the changed fields are written here, the rest is kept.


@openupgrade.migrate()
def migrate(env, version):
    rule = env.ref(
        "sbc_switzerland.letter_followup_no_child_letter_1y", raise_if_not_found=False
    )
    action = env.ref(
        "sbc_switzerland.letter_followup_no_child_letter_1y_action",
        raise_if_not_found=False,
    )
    if not rule or not action:
        return
    rule.write(
        {
            "name": "Sponsorship: no child letter for 1 year",
            "description": (
                "<p>Active sponsorships (S, SC, SWP), except those of the origin "
                '"unsponsored/surplus fund", where no letter from the child has '
                'reached the sponsor (state "Published to Global Partner") for '
                "1 year: 1 year after the last such letter, or after the start "
                "date when there is none.</p>"
            ),
            "trg_date_id": env.ref(
                "sbc_switzerland.field_recurring_contract__last_child_letter_date"
            ).id,
            "filter_domain": (
                '[("state", "=", "active"), ("type", "in", ["S", "SC", "SWP"]), '
                '("origin_id", "not any", '
                '[("name", "=", "unsponsored/surplus fund")])]'
            ),
        }
    )
    action.write(
        {
            "name": "Create activity: No child letter for 1 year",
            "activity_summary": "No child letter for 1 year",
            "activity_note": (
                "The sponsor has not received any letter from the child for "
                "1 year (since the last letter, or since the sponsorship start "
                "date)."
            ),
        }
    )

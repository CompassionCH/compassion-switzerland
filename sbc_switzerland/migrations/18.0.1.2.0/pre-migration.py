from openupgradelib import openupgrade

# T3636: fill the new stored field recurring.contract.last_child_letter_date in
# SQL. The column then exists before the module loads, so the ORM does not
# recompute it on every sponsorship. Same rule as _compute_last_child_letter_date.


@openupgrade.migrate()
def migrate(env, version):
    openupgrade.logged_query(
        env.cr,
        """
        ALTER TABLE recurring_contract
        ADD COLUMN IF NOT EXISTS last_child_letter_date date
        """,
    )
    openupgrade.logged_query(
        env.cr,
        """
        UPDATE recurring_contract rc
        SET last_child_letter_date = letter.last_date::date
        FROM (
            SELECT sponsorship_id, max(status_date) AS last_date
            FROM correspondence
            WHERE direction = 'Beneficiary To Supporter'
              AND state = 'Published to Global Partner'
            GROUP BY sponsorship_id
        ) letter
        WHERE letter.sponsorship_id = rc.id
        """,
    )
    openupgrade.logged_query(
        env.cr,
        """
        UPDATE recurring_contract
        SET last_child_letter_date = start_date::date
        WHERE last_child_letter_date IS NULL
        """,
    )

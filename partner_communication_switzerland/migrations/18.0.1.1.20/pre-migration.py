from openupgradelib import openupgrade

MODULE = "partner_communication_switzerland"


@openupgrade.migrate()
def migrate(env, version):
    # XML ids may not contain spaces. Databases created before that rule hold
    # this term under an id with a space: renaming it lets the data file match
    # it instead of creating it again, which the unique (src, lang) forbids.
    openupgrade.rename_xmlids(
        env.cr, [(f"{MODULE}.child_each of_fr", f"{MODULE}.child_each_of_fr")]
    )

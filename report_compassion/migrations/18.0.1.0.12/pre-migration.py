from openupgradelib import openupgrade


@openupgrade.migrate()
def migrate(env, version):
    """T3703: signatures.xml is no longer noupdate. Clear the flag in the DB so
    that the module update reloads the template (fixed info@ mailto link)."""
    openupgrade.set_xml_ids_noupdate_value(
        env, "report_compassion", ["user_signature"], False
    )

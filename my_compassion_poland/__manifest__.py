##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    @author: Noé Berdoz <nberdoz@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
# pylint: disable=C8101
{
    "name": "MyCompassion Poland",
    "summary": "MyCompassion for Compassion Polska, a company of the Swiss database",
    "version": "18.0.1.2.0",
    "category": "Website",
    "author": "Compassion CH",
    "license": "AGPL-3",
    "website": "https://github.com/CompassionCH/compassion-switzerland",
    "depends": [
        "crm_request",
        "my_compassion",
        "partner_communication_switzerland",
        "report_compassion",
        "sbc_compassion",
        "sbc_translation",
    ],
    "data": [
        "data/portal_invitation.xml",
        "data/res.lang.compassion.csv",
        "data/translation_competence.xml",
        "report/office_signature.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
}

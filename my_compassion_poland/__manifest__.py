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
    "version": "18.0.1.0.0",
    "category": "Website",
    "author": "Compassion CH",
    "license": "AGPL-3",
    "website": "https://github.com/CompassionCH/compassion-switzerland",
    "depends": [
        "my_compassion",
        "partner_communication_switzerland",
        "sbc_translation",
    ],
    "data": [
        "data/res.lang.compassion.csv",
        "data/translation_competence.xml",
        "data/portal_invitation.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
}

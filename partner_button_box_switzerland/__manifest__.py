##############################################################################
#
#       ______ Releasing children from poverty      _
#      / ____/___  ____ ___  ____  ____ ___________(_)___  ____
#     / /   / __ \/ __ `__ \/ __ \/ __ `/ ___/ ___/ / __ \/ __ \
#    / /___/ /_/ / / / / / / /_/ / /_/ (__  |__  ) / /_/ / / / /
#    \____/\____/_/ /_/ /_/ .___/\__,_/____/____/_/\____/_/ /_/
#                        /_/
#                            in Jesus' name
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################

# pylint: disable=C8101
{
    "name": "Compassion CH Partner Button Box",
    "summary": "Reorganize the partner stat buttons and fit them to the screen",
    "version": "18.0.1.0.0",
    "category": "Partner Management",
    "author": "Compassion CH",
    "license": "AGPL-3",
    "website": "https://github.com/CompassionCH/compassion-switzerland",
    "depends": [
        "web",
        "partner_compassion",
        # Modules adding a stat button on the partner form: they must be loaded
        # before this module so that its view can reorder their buttons.
        "account",
        "calendar",
        "crm",
        "event",
        "hr",
        "payment",
        "project",
        "sale",
        "survey",
        "crm_claim",
        "crm_phonecall",
        "crowdfunding_compassion",
        "helpdesk_mgmt",
        "interaction_resume",
        "partner_multi_relation",
        "survival_sponsorship_compassion",
    ],
    "data": ["views/res_partner_view.xml"],
    "assets": {
        "web.assets_backend": [
            "partner_button_box_switzerland/static/src/scss/button_box.scss",
            "partner_button_box_switzerland/static/src/js/button_box.js",
            "partner_button_box_switzerland/static/src/xml/button_box.xml",
        ],
    },
    "installable": True,
    "auto_install": False,
}

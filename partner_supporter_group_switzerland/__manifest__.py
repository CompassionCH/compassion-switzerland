#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Compassion CH - Partner Supporter Groups",
    "summary": "Partner kinds, supporter groups of individuals, work contacts "
    "and relations, as the base for hard and soft giving",
    "version": "18.0.1.0.0",
    "development_status": "Alpha",
    "license": "AGPL-3",
    "category": "Partner Management",
    "author": "Compassion CH",
    "website": "https://github.com/CompassionCH/compassion-switzerland",
    "depends": [
        "partner_compassion",
        "sponsorship_switzerland",
        "sponsorship_compassion",
        "partner_communication_switzerland",
        "survival_sponsorship_compassion",
        "crm_request",
        "partner_firstname",
        "partner_multi_relation",
        "partner_company_group",
        "interaction_resume",
        "base_location",
        "contacts",
        "account_add_gln",
        "account_invoice_transmit_method",
        "partner_autocomplete",
    ],
    "data": [
        "data/res_partner_relation_type_data.xml",
        "views/res_partner_views.xml",
        "views/res_partner_relation_views.xml",
        "views/res_partner_context_form.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "partner_supporter_group_switzerland/static/src/partner_context/*",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
}

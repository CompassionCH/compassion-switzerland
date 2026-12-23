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
        "partner_compassion",  # compassion-switzerland
        "sponsorship_switzerland",  # compassion-switzerland, tags that warn
        "sponsorship_compassion",  # compassion-modules
        "partner_communication_switzerland",  # compassion-switzerland, no paper
        "survival_sponsorship_compassion",  # compassion-modules, countries
        "crm_request",  # compassion-modules, cleanup of the duplicates
        "partner_firstname",  # OCA/partner-contact
        "partner_multi_relation",  # OCA/partner-contact
        "partner_company_group",  # OCA/partner-contact, hierarchy of companies
        "interaction_resume",  # compassion-modules
        "base_location",  # OCA/partner-contact
        "contacts",  # odoo
        # Fields of the member form, a copy of the contacts tab of the usual form
        "account_add_gln",  # odoo
        "account_invoice_transmit_method",  # OCA/account-invoicing
        "partner_autocomplete",  # odoo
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

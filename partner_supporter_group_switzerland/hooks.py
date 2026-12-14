#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import logging

_logger = logging.getLogger(__name__)

MODULE = "partner_supporter_group_switzerland"

# Titles of the partners that hold several persons
SUPPORTER_GROUP_TITLES = [
    "partner_compassion.res_partner_title_family",
    "partner_compassion.res_partner_title_mister_miss",
    "partner_compassion.res_partner_title_men",
    "partner_compassion.res_partner_title_ladies",
]

# Relation types created in the interface, without XML id: (en_US name,
# XML id given to it, influence)
EXISTING_RELATION_TYPES = [
    ("is director/founder of", "relation_type_director", "strong"),
    ("Is pastor of", "relation_type_pastor", "strong"),
    ("married to", "relation_type_married", "weak"),
    ("Parent(s) of", "relation_type_parent", "weak"),
    ("lives in same household as", "relation_type_same_household", "weak"),
    ("is a sibling of", "relation_type_sibling", "weak"),
    ("Is associated with", "relation_type_associated", "weak"),
]


def post_init_hook(env):
    _set_partner_kinds(env)
    _recompute_members(env)
    _map_relation_types(env)


def _set_partner_kinds(env):
    cr = env.cr
    title_ids = tuple(
        title.id
        for xmlid in SUPPORTER_GROUP_TITLES
        if (title := env.ref(xmlid, raise_if_not_found=False))
    ) or (0,)
    church_tag = (
        env["res.partner.category"]
        .with_context(lang="en_US")
        .search([("name", "=", "Church")], limit=1)
    )
    cr.execute(
        """
        UPDATE res_partner p SET partner_kind = CASE
            WHEN p.is_company AND EXISTS (
                SELECT 1 FROM res_partner_res_partner_category_rel r
                WHERE r.partner_id = p.id AND r.category_id = %(tag)s
            ) THEN 'church'
            WHEN p.is_company THEN 'organisation'
            WHEN p.parent_id IS NULL AND p.title IN %(titles)s
                THEN 'supporter_group'
            ELSE 'person'
        END
        """,
        {"tag": church_tag.id or 0, "titles": title_ids},
    )
    cr.execute(
        "SELECT id FROM res_partner WHERE is_church AND partner_kind != 'church'"
    )
    lost = [row[0] for row in cr.fetchall()]
    if lost:
        _logger.warning(
            "%s persons tagged Church are no longer churches, to review: %s",
            len(lost),
            lost,
        )
    cr.execute(
        """
        UPDATE res_partner SET is_church = (partner_kind = 'church')
        WHERE is_church IS DISTINCT FROM (partner_kind = 'church')
        """
    )
    cr.execute("SELECT partner_kind, count(*) FROM res_partner GROUP BY partner_kind")
    _logger.info("Partner kinds set: %s", dict(cr.fetchall()))
    env.invalidate_all()


def _recompute_members(env):
    """Members of supporter groups keep their own accounting and get their
    new display name."""
    partner_obj = env["res.partner"].with_context(active_test=False)
    members = partner_obj.search(
        [("parent_id.partner_kind", "=", "supporter_group"), ("type", "=", "contact")]
    )
    if not members:
        return
    descendants = partner_obj.search([("id", "child_of", members.ids)])
    env.add_to_compute(partner_obj._fields["commercial_partner_id"], descendants)
    env.add_to_compute(partner_obj._fields["complete_name"], members)
    env.flush_all()
    _logger.info("%s members of supporter groups recomputed", len(members))


def _map_relation_types(env):
    """Give an XML id to the relation types created in the interface."""
    type_obj = env["res.partner.relation.type"].with_context(lang="en_US")
    for name, xmlid, influence in EXISTING_RELATION_TYPES:
        if env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False):
            continue
        relation_type = type_obj.search([("name", "=", name)], limit=1)
        if not relation_type:
            continue
        env["ir.model.data"].create(
            {
                "module": MODULE,
                "name": xmlid,
                "model": relation_type._name,
                "res_id": relation_type.id,
                "noupdate": True,
            }
        )
        relation_type.influence = influence

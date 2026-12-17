#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import logging

from .models.res_partner import COMPANY_KINDS
from .tools.partner_dedup import clean_duplicates

_logger = logging.getLogger(__name__)

MODULE = "partner_supporter_group_switzerland"

# Titles of the partners that hold several persons. Friends of Compassion is
# also plural, but it is the salutation of the companies.
SUPPORTER_GROUP_TITLES = [
    "partner_compassion.res_partner_title_family",
    "partner_compassion.res_partner_title_mister_miss",
    "partner_compassion.res_partner_title_men",
    "partner_compassion.res_partner_title_ladies",
]
# Tags (English names) of the churches and of the foundations
CHURCH_TAGS = ["Church", "state church", "partnerchurch"]
FOUNDATION_TAG = "Foundation"
# Kind of a partner from its name (PostgreSQL regular expressions, matched
# without case). A name with a legal form is a business: an organisation.
KIND_NAME_PATTERNS = {
    "legal_form": r"\y(ag|gmbh|sa|s\.a\.|s[aà]rl|ltd|inc)(\y|$)",
    "church": r"(kirche|kirchgemeinde|church|[ée]glise|chiesa|paroisse|parrocchia"
    r"|pfingstgemeinde|baptistengemeinde|missionsgemeinde)\y|\y(feg|icf|vineyard)\y",
    "foundation": r"stiftung|\y(fondation|fondazione|foundation|fundaci[oó]n"
    r"|stichting)\y",
    "association": r"verein\y|verband\y|club\y|\y(vereinigung|association"
    r"|associazione|f[ée]d[ée]ration)\y|\ye\.\s?v\.",
    "school": r"schule\y|\y([ée]cole|scuola|school)\y",
    # A first name holding several persons: "Karin und Martin"
    "couple": r"\s(und|u\.|et|e|and|&)\s|,\s*\w",
}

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
    # The duplicates go first, so that only the partners kept get a kind
    clean_duplicates(env, _group_title_ids(env))
    _set_partner_kinds(env)
    _recompute_members(env)
    _map_relation_types(env)


def _group_title_ids(env):
    return tuple(
        title.id
        for xmlid in SUPPORTER_GROUP_TITLES
        if (title := env.ref(xmlid, raise_if_not_found=False))
    ) or (0,)


def _set_partner_kinds(env, partner_ids=None):
    """Give the existing partners their kind, from their tags, title and name.
    The first matching rule wins (roadmap D2.13 and D2.14).

    :param partner_ids: only these partners (the ones kept by a merge)
    """
    env.flush_all()
    cr = env.cr
    title_ids = _group_title_ids(env)
    tag_obj = env["res.partner.category"].with_context(lang="en_US")
    church_tags = tuple(tag_obj.search([("name", "in", CHURCH_TAGS)]).ids) or (0,)
    foundation_tags = tuple(tag_obj.search([("name", "=", FOUNDATION_TAG)]).ids) or (0,)
    scope = "WHERE p.id IN %(partner_ids)s" if partner_ids is not None else ""
    cr.execute(
        f"""
        WITH kinds AS (
            SELECT p.id, CASE
                -- Companies
                WHEN p.is_company AND (p.is_church OR EXISTS (
                    SELECT 1 FROM res_partner_res_partner_category_rel r
                    WHERE r.partner_id = p.id
                    AND r.category_id IN %(church_tags)s
                )) THEN 'church'
                WHEN p.is_company AND p.name ~* %(legal_form)s
                    THEN 'organisation'
                WHEN p.is_company AND p.name ~* %(church)s THEN 'church'
                WHEN p.is_company AND (p.name ~* %(foundation)s OR EXISTS (
                    SELECT 1 FROM res_partner_res_partner_category_rel r
                    WHERE r.partner_id = p.id
                    AND r.category_id IN %(foundation_tags)s
                )) THEN 'foundation'
                WHEN p.is_company AND p.name ~* %(association)s
                    THEN 'association'
                WHEN p.is_company THEN 'organisation'
                -- Persons: only the partners without parent can be groups
                -- or companies, the others are their contacts and addresses
                WHEN p.parent_id IS NOT NULL THEN 'person'
                WHEN p.title IN %(titles)s THEN 'supporter_group'
                WHEN p.firstname ~* %(couple)s THEN 'supporter_group'
                -- A company recorded as a person (not an e-mail as name)
                WHEN COALESCE(p.firstname, '') = ''
                    AND position('@' IN p.name) = 0 THEN CASE
                    WHEN p.name ~* %(legal_form)s THEN 'organisation'
                    WHEN p.name ~* %(church)s THEN 'church'
                    WHEN p.name ~* %(foundation)s THEN 'foundation'
                    WHEN p.name ~* %(association)s THEN 'association'
                    WHEN p.name ~* %(school)s THEN 'organisation'
                    ELSE 'person'
                END
                ELSE 'person'
            END AS kind
            FROM res_partner p
            {scope}
        )
        UPDATE res_partner p
        SET partner_kind = kinds.kind,
            is_company = kinds.kind IN %(company_kinds)s
        FROM kinds
        WHERE kinds.id = p.id
        AND (p.partner_kind IS DISTINCT FROM kinds.kind
             OR p.is_company IS DISTINCT FROM (kinds.kind IN %(company_kinds)s))
        """,
        {
            "church_tags": church_tags,
            "foundation_tags": foundation_tags,
            "titles": title_ids,
            "company_kinds": COMPANY_KINDS,
            "partner_ids": tuple(partner_ids or ()) or (0,),
            **KIND_NAME_PATTERNS,
        },
    )
    _logger.info("Partner kind set on %s partners", cr.rowcount)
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
    _logger.info("Partner kinds: %s", dict(cr.fetchall()))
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

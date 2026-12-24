#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Install hook: cleanup of the duplicates, kinds of the existing partners and
XML ids of the relation types created in the interface.

- SUPPORTER_GROUP_TITLES: Friends of Compassion is also plural, but it is the
  salutation of the companies.
- KIND_NAME_PATTERNS: PostgreSQL regular expressions, matched without case.
  "couple" is a first name holding several persons: "Karin und Martin".
- EXISTING_RELATION_TYPES: en_US name, XML id given to it, influence.
"""

import logging

from .models.res_partner import COMPANY_KINDS
from .tools.partner_dedup import clean_duplicates

_logger = logging.getLogger(__name__)

MODULE = "partner_supporter_group_switzerland"

SUPPORTER_GROUP_TITLES = [
    "partner_compassion.res_partner_title_family",
    "partner_compassion.res_partner_title_mister_miss",
    "partner_compassion.res_partner_title_men",
    "partner_compassion.res_partner_title_ladies",
]
CHURCH_TAGS = ["Church", "state church", "partnerchurch"]
FOUNDATION_TAG = "Foundation"
KIND_NAME_PATTERNS = {
    "legal_form": r"\y(ag|gmbh|sa|s\.a\.|s[aà]rl|ltd|inc)(\y|$)",
    "church": r"(kirche|kirchgemeinde|church|[ée]glise|chiesa|paroisse|parrocchia"
    r"|pfingstgemeinde|baptistengemeinde|missionsgemeinde)\y|\y(feg|icf|vineyard)\y",
    "foundation": r"stiftung|\y(fondation|fondazione|foundation|fundaci[oó]n"
    r"|stichting)\y",
    "association": r"verein\y|verband\y|club\y|\y(vereinigung|association"
    r"|associazione|f[ée]d[ée]ration)\y|\ye\.\s?v\.",
    "school": r"schule\y|\y([ée]cole|scuola|school)\y",
    "couple": r"\s(und|u\.|et|e|and|&)\s|,\s*\w",
}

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
    """The duplicates go first, so that only the partners kept get a kind."""
    clean_duplicates(env, _group_title_ids(env))
    _set_partner_kinds(env)
    _recompute_members(env)
    _recompute_churches(env)
    _map_relation_types(env)


def _group_title_ids(env):
    return tuple(
        title.id
        for xmlid in SUPPORTER_GROUP_TITLES
        if (title := env.ref(xmlid, raise_if_not_found=False))
    ) or (0,)


def _kinds_query(env, partner_ids=None):
    """Query of the kind of the partners (id, kind) with its parameters, from their
    tags, title and name. The first matching rule wins.

    - Companies: a name with a legal form is a business, an organisation.
    - Persons: only the partners without parent can be groups or companies, the
      others are their contacts and addresses. Without a first name, the name of
      a company, not an e-mail, is a company recorded as a person.

    :param partner_ids: only these partners (the ones kept by a merge)
    """
    tag_obj = env["res.partner.category"].with_context(lang="en_US")
    church_tags = tuple(tag_obj.search([("name", "in", CHURCH_TAGS)]).ids) or (0,)
    foundation_tags = tuple(tag_obj.search([("name", "=", FOUNDATION_TAG)]).ids) or (0,)
    scope = "WHERE p.id IN %(partner_ids)s" if partner_ids is not None else ""
    query = f"""
            SELECT p.id, CASE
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
                WHEN p.parent_id IS NOT NULL THEN 'person'
                WHEN p.title IN %(titles)s THEN 'supporter_group'
                WHEN p.firstname ~* %(couple)s THEN 'supporter_group'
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
    """
    return query, {
        "church_tags": church_tags,
        "foundation_tags": foundation_tags,
        "titles": _group_title_ids(env),
        "partner_ids": tuple(partner_ids or ()) or (0,),
        **KIND_NAME_PATTERNS,
    }


def _kinds_by_rules(env, partner_ids):
    """Kind the rules give to these partners as they are now: {id: kind}."""
    env.flush_all()
    env.cr.execute(*_kinds_query(env, partner_ids))
    return dict(env.cr.fetchall())


def _set_partner_kinds(env, partner_ids=None):
    """Give the existing partners their kind (see _kinds_query), in SQL. The stored
    fields that depend on it are marked as changed.

    :param partner_ids: only these partners (the ones kept by a merge)
    """
    env.flush_all()
    cr = env.cr
    query, params = _kinds_query(env, partner_ids)
    cr.execute(
        f"""
        WITH kinds AS ({query})
        UPDATE res_partner p
        SET partner_kind = kinds.kind,
            is_company = kinds.kind IN %(company_kinds)s
        FROM kinds
        WHERE kinds.id = p.id
        AND (p.partner_kind IS DISTINCT FROM kinds.kind
             OR p.is_company IS DISTINCT FROM (kinds.kind IN %(company_kinds)s))
        RETURNING p.id
        """,
        {**params, "company_kinds": COMPANY_KINDS},
    )
    changed = {row[0] for row in cr.fetchall()}
    _logger.info("Partner kind set on %s partners", cr.rowcount)
    scope = "AND id IN %(partner_ids)s" if partner_ids is not None else ""
    cr.execute(
        f"""
        SELECT id FROM res_partner
        WHERE is_church AND partner_kind != 'church' {scope}
        """,
        params,
    )
    lost = [row[0] for row in cr.fetchall()]
    if lost:
        _logger.warning(
            "%s persons tagged Church are no longer churches, to review: %s",
            len(lost),
            lost,
        )
    cr.execute(
        f"""
        UPDATE res_partner SET is_church = (partner_kind = 'church')
        WHERE is_church IS DISTINCT FROM (partner_kind = 'church') {scope}
        RETURNING id
        """,
        params,
    )
    changed |= {row[0] for row in cr.fetchall()}
    if partner_ids is None:
        cr.execute(
            "SELECT partner_kind, count(*) FROM res_partner GROUP BY partner_kind"
        )
        _logger.info("Partner kinds: %s", dict(cr.fetchall()))
    env.invalidate_all()
    env["res.partner"].browse(sorted(changed)).modified(
        ["partner_kind", "is_company", "is_church"]
    )
    _clear_church_of_churches(env, partner_ids)


def _clear_church_of_churches(env, partner_ids=None):
    """A church can't have a church (_check_church_id): a partner that becomes one
    loses its own."""
    domain = [("partner_kind", "=", "church"), ("church_id", "!=", False)]
    if partner_ids is not None:
        domain.append(("id", "in", list(partner_ids)))
    churches = env["res.partner"].with_context(active_test=False).search(domain)
    if churches:
        _logger.warning(
            "%s churches were linked to another church, to review: %s",
            len(churches),
            {church.id: church.church_id.id for church in churches},
        )
        churches.write({"church_id": False})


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


def _recompute_churches(env):
    """The stored member count of the churches leaves out the supporter groups
    with members, and the cleanup set the groups and their members in SQL. Only the
    partners that have or had members are counted again."""
    env.flush_all()
    env.cr.execute(
        """
        SELECT church_id FROM res_partner WHERE church_id IS NOT NULL
        UNION
        SELECT id FROM res_partner WHERE church_member_count > 0
        """
    )
    churches = env["res.partner"].browse([row[0] for row in env.cr.fetchall()])
    env.add_to_compute(churches._fields["church_member_count"], churches)
    churches.flush_recordset(["church_member_count"])
    _logger.info("Members of %s churches counted again", len(churches))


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

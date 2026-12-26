#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Cleanup of the duplicated persons, before the kinds are set.

It runs after the one of T3642 (crm_request), which already merged the
persons with the same name and e-mail, zip, birthdate or street. Only the
active partners are looked at; persons are the partners without parent that
are not companies.

1. The children of a person that carry nothing of their own (name, e-mail,
   address, phone numbers, birthdate) are archived, their relations moved to the
   parent.
2. The persons with the last name and address of a family become its members. A
   family is a partner with a plural title, or with the first names of a couple.
3. The persons with the same last name and other first names, sharing an
   e-mail or an address (spouses, households), become the members of a new
   supporter group.
4. The same person recorded several times is merged, in jobs: same e-mail and
   first name (or one missing), same name and address, same name and phone. A
   family is never merged with one of its persons.
   Partners with more than one user or running sponsorship are never merged:
   a review activity is scheduled instead.

The database is shared by several offices: partners of different companies are
never put together nor merged. A partner without company goes with any other.

RUNNING_CONTRACT leaves out the ended sponsorships, which are moved to the kept
partner. INFO_FIELDS are counted to keep the partner with the most information.
COUPLE_NAME finds the first names of a couple ("Karin und Martin"), here and in the
SQL rules of the kinds.
"""

import logging
import re
import unicodedata
from collections import defaultdict

from odoo.addons.crm_request.tools import partner_cleanup as cleanup

_logger = logging.getLogger(__name__)

RUNNING_CONTRACT = "state NOT IN ('terminated', 'cancelled')"
COUPLE_NAME = r"\s(und|u\.|et|e|and|&)\s|,\s*\w"
MISTER = "base.res_partner_title_mister"
MADAM = "base.res_partner_title_madam"
GROUP_TITLE_BY_GENDERS = {
    frozenset({MISTER, MADAM}): "partner_compassion.res_partner_title_mister_miss",
    frozenset({MISTER}): "partner_compassion.res_partner_title_men",
    frozenset({MADAM}): "partner_compassion.res_partner_title_ladies",
}
GROUP_TITLE_DEFAULT = "partner_compassion.res_partner_title_family"
INFO_FIELDS = (
    "firstname",
    "email",
    "phone",
    "mobile",
    "street",
    "zip",
    "city",
    "birthdate_date",
    "title",
)
REVIEW_SUMMARY = "Review possible duplicates of this contact"


def clean_duplicates(env, group_title_ids, partner_ids=None):
    """Run the cleanup. ``partner_ids`` limits it to these partners (tests).
    The rules read the partners in SQL: the pending computations are written
    first.

    :param group_title_ids: ids of the plural titles of the supporter groups
    """
    env.flush_all()
    archive_redundant_children(env, partner_ids)
    attach_members(env, group_title_ids, partner_ids)
    group_households(env, group_title_ids, partner_ids)
    enqueue_merges(env, group_title_ids, partner_ids)


def _key(text):
    """Lower case, without accents nor spaces at both ends."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


def _street_key(street):
    return re.sub(r"[\s.,-]+", "", _key(street))


def _phone_keys(*numbers):
    """The last 9 digits, so that 0041 79..., +41 79... and 079... match."""
    digits = (re.sub(r"\D", "", number or "") for number in numbers)
    return {d[-9:] for d in digits if len(d) >= 9}


def _compatible_names(one, other):
    """Whether two partners, rows or records, can be the same person: the same full
    name, or no other first name nor last name (either may lack one)."""
    if _key(one["name"]) == _key(other["name"]):
        return True
    return all(
        not _key(one[field])
        or not _key(other[field])
        or _key(one[field]) == _key(other[field])
        for field in ("firstname", "lastname")
    )


def _is_family(row, group_title_ids):
    """Whether a person is a couple or a family, as for its kind: from its title, or
    from its first names."""
    return row["title"] in group_title_ids or bool(
        re.search(COUPLE_NAME, row["firstname"] or "", re.IGNORECASE)
    )


def _scope(column, partner_ids):
    if partner_ids is None:
        return "", {}
    return f" AND {column} IN %(scope)s", {"scope": tuple(partner_ids) or (0,)}


def _read_persons(cr, partner_ids=None):
    """The active persons without parent, with the keys of the rules: "home" is the
    address when its town is known, "companies" the companies of the partner and of
    its contacts."""
    scope, params = _scope("p.id", partner_ids)
    cr.execute(
        f"""
        SELECT p.id, p.firstname, p.lastname, p.name, p.email,
            p.email_normalized, p.phone, p.mobile, p.street, p.zip, p.city,
            p.birthdate_date, p.title, p.lang, p.company_id
        FROM res_partner p
        WHERE p.active AND p.parent_id IS NULL
        AND NOT COALESCE(p.is_company, false){scope}
        """,
        params,
    )
    rows = cr.dictfetchall()
    cr.execute(
        "SELECT DISTINCT parent_id, company_id FROM res_partner "
        "WHERE active AND parent_id IS NOT NULL AND company_id IS NOT NULL"
    )
    companies = defaultdict(set)
    for parent_id, company_id in cr.fetchall():
        companies[parent_id].add(company_id)
    persons = {}
    for row in rows:
        street = _street_key(row["street"])
        town = (row["zip"] or "").strip() or _key(row["city"])
        row["first"] = _key(row["firstname"])
        row["last"] = _key(row["lastname"])
        row["full"] = _key(row["name"])
        row["email_key"] = row["email_normalized"] or ""
        row["address"] = (street, town) if street else None
        row["home"] = row["address"] if town else None
        row["companies"] = companies[row["id"]] | {row["company_id"]} - {None}
        row["phones"] = _phone_keys(row["phone"], row["mobile"])
        row["info"] = sum(1 for field in INFO_FIELDS if row[field])
        persons[row["id"]] = row
    return persons


def _compatible_addresses(rows):
    """At most one address among the partners (the others have none)."""
    return len({r["address"] for r in rows if r["address"]}) <= 1


def _compatible_companies(rows):
    """At most one company among the partners and their contacts (the others have
    none)."""
    return len(set().union(*(r["companies"] for r in rows))) <= 1


def _add_usage(cr, persons):
    """Tell which persons have a user or a running sponsorship, and count their
    invoices."""
    ids = tuple(persons) or (0,)
    for person in persons.values():
        person["protected"] = []
        person["invoices"] = 0
    cr.execute("SELECT partner_id FROM res_users WHERE partner_id IN %s", (ids,))
    for (partner_id,) in cr.fetchall():
        persons[partner_id]["protected"].append("a user")
    cr.execute(
        f"""
        SELECT DISTINCT pid FROM (
            SELECT partner_id AS pid FROM recurring_contract
            WHERE {RUNNING_CONTRACT}
            UNION ALL SELECT correspondent_id FROM recurring_contract
            WHERE {RUNNING_CONTRACT}
        ) c WHERE pid IN %s
        """,
        (ids,),
    )
    for (partner_id,) in cr.fetchall():
        persons[partner_id]["protected"].append("a running sponsorship")
    cr.execute(
        "SELECT partner_id, count(*) FROM account_move "
        "WHERE partner_id IN %s AND move_type LIKE 'out_%%' GROUP BY 1",
        (ids,),
    )
    for partner_id, count in cr.fetchall():
        persons[partner_id]["invoices"] = count


def _set_members(env, members):
    """Attach the persons to their supporter group, in SQL to avoid the
    overrides of res.partner for thousands of contacts. The accounting and the
    display names of the members are recomputed after the kinds are set.

    :param members: dict member id -> supporter group id
    """
    if not members:
        return
    env.cr.executemany(
        "UPDATE res_partner SET parent_id = %s, type = 'contact' WHERE id = %s",
        [(group_id, member_id) for member_id, group_id in members.items()],
    )
    env.invalidate_all()


def archive_redundant_children(env, partner_ids=None):
    """Archive the other addresses and e-mail aliases of a person that carry
    nothing of their own; their relations go to the person. The contacts of a
    company are other people, the members (type contact) are kept, and so are the
    children with another name."""
    cr = env.cr
    scope, params = _scope("c.id", partner_ids)
    cr.execute(
        f"""
        SELECT c.id, c.parent_id, c.name, c.firstname, c.lastname,
            p.name AS parent_name, p.firstname AS parent_firstname,
            p.lastname AS parent_lastname
        FROM res_partner c
        JOIN res_partner p ON p.id = c.parent_id
        WHERE c.active AND p.active AND NOT COALESCE(p.is_company, false)
        AND c.type IN ('other', 'email_alias')
        AND COALESCE(c.company_id, p.company_id, 0)
            = COALESCE(p.company_id, c.company_id, 0)
        AND NOT EXISTS (SELECT 1 FROM res_users u WHERE u.partner_id = c.id)
        AND NOT EXISTS (
            SELECT 1 FROM recurring_contract x
            WHERE (x.partner_id = c.id OR x.correspondent_id = c.id)
            AND x.{RUNNING_CONTRACT}
        ){scope}
        """,
        params,
    )
    parents = {
        row["id"]: row["parent_id"]
        for row in cr.dictfetchall()
        if _compatible_names(
            row,
            {
                field: row[f"parent_{field}"]
                for field in ("name", "firstname", "lastname")
            },
        )
    }
    if not parents:
        return
    redundant, _with_email = cleanup.classify_aliases(cr, parents)
    main = {child: parents[child] for child in redundant}
    if main:
        cleanup.move_relations(env, main)
        cr.execute(
            "UPDATE res_partner SET active = false WHERE id IN %s", (tuple(main),)
        )
        cleanup.reset_interactions(cr, set(main.values()))
        env.invalidate_all()
    _logger.info("%s children without data of their own archived", len(main))


def attach_members(env, group_title_ids, partner_ids=None):
    """A person with the last name and address of a partner with a plural title
    becomes its member. A person matching several groups is left as it is, and so
    are the persons of several companies matching the same group."""
    persons = _read_persons(env.cr, partner_ids)
    groups = defaultdict(list)
    for person in persons.values():
        if person["home"] and _is_family(person, group_title_ids):
            groups[(person["last"], person["home"])].append(person["id"])
    matches = defaultdict(list)
    ambiguous = 0
    for person in persons.values():
        if not person["first"] or _is_family(person, group_title_ids):
            continue
        matching = [
            group_id
            for group_id in groups.get((person["last"], person["home"]), [])
            if _compatible_companies([person, persons[group_id]])
        ]
        if len(matching) == 1:
            matches[matching[0]].append(person["id"])
        elif matching:
            ambiguous += 1
    members = {}
    for group_id, ids in matches.items():
        if _compatible_companies([persons[pid] for pid in (group_id, *ids)]):
            members.update(dict.fromkeys(ids, group_id))
        else:
            ambiguous += len(ids)
    _set_members(env, members)
    _logger.info(
        "%s persons attached to %s supporter groups, %s matching several groups "
        "or of several companies left as they are",
        len(members),
        len(set(members.values())),
        ambiguous,
    )


def group_households(env, group_title_ids, partner_ids=None):
    """Persons with the same last name and other first names, sharing an
    e-mail (spouses sharing a mailbox) or an address (a household), with a
    compatible address. If one of them is a family, the others become its
    members, whether or not it has a first name; otherwise a new supporter
    group gets them all as members. Persons with the same first name are the same
    person, merged later."""
    persons = _read_persons(env.cr, partner_ids)
    keys = defaultdict(list)
    for person in persons.values():
        if not person["last"]:
            continue
        if person["email_key"]:
            keys[("email", person["last"], person["email_key"])].append(person["id"])
        if person["home"]:
            keys[("home", person["last"], person["home"])].append(person["id"])
    members = {}
    created = 0
    for ids in _clusters(keys):
        rows = [persons[pid] for pid in ids]
        families = [r for r in rows if _is_family(r, group_title_ids)]
        firsts = [r["first"] for r in rows if r not in families]
        if (
            len(families) > 1
            or not all(firsts)
            or len(set(firsts)) < len(firsts)
            or not _compatible_addresses(rows)
            or not _compatible_companies(rows)
        ):
            continue
        if families:
            group_id = families[0]["id"]
        else:
            group_id = _create_group(env, rows).id
            created += 1
        for row in rows:
            if row["id"] != group_id:
                members[row["id"]] = group_id
    _set_members(env, members)
    _logger.info(
        "%s persons sharing an e-mail or an address put in supporter groups "
        "(%s new groups)",
        len(members),
        created,
    )


def _create_group(env, rows):
    """A supporter group for the persons: the last name, address, e-mail and
    language of the person with an address, the company of the persons, the title
    from their titles. A member
    without Mister or Madam makes the group a family. When the members have
    several e-mails, none is the one of the group."""
    partners = env["res.partner"].with_context(tracking_disable=True)
    source = partners.browse(
        next((r["id"] for r in rows if r["address"]), rows[0]["id"])
    )
    emails = {r["email"] for r in rows if r["email"]}
    gender_titles = {
        title.id: xmlid
        for xmlid in (MISTER, MADAM)
        if (title := env.ref(xmlid, raise_if_not_found=False))
    }
    genders = frozenset(gender_titles.get(row["title"]) for row in rows)
    group_title = env.ref(
        GROUP_TITLE_BY_GENDERS.get(genders, GROUP_TITLE_DEFAULT),
        raise_if_not_found=False,
    )
    return partners.create(
        {
            "partner_kind": "supporter_group",
            "lastname": source.lastname,
            "title": group_title.id if group_title else False,
            "street": source.street,
            "street2": source.street2,
            "street3": source.street3,
            "zip": source.zip,
            "city": source.city,
            "state_id": source.state_id.id,
            "country_id": source.country_id.id,
            "email": emails.pop() if len(emails) == 1 else False,
            "lang": source.lang,
            "company_id": next(
                (r["company_id"] for r in rows if r["company_id"]), False
            ),
        }
    )


def _same_person(rows, group_title_ids):
    """Whether the rows can all be the same person: one first name at most, and no
    family beside a person with a first name."""
    families = [r for r in rows if _is_family(r, group_title_ids)]
    people = [r for r in rows if r["first"] and r not in families]
    return len({r["first"] for r in rows if r["first"]}) <= 1 and not (
        families and people
    )


def _find_duplicate_groups(persons, group_title_ids):
    """Groups of ids of the same person, linked by any rule: same name and
    address, same name and phone, or same e-mail with the same first name (or one
    missing) and a compatible address. A family sharing the e-mail of one of its
    persons is left out. The rules can link different people through a record
    without a first name: see _same_person."""
    keys = defaultdict(list)
    by_email = defaultdict(list)
    for person in persons.values():
        if person["email_key"] and person["last"]:
            by_email[(person["email_key"], person["last"])].append(person)
        if person["full"] and person["home"]:
            keys[("address", person["full"], person["home"])].append(person["id"])
        if person["full"]:
            for phone in person["phones"]:
                keys[("phone", person["full"], phone)].append(person["id"])
    for email, sharing in by_email.items():
        single = [r for r in sharing if not _is_family(r, group_title_ids)]
        rows = single if any(r["first"] for r in single) else sharing
        if _same_person(rows, group_title_ids) and _compatible_addresses(rows):
            keys[("email",) + email] = [r["id"] for r in rows]
    return _clusters(keys)


def _clusters(keys):
    """Groups of ids linked by sharing any key (union-find).

    :param keys: dict key -> list of ids
    """
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for ids in keys.values():
        for other in ids[1:]:
            parent[find(other)] = find(ids[0])
    clusters = defaultdict(list)
    for partner_id in list(parent):
        clusters[find(partner_id)].append(partner_id)
    return [sorted(ids) for ids in clusters.values() if len(ids) > 1]


def enqueue_merges(env, group_title_ids, partner_ids=None):
    """One job per kept partner, merging its duplicates in it. With other
    birthdates, the same name is another person (a relative...). Partners of
    different companies belong to different offices."""
    persons = _read_persons(env.cr, partner_ids)
    groups = _find_duplicate_groups(persons, group_title_ids)
    involved = {pid: persons[pid] for group in groups for pid in group}
    _add_usage(env.cr, involved)
    partners = env["res.partner"]
    jobs = merged = flagged = different = companies = several = 0
    for ids in groups:
        rows = [persons[pid] for pid in ids]
        if not _same_person(rows, group_title_ids):
            several += 1
            continue
        if len({r["birthdate_date"] for r in rows if r["birthdate_date"]}) > 1:
            different += 1
            continue
        if not _compatible_companies(rows):
            companies += 1
            continue
        protected = [r for r in rows if r["protected"]]
        if len(protected) > 1:
            cleanup.schedule_review(
                env,
                partners.browse(protected[0]["id"]),
                REVIEW_SUMMARY,
                [
                    (
                        partners.browse(r["id"]),
                        "possible duplicate, linked to "
                        + (" and ".join(r["protected"]) or "nothing"),
                    )
                    for r in rows
                ],
            )
            flagged += 1
            continue
        main = (protected or [max(rows, key=_merge_rank)])[0]
        duplicate_ids = [r["id"] for r in rows if r is not main]
        partners.browse(main["id"]).with_delay_sh(
            "_dedup_merge",
            duplicate_ids,
            channel="root.res_partner",
            identity_key=f"res.partner._dedup_merge.{main['id']}",
        )
        jobs += 1
        merged += len(duplicate_ids)
    _logger.info(
        "%s groups of duplicates: %s partners to merge in %s jobs, %s flagged for "
        "review, %s with other birthdates, %s of several companies and %s of several "
        "people left as they are",
        len(groups),
        merged,
        jobs,
        flagged,
        different,
        companies,
        several,
    )


def merge_obstacle(env, partner, duplicate):
    """Why a duplicate can't be merged in a partner any more, or an empty text.
    The job may run long after the cleanup: meanwhile the duplicate can have got a
    user or a sponsorship, or another company, and the staff can have corrected a
    name or a birthdate."""
    env.flush_all()
    usage = {duplicate.id: {}}
    _add_usage(env.cr, usage)
    protected = usage[duplicate.id]["protected"]
    if protected:
        return "linked to " + " and ".join(protected)
    if not _compatible_names(partner, duplicate):
        return "with another name"
    birthdates = {p.birthdate_date for p in partner | duplicate if p.birthdate_date}
    if len(birthdates) > 1:
        return "with another birthdate"
    companies = [
        {"companies": set((p | p.child_ids).company_id.ids)}
        for p in partner | duplicate
    ]
    return "" if _compatible_companies(companies) else "of another company"


def _merge_rank(row):
    """The partner kept by a merge: the most invoices, then the most
    information, then the oldest."""
    return (row["invoices"], row["info"], -row["id"])

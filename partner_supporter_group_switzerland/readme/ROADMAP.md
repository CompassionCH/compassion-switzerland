This roadmap holds what is still to decide or to build. What is done is
described by the code; the decisions behind it are in the git history of this
file. The points come from the T3758 specification, the PGE work document for
data cleaning (amended on 28.05.2026 after the exchange with Compassion UK) and
a review of the code. Volumes come from an anonymised copy of the v18 database
and must be recomputed on production.

Each point has a number so that it can be referred to in reviews and commits.
The numbers don't change when other points are removed.

## 1. Scope and placement

- **D1.1 Location of the generic part.** The specification puts partner kinds,
  supporter groups, relations and giving in compassion-modules, to share them
  with
  the Nordic offices. The module starts in compassion-switzerland. Decide
  whether the generic part moves to compassion-modules later, once the Nordic
  offices confirm that it fits them, and which parts stay Swiss (tax receipts,
  communication rules, salutations).
- **D1.2 One module or several.** Proposal: this foundation module (kinds,
  supporter groups, work contacts, relation types), a split module holding the
  migration wizard and the mass action (it can be uninstalled once the data is
  clean), a giving module (soft credit, giving report) and a communication
  module that depends on partner_communication_switzerland.
- **D1.3 Vocabulary: supporter group (preferred, not final).** The PGE
  amendment speaks of a "supporter group", the UK term, where the
  specification says "household" (foyer). The model compassion.household
  already exists in child_compassion for the beneficiary's family, so
  "household" would be ambiguous in code and in the interface. Preferred term:
  supporter group (module partner_supporter_group_switzerland, partner_kind
  value supporter_group). Still to confirm, with the labels in each language,
  following the translation glossary.

## 2. Data model of res.partner

Principle: add as few fields as possible and keep the standard meaning of the
fields of Odoo and of the OCA modules, to keep maintenance low.

- **D2.5 Remaining effects of the supporter group tree (accepted).** The "child
  of" domains don't go through the commercial partner. These effects are
  accepted as they are:
  - the contract and event filters on a supporter group also show the members'
    records (wanted);
  - the portal rules of Odoo let a login on a supporter group see the members'
    invoices (1 886 logins stay on supporter groups after the split);
  - validating a mandate of the supporter group also triggers the members'
    contracts
    waiting for an LSV mandate (sponsorship_switzerland,
    account_banking_mandate.py, _trigger_contracts);
  - the reconciliation model matching on the commercial partner (T3677)
    proposes the members' open items for a payment of the supporter group.
- **D2.7 Children (decided).** A child becomes a contact under the supporter
  group
  only when its first name and birth date are known and useful
  (partner_contact_birthdate is installed), with the parents' consent (nLPD /
  GDPR). No field for the number of children: names found during the split
  without a birth date go to the notes of the supporter group.
- **D2.8 Salutations.** salutation (partner_salutation), informal_salutation,
  plural, dear_firstname (partner_communication_switzerland) and
  short_address (thankyou_letters) are already computed from the title and the
  name. Compute them from the members for a supporter group instead of adding
  fields. Decide whether they must stay editable.
- **D2.9 Donor status.** Prospect, one-time donor, regular donor or sponsor,
  former donor. The PGE document makes a donor former after 12 months without
  a gift, the specification after 24 months. Decide the threshold, and whether
  it is a stored field or only a search filter.
- **D2.10 Work contacts.** A contact of type contact whose parent is a company
  is a work contact. The selections, the statistics and the split must leave
  them out. A person who starts giving privately gets an own partner, linked to
  the work contact.
- **D2.11 Link between a work contact and the person.** The relation type "is
  work contact of" links them. Decide whether the name, title and language of
  the work contact follow the person.
- **D2.12 Churches.** The church denomination replaces the tag "state church"
  (369 partners): free text, selection or configurable model. The persons
  tagged Church (15), listed in the log of the install, are reviewed by hand.

## 3. Relations (partner_multi_relation)

- **D3.2 Influence.** The install sets "is part of" (strong) for
  director/founder of, pastor of and board member of, and "has a relation with"
  (weak) for the others. Confirm the category of each type before it carries
  soft credit.
- **D3.3 New types.** Still missing: owner or influencer of a company (extend
  director/founder of), influencer of a church.
- **D3.5 Existing family relations.** "lives in same household as" (128) and
  "married to" (99) become supporter groups during the split. Parent of (148)
  and
  sibling of (50) are cleaned up and kept.

## 4. Hard and soft giving

To validate with the author of the PGE document.

- **D4.1 Measures.** The PGE document adds the supporter group gifts to the
  hard
  giving of each member and counts the whole network, own gifts included, as
  soft giving: its example totals 22 600 of hard giving for 15 200 received.
  Proposal: three measures. Fiscal hard (who paid and gets the receipt, the
  only measure that can be added up), supporter group generosity (hard of the
  supporter group and its members, shown on each) and network (total of all the
  partners linked by "is part of" relations). Decide their labels on the
  form.
- **D4.2 Network depth.** Unlimited, step by step, or two levels.
- **D4.3 Soft credit share.** 100 % for each supporter group member, or split.
- **D4.4 Supporter group for every donor.** The PGE document links every
  sponsorship to a supporter group, even for a donor alone. Option A: a group
  created for every donor, as in Salesforce NPSP. Option B (specification):
  a supporter group only for several persons, a person alone being its own
  mailing unit. Decide also whether the group is always the payer or only the
  mailing unit.
- **D4.5 Ambassador influence.** Whether the partner of an event origin gets
  the credit of every sponsorship of the event or only when the contract has
  no ambassador; whether the influence spreads into the network measure
  (proposal: no, it stays personal); whether a member's influence shows on
  the supporter group.
- **D4.6 Computation.** A SQL view (res.partner.giving) over paid customer
  invoice lines, or stored totals refreshed by a job. About one million paid
  lines today. Decide the lines that count (sponsorships, gifts, one-time
  donations, refunds), and whether totals use the calendar year or the last
  12 months.

## 5. Tax receipts and communication

To validate with finance and the communication team.

- **D5.1 Consolidated receipt.** One receipt for the gifts of a couple, as an
  option on the supporter group. Decide whether it is the default for married
  couples and how a marriage is known (relation "married to").
- **D5.2 Receipt preference.** tax_receipt_preference of the payer; for a
  consolidated receipt, the supporter group's.
- **D5.3 Sending level.** A setting "donor or supporter group" on each
  communication configuration, applied when the jobs are created.
- **D5.4 Preference levels and conflicts.** Paper and magazine at supporter
  group
  level (most restrictive wins?), e-mail consent per individual, solicitations
  at supporter group level (if one member refuses: no appeal to the couple, or
  an
  appeal to the member who accepts?).
- **D5.5 Segmentation tags.** What becomes of "sponsor and church" (1 954),
  "church and pastor" (1 777) and "Amis de Compassion" (2 627).
- **D5.6 Channels.** Paper once per supporter group; e-mail appeal to the
  e-mail
  of the supporter group; newsletter to each subscribed member with an own
  address; no second
  channel for the same appeal unless planned; optional exclusion of a
  director when the company is solicited by the same campaign.
- **D5.7 Interaction resume of a supporter group (decided).** The interaction
  resume (interaction_resume, compassion-modules) is a cache of the
  interactions of one partner, which already includes the interactions of its
  e-mail aliases.
  - The resume of a supporter group shows its own interactions and those of
    its members and of their e-mail aliases.
  - The resume of a member shows its own interactions and those of its
    supporter group, but not the personal interactions of the other members.
  - A Contact column shows which contact each line concerns, with filters and
    a group by contact. It is hidden when the resume covers one person only,
    so nothing changes for a donor alone or for the Nordic offices. It needs
    one new field on the cache (interaction.resume contact_id), not on
    res.partner.
  - Logging an interaction from the resume of a supporter group lets the user
    choose the supporter group or one of its members (default: the supporter
    group).
  - Work contacts keep their own resume, shown on their organisation, and are
    not merged into the resume of the person.
  - Implementation: two generic hooks in interaction_resume, one returning the
    partners whose interactions build a resume (today the partner and its
    e-mail aliases), one returning the resumes to refresh when an interaction
    is added. This module extends them for supporter groups and members, so
    that a communication sent to a member also refreshes the resume of its
    supporter group.

  Open: whether the resume of a member also shows the personal interactions
  of the other members (proposal: no), and whether the resume of a person
  links to the interactions of its work contacts (proposal: not for now).

## 6. Split of the existing partners

- **D6.1 Prerequisite.** Run the crm_request migration (T3642) on a copy,
  which cleans the 4 400 or so "other" contacts left from v14, then redo the
  name analysis.
- **D6.2 In place.** The collective partner becomes the supporter group and
  keeps
  its id, contracts, invoices, mandates, history and login. The members are
  created as its child contacts. Decide who becomes
  the correspondent of the sponsorships (supporter group or one member), since
  child
  letters follow the correspondent.
- **D6.3 Gender and title of the members.** From the order of the title
  ("Monsieur et Madame") or a first-name dictionary: decide its source.
- **D6.4 E-mail and phone.** They stay on the supporter group and are copied to
  a
  member only when the address contains the member's first name.
- **D6.5 Manual review.** About 30 % of the cases (initials, three first
  names or more, ambiguous double names). Decide who reviews them and in which
  order (active partners first).
- **D6.6 Archiving.** Threshold of inactivity (3 to 5 years without gift or
  interaction) and the 209 empty or name-only partners. Archive, never delete.
- **D6.8 Calendar.** The split runs in v18 with a dedicated tool. Decide the
  date of the production run.

## 7. Possible future additions

Not part of the current scope.

- **D7.1 Date of the last solicitation** on the supporter group, to limit the
  solicitation pressure.
- **D7.2 Stored mailing unit**, if computing it at selection time turns out
  too slow.
- **D7.3 Partner kind restriction on relation types.** A relation type can
  only restrict each side to organisation or person (is_company) and to a
  tag, so a supporter group passes as a person. This is generic and could be
  proposed to OCA.
- **D7.4 Default context of the partner form.** Open the form on a context
  chosen per user group or in the user's preferences, and churches and
  organisations on involvement. Dropped from the first version: opening a
  context from the tabs or the overview takes one click.
- **D7.5 Relation graph (idea, 14.12.2026).** A "Show relation graph" smart
  button on the partner form draws the whole network of the partner: its
  supporter group and members, work contacts and companies, church, and the
  partner_multi_relation relations, as cards linked by labelled arrows (like
  "The model in one picture" diagram of the team presentation). Clicking a
  card opens that partner. A switch shows the same partners in a regular
  list view, ideally with a column giving each one's relation to the
  partner the graph started from.

## 8. Partner form by context

- **D8.6 Smart buttons.** Communications and Interaction Resume may go once the
  contexts show the same information.
- **D8.7 Cleanup of the tags (to decide with marketing, not code).** On the
  anonymised copy, an active partner has 5 tags on median, 14 at the 90th
  percentile and up to 35. 95 % of the links come from the smart tags of
  partner_tag_smart_assignation. The 197 active tags fall
  into four groups:
  - Facts the form now shows: Sponsor, Donor, Donor or sponsor, sponsor
    and church, Church (the partner kind), active correspondent. Drop them
    once no mailing, export or communication rule uses them.
  - Campaign selections (tpl2024, lastchristmas_reminder2025, donation
    since easter 2025, the 2023 surveys...): set valid_until, empty on
    every tag today, and archive the past ones.
  - Mailchimp lists (120 tags with a mailchimp_id): keep, they are synced.
  - Technical markers (MessagesToInteractionResume, TaxToGenerate,
    no_sending): keep, or move to a field if a process depends on them.
  - Optional: group the remaining tags set by hand under a few parents
    (parent_id is unused).

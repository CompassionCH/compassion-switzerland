This module is a skeleton. The decisions below must be taken before the logic
is implemented. They come from the T3758 specification, the PGE work document
for data cleaning (amended on 28.05.2026 after the exchange with Compassion UK)
and a review of the current code. Volumes come from an anonymised copy of the
v18 database and must be recomputed on production.

Each decision has a number so that it can be referred to in reviews and
commits.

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

Decided model in short:

- one new field, partner_kind;
- supporter groups are parents of their members (parent_id / child_ids), with
  an
  override of the commercial partner so that each member keeps its own
  accounting;
- work contacts are the standard contacts of an organisation, linked to the
  person by a partner_multi_relation relation;
- is_church is computed from partner_kind.

No other field on res.partner: no supporter_group_id, primary member, mailing
partner, number of children, person_id or contact type work.

- **D2.1 partner_kind (decided).** The only new field on res.partner. Values:
  person, supporter_group, organisation, foundation, association, church,
  extensible (school, group). Stored, required, indexed. Company kinds if and
  only if is_company: the kind sets is_company, and a change of is_company
  alone (or of the company_type switch) moves the kind to organisation or
  person. New partners are persons by default. In the form, a partner_kind
  radio replaces the company_type switch, which stays hidden (decided
  14.12.2026). Rejected alternative: adding the kinds to the selection of
  company_type. That field
  is computed from is_company and not stored, and Odoo says it is for the
  interface only. Extending it means storing it and overriding its compute,
  its inverse and its onchange, and every `company_type == "company"` test
  (partner_firstname at creation, mail_plugin, website_event_track) would
  then treat foundations, associations and churches as persons.
- **D2.2 Members are children of the supporter group (decided).** A supporter
  group is a
  res.partner without parent and with is_company unset. Its members have it as
  parent_id, with the type contact, and child_ids lists them. Odoo then copies
  the supporter group address to the members and makes it read-only on them,
  and
  "child of" searches on the supporter group include the members. Adding a
  contact from the form of a supporter group creates a member (type contact,
  usual communication preferences), not an e-mail alias as for other
  partners. The members are listed with the other children (e-mail aliases,
  addresses) under "Members and other contacts".
- **D2.3 The commercial partner stops at the supporter group (decided).**
  Without
  change, Odoo makes the supporter group the commercial partner of its members
  (base res_partner.py, _compute_commercial_partner), and the members' journal
  items, tax receipts, thank-you letters, mandates, payment tokens and BVR
  would all go to the supporter group. Override this compute so that a member
  stays
  its own commercial partner, as Odoo already does for a company whose parent
  is a company. Everything listed above goes through commercial_partner_id and
  then stays on the member. The parent field of the form must also accept
  supporter groups (its domain is is_company = True).
- **D2.4 Display name (decided).** The display name of a child contact
  (_get_complete_name) depends on the kind of its parent:
  - supporter group: "Family {last name of the supporter group}, {first name}",
    with "Family" translated as in the existing partner title of
    partner_compassion: Famille (fr), Familie (de), Famiglia (it);
  - any other parent (person, organisation, foundation, association,
    church): "{name of the parent}, {name}", as Odoo does today.

  A person can still be the parent of other contacts, as in standard Odoo:
  delivery and invoice addresses, other addresses and e-mail aliases (type
  email_alias of crm_request). Only the children of type contact of a
  supporter group are its members. Rejected: a constraint forbidding a person
  as parent, which would block these addresses and aliases.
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
- **D2.6 No primary member and no mailing partner field (decided).** The
  supporter group keeps its own e-mail and phone, which receive the appeals
  sent to
  the supporter group. The mailing unit of a partner is its parent when the
  parent
  is a supporter group, otherwise the partner itself: a method computes it when
  a
  selection is made, without a stored field.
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
- **D2.10 Work contacts (decided).** No new contact type. Once supporter groups
  use parent_id, a person sits under an organisation only as one of its
  contacts, so a contact of type contact whose parent is a company is a work
  contact. Odoo copies the organisation address to it and makes the
  organisation its commercial partner. Selections, statistics, the split and
  the duplicate check of persons leave out the contacts whose parent is a
  company. A person who starts giving privately gets an own partner, linked
  to the work contact.
- **D2.11 Link between a work contact and the person (decided).** Through a
  partner_multi_relation relation type ("is work contact of"), not a new
  field. The role (director, employee, board member, pastor) stays on the
  relation between the person and the organisation. Decide whether the name,
  title and language of the work contact follow the person.
- **D2.12 Churches (decided).** is_church becomes computed from partner_kind,
  still stored, so that its 30 or so usages don't change. The compute is
  overridden in this module, so only Switzerland changes (decided
  14.12.2026). The church denomination replaces the tag
  "state church" (369 partners): free text, selection or configurable model.
  The 13 persons tagged Church are reviewed by hand.

- **D2.13 Kinds of the existing partners at install (decided 14.12.2026).**
  The install hook sets the kind in SQL: companies tagged Church become
  churches, other companies organisations, partners without parent whose
  title is Family, Mister and Madam, Ladies or Misters supporter groups, all
  the others persons. The collective partners are thus supporter groups
  before the split, which then only creates their members. On the anonymised
  copy: 1 903 churches, 1 446 organisations, 6 477 supporter groups,
  35 830 persons. The persons tagged Church (15) are no longer churches and
  are listed in the log, to review by hand.
- **D2.14 Kinds found from the tags and the name (T3789, decided
  17.12.2026).** The install hook sets them (the module is new in
  production, so no migration script); the first matching rule wins. Companies: tagged Church, state church
  or partnerchurch, or is_church, are churches; a name with a legal form (AG,
  GmbH, SA, Sàrl, Ltd, Inc) is an organisation; then a church name (Kirche,
  Kirchgemeinde, Church, Église, Chiesa, Paroisse, FEG, ICF, Vineyard...), a
  foundation name (Stiftung, Fondation, Foundation, Stichting...) or the
  Foundation tag, an association name (Verein, Verband, Club, Association,
  Fédération, e.V....); the others are organisations. Partners without
  parent: a plural title (except Friends of Compassion, the salutation of
  the companies) or a first name holding several persons ("Karin und
  Martin", "Rosa e Benedetto") make a supporter group; without first name,
  a name of company (not an e-mail) makes the matching company kind. Schools
  stay organisations. On the copy
  with real names: 52 more churches, 53 foundations, 54 associations,
  109 more supporter groups, 3 persons become companies.
- **D2.15 Hierarchy of the companies (decided 17.12.2026).** The field
  company_group_id of partner_company_group (OCA/partner-contact) links a
  company to the one it is part of: mother company and subsidiaries,
  denomination, regional group and churches. A group can be part of another
  group; a loop is refused. In the header of the partner form, for the
  companies only: "Part of" and a link to the member companies.

## 3. Relations (partner_multi_relation)

- **D3.1 Relation types in data files (done).** The existing types (parent of,
  lives in same household as, married to, sibling of, director/founder of, is
  associated with, is pastor of) were created in the interface and have no
  XML id. The install hook gives them one, found by their English name. The
  module ships the new types with an XML id: is work contact of, is board
  member of, is employee of.
- **D3.2 Influence.** Each relation type is either "is part of" (strong
  influence, can carry soft credit) or "has a relation with" (weak influence,
  shown only). A field influence on the relation type holds it, shown in the
  relation list. Set at install: strong for director/founder of, pastor of
  and board member of, weak for the others. Decide the category of each
  existing type. A supporter group
  gives
  soft credit to its members through parent_id, not through a relation.
- **D3.3 New types.** Is work contact of (person and work contact); owner,
  director or influencer of a company (extend director/founder of); board
  member of a foundation or an association; pastor or influencer of a church;
  employee of a company.
- **D3.4 Churchgoers.** church_id stays as it is (12 158 partners) and does
  not become relations.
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
- **D6.7 Duplicates (decided 17.12.2026).** A cleanup runs in the install
  hook, before the kinds are set; it comes after the one of T3642
  (crm_request), which already merged the persons with the same name and
  e-mail, zip, birthdate or street. Persons are the active partners without
  parent, not companies. Figures of the copy with real names (swiss18):
  - children with nothing of their own (e-mail, address and phone empty or
    equal to the parent) under a person are archived (23); the contacts of a
    company with the company e-mail are other people and are kept (361);
  - same e-mail, compatible address (equal, or missing on one side) and the
    same person (same first name, or one missing): merged (13 groups);
  - same last name and other first names, sharing an e-mail (spouses
    sharing a mailbox, 325 groups on swiss18) or an address (a household,
    1 122 on partner_dedup, 162 of them parents with adult children): a new
    supporter group gets them as members, nobody is merged; the group gets
    the e-mail only if they share it;
  - same name and address (17 groups), or same name and phone number
    (18 groups): merged;
  - persons with the last name and address of a partner with a plural title
    (725 persons next to 547 groups) become its members (parent, type
    contact): they keep their sponsorships and history, and the split does
    not create them again.
  A merge keeps the partner with a user, then a running sponsorship, then
  the most invoices, then the most filled fields, then the oldest. Partners
  with more than one running sponsorship (not terminated or cancelled) or
  user are never merged: a review activity is scheduled, as in T3642. The
  merges run one group per job (with_delay_sh), with the merge wizard of
  partner_compassion (the other e-mails become aliases); archiving and
  attaching the members are done in SQL. Each merge job sets the kind
  of the partner it keeps again. Archive, never delete.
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

- **D8.1 A standalone partner form (proposed 14.12.2026).** The current form
  stacks the views of many modules: 307 fields, 79 of them above the tabs, 28
  smart buttons of which 5 fit in the row, 12 tabs. The module defines its own
  form view, not inheriting the current one, with Owl components where they
  help. It shows the most useful information at a glance and lets the user dig
  into the details. The current form stays reachable ("Full form") for the
  fields used rarely.
- **D8.2 Contexts (decided 14.12.2026).** Based on the activity of the last 12
  months in the database and on the departments:
  0. Overview: identity, supporter group or church, badges, one summary card
     per context.
  1. Sponsorship: children, letters, gifts, survival sponsorships, birthdays
     and anniversaries.
  2. Donations and major donors: donations by year and fund, invoices,
     payment method and mandate, tax receipt, giving potential, later soft
     giving. Shown to everyone. The opportunities moved to the involvement
     context (T3797).
  3. Preferences and follow-up: communication preferences, opt-outs, e-mail
     quality, mailings and segment, surveys, open requests and tasks.
  4. Involvement and network: advocate, events, crowdfunding, church,
     relations, opportunities, members of the supporter group. Main context
     for churches and organisations.
- **D8.3 History visible in every context (decided 14.12.2026).** Everyone
  needs the recent exchanges, whatever the reason for opening the partner. The
  interaction resume becomes a permanent panel at the right, in place of the
  chatter, with its actions (send a message, log a note, schedule an
  activity). It shows everything by default and can be filtered on the open
  context. Critical warnings (opted out, bounced e-mail, open request) are in
  a header visible in every context.
  - Payments are not part of the history: they stay in the donations context
    (decided 14.12.2026).
  - The panel goes where the user's chatter goes: it follows the "chatter
    position" preference of web_chatter_position (automatic, side or
    bottom), with the same screen width rules as the standard chatter
    (decided 14.12.2026).
  - Implementation (implemented 14.12.2026): an Owl timeline over the
    interaction resume cache, most recent first, with "Older..." loading two
    years at a time. The form renders its chatter with this panel instead
    (its own form view, js_class "partner_context_form"), so the panel goes
    where the chatter goes; the other forms keep the usual chatter.
  - It also lists the notes and messages posted on the partner and the
    activities done on it, which are not in the resume, and the planned
    activities.
  - The buttons open the standard Odoo dialogs (full mail composer, schedule
    activity), then the timeline is read again and the cache refreshed. A
    click on a line opens its record (a note opens in the panel). No rewrite
    of the chatter: inline writing, followers and attachments stay in the
    full form.
  - Speed: the form opens on what the cache holds. If it was fetched more
    than 5 minutes ago, the last two years are fetched again in the
    background and the timeline is updated. Older pages are fetched when
    asked for.
  - Filters: "All" when the form opens, then one per context. A
    communication goes to the context of the model of its rule: sponsorship
    (contracts, letters, children, gifts), donations (invoice lines and tax
    receipts), involvement (events, crowdfunding, Zoom sessions). Everything
    else is preferences and follow-up (requests, calls, SMS, mailings, other
    interactions, communications on the partner). Notes and messages are in
    every context.
- **D8.4 Switching context (decided 14.12.2026).**
  - A row of context buttons under the header. A context with nothing to show
    is greyed out but can still be opened.
  - The form always opens on the overview. A default context per user was
    dropped once the form was tried (14.12.2026): the tabs and the "See"
    links of the overview cards open a context in one click. Kept for later
    (D7.4).
  - Details open the standard Odoo way: the related form view, with the
    breadcrumbs or the browser history to come back. No side panel.
  - A "Full form" button in the header opens the current partner form, which
    the staff is used to.
- **D8.5 Content of each context.** The involvement context is decided in
  D8.8, the sponsorship context in D8.9, the follow-up context in D8.10, the
  donations context in D8.11. The overview is decided and
  implemented (T3788, 15.12.2026), after HTML mockups:
  - It answers "who is this partner for us, and is there anything to
    know now?". Three parts: a "Good to know" box, the key figures, then
    one card per context (the "tiles and icons" set of the mockups). Tiles
    inside the cards have a light background and no border.
  - Good to know: what is happening now and matters, not necessarily an
    action to take; shown only when there is something, the most important
    first. Red: sponsorship in the SUB procedure (sub_waiting, sub: the state
    is on the terminated sponsorship of the child who left, with the new
    child if there is one; the tile of the new child shows "SUB"), project
    of a sponsored child suspended, active disaster alert of the last 3
    months on a sponsored child, invoices due for more than a month (the open ones would be too
    many). Orange: sponsorship waiting for the first payment, invoices of a
    payment group suspended, open requests. Blue: pending communications,
    letters in the Global Partner translation queue (the other translation
    states are outside of Odoo). Purple: child birthday in the next 30 days,
    event registration to come, running crowdfunding (owner or
    participant). Each entry opens its record: a letter opens in the
    translation views (sbc_translation), a birthday opens the child. The
    birthdays on the same date are one entry (many children are born on the
    1st of January); above 3 children, it shows their number and the first
    3 names. Above 3
    entries of the same kind (a company with hundreds of sponsorships), they
    are grouped in one entry that opens their list. The planned activities
    are not listed: the history panel shows them.
  - Open requests are the requests that are not in the stages Resolved or
    Rejected: date_closed is never set.
  - Key figures, which open their list: sponsorships (and survival
    sponsorships), sponsor letters of the last 12 months (sponsors only, even
    at 0), given in the last 12 months with the trend against the 12 months
    before, supporter since (with the total, opens nothing). "Last exchange"
    was dropped: the history panel is enough.
  - Sponsorship card: the 5 most recent sponsorships as tiles (portrait, or
    the first letter of the name; flag, age, SUB or waiting badge, letters
    of the last 6 months as dots), the survival sponsorships, then a "+N
    more" tile that opens the list.
  - Donations card: one bar of the last 12 months split by kind (the four
    kinds of D8.11; the total is in the key figures), the largest first, the
    amounts aligned on the right; major donor, payment mode, and mandate next
    to a direct debit.
  - Preferences card: e-mail status, phone (mobile, else phone; a click
    dials with click2dial of base_phone, so Asterisk once
    asterisk_click2dial is ported to 18), communications, mailings, thank
    you letters, age. A click on a setting switches it (the next value of a
    selection) and saves. A missing or bounced e-mail leads to the e-mail of
    the header, an unknown age to the birth date of the Preferences context
    (in the Contact section, with the age). Child letters, tax receipt, birthday reminder and
    magazine stay in the follow-up context (the magazine setting is no
    longer used).
  - Involvement card: badges shown only when not empty: advocate, events,
    crowdfunding, church (or its members for a church), opportunities still
    open. Supporter group and relations as chips.
  - A context with nothing to show shrinks to one dashed line.
  - The history panel, titled "Interaction resume" as elsewhere, has "Log
    call" (crm_compassion) and "Log interaction" (interaction_resume) next
    to "Log a note". "Send a communication" generates a communication
    (partner_communication) for the partner instead of a chatter e-mail.
  - Header: the partner kind is a badge under the name (a click opens the
    kinds: changing it is rare); street 2 and 3 are hidden while empty, a
    "+" before the line above shows them; the location completion shows
    only while the ZIP, city, state or country is missing.
  - Secondary texts and placeholders reach the 4.5:1 contrast minimum.
- **D8.6 First version (implemented 14.12.2026).** The form opens from the
  Contacts menu and from Sponsorship / Supporters; elsewhere Odoo still opens
  the usual form.
  - Header of regular fields: photo, partner kind, title, first and last name
    (or company name), the supporter group or company the contact belongs
    to, tags, address and e-mail. Title, first and last name are required
    for a person.
  - The supporter group or company of a person shows as a band under the
    name: "Member of the supporter group", "Pastor of" a church or "Work
    contact of", with a link to it and the other members as chips. Its
    colour is the one of the partner kind badge of the partner list.
    "Change" shows the usual field. A person without one shows a small
    "+ Link" link (linking is not that frequent).
  - A supporter group or a company shows the same band with its members,
    contacts and other addresses. The e-mail aliases and addresses of a
    person are at the top of the Preferences context. "Add" opens a short form: an e-mail alias for a person, a
    contact otherwise, filled with the usual defaults. It replaces the list
    of contacts of the involvement context. A member shows by first name
    when it has the last name of the band's partner, by full name otherwise.
  - The contexts are the tabs of a notebook. One Owl widget shows the summary
    of each context, read by the server with the rights of the user, without
    new fields. Preferences are regular fields.
  - Smart buttons: Full form, Communications and Interaction Resume, taken
    from the usual form. The last two may go once the contexts show the same
    information. "Church members", which lists the partners whose church
    it is, moved to the involvement context (D8.8).
  - The exchange history panel in place of the chatter (D8.3).
  - Still to do: greyed empty contexts.
  - Still to do: in the Preferences context, a way to change the address
    type (field type: contact, invoice, delivery, other address, e-mail
    alias) of a contact listed at its top, without opening the contact or
    the full form.
- **D8.7 Tags (header implemented 14.12.2026, cleanup open).** On the
  anonymised copy, an active partner has 5 tags on median, 14 at the 90th
  percentile and up to 35. 95 % of the links come from the smart tags of
  partner_tag_smart_assignation (computed by a filter), which tell a user
  reading the partner little.
  - Header (implemented): only the tags set by hand are shown, and the tags
    that warn before a sponsorship (warn_sponsorship) come first, in red. The
    smart tags hide behind a "segments" chip that shows them on click. Only
    tags set by hand can be added from the header.
  - Cleanup (to decide with marketing, not code). The 197 active tags fall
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
- **D8.8 Involvement and network (T3797, decided and implemented
  17.12.2026, after HTML mockups).** It answers "how does this partner help
  us beyond paying, and who is it connected to?". Each part shows only when
  it has something; otherwise it shrinks to one dashed line.
  - Key figures, each opening its list. Person: sponsorships brought (as
    ambassador, recurring.contract ambassador_id, now indexed), raised as
    ambassador, events (registered, as staff or as venue), letters translated.
    Company: church members, events hosted, sponsorships won and income of
    those events, then the person's figures when not 0.
  - Raised as ambassador: the paid income lines whose ambassador
    (account.move.line user_id) is the partner and that are not related to a
    contract, its own gifts included. The sponsorships brought are counted
    as sponsorships, not as money. Shown, not credited: soft giving stays
    open (D4.5).
  - Relationship: the opportunities are the pipeline of the church
    relationship managers (73 % of the open ones are on churches, an expected
    amount is almost never filled), so they live here, not in the donations
    context. The card shows the open opportunity changed last, with its
    stage, owner, next steps and linked events; a church or an organisation
    without one gets "+ Opportunity". The overview shows it instead of a
    count and an amount. Open means not archived (lost): the probability
    and the won stages are not used that way (on partner_cleanup, 397
    opportunities stay at 100 % in a stage that is not won, and the won
    stage "Youth Groups CH-D" is a working column).
  - History panel: the planned activities also list the activities of the
    open opportunities of the partner and the open phone calls
    (crm_phonecall) of the partner and of those opportunities, dated in the
    last 12 months or later (most older open calls were never closed).
  - Role cards: advocate (state, since, trainings, last event, T-shirt and
    car, engagements, quote), translator (letters this year and last year,
    skills, verified first), child protection.
  - Child protection: for advocates not inactive, active translators, trip
    participants and event staff of the last 36 months. Persons only: not
    for a company, nor for a supporter group with members (they sign for
    themselves); a group without members does. A criminal record
    is due 36 months after its date. Everyone sees the status (charter,
    criminal record valid until or due, code of conduct); the criminal
    record file is shown and changed only by the group Manage Criminal
    Records, in a dialog. The overview shows "Criminal record due", not in
    "Good to know".
  - Activities: one list with filters by kind (events, trips and
    Muskathlon, crowdfunding, trainings), coming ones first. Zoom sessions
    are not part of it: every new sponsor is invited, so only one line says
    when the partner last attended one.
  - Brought, by origin: the sponsorships brought grouped by origin.
  - Network: the church, then the relations grouped by influence (is part
    of, has a relation with).
  - Church: the people to know (strong relations such as pastor and board
    members, then the members who are advocates), and the members split by
    sponsors, donors of the last 12 months and not giving. The "Church
    members" smart button moved there.
  - The Events button of crm_compassion (open_events) only listed the events
    at the partner's place: the context lists the events at its place, as
    staff and registered.
- **D8.9 Sponsorship (T3794, decided 22.12.2026, after an HTML mockup).** It
  answers "who are the children of this sponsor, how is each relationship
  going, and what is on its way?". 82 % of the sponsors have one child: a
  single child shows open; from two on, each child is a line that opens into
  the same block.
  - Key figures of a partner who sponsors now: sponsorships, letters and
    gifts to children of the last 12 months, sponsor since. Each opens its
    list, except the last one.
  - At most five lines, the children with an alert first, then the most recent
    sponsorships; "+ N more" opens the list. The alerts sit on the child they
    concern: SUB, project suspended (with what is on hold), waiting for the
    first payment or the mandate, no letter from the child for 9 months,
    leaving within 12 months. A child who left without a new child yet has its
    own line, that opens the SUB form.
  - No time line (dropped 23.12.2026): the letters and gifts have their own
    cards. A line shows who, since when, until when it is paid and the alerts;
    the codes of the child (local and global) can be copied.
  - Late in payment: an invoice due for more than a month, the rule of the
    overview, gifts left out. "Paid until" is the last month paid, also in
    advance.
  - Survival and Compassion Communities (contract type M2M) have their own
    lines, with the country, or the project read from the reference of the
    product (m2m_UG1101_fr).
  - Gifts to children: a list like the letters (child, type, amount, status),
    whatever their date, then the gifts given every year.
  - No letter for 9 months: counted from the last letter that reached the
    sponsor, or from the start of the sponsorship (302 active sponsorships on
    swiss18, 35 at 12 months). Also in "Good to know" of the overview, in
    orange.
  - Letters: the last 12 months, with their state in plain words. "Blocked"
    leaves out the letters generated by Compassion that were refused (845 of
    the 865 on swiss18, one batch of 25.12.2025).
  - Children sponsored before: one line per series of replacements (SUB), with
    the reason of the end, shown to everyone. The sponsorships ended as a
    mistake of our staff are left out (2 563 on swiss18, 2 491 of them on one
    partner).
  - A supporter group shows the sponsorships and letters of its members, in
    the overview too; a member shows its own, with a link to its group.
  - No button to write a letter or make a gift: the team doesn't do it on
    behalf of the sponsors.
- **D8.10 Preferences and follow-up (T3796, decided 23.12.2026, after an HTML
  mockup).** It answers "how do we reach this partner, what do they want to
  receive, and what are we still handling for them?". 89 % of the partners
  have all their delivery settings at the default: each setting is one line,
  and only what differs from the default of a new partner is marked.
  - Settings: fields of the form, saved with it. The menu separates the channel
    from "we check it before it is sent"; the stored values don't change. "No
    paper" is the button of the usual form (compute_inverse_no_physical_letter),
    it also switches off the anniversary card.
  - Contradictions show on the line they concern: only by e-mail without an
    e-mail address, unsubscribed from a mailing list without being marked as
    opted out (669 partners on swiss18). The overview shows "unsubscribed" too.
    Subscribing such a partner again asks for a confirmation. No correction in
    bulk.
  - "To follow up": the open requests, the pending communications, and the ones
    that failed in the last 12 months. Calls and activities stay in the history
    panel.
  - Mailings and surveys: everyone sees which ones, as in the history panel;
    their list and the answers need the rights on them. The two medical surveys
    are not listed. Only answered surveys count, in the overview too.
  - The e-mail status comes from email_bounced, in the overview too:
    message_bounce is 0 for everyone.
  - A supporter group shows the settings of its members, read only. Which one
    wins when they differ stays open (D5.4).
  - Left out, in the full form only: magazine, Christmas card, calendar, "CC
    e-mails sent to main partner" and parents' consent.
- **D8.11 Donations and major donors (T3795, decided 23.12.2026, after an HTML
  mockup).** It answers "what does this partner give, how do they pay, and is
  anything stuck?". 58 % of the donors only give through a sponsorship: their
  monthly payments must not bury the one-time donations.
  - Given means received: the paid invoices on the day of the payment, and the
    bank transfers booked without an invoice, for the products of the tax
    receipt. Only the income accounts count: the bank line that settles an
    invoice holds the product too. The overview and the donors of a church
    follow the same rule. An unpaid invoice, or one billed ahead, is not given.
  - Four kinds, here and in the overview: sponsorships (with their general
    fund share), gifts to children, one-time donations (without a contract),
    regular donations (contract types O and G).
  - One row per calendar year, for five years, with its tax receipt; a click
    shows the donations of the year. The payments of a contract fold into one
    line. The older years are one line.
  - Each gift and one-time donation says what became of its thank-you: sent,
    waiting, failed, not wanted, or not thanked.
  - How they pay: one block per payment group with a running contract. The
    mandate shows only next to a direct debit, with the end of the account
    number. A contract is worth its total each month: "Generate every" only
    says how the invoices are made ahead.
  - The open invoices show when one is due for more than a month, as in the
    overview, with the money received that pays no invoice.
  - Major donor: CHF 5 000 or more of one-time donations in one of the last
    three calendar years (93 partners on swiss18). A badge says so, in the
    overview too.
  - Around them: the partners with a strong relation, the supporter group and
    the group of companies, when they gave in the last 12 months. Their
    amounts are shown, never added (soft giving is open, D4).
  - Everyone who may open the partner sees the amounts. The accounting lists
    and the print windows keep their rights: their links are hidden without
    them.
  - A supporter group shows what its members give, in the overview too; a
    member shows its own, with a link to its group.
  - Left out: giving potential (no data), refused direct debits (none recorded
    since 12.03.2024), money raised as ambassador and the income a church
    brings (in the involvement context).

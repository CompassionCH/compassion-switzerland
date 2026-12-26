One contact per person, supporter groups for the couples and families, and a
partner form organised by context.

## Partner kinds and supporter groups

Every partner has an explicit kind (person, supporter group, organisation,
foundation, association, church) instead of being identified by tags. A couple
or a family ("Famille Dupont", "Monsieur et Madame Dupont") is a supporter group,
parent of one contact per member. A member shows as "Family Dupont, Sandra" and
keeps its own accounting: invoices, tax receipts, thank-you letters and mandates.
Churches are computed from their kind, and the relation types have an influence
(strong or weak).

## Partner form by context

The default form of a partner has one tab per subject:

- **Overview**: what to deal with, the key figures and one card per subject;
- **Sponsorship**: the sponsored children, the letters, the gifts and the
  children sponsored before;
- **Donations**: what was given per year, how the partner pays and what is
  overdue;
- **Involvement and network**: advocate, translator, events, opportunities,
  relations and church;
- **Preferences and follow-up**: what the partner wants to receive, open requests,
  mailings and surveys.

Beside the tabs, a history panel replaces the chatter. It shows the interaction
resume, the notes and the planned activities. A supporter group shows the
exchanges of its members too, with a filter by person; a member shows its own and
those of its supporter group, not those of the other members. The usual form
stays available with the Full form button.

Everything is read with the rights of the user. What a user may not see is
hidden, and a note with a lock names it: missing rights never look like a partner
without donation or sponsorship.

The donations and the invoices are those of the active company only, as each office
has its own currency. Switch the company to see those of another office.

## What installing changes in the existing contacts

**Make a backup first: these changes can't be undone by uninstalling the
module.** The install works on the active contacts of the database:

1. The other addresses and e-mail aliases of a person that hold no data of their
   own are archived. Their relations go to the person.
2. The persons with the same last name who share an address or an e-mail become
   members of a supporter group, which is created when there is none.
3. The same person recorded several times is merged by queue jobs (channel
   `root.res_partner`): **the duplicates are deleted**, and their data goes to the
   contact that is kept. Two contacts that both have a user or a running
   sponsorship are never merged: an activity asks for a review. The job checks it
   again, as a sponsorship can start before it runs.
4. Every partner gets its kind, from its tags, title and name. The persons tagged
   as a church who are none are listed in the log.

Contacts of different companies are never put together nor merged.

See the roadmap for the open decisions and the next steps.

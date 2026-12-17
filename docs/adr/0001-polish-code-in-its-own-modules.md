# Polish code lives in its own modules, in this repository

Compassion Polska is a company of the Swiss Odoo database, not a separate installation, so its code runs and is deployed together with the Swiss code. The code specific to it goes in modules of this repository named `*_poland`, starting with `my_compassion_poland`, and not in the Swiss modules. They may depend on Swiss modules; a Swiss module never depends on them.

Code that any office could use, such as the PayU payments, stays in the shared repositories.

## Considered options

- **A `compassion-poland` repository**, as the Nordic countries have `compassion-nordic`. The Nordic countries have their own database and deployment; Poland has neither. The Polish modules depend on Swiss ones (`my_compassion_poland` extends the communications of `partner_communication_switzerland`), so a separate repository would split one change over two pull requests that have to be merged in order.
- **Company checks inside the Swiss modules**, as `partner_communication_switzerland` does today. Quick to add, but the rules of two offices end up mixed, every Polish change touches code that serves Swiss sponsors, and separating them costs more with each addition.

## Consequences

- The database is shared: a Polish override of a shared method checks the company of the record and calls `super()` for the others. A method that Odoo picks by language, such as `_get_salutation_pl_PL`, needs no check.
- Where a Swiss method has no hook for another company, the hook is added to the Swiss module and the Polish behaviour to the Polish one.
- The Polish parts of `partner_communication_switzerland` predate this decision and move to a Polish module without a change in behaviour: the payment sentence (`models/contracts.py`), the standing order details and their use in the dossiers and reminders (`models/partner_communication.py`, `report/standing_order_pl.xml`) and the salutation (`models/res_partner.py`).
- If Poland gets its own database, its modules can move to their own repository. Odoo knows a module by its name, so that move needs no data migration, but the dependencies on Swiss modules have to go first.

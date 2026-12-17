def post_init_hook(env):
    """Give Polish to the sponsors of the Polish office registered in Polish: a
    child's letter is translated into the spoken language that is the one of the
    sponsor. It is set when a contact is created, and theirs was created before
    Polish was a letter language."""
    polish = env.ref("advanced_translation.lang_compassion_polish")
    sponsorships = env["recurring.contract"].search(
        [("company_id", "in", env["res.company"]._my2_polish_companies().ids)]
    )
    sponsors = sponsorships.partner_id | sponsorships.correspondent_id
    sponsors.filtered(lambda partner: partner.lang == "pl_PL").write(
        {"spoken_lang_ids": [(4, polish.id)]}
    )

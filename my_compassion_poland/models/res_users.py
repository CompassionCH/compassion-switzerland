from odoo import api, models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _my2_office_signature(self, template):
        """The signature of the Polish office, for its communications only."""
        company = self.env["res.company"].browse(
            self.env.context.get("my2_signature_company")
        )
        if not company:
            return None
        return self.env["ir.qweb"]._render(
            f"my_compassion_poland.{template}", {"company": company.sudo()}
        )

    @api.depends_context("my2_signature_company")
    def _compute_signature(self):
        signature = self._my2_office_signature("office_signature")
        if signature is None:
            return super()._compute_signature()
        self.signature = signature
        return None

    @api.depends_context("my2_signature_company")
    def _compute_short_signature(self):
        signature = self._my2_office_signature("office_team")
        if signature is None:
            return super()._compute_short_signature()
        self.short_signature = signature.striptags()
        return None

    @api.depends_context("my2_signature_company")
    def _compute_signature_letter(self):
        signature = self._my2_office_signature("office_team")
        if signature is None:
            return super()._compute_signature_letter()
        self.signature_letter = signature
        return None

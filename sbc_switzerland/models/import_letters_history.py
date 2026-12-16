##############################################################################
#
#    Copyright (C) 2014-2015 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emmanuel Mathier, Loic Hausammann <loic_hausammann@hotmail.com>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
"""
This module reads a zip file containing scans of mail and finds the relation
between the database and the mail.
"""

import base64
import logging
from pathlib import Path

from paramiko.ssh_exception import SSHException

from odoo import api, fields, models
from odoo.tools.config import config

logger = logging.getLogger(__name__)

try:
    import pysftp
except ImportError:
    logger.warning("Please install pysftp.")


class SftpConnection:
    """
    Class helper used to handle connection between server and SFTP server.
    """

    def __init__(self, key_data=None):
        self.sftp_config = {
            "username": config.get("sftp_user"),
            "password": config.get("sftp_pwd"),
            "host": config.get("sftp_ip"),
            "port": int(config.get("sftp_port", 22)),
        }

        self.credential_ok = all(self.sftp_config.values())

        if not self.credential_ok:
            logger.error(
                """
                Missing credentials for sftp connection to NAS.
                Please update configuration file with :
                - sftp_user
                - sftp_pwd
                - sftp_ip
                - sftp_port (default 22)
                """
            )

        cnopts = pysftp.CnOpts()

        try:
            key = pysftp.RSAKey(data=base64.decodebytes(key_data.encode("utf-8")))
            cnopts.hostkeys.add(config.get("sftp_ip"), "ssh-rsa", key)
        except SSHException:
            cnopts.hostkeys = None
            logger.warning(
                "No hostkeys defined in StfpConnection. Connection will be unsecured."
                "Please configure parameter sbc_switzerland.nas_ssh_key"
                "with ssh_key data."
            )

        self.sftp_config.update({"cnopts": cnopts})

    def get_connection(self, starting_dir=None):
        """
        Use instance config to start a connection with sftp server
        raise AssertionError if credential are not set or IOError if
        starting_dir is not None and points to a not existing directory
        :param starting_dir: (optional) starting dir for the connection
        :return: Return a pysftp connection object
        """

        assert self.credential_ok, "Missing credentials for sftp connection to NAS."

        conn = pysftp.Connection(**self.sftp_config)
        if starting_dir:
            conn.chdir(starting_dir)

        return conn


class ImportLettersHistory(models.Model):
    _inherit = "import.letters.history"

    manual_import = fields.Boolean("Manual import", default=False)

    @api.onchange("data", "import_folder_path")
    def _compute_nber_letters(self):
        to_check = self.filtered(lambda _import: _import.state != "done")
        others = self - to_check
        for letter in to_check:
            try:
                logger.info(
                    "Checking number of letters in %s", letter.import_folder_path
                )
                with letter._get_connection() as sftp:
                    letter.nber_letters = len(
                        self._list_pdfs(sftp, letter.import_folder_path)
                    )
                    logger.info(
                        "Found %s letters in %s",
                        letter.nber_letters,
                        letter.import_folder_path,
                    )
            except (FileNotFoundError, TypeError, SSHException):
                logger.warning(
                    "Could not find import folder path %s or establish connection "
                    "with sftp server",
                    letter.import_folder_path,
                    exc_info=True,
                )
                others += letter
        return super(ImportLettersHistory, others)._compute_nber_letters()

    def _get_connection(self):
        key = self.env.ref("sbc_switzerland.nas_ssh_key").value
        share = self.env.ref("sbc_switzerland.share_on_nas").value
        return SftpConnection(key).get_connection(share)

    @staticmethod
    def _list_pdfs(sftp, folder):
        # Skip folders and hidden files, e.g. the QNAP thumbnail folder .@__thumb
        return [
            name
            for name in sftp.listdir(folder)
            if name.lower().endswith(".pdf") and not name.startswith(".")
        ]

    def sftp_generator(self):
        """
        Generator function for the sftp imports
        Read the files from the specified stfp directory and analyse them

        yield:
            int: the current step in the analysis
            int: the current last step for the analysis
            str: the name of the file analysed
        """
        logger.info("Starting sftp generator for import letters history %s", self.id)
        try:
            import_letter_path = Path(self.import_folder_path)
            imported_letter_path = Path(
                self.env.ref("sbc_switzerland.scan_letter_done").value
            )
        except TypeError:
            logger.error("Could not find import or imported folder path", exc_info=True)
            return
        try:
            with self._get_connection() as sftp:
                files = self._list_pdfs(sftp, str(import_letter_path))
                for i, file in enumerate(files):
                    logger.info("Analyzing file %s/%s: %s", i + 1, len(files), file)
                    file = Path(file)
                    import_full_path = str(import_letter_path / file)
                    imported_full_path = str(imported_letter_path / file)
                    # The scanner reuses numbers: never overwrite an old scan in Done
                    if sftp.exists(imported_full_path):
                        stamp = fields.Datetime.now().strftime("%Y%m%d%H%M%S")
                        imported_full_path = str(
                            imported_letter_path / f"{file.stem}_{stamp}{file.suffix}"
                        )

                    pdf_data = sftp.open(import_full_path).read()
                    self._analyze_pdf(pdf_data, file)

                    try:
                        sftp.rename(import_full_path, imported_full_path)
                    except OSError:
                        logger.warning(
                            "Failed to move %s to %s on NAS",
                            import_full_path,
                            imported_full_path,
                            exc_info=True,
                        )
                    yield i + 1, len(files), import_full_path
        except (OSError, AssertionError):
            logger.error(
                "Could not establish connection with sftp server", exc_info=True
            )
            return

    def run_analyze(self):
        if not self.manual_import:
            return super().run_analyze(self.sftp_generator)
        else:
            return super().run_analyze()

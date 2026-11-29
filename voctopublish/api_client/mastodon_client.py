#    Copyright (C) 2018  derpeter, 2023+2026 kunsi
#    derpeter@berlin.ccc.de
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.

import logging
from os import environ
from pathlib import Path

from mastodon import Mastodon
from tools.announcements import EmptyAnnouncementMessage, make_message


MASTODON_CREDENTIALS_CACHE = Path(environ.get('MASTODON_CREDENTIALS_CACHE', '.'))


def send_toot(ticket, config):
    LOG = logging.getLogger("Mastodon")
    LOG.info("toot the release")

    try:
        message = make_message(ticket, config, 500)
    except EmptyAnnouncementMessage:
        return

    clientcred = MASTODON_CREDENTIALS_CACHE / "mastodon_clientcred.secret"
    usercred = MASTODON_CREDENTIALS_CACHE / "mastodon_usercred.secret"

    try:
        # check if we already have our client token and secret and if not get a new one
        if not clientcred.exists():
            LOG.debug("no mastodon client credentials found, get fresh ones")
            Mastodon.create_app(
                "voctopublish",
                api_base_url=config["mastodon"]["api_base_url"],
                to_file=clientcred,
            )
        else:
            LOG.debug("Using existing Mastodon client credentials")

        mastodon = Mastodon(
            client_id=clientcred,
            api_base_url=config["mastodon"]["api_base_url"],
        )

        # check if we already have an access token, if not get a fresh one
        if not usercred.exists():
            LOG.debug("no mastodon user credentials found, getting a fresh token")
            mastodon.log_in(
                config["mastodon"]["email"],
                config["mastodon"]["password"],
                to_file=usercred,
            )
        else:
            LOG.debug("Using existing Mastodon user token")

        # Create actual API instance
        mastodon = Mastodon(
            access_token=usercred,
            api_base_url=config["mastodon"]["api_base_url"],
        )
        toot = mastodon.status_post(
            message,
            language="en",  # announcements are always in english
        )
        LOG.debug(toot)
        return {
            "id": toot["id"],
            "uri": toot["uri"],
        }
    except Exception:
        # we don't care if tooting fails here.
        LOG.exception("Tooting failed")

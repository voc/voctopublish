#    Copyright (C) 2023 kunsi
#    git@kunsmann.eu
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
from os.path import join

from requests import RequestException, post
from tools.announcements import EmptyAnnouncementMessage, make_message
from voctopublish.model.ticket_module import PublishingTicket

LOG = logging.getLogger("Webhook")

"""
    Webhook gets POSTed to the specified url, format is JSON:

    {
        "event": "publish", # or "depublish"
        "announcement": "announcement message like it gets posted to social media", # or null if no message was generated
        "is_master": true,
        "fahrplan": {
            "conference": "democon",
            "guid": "973b0236-3c1c-4bda-8c1b-1d51929d819e", # or null if not available
            "id": 123,
            "language": "eng",
            "slug": "my-super-cool-talk",
            "title": "my super cool talk",
        },
        "voctoweb": {
            "cdn_url": "https://cdn.example.com/my-video.mp4",
            "thumb_url": "https://static.example.com/my-video.jpg",
            "cdn_path": "https://cdn.example.com/my-video.mp4",       # DEPRECATED, use "cdn_url"
            "thumb_path": "https://static.example.com/my-video.jpg",  # DEPRECATED, use "thumb_url"
            "enabled": true,
            "format": "h264-hd",
            "frontend_url": "https://example.com/my-video",
            "title": "media.ccc.de".
        },
        "youtube": {
            "enabled": true,
            "privacy": "private", # or "public", "unlisted"
            "publish_at": "ISO8601 datetime", # or null
            "urls": [
                "https://example.com/asdf",
                "https://example.com/uiae",
            ],
        },
        "rclone": {
            "enabled": true,
            "destination": "demo:/my-video.mp4",
        },
    }

    If "enabled" is false, all other fields are missing.

    For "depublish" events, voctoweb and youtube are sent with "enabled": true
    and empty urls so consumers can clear their stored links.
"""


def send(
    ticket: PublishingTicket,
    config=None,
    voctoweb_filename=None,
    voctoweb_language=None,
    rclone=None,
    event="publish",
):
    LOG.info(f"post {event} webhook to {ticket.webhook_url}")

    r = None
    result = None
    try:
        content = _get_json(
            ticket, config, voctoweb_filename, voctoweb_language, rclone, event
        )
        LOG.debug(f"{content=}")

        kwargs = {
            "json": content,
        }

        if ticket.webhook_user and ticket.webhook_pass:
            # have username and password, assume basic auth
            kwargs["auth"] = (ticket.webhook_user, ticket.webhook_pass)
        elif ticket.webhook_pass:
            # have only password, assume Authorization header
            kwargs["headers"] = {
                "Authorization": ticket.webhook_pass,
            }
        r = post(ticket.webhook_url, **kwargs)
        LOG.debug(f"{r.status_code=} {r.text=}")
        result = r.status_code
        # we intentionally don't raise_for_status() here
    except RequestException:
        LOG.exception("could not post to webhook at {ticket.webhook_url}")

    return result


def _get_json(
    ticket: PublishingTicket,
    config=None,
    voctoweb_filename=None,
    language=None,
    rclone=None,
    event="publish",
):
    if not config:
        config = ticket.config
    if not voctoweb_filename:
        voctoweb_filename = ticket.filename
    if not language:
        language = ticket.language

    if event == "publish":
        try:
            message = make_message(ticket, config)
        except EmptyAnnouncementMessage:
            message = None
    else:
        # depublishing is not something we want to announce publicly
        message = None

    content = {
        "event": event,
        "announcement": message,
        "is_master": ticket.master,
        "fahrplan": {
            "conference": ticket.acronym,
            "guid": ticket.guid,
            "id": int(ticket.fahrplan_id),
            "language": language,
            "slug": ticket.slug,
            "title": ticket.title,
        },
    }

    if ticket.voctoweb_enable:
        if event == "depublish":
            # Empty urls tell consumers to clear their stored voctoweb links.
            content["voctoweb"] = {
                "cdn_path": "",  # DEPRECATED, use "cdn_url"
                "cdn_url": "",
                "thumb_path": "",  # DEPRECATED, use "thumb_url"
                "thumb_url": "",
                "cdn_filename": "",
                "enabled": True,
                "format": ticket.folder,
                "frontend_url": "",
                "title": config["voctoweb"]["instance_name"],
            }
        else:
            # TODO cdn_url + thumb_url should be returned by voctoweb private API in method create_upsert_event
            # -> https://github.com/voc/voctoweb/issues/860
            cdn_path = join(ticket.voctoweb_path, ticket.folder, voctoweb_filename)
            cdn_url = join("https:/" + cdn_path)
            thumb_path = join(
                ticket.voctoweb_thumb_path,
                ticket.voctoweb_filename_base + "_preview.jpg",
            )
            thumb_path_split = thumb_path.split("/", 2)
            thumb_url = f"https://{thumb_path_split[1]}/media/{thumb_path_split[2]}"

            content["voctoweb"] = {
                "cdn_path": cdn_path,  # DEPRECATED, use "cdn_url"
                "cdn_url": cdn_url,
                "thumb_path": thumb_path,  # DEPRECATED, use "thumb_url"
                "thumb_url": thumb_url,
                "cdn_filename": voctoweb_filename,
                "enabled": True,
                "format": ticket.folder,
                "frontend_url": "{}/v/{}".format(
                    config["voctoweb"]["frontend_url"],
                    ticket.slug,
                ),
                "title": config["voctoweb"]["instance_name"],
            }
    else:
        content["voctoweb"] = {"enabled": False}

    if ticket.youtube_enable:
        if event == "depublish":
            # Empty urls tell consumers to clear their stored youtube links.
            content["youtube"] = {
                "enabled": True,
                "privacy": ticket.youtube_privacy,
                "publish_at": None,
                "urls": [],
            }
        else:
            content["youtube"] = {
                "enabled": True,
                "privacy": ticket.youtube_privacy,
                "publish_at": (
                    ticket.youtube_publish_at.isoformat()
                    if ticket.youtube_publish_at
                    else None
                ),
                "urls": list(ticket.youtube_urls.values()),
            }
    else:
        content["youtube"] = {"enabled": False}

    if ticket.rclone_enable and rclone:
        content["rclone"] = {
            "destination": rclone.destination,
            "enabled": True,
        }
    else:
        content["rclone"] = {"enabled": False}

    return content

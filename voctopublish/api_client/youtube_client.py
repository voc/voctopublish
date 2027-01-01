#    Copyright (C) 2017  andi, derpeter
#    andi@muc.ccc.de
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

import json
import logging
import mimetypes
import os
import re
from html.parser import HTMLParser

import langcodes
import requests
from model.ticket_module import Ticket
from tools.ffmpeg import ffmpeg
from tools.thumbnails import ThumbnailGenerator

LOG = logging.getLogger("YoutubeAPI")


class YoutubeAPI:
    """
    This class implements the YouTube API v3
    https://developers.google.com/youtube/v3/docs
    """

    def __init__(
        self, t: Ticket, thumb: ThumbnailGenerator, config, client_id: str, secret: str
    ):
        self.t = t
        self.thumbnail = thumb
        self.client_id = client_id
        self.secret = secret
        self.config = config

        self.lang_map = {
            "deu": "German",
            "eng": "English",
            "spa": "Spanish",
            "gsw": "Schweizerdeutsch",
            "fra": "French",
            "rus": "Russian",
            "fas": "Farsi",
            "chi": "Chinese",
            "ara": "Arabic",
            "hrv": "Croatian",
            "pol": "Polish",
            "por": "Portuguese",
            "ind": "Bahasa Indonesia",
            "ben": "Bengali",
            "ita": "Italian",
            "swe": "Swedish",
            "nld": "Dutch",
            "lav": "Latvian",
            "jpn": "Japanese",
            "srb": "Serbian",
            "ukr": "Ukrainian",
        }

        self.translation_strings = {
            "deu": "deutsche Übersetzung",
            "eng": "english translation",
            "spa": "traducción al español",
            "gsw": "schwizerdüütschi Übersetzig",
            "fra": "traduction française",
            "rus": "russian (русский) translation",
            "chi": "中文翻译",
            "ara": "الترجمة العربية",
            "hrv": "Hrvatski prijevod",
            "pol": "tłumaczenie na polski",
            "por": "tradução portuguesa",
            "ind": "terjemahan bahasa Indonesia",
            "ben": "bengali translation",
            "ita": "traduzione italiana",
            "swe": "svensk översättning",
            "nld": "nederlandse Vertaling",
            "lav": "tulkojums latviešu valodā",
            "jpn": "日本語訳",
            "srb": "српски превод",
            "ukr": "український переклад",
        }

        self.youtube_urls = {}
        self.channelId = None
        self.accessToken = None

    def setup(self, token):
        """
        fetch access token and channel if form youtube
        :param token: youtube token to be used
        """
        self.accessToken = self.get_fresh_token(token, self.client_id, self.secret)
        self.channelId = self.get_channel_id(self.accessToken)

    def publish(self):
        """
        publish a file on youtube
        :return: returns a dict mapping language code to youtube url for each released file
        """
        LOG.info(f"publishing Ticket {self.t.fahrplan_id} ({self.t.title}) to youtube")

        # handle multi-language events
        if len(self.t.languages) > 1:
            LOG.debug("Languages: " + str(self.t.languages))

            for index, lang_code in self.t.languages.items():
                if self.t.youtube_only_original_audio and index != 0:
                    LOG.info(
                        f"skipping language track {lang_code} because "
                        "Publishing.YouTube.OnlyOriginalAudio is set"
                    )
                    continue

                video_url = self.t.get_youtube_url(lang_code)
                if video_url and self.t.youtube_update != "force":
                    LOG.info(
                        f"Video track {index} ({lang_code}) is already on youtube, "
                        f"returning previous URL {video_url}"
                    )
                else:
                    out_filename = (
                        self.t.fahrplan_id
                        + "-"
                        + self.t.profile_slug
                        + "-audio"
                        + str(index)
                        + "."
                        + self.t.profile_extension
                    )
                    out_path = os.path.join(self.t.publishing_path, out_filename)

                    LOG.info("remuxing " + self.t.local_filename + " to " + out_path)

                    try:
                        ffmpeg(
                            "-i",
                            os.path.join(self.t.publishing_path, self.t.local_filename),
                            "-map",
                            "0:0",
                            "-map",
                            "0:a:" + str(index),
                            "-c",
                            "copy",
                            out_path,
                        )
                    except Exception as e_:
                        raise YouTubeException(
                            "error remuxing "
                            + self.t.local_filename
                            + " to "
                            + out_path
                        ) from e_

                    upload_lang = None if index == 0 else lang_code
                    video_id = self.upload(out_path, upload_lang)
                    video_url = "https://www.youtube.com/watch?v=" + video_id
                    LOG.info(f"published {upload_lang} video track to {video_url}")

                self.youtube_urls[lang_code] = video_url
        else:
            video_id = self.upload(
                os.path.join(self.t.publishing_path, self.t.local_filename), None
            )

            video_url = "https://www.youtube.com/watch?v=" + video_id
            LOG.info(f"published Ticket to {video_url}")
            self.youtube_urls[self.t.languages[0]] = video_url

        return self.youtube_urls

    def upload(self, file, lang):
        """
        Call the youtube API and push the file to youtube
        :param file: file to upload
        :param lang: language of the file
        :return:
        """
        # todo split up event creation and upload
        # todo change function name
        # todo add the license properly

        title = self._build_title(lang)
        if self.t.subtitle:
            subtitle = self.t.subtitle
        else:
            subtitle = ""
        if self.t.abstract:
            abstract = self.strip_tags(self.t.abstract)
        else:
            abstract = ""

        if self.t.description:
            description = self.strip_tags(self.t.description)
        else:
            description = ""

        if self.t.url:
            if self.t.url.startswith("//"):
                url = "https:" + self.t.url
            else:
                url = self.t.url
        else:
            url = ""

        topline = [
            "#" + re.sub("[^A-Za-z0-9]+", "", x)
            for x in [self.t.acronym, self.t.track]
            if x
        ]
        if self.t.acronym and lang and lang != self.t.languages[0]:
            topline.append(topline[0] + "_" + lang)

        description_components = [
            subtitle,
            abstract,
            description,
            ", ".join(self.t.people),
            url,
            " ".join(topline),
        ]
        if self.t.voctoweb_enable:
            description_components.insert(
                0, f"{self.config['voctoweb']['frontend_url']}/v/{self.t.slug}"
            )

        license = "youtube"
        if self.t.license:
            if "https://creativecommons.org/licenses/by" in self.t.license:
                license = "creativeCommon"
            description_components.append(self.t.license)

        LOG.debug(f"{description_components=}")

        description = ""
        for item in description_components:
            if item:
                description += f"\n\n{item}"
        description = self.strip_tags(description.strip())

        LOG.debug(f"{description=}")

        metadata = {
            "snippet": {
                "title": title,
                # YouTube does not allow <> in description -> escape them
                "description": description.replace("<", "&lt").replace(">", "&gt"),
                "channelId": self.channelId,
                "tags": self._select_tags(lang),
                "defaultLanguage": langcodes.get(self.t.languages[0]).language,
                "defaultAudioLanguage": langcodes.get(
                    lang or self.t.languages[0]
                ).language,
            },
            "status": {
                "embeddable": True,
                "license": license,
                "privacyStatus": self.t.youtube_privacy,
                "publicStatsViewable": True,
                "selfDeclaredMadeForKids": False,
            },
            "recordingDetails": {
                "recordingDate": self.t.date,
            },
        }

        if self.t.youtube_publish_at:
            metadata["status"]["publishAt"] = self.t.youtube_publish_at.isoformat(
                timespec="seconds"
            )

        # limit title length to 100 (YouTube api conformity)
        metadata["snippet"]["title"] = metadata["snippet"]["title"][:100]
        # limit Description length to 5000 (YouTube api conformity)
        metadata["snippet"]["description"] = metadata["snippet"]["description"][:5000]

        if self.t.youtube_category:
            metadata["snippet"]["categoryId"] = int(self.t.youtube_category)

        mimetype, _ = mimetypes.guess_type(file)
        size = os.stat(file).st_size

        LOG.debug(
            f"guessed mime type for file {file} as {mimetype} "
            f"and its size as {size} bytes"
        )

        metadata_json = json.dumps(metadata)
        LOG.debug(f"{metadata_json=}")
        # https://developers.google.com/youtube/v3/docs/videos#resource
        r = requests.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={
                "uploadType": "resumable",
                "part": "snippet,status,recordingDetails",
            },
            headers={
                "Authorization": "Bearer " + self.accessToken,
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": mimetype,
                "X-Upload-Content-Length": str(size),
            },
            data=metadata_json,
        )
        LOG.info(
            f"Request to create youtube video yielded status code {r.status_code}: {r.text}"
        )
        LOG.debug(f"{r.headers=}")

        if 200 != r.status_code:
            error_from_youtube = r.json().get("error", {}).get("message", None)
            exception_message = []

            if error_from_youtube:
                exception_message.append(error_from_youtube)
            else:
                exception_message.append(
                    f"Video creation failed with http status code {r.status_code}"
                )
            exception_message.append(r.text)
            exception_message.append(json.dumps(metadata, indent=2))

            raise YouTubeException("\n\n".join(exception_message))

        if "location" not in r.headers:
            raise YouTubeException(
                "Video creation did not return a location-header to upload to:\n"
                f"{r.headers}"
            )

        LOG.info(
            "successfully created video and received upload-url from "
            f"{r.headers.get('server', '-')}"
        )
        LOG.debug(f"uploading video-data to {r.headers['location']}")

        with open(file, "rb") as fp:
            upload = requests.put(
                r.headers["location"],
                headers={
                    "Authorization": "Bearer " + self.accessToken,
                    "Content-Type": mimetype,
                },
                data=fp,
            )

            if 200 != upload.status_code and 201 != upload.status_code:
                raise YouTubeException(
                    f"uploading video failed with error-code {r.status_code}: {r.text}"
                )

        video = upload.json()

        if self.t.youtube_update_thumbnail:
            self.generate_and_upload_thumbnail(video["id"])

        youtube_url = "https://www.youtube.com/watch?v=" + video["id"]
        LOG.info("successfully uploaded video as %s", youtube_url)

        return video["id"]

    def generate_and_upload_thumbnail(self, video_id):
        outjpg = os.path.join(
            self.t.publishing_path, self.t.fahrplan_id + "_youtube.jpg"
        )

        try:
            ffmpeg(
                "-i",
                self.thumbnail.path,
                "-f",
                "image2",
                "-vcodec",
                "mjpeg",
                "-pix_fmt",
                "yuvj420p",
                "-q:v",
                "0",
                outjpg,
            )
            LOG.info("thumbnails reformatted for youtube")
        except Exception as e_:
            raise YouTubeException("Could not scale thumbnail") from e_

        YoutubeAPI.update_thumbnail(self.accessToken, video_id, outjpg)

    def _build_title(self, lang=None):
        """
        Build the title
        :param lang: if present the language will be added to the title
        :return: Returns the title string
        """
        title = self.t.title
        language = lang if lang else self.t.languages[0]

        title_prefix = (
            self.t.youtube_translation_title_prefix
            if lang and self.t.youtube_translation_title_prefix
            else self.t.youtube_title_prefix
        )
        # if localized title exits, overwrite original title
        if lang:
            localized_title = self.t._get_str(f"Fahrplan.Title.{lang}", optional=True)
            if localized_title:
                title = localized_title

        if title_prefix:
            title_prefix = self._replace_language_placeholders(title_prefix, language)
            title = title_prefix + " " + title
            LOG.debug("adding " + str(title_prefix) + " as title prefix")

        # when self.t.youtube_title_prefix_speakers is set, prepend up to x people to title,
        # where x is defined by the integer in self.t.youtube_title_prefix_speakers
        if self.t.youtube_title_prefix_speakers and len(self.t.people) <= int(
            self.t.youtube_title_prefix_speakers
        ):
            title = (", ".join(self.t.people)) + ": " + title
            LOG.debug("adding speaker names as title prefix: " + title)
        elif self.t.youtube_title_append_speakers and len(self.t.people) <= int(
            self.t.youtube_title_append_speakers
        ):
            title += " (" + (", ".join(self.t.people)) + ")"
            LOG.debug("appending speaker names to title: " + title)

        title_suffix = (
            self.t.youtube_translation_title_suffix
            if lang and self.t.youtube_translation_title_suffix
            else self.t.youtube_title_suffix
        )
        if title_suffix:
            title_suffix = self._replace_language_placeholders(title_suffix, language)
            title = title + " " + title_suffix
            LOG.debug(f"adding '{title_suffix}' as title suffix, new title: {title}")

        if (
            lang
            and not self.t.youtube_translation_title_prefix
            and not self.t.youtube_translation_title_suffix
        ):
            title += self._replace_language_placeholders(" - ${translation}", lang)

        # YouTube does not allow <> in titles – even not as &gt;&lt;
        title = title.replace("<", "(").replace(">", ")")
        LOG.debug(f"final title: {title}")
        return title

    def _replace_language_placeholders(self, string, lang):
        """
        Replace language related placeholders in a string
        :param string: string where the placeholders should be replaced
        :param lang: the language
        :return: Returns the string with applied replacements
        """
        translation = ""
        language_name = ""
        if lang:
            if lang in self.translation_strings and lang in self.lang_map:
                translation = self.translation_strings[lang]
                language_name = self.lang_map[lang]
            else:
                raise YouTubeException(
                    f"language not defined in translation strings, got {lang!r}, known languages: {self.lang_map}"
                )

        return (
            string.replace("${translation}", translation)
            .replace("${language_code}", lang)
            .replace("${language_name}", language_name)
        )

    def _select_tags(self, lang=None):
        """
        Build the tag list
        :param lang: if present the language will be added to the tags
        :return: Returns an array of tag strings
        """
        tags = []

        # if tags are set - copy them into the metadata dict
        if self.t.youtube_tags:
            tags.extend(tag for tag in self.t.youtube_tags if tag)

        if lang:
            if lang in self.lang_map:
                if self.t.languages[0] == lang:
                    tags.append(self.t.acronym + " " + self.lang_map[lang])
                    tags.append(self.t.acronym + " ov")
                else:
                    tags.append(
                        self.lang_map[lang]
                        + " ("
                        + self.translation_strings[lang]
                        + ")"
                    )
                    tags.append(self.t.acronym + " " + lang)
            else:
                raise YouTubeException("language not in lang map")
        else:
            tags.append(self.t.acronym + " ov")
            tags.append(self.t.acronym + " " + self.t.languages[0])

        tags.extend(self.t.people)

        LOG.debug("YouTube Tags: " + str(tags))

        return tags

    def depublish(self):
        """
        depublish videos on youtube
        :return:
        """
        LOG.info(
            f"depublishing Ticket {self.t.fahrplan_id} ({self.t.title}) from youtube"
        )

        # second YoutubeAPI instance for playlist management at youtube.com, if the playlist is on a different channel that the video
        # if 'playlist_token' in self.config['youtube'] and self.ticket.youtube_token != self.config['youtube']['playlist_token']:
        #    yt = YoutubeAPI(self.ticket, self.config['youtube']['client_id'], self.config['youtube']['secret'])
        #    yt.setup(self.config['youtube']['playlist_token'])
        # else:
        #    LOG.debug('using same token for publishing and playlist management')
        yt = self

        depublished_urls = {}
        props = {}
        for prop, video_url in self.t.youtube_urls.items():
            try:
                video_id = video_url.split("=", 2)[1]
                self.update_metadata(
                    {"id": video_id, "status": {"privacyStatus": "private"}},
                )
                LOG.info(f"depublished video track from {video_url}")
                lang_code = self.t.get_youtube_language(prop) or prop
                depublished_urls[lang_code] = video_url
                props[prop] = ""

                if self.t.youtube_playlists:
                    yt.remove_from_playlists(video_id, self.t.youtube_playlists)
            except Exception as e:  # noqa: BLE001 - keep depublishing remaining tracks
                LOG.error(f"debublishing of {video_url} failed with {e}")
        return depublished_urls, props

    def update_metadata(self, metadata):
        # https://developers.google.com/youtube/v3/docs/videos#resource
        r = requests.put(
            "https://youtube.googleapis.com/youtube/v3/videos",
            params={
                "part": "status"  # TODO extract keys from ','.join(metadata.keys())
            },
            headers={
                "Authorization": "Bearer " + self.accessToken,
                "Content-Type": "application/json; charset=UTF-8",
            },
            data=json.dumps(metadata),
        )

        if 200 != r.status_code:
            LOG.debug(metadata)
            error_from_youtube = r.json().get("error", {}).get("message", None)
            exception_message = []

            if error_from_youtube:
                exception_message.append(error_from_youtube)
            else:
                exception_message.append(
                    f"Video update failed with http status code {r.status_code}"
                )
            exception_message.append(r.text)
            exception_message.append(json.dumps(metadata, indent=2))

            raise YouTubeException("\n\n".join(exception_message))
        return r

    def add_to_playlists(self, video_id: str, playlist_ids):
        for p in playlist_ids:
            YoutubeAPI.add_to_playlist(self, video_id, p)

    def add_to_playlist(self, video_id: str, playlist_id: str):
        """
        documentation: https://developers.google.com/youtube/v3/docs/playlistItems/insert
        :param video_id:
        :param playlist_id:
        """
        r = requests.post(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet"},
            headers={
                "Authorization": "Bearer " + self.accessToken,
                "Content-Type": "application/json; charset=UTF-8",
            },
            data=json.dumps(
                {
                    "snippet": {
                        "playlistId": playlist_id,  # required
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id,
                        },  # required
                    },
                }
            ),
        )

        if 200 != r.status_code:
            raise YouTubeException(
                "Adding video to playlist failed with error-code "
                f"{r.status_code}\n\n{r.text}"
            )

        LOG.info("video added to playlist: " + playlist_id)

    def remove_from_playlists(self, video_id: str, ids):
        """
        documentation: https://developers.google.com/youtube/v3/docs/playlistItems/list
        :param video_id:
        :param ids: list or string of playlist ids
        """
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={
                "part": "id",
                "id": ",".join(ids),
                "videoId": video_id,
            },
            headers={
                "Authorization": "Bearer " + self.accessToken,
                "Content-Type": "application/json; charset=UTF-8",
            },
        )

        if 200 != r.status_code:
            raise YouTubeException(
                "Could not lookup playlist item ids, failed with error-code "
                f"{r.status_code}\n\n{r.text}"
            )

        for item in r.json()["items"]:
            self.remove_playlist_item(item["id"])

    def remove_playlist_item(self, item_id: str):
        """
        documentation: https://developers.google.com/youtube/v3/docs/playlistItems/delete
        :param item_id:
        """
        r = requests.delete(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "id"},
            headers={
                "Authorization": "Bearer " + self.accessToken,
                "Content-Type": "application/json; charset=UTF-8",
            },
            data=json.dumps(
                {
                    "id": item_id,
                }
            ),
        )

        if 204 != r.status_code:
            raise YouTubeException(
                "Removing video from playlist failed with error-code "
                f"{r.status_code}\n\n{r.text}"
            )

        LOG.info("video removed from playlist ")

    @staticmethod
    def update_thumbnail(access_token: str, video_id: str, thumbnail: str):
        """
        https://developers.google.com/youtube/v3/docs/thumbnails/set
        :param access_token:
        :param video_id:
        :param thumbnail:
        """
        with open(thumbnail, "rb") as fp:
            r = requests.post(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                params={"videoId": video_id},
                headers={
                    "Authorization": "Bearer " + access_token,
                    "Content-Type": "image/png",
                },
                data=fp.read(),
            )

        if 200 != r.status_code:
            raise YouTubeException(
                f"Video update failed with error-code {r.status_code}\n\n{r.text}"
            )

        LOG.info(f"Thumbnails for {video_id} updated")

    @staticmethod
    def get_playlist(access_token: str, playlist_id: str):
        """
        currently a method to help with debugging --Andi, August 2016
        :param access_token:
        :param playlist_id:
        :return:
        """
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet", "playlistId": playlist_id},
            headers={
                "Authorization": "Bearer " + access_token,
                "Content-Type": "application/json; charset=UTF-8",
            },
        )

        if 200 != r.status_code:
            raise YouTubeException(
                "Video add to playlist failed with error-code "
                f"{r.status_code}\n\n{r.text}"
            )

        LOG.debug(json.dumps(r.json(), indent=4))

    @staticmethod
    def get_fresh_token(refresh_token: str, client_id: str, client_secret: str):
        """
        request a 'fresh' youtube token
        :param refresh_token:
        :param client_id:
        :param client_secret:
        :return: YouTube access token
        """
        LOG.debug(
            f"fetching fresh Access-Token on behalf of the refreshToken {refresh_token}"
        )
        r = requests.post(
            "https://accounts.google.com/o/oauth2/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )

        if 200 != r.status_code:
            raise YouTubeException(
                "fetching a fresh authToken failed with error-code "
                f"{r.status_code}\n\n{r.text}"
            )

        data = r.json()
        if "access_token" not in data:
            raise YouTubeException(
                f"fetching a fresh authToken did not return a access_token\n\n{r.text}"
            )

        LOG.info(f"successfully fetched Access-Token {data['access_token']}")
        return data["access_token"]

    @staticmethod
    def get_channel_id(access_token: str):
        """
        request the channel id associated with the access token
        :param access_token: YouTube access token
        :return: YouTube channel id
        """
        LOG.debug(f"fetching Channel-Info on behalf of the accessToken {access_token}")
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            headers={
                "Authorization": "Bearer " + access_token,
            },
            params={
                "part": "id,brandingSettings",
                "mine": "true",
            },
        )

        if 200 != r.status_code:
            raise YouTubeException(
                f"fetching channelID failed with error-code {r.status_code}\n\n{r.text}"
            )

        data = r.json()
        channel = data["items"][0]

        LOG.info(f"successfully fetched Channel-ID {channel['id']} ")
        return channel["id"]

    @staticmethod
    def strip_tags(html):
        """
        wrapper around MLStripper to clean html input
        :return: stripped input
        """
        s = MLStripper()
        s.feed(html)
        return s.get_data()

    @staticmethod
    def get_oembed_json(youtube_url):
        """
        fetch oembed json data from youtube for a given youtube url
        :param youtube_url: youtube video url
        :return: oembed json data
        """
        r = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": youtube_url, "format": "json"},
        )

        data = {}
        try:
            data = r.json()
        except Exception:
            pass

        data["status"] = r.status_code

        return data


class MLStripper(HTMLParser):
    """Collect text content from HTML input while dropping markup tags."""

    def error(self, message):
        pass

    def __init__(self):
        super().__init__()
        self.reset()
        self.fed = []

    def handle_data(self, d):
        self.fed.append(d)

    def get_data(self):
        return "".join(self.fed)


class YouTubeException(Exception):
    pass

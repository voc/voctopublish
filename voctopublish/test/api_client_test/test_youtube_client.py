import json
import unittest
from unittest import mock

from api_client.youtube_client import YoutubeAPI
from model.ticket_module import PublishingTicket


class TestYouTubeClient(unittest.TestCase):
    def setUp(self):
        self.ticket_data = {
            "Project.Slug": "yt-test",
            "EncodingProfile.IsMaster": "yes",
            "EncodingProfile.Extension": "mp4",
            "EncodingProfile.Slug": "hd",
            "EncodingProfile.Basename": "yt-test-42-eng-test_hd",
            "EncodingProfile.MirrorFolder": "h264-hd",
            "Fahrplan.Slug": "yt-test",
            "Fahrplan.GUID": "84b77855-e324-4a8b-88a8-6076f5203293",
            "Fahrplan.ID": 42,
            "Fahrplan.Title": "Test Event",
            "Fahrplan.DateTime": "2023-01-01T23:42:42+0100",
            "Fahrplan.Room": "Room 0",
            "Record.Language": "eng",
            "Encoding.LanguageTemplate": "yt-test-42-%s-test_hd",
            "Publishing.Path": "/video/4release/yt-test/",
            "Publishing.YouTube.EnableProfile": "yes",
            "Publishing.YouTube.Enable": "yes",
            "Publishing.YouTube.Token": "TheToken",
            "Publishing.YouTube.Privacy": "private",
            "Publishing.YouTube.Category": "28",
            "Publishing.YouTube.UpdateThumbnail": "no",
            "Publishing.Rclone.Enable": "no",
            "Publishing.Voctoweb.EnableProfile": "no",
            "Publishing.Voctoweb.Enable": "no",
            "Publishing.Mastodon.Enable": "no",
            "Encoding.Language": "eng",
        }

    def test_init(self):
        client = YoutubeAPI(None, None, {}, "my-client", "my-secret")

        self.assertEqual(client.client_id, "my-client")
        self.assertEqual(client.secret, "my-secret")

    def test_select_tags(self):
        client = self.build_client()

        tags = client._select_tags()
        self.assertEqual(
            tags,
            ["yt-test", "Room 0", "yt-test-eng", "2023", "yt-test ov", "yt-test eng"],
        )

        tags = client._select_tags("rus")
        self.assertEqual(
            tags,
            [
                "yt-test",
                "Room 0",
                "yt-test-eng",
                "2023",
                "Russian (russian (русский) translation)",
                "yt-test rus",
            ],
        )

        tags = client._select_tags("eng")
        self.assertEqual(
            tags,
            [
                "yt-test",
                "Room 0",
                "yt-test-eng",
                "2023",
                "yt-test English",
                "yt-test ov",
            ],
        )

        client = self.build_client({"Fahrplan.Day": "1"})
        tags = client._select_tags()
        self.assertEqual(
            tags,
            [
                "yt-test",
                "Room 0",
                "yt-test-eng",
                "2023",
                "yt-test Day 1",
                "yt-test ov",
                "yt-test eng",
            ],
        )

    def mocked_requests_post(*args, **kwargs):
        class MockResponse:
            def __init__(self, status_code):
                self.status_code = status_code
                self.text = ""
                self.headers = {
                    "location": "https://www.googleapis.com/upload/youtube/v3/videos/42"
                }

        if args[0] == "https://www.googleapis.com/upload/youtube/v3/videos":
            return MockResponse(200)

        return MockResponse(None, 404)

    def mocked_requests_put(*args, **kwargs):
        class MockResponse:
            def __init__(self, status_code, json_data):
                self.status_code = status_code
                self.json_data = json_data

            def json(self):
                return self.json_data

        if args[0] == "https://www.googleapis.com/upload/youtube/v3/videos/42":
            return MockResponse(200, {"id": "my-video-id"})

        return MockResponse(404, None)

    @mock.patch("requests.post", side_effect=mocked_requests_post)
    @mock.patch("requests.put", side_effect=mocked_requests_put)
    def test_upload(self, mock_put, mock_post):
        client = self.build_client()

        client.upload("testdata/video.mp4", None)
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["defaultLanguage"], "en")
        self.assertEqual(snippet["defaultAudioLanguage"], "en")
        self.assertEqual(snippet["title"], "Test Event")
        self.assertEqual(snippet["description"], "#yttest")

        client.upload("testdata/video.mp4", "rus")
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["defaultLanguage"], "en")
        self.assertEqual(snippet["defaultAudioLanguage"], "ru")
        self.assertEqual(snippet["title"], "Test Event - russian (русский) translation")
        self.assertEqual(snippet["description"], "#yttest #yttest_rus")

        client.upload("testdata/video.mp4", "ind")
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["defaultLanguage"], "en")
        self.assertEqual(snippet["defaultAudioLanguage"], "id")
        self.assertEqual(snippet["title"], "Test Event - terjemahan bahasa Indonesia")
        self.assertEqual(snippet["description"], "#yttest #yttest_ind")

        client = self.build_client({"Fahrplan.Track": "Track 1"})
        client.upload("testdata/video.mp4", "ind")
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["description"], "#yttest #Track1 #yttest_ind")

        client = self.build_client({"Publishing.YouTube.TitlePrefix": "[My Prefix]"})
        client.upload("testdata/video.mp4", None)
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["title"], "[My Prefix] Test Event")

        client.upload("testdata/video.mp4", "ind")
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(
            snippet["title"], "[My Prefix] Test Event - terjemahan bahasa Indonesia"
        )

        client = self.build_client({"Publishing.YouTube.TitleSuffix": "- My Suffix"})
        client.upload("testdata/video.mp4", None)
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["title"], "Test Event - My Suffix")

        client.upload("testdata/video.mp4", "ind")
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(
            snippet["title"], "Test Event - My Suffix - terjemahan bahasa Indonesia"
        )

        client = self.build_client(
            {
                "Publishing.YouTube.TitlePrefixSpeakers": 2,
                "Fahrplan.Person_list": "Alice, Bob",
            }
        )
        client.upload("testdata/video.mp4", None)
        post_data = json.loads(mock_post.call_args[1]["data"])
        snippet = post_data["snippet"]
        self.assertEqual(snippet["title"], "Alice, Bob: Test Event")

    def test_only_original_audio_property(self):
        client = self.build_client()
        self.assertFalse(client.t.youtube_only_original_audio)

        client = self.build_client({"Publishing.YouTube.OnlyOriginalAudio": "yes"})
        self.assertTrue(client.t.youtube_only_original_audio)

    def test_get_youtube_url(self):
        client = self.build_client(
            {
                "Encoding.Language": "eng-deu",
                "YouTube.Url.eng": "https://www.youtube.com/watch?v=new",
                "YouTube.Url1": "https://www.youtube.com/watch?v=legacy",
            }
        )
        self.assertEqual(
            client.t.get_youtube_url("eng"), "https://www.youtube.com/watch?v=new"
        )
        self.assertEqual(
            client.t.get_youtube_url("deu"), "https://www.youtube.com/watch?v=legacy"
        )
        self.assertIsNone(client.t.get_youtube_url("spa"))

    def test_get_youtube_language(self):
        client = self.build_client({"Encoding.Language": "eng-deu"})
        self.assertEqual(client.t.get_youtube_language("YouTube.Url.deu"), "deu")
        self.assertEqual(client.t.get_youtube_language("YouTube.Url1"), "deu")

    def test_publish_single_language(self):
        client = self.build_client()
        client.upload = mock.Mock(return_value="video-eng")

        urls = client.publish()

        self.assertEqual(urls, {"eng": "https://www.youtube.com/watch?v=video-eng"})
        client.upload.assert_called_once()

    @mock.patch("api_client.youtube_client.ffmpeg")
    def test_publish_multi_language(self, mock_ffmpeg):
        client = self.build_client({"Encoding.Language": "eng-deu"})
        client.upload = mock.Mock(side_effect=["video-eng", "video-deu"])

        urls = client.publish()

        self.assertEqual(
            urls,
            {
                "eng": "https://www.youtube.com/watch?v=video-eng",
                "deu": "https://www.youtube.com/watch?v=video-deu",
            },
        )
        self.assertEqual(
            [call.args[1] for call in client.upload.call_args_list], [None, "deu"]
        )
        self.assertEqual(mock_ffmpeg.call_count, 2)

    @mock.patch("api_client.youtube_client.ffmpeg")
    def test_publish_only_original_audio(self, mock_ffmpeg):
        client = self.build_client(
            {
                "Encoding.Language": "eng-deu",
                "Publishing.YouTube.OnlyOriginalAudio": "yes",
            }
        )
        client.upload = mock.Mock(return_value="video-eng")

        urls = client.publish()

        self.assertEqual(urls, {"eng": "https://www.youtube.com/watch?v=video-eng"})
        client.upload.assert_called_once()
        self.assertEqual(mock_ffmpeg.call_count, 1)

    @mock.patch("api_client.youtube_client.ffmpeg")
    def test_publish_reuses_existing_urls(self, mock_ffmpeg):
        client = self.build_client(
            {
                "Encoding.Language": "eng-deu",
                "YouTube.Url.eng": "https://www.youtube.com/watch?v=existing-eng",
                "YouTube.Url1": "https://www.youtube.com/watch?v=legacy-deu",
            }
        )
        client.upload = mock.Mock()

        urls = client.publish()

        self.assertEqual(
            urls,
            {
                "eng": "https://www.youtube.com/watch?v=existing-eng",
                "deu": "https://www.youtube.com/watch?v=legacy-deu",
            },
        )
        client.upload.assert_not_called()
        mock_ffmpeg.assert_not_called()

    def test_depublish_returns_urls_by_language(self):
        client = self.build_client(
            {
                "Encoding.Language": "eng-deu",
                "YouTube.Url.eng": "https://www.youtube.com/watch?v=abc",
                "YouTube.Url1": "https://www.youtube.com/watch?v=def",
            }
        )
        client.update_metadata = mock.Mock()

        urls, props = client.depublish()

        self.assertEqual(
            urls,
            {
                "eng": "https://www.youtube.com/watch?v=abc",
                "deu": "https://www.youtube.com/watch?v=def",
            },
        )
        self.assertEqual(props, {"YouTube.Url.eng": "", "YouTube.Url1": ""})

    def test_build_title(self):
        client = self.build_client()
        self.assertEqual(client._build_title(), "Test Event")
        self.assertEqual(
            client._build_title("rus"), "Test Event - russian (русский) translation"
        )

        client = self.build_client(
            {
                "Publishing.YouTube.TitlePrefix": "[My Prefix]",
                "Publishing.YouTube.TranslationTitlePrefix": "[My Prefix (${translation})]",
            }
        )
        self.assertEqual(client._build_title(), "[My Prefix] Test Event")
        self.assertEqual(
            client._build_title("rus"),
            "[My Prefix (russian (русский) translation)] Test Event",
        )

        client = self.build_client(
            {
                "Publishing.YouTube.TitleSuffix": "- My Suffix",
                "Publishing.YouTube.TranslationTitleSuffix": "- My Suffix (${translation})",
            }
        )
        self.assertEqual(client._build_title(), "Test Event - My Suffix")
        self.assertEqual(
            client._build_title("rus"),
            "Test Event - My Suffix (russian (русский) translation)",
        )

        client = self.build_client(
            {
                "Publishing.YouTube.TitleSuffix": "- ${translation} - ${language_code} - ${language_name} (Original)",
                "Publishing.YouTube.TranslationTitleSuffix": "- ${translation} - ${language_code} - ${language_name} (Translation)",
            }
        )
        self.assertEqual(
            client._build_title(),
            "Test Event - english translation - eng - English (Original)",
        )
        self.assertEqual(
            client._build_title("rus"),
            "Test Event - russian (русский) translation - rus - Russian (Translation)",
        )

    def build_client(self, additional_ticket_data=None):
        ticket_data = self.ticket_data.copy()
        if additional_ticket_data is not None:
            ticket_data.update(additional_ticket_data)
        client = YoutubeAPI(
            PublishingTicket(ticket_data, 1, {}), None, {}, "my-client", "my-secret"
        )
        client.accessToken = "my-access-token"

        return client


if __name__ == "__main__":
    unittest.main()

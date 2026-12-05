import unittest

from src.media import steam_extra_video_urls


class SteamDetailedDescriptionVideoTests(unittest.TestCase):
    def test_extracts_only_exact_app_steam_cdn_extras_and_deduplicates_encodings(self):
        html = """
        <video><source src="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/3384600/extras/6561b8104f1a0081c20e5d3ec9707072.webm"></video>
        <video><source src="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/3384600/extras/6561b8104f1a0081c20e5d3ec9707072.mp4"></video>
        <video><source src="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/3384600/extras/3595dc94f085a57d4864b48013b89efd.mp4"></video>
        <video><source src="https://third-party.example/store_item_assets/steam/apps/3384600/extras/4675f50ca696a3f40a8b4fca37154e88.mp4"></video>
        <video><source src="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/999/extras/83a05139b70c5199b1b20c4fbb8d37bb.mp4"></video>
        """
        rows = steam_extra_video_urls(3384600, html)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("steamstatic.com/store_item_assets/steam/apps/3384600/extras/" in row[0] for row in rows))
        self.assertTrue(all(row[0].endswith(".mp4") for row in rows))
        self.assertEqual({row[2] for row in rows}, {
            "3595dc94f085a57d4864b48013b89efd",
            "6561b8104f1a0081c20e5d3ec9707072",
        })

    def test_empty_description_returns_no_assets(self):
        self.assertEqual(steam_extra_video_urls(3384600, ""), [])


if __name__ == "__main__":
    unittest.main()

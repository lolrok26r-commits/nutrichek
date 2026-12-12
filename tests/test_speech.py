"""Money side of reading aloud: price estimate, confirmation data, daily limit, ledger, statistics, download."""
import base64
import json
import os
import struct
import sys
import tempfile
import unittest
import wave
import io
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import tts, voices  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.usage import UsageLedger  # noqa: E402

MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb" + b"\x00" * 200


def _wav(frames: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(frames)
    return out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.addCleanup(self.api._storage.close)
        self.api._settings._vault = None
        self.api.save_settings({"api_key": "k", "tts_price": 3624, "extra_keys": [
            {"id": "voice", "enabled": False, "model_id": "deepgram/aura-2"}]})
        self.synth = mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg"))
        self.syn = self.synth.start()
        self.addCleanup(self.synth.stop)


class EstimateTests(Base):
    def test_price_is_characters_times_rate(self):
        text = "а" * 1000
        est = self.api.tts_estimate(text)["data"]
        self.assertTrue(est["cloud"])
        self.assertEqual(est["chars"], 1000)
        self.assertAlmostEqual(est["cost"], 1000 * 3624 / 1_000_000)      # 3,624 ₽
        self.assertEqual(est["billable_chars"], 1000)
        self.assertTrue(est["confirm"])
        self.assertEqual(est["minutes"], 1.1)
        self.assertFalse(self.syn.called)                                  # an estimate buys nothing

    def test_pieces_already_on_disk_are_free(self):
        text = "Первое предложение. " * 60                                 # several pieces
        self.api.tts_chunk(tts.split_text(text)[0])
        est = self.api.tts_estimate(text)["data"]
        self.assertEqual(est["cached_pieces"], 1)
        self.assertLess(est["cost"], est["chars"] * 3624 / 1_000_000)
        self.assertEqual(est["billable_chars"], est["chars"] - est["cached_chars"])

    def test_everything_cached_costs_nothing(self):
        self.api.tts_chunk("Один ответ.")
        est = self.api.tts_estimate("Один ответ.")["data"]
        self.assertEqual((est["cost"], est["billable_chars"]), (0.0, 0))

    def test_system_voice_is_free_and_needs_no_confirmation(self):
        self.api.save_settings({"extra_keys": [{"id": "voice", "enabled": False, "model_id": ""}]})
        est = self.api.tts_estimate("Привет")["data"]
        self.assertFalse(est["cloud"])
        self.assertEqual(est["cost"], 0.0)

    def test_without_a_price_only_characters_are_known(self):
        self.api.save_settings({"tts_price": 0})
        est = self.api.tts_estimate("Привет")["data"]
        self.assertFalse(est["has_price"])
        self.assertEqual(est["cost"], 0.0)
        self.assertEqual(est["chars"], 6)

    def test_confirm_setting_is_passed_on(self):
        self.api.save_settings({"tts_confirm": False})
        self.assertFalse(self.api.tts_estimate("Привет")["data"]["confirm"])

    def test_too_long(self):
        r = self.api.tts_estimate("а" * (tts.MAX_TEXT_CHARS + 1))
        self.assertEqual(r["code"], "tts_too_long")


class SpendingTests(Base):
    def test_a_paid_piece_is_counted_with_its_price(self):
        r = self.api.tts_chunk("а" * 500)["data"]
        self.assertAlmostEqual(r["cost"], 500 * 3624 / 1_000_000)
        self.assertFalse(r["cached"])
        stats = self.api.tts_stats()["data"]
        self.assertEqual(stats["total"]["chars"], 500)
        self.assertEqual(stats["total"]["calls"], 1)
        self.assertAlmostEqual(stats["total"]["rub"], 500 * 3624 / 1_000_000)
        self.assertEqual(stats["models"][0]["model"], "deepgram/aura-2")
        self.assertEqual(len(stats["days"]), 14)
        self.assertEqual(stats["days"][-1]["chars"], 500)

    def test_a_cache_hit_is_free_and_counted_as_saved(self):
        self.api.tts_chunk("а" * 500)
        again = self.api.tts_chunk("а" * 500)["data"]
        self.assertTrue(again["cached"])
        self.assertEqual(again["cost"], 0.0)
        self.assertEqual(self.syn.call_count, 1)
        total = self.api.tts_stats()["data"]["total"]
        self.assertEqual((total["chars"], total["hit"], total["hit_share"]), (500, 500, 50))
        self.assertAlmostEqual(total["saved_rub"], 500 * 3624 / 1_000_000)

    def test_the_test_sample_is_paid_but_not_cached(self):
        self.api.tts_test({"own": False, "model_id": "deepgram/aura-2"})
        self.api.tts_test({"own": False, "model_id": "deepgram/aura-2"})
        self.assertEqual(self.syn.call_count, 2)
        self.assertEqual(self.api.tts_stats()["data"]["total"]["calls"], 2)

    def test_token_ledger_is_untouched(self):
        self.api.tts_chunk("Привет")
        day = next(iter(self.api.usage_stats()["data"].values()))
        self.assertEqual((day["inn"], day["out"], day["total"]), (0, 0, 0))
        self.assertIn("v", day)

    def test_daily_limit_stops_the_next_piece(self):
        self.api.save_settings({"tts_daily_limit": 1.0})            # 1 ₽ is about 276 characters at this price
        self.assertTrue(self.api.tts_chunk("а" * 200)["ok"])
        r = self.api.tts_chunk("б" * 200)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "tts_limit")
        self.assertEqual(self.syn.call_count, 1)                    # the second was never bought

    def test_limit_does_not_block_what_is_already_recorded(self):
        self.api.tts_chunk("а" * 200)
        self.api.save_settings({"tts_daily_limit": 0.01})
        self.assertTrue(self.api.tts_chunk("а" * 200)["ok"])         # from the cache: nothing is spent

    def test_estimate_warns_about_the_limit(self):
        self.api.save_settings({"tts_daily_limit": 1.0})
        est = self.api.tts_estimate("а" * 1000)["data"]
        self.assertTrue(est["over_limit"])
        self.assertEqual((est["limit"], est["today"]), (1.0, 0.0))

    def test_failed_synthesis_costs_nothing(self):
        self.syn.side_effect = tts.err("network")
        self.assertFalse(self.api.tts_chunk("Привет")["ok"])
        self.assertEqual(self.api.tts_stats()["data"]["total"]["rub"], 0.0)


class LedgerTests(unittest.TestCase):
    def test_voice_block_survives_a_reload_and_by_model_split(self):
        path = os.path.join(tempfile.mkdtemp(), "usage.json")
        led = UsageLedger(path)
        led.add_voice(1000, 3.0, "a/x")
        led.add_voice(500, 5.0, "b/y")
        led.add_voice(700, 0, "a/x", cached=True)
        again = UsageLedger(path)
        st = again.voice_stats(7, 3000)
        self.assertEqual([m["model"] for m in st["models"]], ["b/y", "a/x"])    # the pricier first
        self.assertAlmostEqual(st["total"]["rub"], 8.0)
        self.assertEqual(st["total"]["hit"], 700)
        self.assertAlmostEqual(st["total"]["saved_rub"], 700 * 3000 / 1_000_000)
        self.assertAlmostEqual(again.voice_today(), 8.0)

    def test_zero_characters_are_ignored(self):
        led = UsageLedger(os.path.join(tempfile.mkdtemp(), "u.json"))
        led.add_voice(0, 5, "m")
        self.assertEqual(led.data(), {})


class MergeTests(unittest.TestCase):
    def test_mp3_pieces_are_joined_and_inner_tags_dropped(self):
        a = b"ID3\x03\x00\x00\x00\x00\x00\x04abcd" + b"\xff\xfbAAAA"
        b = b"ID3\x03\x00\x00\x00\x00\x00\x04wxyz" + b"\xff\xfbBBBB"
        data, ext = tts.merge_audio([(a, "audio/mpeg"), (b, "audio/mpeg")])
        self.assertEqual(ext, "mp3")
        self.assertEqual(data, a + b"\xff\xfbBBBB")

    def test_wav_pieces_are_really_joined(self):
        data, ext = tts.merge_audio([(_wav(b"\x01\x00" * 100), "audio/wav"), (_wav(b"\x02\x00" * 50), "audio/wav")])
        self.assertEqual(ext, "wav")
        with wave.open(io.BytesIO(data), "rb") as w:
            self.assertEqual(w.getnframes(), 150)

    def test_one_piece_is_returned_as_it_is(self):
        self.assertEqual(tts.merge_audio([(b"OggS....", "audio/ogg")]), (b"OggS....", "ogg"))

    def test_unjoinable_formats_are_refused(self):
        with self.assertRaises(AppError) as cm:
            tts.merge_audio([(b"OggS1", "audio/ogg"), (b"OggS2", "audio/ogg")])
        self.assertEqual(cm.exception.code, "tts_merge")
        with self.assertRaises(AppError):
            tts.merge_audio([])


class DownloadTests(Base):
    def test_download_saves_one_file_and_reports_the_price(self):
        target = os.path.join(self.tmp, "out.mp3")
        text = " ".join(f"Предложение номер {i} из длинного ответа." for i in range(80))
        with mock.patch.object(self.api, "_save_path", return_value=target):
            r = self.api.tts_download(text, "Мой ответ")
        self.assertTrue(r["ok"], r)
        self.assertFalse(r["data"]["cancelled"])
        self.assertTrue(os.path.getsize(target) > 0)
        self.assertGreater(self.syn.call_count, 1)                   # several pieces
        self.assertAlmostEqual(r["data"]["cost"], r["data"]["chars"] * 3624 / 1_000_000)

    def test_cancelling_the_dialog_costs_nothing(self):
        with mock.patch.object(self.api, "_save_path", return_value=None):
            r = self.api.tts_download("Привет")
        self.assertTrue(r["data"]["cancelled"])
        self.assertFalse(self.syn.called)

    def test_download_needs_a_voice_model(self):
        self.api.save_settings({"extra_keys": [{"id": "voice", "enabled": False, "model_id": ""}]})
        with mock.patch.object(self.api, "_save_path", return_value=os.path.join(self.tmp, "o.mp3")):
            r = self.api.tts_download("Привет")
        self.assertEqual(r["code"], "tts_no_model")

    def test_second_download_of_the_same_text_is_free(self):
        with mock.patch.object(self.api, "_save_path", return_value=os.path.join(self.tmp, "o.mp3")):
            self.api.tts_download("Короткий ответ.")
            r = self.api.tts_download("Короткий ответ.")
        self.assertEqual(r["data"]["cost"], 0.0)


class CatalogTests(Base):
    def test_known_models_have_prices_and_voices(self):
        cat = self.api.tts_catalog()["data"]
        ids = [m["id"] for m in cat["models"]]
        self.assertIn("elevenlabs/text-to-speech-turbo-2-5", ids)
        self.assertEqual(voices.find("ELEVENLABS/eleven-v4")["price"], 9663.0)
        # polza.ai wants ElevenLabs voice ids, not names
        self.assertIn("EXAVITQu4vr4xnSDxMaL", [v["id"] for v in voices.voices_for("elevenlabs/eleven-v4")])
        self.assertIn("en-US-Harper:MAI-Voice-2", [v["id"] for v in voices.voices_for("microsoft/mai-voice-2-flash")])

    def test_unknown_models_of_a_known_family_get_that_familys_voices(self):
        self.assertTrue(voices.voices_for("elevenlabs/some-new-model"))
        self.assertIn("alloy", [v["id"] for v in voices.voices_for("openai/tts-1-hd")])

    def test_settings_round_trip(self):
        self.api.save_settings({"tts_price": "12,5", "tts_daily_limit": 30, "tts_confirm": False, "tts_read_quote": False})
        pub = self.api.get_settings()["data"]
        self.assertEqual((pub["tts_price"], pub["tts_daily_limit"], pub["tts_confirm"], pub["tts_read_quote"]),
                         (12.5, 30.0, False, False))
        self.assertTrue(pub["tts_ready"])
        self.api.save_settings({"tts_price": -5})
        self.assertEqual(self.api.get_settings()["data"]["tts_price"], 0.0)

    def test_elevenlabs_json_with_content_type_is_understood(self):
        # the shape polza.ai documents: base64 in `audio`, plus `contentType`
        wrapped = json.dumps({"audio": base64.b64encode(MP3).decode(), "contentType": "audio/mpeg"}).encode()

        class R:
            headers = {"Content-Type": "application/json"}
            def read(self): return wrapped
            def __enter__(self): return self
            def __exit__(self, *a): return False
        data, mime = tts.synthesize({"api_key": "k", "base_url": "https://polza.ai/api/v1",
                                     "model_id": "elevenlabs/text-to-speech-turbo-2-5", "voice": "Rachel"}, "Привет",
                                    opener=lambda req, timeout=60, **kw: R())
        self.assertEqual((data, mime), (MP3, "audio/mpeg"))


if __name__ == "__main__":
    unittest.main()


class ConcurrencyTests(Base):
    def test_two_pieces_in_flight_cannot_both_slip_under_the_limit(self):
        import threading
        import time
        self.api.save_settings({"tts_daily_limit": 0.5, "tts_price": 2000})   # 200 characters = 0.4 ₽: room for one piece, not two
        gate = threading.Event()

        def slow(profile, text, **kw):
            gate.wait(2)
            return MP3, "audio/mpeg"
        results = []
        with mock.patch.object(tts, "synthesize", side_effect=slow):
            threads = [threading.Thread(target=lambda t=t: results.append(self.api.tts_chunk(t))) for t in ("а" * 200, "б" * 200)]
            for t in threads:
                t.start()
            time.sleep(0.3)                                         # both have been asked while the first is still being made
            gate.set()
            for t in threads:
                t.join()
        self.assertEqual(sorted(r["ok"] for r in results), [False, True])
        self.assertEqual(self.api.tts_stats()["data"]["total"]["calls"], 1)

    def test_a_failed_piece_releases_its_reservation(self):
        self.api.save_settings({"tts_daily_limit": 0.5, "tts_price": 2000})
        self.syn.side_effect = tts.err("network")
        self.assertFalse(self.api.tts_chunk("а" * 200)["ok"])
        self.syn.side_effect = None
        self.syn.return_value = (MP3, "audio/mpeg")
        self.assertTrue(self.api.tts_chunk("а" * 200)["ok"])         # the failed attempt did not eat the limit

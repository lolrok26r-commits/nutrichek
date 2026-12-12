"""Reading answers aloud with a neural voice (offline: the service is a fake)."""
import base64
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import tts  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.errors import AppError  # noqa: E402

MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 200


class _Resp:
    def __init__(self, data: bytes, ctype: str = "audio/mpeg"):
        self._data = data
        self.headers = {"Content-Type": ctype}

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _opener(data=MP3, ctype="audio/mpeg", seen=None):
    def op(req, timeout=60, **kw):
        if seen is not None:
            seen.append(req)
        return _Resp(data, ctype)
    return op


def _http_error(code, body=b""):
    def op(req, timeout=60, **kw):
        raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(body))
    return op


PROFILE = {"api_key": "pza_secret", "base_url": "https://polza.ai/api/v1", "model_id": "openai/tts-1", "voice": ""}


class SplitTests(unittest.TestCase):
    def test_short_text_is_one_piece(self):
        self.assertEqual(tts.split_text("Да. Подтверждается документом."), ["Да. Подтверждается документом."])

    def test_empty(self):
        self.assertEqual(tts.split_text(""), [])
        self.assertEqual(tts.split_text("   \n  "), [])

    def test_pieces_stay_under_the_limit_and_keep_all_words(self):
        text = " ".join(f"Предложение номер {i} про витамин C и железо." for i in range(120))
        parts = tts.split_text(text, limit=300)
        self.assertGreater(len(parts), 5)
        self.assertTrue(all(len(p) <= 300 for p in parts))
        self.assertEqual(" ".join(parts).split(), text.split())

    def test_breaks_at_sentence_ends(self):
        parts = tts.split_text("Первое предложение. Второе предложение. Третье предложение.", limit=25)
        self.assertEqual(parts, ["Первое предложение.", "Второе предложение.", "Третье предложение."])

    def test_one_endless_sentence_is_cut_at_commas_or_spaces(self):
        text = ", ".join(["слово"] * 300)
        parts = tts.split_text(text, limit=200)
        self.assertTrue(all(len(p) <= 200 for p in parts))
        self.assertEqual(" ".join(parts).replace(",", "").split(), text.replace(",", "").split())

    def test_no_spaces_at_all_is_still_cut(self):
        parts = tts.split_text("а" * 1000, limit=300)
        self.assertEqual([len(p) for p in parts], [300, 300, 300, 100])


class SynthesizeTests(unittest.TestCase):
    def test_request_shape_and_result(self):
        seen = []
        data, mime = tts.synthesize(PROFILE, "Привет", opener=_opener(seen=seen))
        self.assertEqual((data, mime), (MP3, "audio/mpeg"))
        req = seen[0]
        self.assertEqual(req.full_url, "https://polza.ai/api/v1/audio/speech")
        self.assertEqual(req.get_header("Authorization"), "Bearer pza_secret")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body, {"model": "openai/tts-1", "input": "Привет", "voice": "alloy"})

    def test_elevenlabs_gets_a_voice_id_and_the_language_hint(self):
        seen = []
        tts.synthesize({**PROFILE, "model_id": "elevenlabs/text-to-speech-turbo-2-5"}, "Привет", opener=_opener(seen=seen))
        body = json.loads(seen[0].data.decode("utf-8"))
        self.assertEqual(body["voice"], tts.default_voice("elevenlabs/text-to-speech-turbo-2-5"))   # an id, not a name
        self.assertEqual(body["language_code"], "ru")
        tts.synthesize({**PROFILE, "model_id": "elevenlabs/eleven-v4"}, "Привет", opener=_opener(seen=seen))
        body2 = json.loads(seen[1].data.decode("utf-8"))
        self.assertIn("voice", body2)
        self.assertEqual(body2["language_code"], "ru")

    def test_polza_models_get_a_default_voice(self):
        seen = []
        tts.synthesize({**PROFILE, "model_id": "microsoft/mai-voice-2-flash"}, "Привет", opener=_opener(seen=seen))
        self.assertEqual(json.loads(seen[0].data.decode("utf-8")),
                         {"model": "microsoft/mai-voice-2-flash", "input": "Привет",
                          "voice": "en-US-Harper:MAI-Voice-2"})

    def test_chosen_voice_is_used(self):
        seen = []
        tts.synthesize({**PROFILE, "voice": "nova"}, "Привет", opener=_opener(seen=seen))
        self.assertEqual(json.loads(seen[0].data.decode("utf-8"))["voice"], "nova")

    def test_the_type_comes_from_the_bytes(self):
        _data, mime = tts.synthesize(PROFILE, "x", opener=_opener(b"RIFF" + b"\x00" * 100, "application/octet-stream"))
        self.assertEqual(mime, "audio/wav")

    def test_sound_wrapped_in_json_is_unwrapped(self):
        wrapped = json.dumps({"audio": base64.b64encode(MP3).decode()}).encode()
        data, mime = tts.synthesize(PROFILE, "x", opener=_opener(wrapped, "application/json"))
        self.assertEqual((data, mime), (MP3, "audio/mpeg"))

    def test_headerless_pcm_in_json_is_wrapped_as_wav(self):
        pcm = bytes(range(256)) * 240            # 61440 bytes = 1.28 s of 16-bit mono PCM at 24 kHz
        wrapped = json.dumps({"audio": base64.b64encode(pcm).decode(),
                              "contentType": "audio/pcm", "duration": len(pcm) / 48000}).encode()
        data, mime = tts.synthesize(PROFILE, "x", opener=_opener(wrapped, "application/json"))
        self.assertEqual(mime, "audio/wav")
        self.assertEqual(data[:4], b"RIFF")
        self.assertEqual(data[44:], pcm)                              # the PCM payload is preserved
        self.assertEqual(tts.pcm_rate(len(pcm) / 48000, len(pcm)), 24000)

    def test_an_answer_that_is_not_sound_is_an_error(self):
        with self.assertRaises(AppError) as cm:
            tts.synthesize(PROFILE, "x", opener=_opener(b'{"error": "nope"}', "application/json"))
        self.assertEqual(cm.exception.code, "tts_empty")
        with self.assertRaises(AppError) as cm:
            tts.synthesize(PROFILE, "x", opener=_opener(b""))
        self.assertEqual(cm.exception.code, "tts_empty")

    def test_missing_key_or_model(self):
        with self.assertRaises(AppError) as cm:
            tts.synthesize({**PROFILE, "api_key": ""}, "x", opener=_opener())
        self.assertEqual(cm.exception.code, "no_key")
        with self.assertRaises(AppError) as cm:
            tts.synthesize({**PROFILE, "model_id": ""}, "x", opener=_opener())
        self.assertEqual(cm.exception.code, "tts_no_model")

    def test_http_errors_become_short_messages(self):
        cases = {401: "invalid_key", 403: "invalid_key", 402: "insufficient_funds", 429: "rate_limit",
                 404: "tts_not_found", 400: "tts_bad_request", 422: "tts_bad_request", 500: "server", 503: "server"}
        for code, expected in cases.items():
            with self.subTest(code=code), self.assertRaises(AppError) as cm:
                tts.synthesize(PROFILE, "x", opener=_http_error(code))
            self.assertEqual(cm.exception.code, expected)

    def test_a_bad_voice_is_named(self):
        with self.assertRaises(AppError) as cm:
            tts.synthesize(PROFILE, "x", opener=_http_error(400, b'{"error":"unknown voice"}'))
        self.assertEqual(cm.exception.code, "tts_bad_voice")

    def test_network_failure(self):
        def boom(req, timeout=60, **kw):
            raise OSError("no route")
        with self.assertRaises(AppError) as cm:
            tts.synthesize(PROFILE, "x", opener=boom)
        self.assertEqual(cm.exception.code, "network")


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_roundtrip_and_key_depends_on_everything(self):
        cache = tts.SpeechCache(self.tmp)
        k = tts.SpeechCache.key("m", "v", "text")
        self.assertIsNone(cache.get(k))
        cache.put(k, MP3)
        self.assertEqual(cache.get(k), MP3)
        self.assertEqual(len({k, tts.SpeechCache.key("m2", "v", "text"), tts.SpeechCache.key("m", "v2", "text"),
                              tts.SpeechCache.key("m", "v", "text2")}), 4)

    def test_oldest_files_go_first(self):
        cache = tts.SpeechCache(self.tmp, limit=1000)
        keys = []
        for i in range(5):
            k = tts.SpeechCache.key("m", "v", str(i))
            cache.put(k, bytes([i + 1]) * 400)
            os.utime(os.path.join(self.tmp, k + ".audio"), (1000 + i, 1000 + i))
            keys.append(k)
        cache.put(tts.SpeechCache.key("m", "v", "new"), b"\x09" * 400)
        left = [p for p in os.listdir(self.tmp) if p.endswith(".audio")]
        self.assertLessEqual(sum(os.path.getsize(os.path.join(self.tmp, p)) for p in left), 1000)
        self.assertIsNone(cache.get(keys[0]))                   # the oldest is gone

    def test_clear(self):
        cache = tts.SpeechCache(self.tmp)
        cache.put("a", MP3)
        cache.put("b", MP3)
        self.assertEqual(cache.clear(), 2)
        self.assertIsNone(cache.get("a"))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.addCleanup(self.api._storage.close)
        self.api._settings._vault = None                         # plain keys in the test config

    def voice_slot(self, **kw):
        slot = {"id": "voice", "enabled": False, "model_id": "openai/tts-1"}
        slot.update(kw)
        return {"extra_keys": [slot]}

    def test_system_voice_when_no_model(self):
        self.api.save_settings({"api_key": "k"})
        r = self.api.tts_prepare("Привет. Мир.")
        self.assertTrue(r["ok"])
        self.assertFalse(r["data"]["cloud"])
        self.assertEqual(r["data"]["chunks"], ["Привет. Мир."])

    def test_cloud_when_model_and_key_are_set(self):
        self.api.save_settings({"api_key": "k", **self.voice_slot()})
        self.assertTrue(self.api.tts_prepare("Привет")["data"]["cloud"])

    def test_the_model_is_shown_to_the_page_but_not_the_key(self):
        self.api.save_settings({"api_key": "k", "tts_voice": "nova",
                                **self.voice_slot(enabled=True, api_key="pza_own_key_123456", base_url="https://polza.ai/api/v1")})
        pub = self.api.get_settings()["data"]
        self.assertEqual((pub["tts_model"], pub["tts_voice"]), ("openai/tts-1", "nova"))
        self.assertNotIn("pza_own_key_123456", json.dumps(pub))

    def test_main_key_speaks_unless_the_voice_slot_is_on(self):
        self.api.save_settings({"api_key": "main_key", **self.voice_slot(api_key="own_key", base_url="https://polza.ai/api/v1")})
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            self.api.tts_chunk("Привет")
        self.assertEqual(syn.call_args[0][0]["api_key"], "main_key")
        self.api.save_settings(self.voice_slot(enabled=True, api_key="own_key", base_url="https://polza.ai/api/v1"))
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            self.api.tts_chunk("Привет")                         # the same text: it was cached by the first call
        self.assertFalse(syn.called)
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            self.api.tts_chunk("Другой текст")
        prof = syn.call_args[0][0]
        self.assertEqual((prof["api_key"], prof["base_url"]), ("own_key", "https://polza.ai/api/v1"))

    def test_second_listening_is_free(self):
        self.api.save_settings({"api_key": "k", **self.voice_slot()})
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            a = self.api.tts_chunk("Один и тот же ответ.")
            b = self.api.tts_chunk("Один и тот же ответ.")
        self.assertEqual(syn.call_count, 1)
        self.assertEqual(a["data"]["audio"], b["data"]["audio"])
        self.assertEqual((a["data"]["cached"], b["data"]["cached"]), (False, True))
        self.assertEqual(base64.b64decode(a["data"]["audio"]), MP3)
        self.assertEqual(a["data"]["mime"], "audio/mpeg")

    def test_changing_the_voice_makes_a_new_recording(self):
        self.api.save_settings({"api_key": "k", **self.voice_slot()})
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            self.api.tts_chunk("Текст")
            self.api.save_settings({"tts_voice": "nova"})
            self.api.tts_chunk("Текст")
        self.assertEqual(syn.call_count, 2)

    def test_errors_come_back_as_messages(self):
        self.api.save_settings({"api_key": "k", **self.voice_slot()})
        with mock.patch.object(tts, "synthesize", side_effect=tts.err("tts_not_found")):
            r = self.api.tts_chunk("Текст")
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "tts_not_found")
        self.assertIn("модел", r["error"])

    def test_test_button_uses_what_is_typed_and_caches_nothing(self):
        self.api.save_settings({"api_key": "main_key"})
        typed = {"own": True, "api_key": "typed_key", "base_url": "https://polza.ai/api/v1/",
                 "model_id": "elevenlabs/text-to-speech-turbo-2-5", "voice": "Rachel"}
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")) as syn:
            r = self.api.tts_test(typed)
        self.assertTrue(r["ok"])
        prof = syn.call_args[0][0]
        self.assertEqual((prof["api_key"], prof["base_url"], prof["model_id"], prof["voice"]),
                         ("typed_key", "https://polza.ai/api/v1", "elevenlabs/text-to-speech-turbo-2-5", "Rachel"))
        self.assertEqual(os.listdir(os.path.join(self.tmp, "tts_cache")) if os.path.isdir(os.path.join(self.tmp, "tts_cache")) else [], [])

    def test_bad_address_is_refused(self):
        r = self.api.tts_test({"own": True, "api_key": "k", "base_url": "ftp://x", "model_id": "m"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "bad_settings")

    def test_too_long_text(self):
        r = self.api.tts_prepare("а" * (tts.MAX_TEXT_CHARS + 1))
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "tts_too_long")

    def test_clear_cache(self):
        self.api.save_settings({"api_key": "k", **self.voice_slot()})
        with mock.patch.object(tts, "synthesize", return_value=(MP3, "audio/mpeg")):
            self.api.tts_chunk("Текст")
        self.assertEqual(self.api.tts_clear_cache()["data"], 1)


if __name__ == "__main__":
    unittest.main()

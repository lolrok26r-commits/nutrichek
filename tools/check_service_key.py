"""Standalone checks of the service key, the naming prompts and the file names (no network, no real openai)."""
import json, os, sys, tempfile, time, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["NUTRICHEK_HOME"] = tempfile.mkdtemp(prefix="nc-test-")

CALLS = []
class _Msg:  # fake completion
    def __init__(self, content): self.content = content
class _Choice:
    def __init__(self, content): self.message = _Msg(content); self.finish_reason = "stop"
class _Usage:
    prompt_tokens = 1000; completion_tokens = 500; completion_tokens_details = None
class _Resp:
    def __init__(self, content): self.choices = [_Choice(content)]; self.usage = _Usage()
def _answer(kw):
    sys_ = next((m["content"] for m in kw["messages"] if m["role"] == "system"), "")
    user = kw["messages"][-1]["content"]
    if "Name this file twice" in sys_ or "ru:" in sys_ and "en:" in sys_: return json.dumps({"ru": "Модуль 3. Урок 11", "en": "Module 3 lesson 11"}, ensure_ascii=False)
    if "catalog card" in sys_: return json.dumps({"description": "Белки и их роль", "keywords": ["белок", "аминокислоты"]}, ensure_ascii=False)
    if "very short title" in user or "Custom naming" in user: return "Белок в продуктах"
    return "ok"
class _Completions:
    def __init__(self, owner): self.owner = owner
    def create(self, **kw):
        CALLS.append({"key": self.owner.api_key, "base": self.owner.base_url, "model": kw["model"], "extra": kw.get("extra_body")})
        return _Resp(_answer(kw))
class OpenAI:
    def __init__(self, api_key, base_url, timeout=0, max_retries=0):
        self.api_key, self.base_url = api_key, base_url
        self.chat = types.SimpleNamespace(completions=_Completions(self))
sys.modules["openai"] = types.SimpleNamespace(OpenAI=OpenAI)

from backend.api import Api
from backend.settings import Settings
ok = lambda r: (r["ok"], r.get("error")) 
passed = 0
def check(name, cond, extra=""):
    global passed
    print(("PASS " if cond else "FAIL ") + name + (" " + str(extra) if extra and not cond else ""))
    if not cond: raise SystemExit(1)
    passed += 1

api = Api()
r = api.save_settings({"api_key": "main-key-0001", "base_url": "https://main.example/v1", "model_id": "main/model", "price_in": 20, "price_out": 80})
check("main settings saved", r["ok"], r)

# ---- 1. the service slot is saved, the key is never sent to the page, and it survives a restart
r = api.save_settings({"extra_keys": [{"id": "service", "enabled": True, "api_key": "svc-key-0002", "base_url": "https://svc.example/v1/",
                                        "model_id": "svc/model", "price_in": 5, "price_out": 10}]})
check("slot saved", r["ok"], r)
pub = r["data"]
slot = pub["extra_keys"][0]
check("slot public: has key, masked, no plaintext", slot["has_key"] and "svc-key-0002" not in json.dumps(pub) and slot["key_mask"].endswith("0002"), slot)
check("slot address cleaned", slot["base_url"] == "https://svc.example/v1" and slot["model_id"] == "svc/model" and slot["price_out"] == 10.0)
check("defaults of the prompts are sent", "short title" in pub["prompt_defaults"]["session_title"] and "Russian" in pub["prompt_defaults"]["file_name"])
again = Settings()
check("slot survives a restart", again.slot("service")["api_key"] == "svc-key-0002" and again.service_profile()["source"] == "service")
r = api.save_settings({"extra_keys": [{"id": "service", "base_url": "ftp://bad"}]})
check("a bad address is refused", not r["ok"] and r.get("code") == "bad_settings")
r = api.save_settings({"extra_keys": [{"id": "nope", "enabled": True}]})
check("an unknown slot is ignored", r["ok"] and len(r["data"]["extra_keys"]) == 1)
r = api.save_settings({"theme": "dark"})
check("saving other settings keeps the slot key", Settings().slot("service")["api_key"] == "svc-key-0002")

# ---- 2. naming a session goes through the service key, at the service prices
sid = api._storage.create_session()["id"]
CALLS.clear()
before = api.usage_stats()["data"]
r = api.name_session(sid, "Что такое белок?")
check("session named by the model", r["ok"] and r["data"]["title"] == "Белок в продуктах", r)
check("name call used the SERVICE key, address and model", CALLS and CALLS[-1]["key"] == "svc-key-0002" and CALLS[-1]["base"] == "https://svc.example/v1" and CALLS[-1]["model"] == "svc/model", CALLS)
day = list(api.usage_stats()["data"].values())[0]
check("spend recorded at the service prices", abs(day["rub"] - (1000 * 5 + 500 * 10) / 1e6) < 1e-9, day)

# ---- 3. the user's own wording for the name request is used
api.save_settings({"prompt_session_title": "Custom naming: one word only."})
CALLS.clear(); seen = []
import backend.prompts as P
orig = P.title_request
P.title_request = lambda q, ins="": (seen.append(ins) or orig(q, ins))
api.name_session(sid, "Витамин C"); P.title_request = orig
check("custom naming prompt reaches the model", seen == ["Custom naming: one word only."], seen)

# ---- 4. with the slot off, the main key does it
api.save_settings({"extra_keys": [{"id": "service", "enabled": False}], "prompt_session_title": ""})
CALLS.clear(); api.name_session(sid, "Что такое белок?")
check("slot off: the main key is used", CALLS[-1]["key"] == "main-key-0001" and CALLS[-1]["model"] == "main/model", CALLS[-1])
api.save_settings({"extra_keys": [{"id": "service", "enabled": True}]})

# ---- 5. files get a Russian name for the person and an English one for the model
folder = api._storage.create_folder("Курс")
chunks = [{"label": "стр. 1", "text": "Белки состоят из аминокислот. Суточная норма белка около 0,8 г на кг массы тела."}]
doc_id = api._storage.save_document("М3 урок 11.txt", "txt", chunks, [], folder["id"])
doc_id2 = api._storage.save_document("Второй.txt", "txt", [{"label": "стр. 1", "text": "Жиры бывают насыщенными и ненасыщенными."}], [], folder["id"])
CALLS.clear()
r = api.describe_folder(folder["id"], None, {})
check("describe job started", r["ok"], r)
job = r["data"]["job_id"] if "job_id" in r["data"] else r["data"].get("id")
for _ in range(100):
    st = api.describe_status(job)["data"]
    if st["state"] != "running": break
    time.sleep(0.05)
check("describe job finished without failures", st["state"] != "running" and st["failed"] == 0, st)
check("every describe/naming call used the service key", CALLS and all(c["key"] == "svc-key-0002" for c in CALLS), [c["key"] for c in CALLS])
info = api._storage.document_info(doc_id)
check("the person sees the Russian name", info["name"] == "Модуль 3. Урок 11" and info["orig_name"] == "М3 урок 11.txt", info)
check("the model gets the English name", info["ai_name"] == "Module 3 lesson 11" and info["names_src"] == 1, info)
lib = api.list_library()["data"] if hasattr(api, "list_library") else None
names = [d["name"] for f in api._storage.list_library(None) for d in f["documents"]]
check("the library shows the Russian names", "Модуль 3. Урок 11" in names, names)

# ---- 6. the model sees the English label, the person gets the Russian one
sess = api._storage.create_session()["id"]
docs = [d for d in api._storage.visible_documents(sess)]
check("documents are visible to the session", len(docs) >= 2)
index = api._index_for_session(sess)
ctx = index.build_context("белок аминокислоты", 100000, 36000, False)
check("context for the model carries the English file name", "[Module 3 lesson 11 · стр. 1]" in ctx.text and "М3 урок" not in ctx.text and "Модуль 3" not in ctx.text, ctx.text[:200])
label = index.verify_quote("Белки состоят из аминокислот.")
check("the quote label for the person is Russian", label == "Модуль 3. Урок 11 · стр. 1", label)
api._storage.set_document_names(doc_id, "Свой заголовок", "My title", 2)
index2 = api._index_for_session(sess)
check("renaming rebuilds the index", index2 is not index and "My title" in index2.build_context("белок", 100000, 36000, False).text)
CALLS.clear(); r = api.describe_folder(folder["id"], None, {})
job = r["data"].get("job_id") or r["data"].get("id")
for _ in range(100):
    st = api.describe_status(job)["data"]
    if st["state"] != "running": break
    time.sleep(0.05)
check("a hand-set name is never overwritten", api._storage.document_info(doc_id)["name"] == "Свой заголовок")

# ---- 7. the settings page helpers for a slot
r = api.test_connection({"slot": "service"})
check("test connection with the slot's own key", r["ok"] and CALLS[-1]["key"] == "svc-key-0002" and CALLS[-1]["base"] == "https://svc.example/v1", CALLS[-1])
r = api.extra_key_reveal("service")
check("the eye shows the saved key of the slot", r["ok"] and r["data"] == "svc-key-0002")
check("the eye refuses an unknown slot", not api.extra_key_reveal("zzz")["ok"])
api.save_settings({"extra_keys": [{"id": "service", "clear_key": True}]})
check("clearing the key switches the slot off", not Settings().slot("service")["api_key"] and not Settings().slot("service")["enabled"])
r = api.model_prices({"slot": "service"})
check("a slot without a key never borrows the main key", not r["ok"] and r.get("code") == "no_key", r)
r = api.detect_provider({"slot": "service"})
check("provider detection of an empty slot asks for a key", not r["ok"] and r.get("code") == "no_key", r)

# ---- 8. price and provider detection for a slot (the network is faked)
import io, urllib.request
import backend.ai_client as AC
class _Resp2:
    status = 200
    def __init__(self, body): self._b = body
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False
seen_urls = []
def fake_urlopen(req, timeout=0, context=None):
    seen_urls.append((req.full_url, req.headers.get("Authorization")))
    return _Resp2(json.dumps({"data": [{"id": "svc/model", "pricing": {"prompt_per_million": 3.5, "completion_per_million": 9}}]}).encode())
AC.urllib.request.urlopen = fake_urlopen
api.save_settings({"extra_keys": [{"id": "service", "api_key": "pza_slotkey123456", "enabled": True, "base_url": "https://svc.example/v1", "model_id": "svc/model"}]})
r = api.model_prices({"slot": "service"})
check("prices of the slot's model come from the slot's own address and key", r["ok"] and r["data"]["in"] == 3.5 and r["data"]["out"] == 9.0 and seen_urls[-1] == ("https://svc.example/v1/models", "Bearer pza_slotkey123456"), (r, seen_urls))
r = api.detect_provider({"slot": "service"})
check("provider of the slot is found by the slot's key prefix", r["ok"] and r["data"]["base_url"] == "https://polza.ai/api/v1", r)
r = api.detect_provider({"slot": "service", "api_key": "sk-or-typednewkey1"})
check("a key typed in the card wins over the saved one", r["ok"] and r["data"]["provider"] == "OpenRouter", r)
print(f"\nALL {passed} CHECKS PASSED")

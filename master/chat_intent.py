"""What the user meant when no command pattern matches, and what an ordinary answer must never claim.

A request to do something with the project, said in the user's own words, is classified by the model into one of the
platform's commands. Commands that only look are run; for the others the exact wording to write is offered, so nothing
is changed on a guess. And an ordinary chat answer that speaks as if it had done something gets a plain correction:
that path cannot do anything.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import json_repair
from prompt_loader import load_prompt

# action -> (what it does, the words that ask for it without doubt, True when it only looks)
ACTIONS: dict[str, tuple[str, str, bool]] = {
    "run": ("projeyi çalıştırıp adres vermek", "projeyi çalıştır", False),
    "stop": ("çalışan projeyi durdurmak", "projeyi durdur", False),
    "lan": ("projeyi aynı ağdaki cihazlara açmak", "ağa aç", False),
    "smoke": ("projeyi çalıştırıp gerçek isteklerle test etmek", "projeyi docker ortamında çalıştır ve test et", False),
    "logs": ("çalışan projenin kayıtlarını (hata günlüğü) göstermek", "logları göster", True),
    "db_status": ("veritabanındaki tabloları ve kayıt sayısını göstermek", "veritabanı durumu", True),
    "database": ("projeye veritabanı eklemek", "veritabanı ekle", False),
    "commit": ("değişiklikleri yerelde kaydetmek (commit)", "commit at", False),
    "publish": ("projeyi GitHub'a göndermek", "github'a at", False),
    "ci_add": ("CI/CD dosyalarını yazmak", "ci/cd ekle", False),
    "ci_run": ("boru hattını bu bilgisayarda çalıştırmak", "pipeline çalıştır", False),
    "ci_status": ("GitHub'daki boru hattı sonuçlarını göstermek", "pipeline durumu", True),
    "deploy": ("projeyi kendi sunucuna kurmak", "sunucuya dağıt: kullanici@sunucu", False),
    "status": ("Docker ve Ollama'nın açık olup olmadığını göstermek", "docker durumu", True),
}
_ABOUT_RE = re.compile(
    r"docker|ollama|github|\bgit\b|\bdepo\w*|\brepo\b|commit|\bpush\b|\btest\w*|veri ?taban\w*|\bsunucu\w*|çalıştır\w*|ayağa|başlat\w*|durdur\w*|\bkapat\w*|yayın\w*|\blink\w*|\badres\w*"
    r"|\bağa\b|\bağda\w*|\bip\b|\blog\w*|günlü\w*|pipeline|boru hattı|\bci\b|dağıt\w*|deploy|telefon\w*|tarayıcıda aç|internet\w*|canlıya|yayına",
    re.IGNORECASE,
)
_WISH_RE = re.compile(
    r"\b(?:yap|et|aç|ver|göster|gönder|at|koy|bak|çalıştır|başlat|durdur|kapat|kur|yükle|al|getir|yolla|paylaş)\w{0,4}\b|istiyorum|lazım|olsun|\bm[ıiuü]s[ıiuü]n\b|bakalım|\w+(?:alım|elim)\b",
    re.IGNORECASE,
)
_ASKS_ABOUT_RE = re.compile(r"\bkaç\b|\?\s*$|\bnedir\b|\bneden\b|\bnasıl\b|\bniye\b|açıkla|anlat|fark(?:ı)? ne|what|why|how", re.IGNORECASE)
_CLAIM_RE = re.compile(
    r"\b(?:çalıştır(?:dım|ıyorum)|gönder(?:dim|iyorum)|yükle(?:dim|niyor)|birleştir(?:dim|iyorum)|dağıt(?:tım|ıyorum)|sil(?:dim|iyorum)|başlat(?:tım|ıyorum)|durdur(?:dum|uyorum)"
    r"|kurdum|kuruyorum|güncelledim|güncelliyorum|değiştirdim|uyguladım|ekledim|ekliyorum|kaydettim|oluşturdum|commit(?:'?ledim|\s+attım|\s+yaptım|\s+yapıyorum)|push(?:'?ladım|\s+ettim|\s+ediyorum)"
    r"|yapıyorum)\b|işlem\s+(?:başarıyla\s+)?tamamlandı",
    re.IGNORECASE,
)
NOTHING_DONE = ("\n\n---\n**Not:** bu cevap yalnız yazıdır; bilgisayarında ya da projende **hiçbir işlem yapmadım**. Yaptırmak için komutu yaz "
                "(ör. `projeyi çalıştır`, `github'a at`) ya da `sen yap: ...` de.")


def sounds_like_a_request(prompt: str) -> bool:
    """A wish about running, sending or checking the project that no pattern recognised."""
    text = prompt.strip()
    if not text or len(text) > 600 or _ASKS_ABOUT_RE.search(text):
        return False
    return bool(_ABOUT_RE.search(text) and _WISH_RE.search(text))


# "dosyalar temizlendi, GitHub'a yüklenmiştir": counted only when the message itself was about doing something
_PASSIVE_RE = re.compile(
    r"\b(?:temizlen|yüklen|gönderil|silin|kaydedil|dağıtıl|kurul|çalıştırıl|güncellen|eklen|oluşturul|birleştiril|yayınlan|aktarıl|taşın)(?:d[ıiuü]|m[ıiuü]ş(?:t[ıiuü]r)?)\b",
    re.IGNORECASE,
)
CANNOT_ACT = ("Bu cevapta hiçbir işlem yapamazsın: komut çalıştıramaz, dosya değiştiremez, GitHub'a gönderemezsin. Yapılmış gibi konuşma; "
              "istenirse kullanıcıya hangi komutu yazacağını söyle. Kullanıcının kendisi hakkında söylediklerini bu sohbette hatırlarsın; "
              "bir bilgi verildiğinde kısaca onayla, \"kaydedemem\" deme.")


# a text handed over to be summarised or translated says nothing about the project
_QUOTED_TEXT_RE = re.compile(r"[\"'\u2018\u201c][^\"'\u2019\u201d]{30,}[\"'\u2019\u201d]")


def claims_an_action(answer: str, prompt: str = "") -> bool:
    if not _ABOUT_RE.search(prompt) and not re.search(r"dosya|\bsil|proje|\bkod", prompt, re.IGNORECASE):
        answer = re.sub(r"\bkaydettim\b", "not aldım", answer)  # "I noted that" about what the user told us is no false claim
    text = re.sub(r"```.*?```", " ", answer, flags=re.DOTALL)
    return bool(_CLAIM_RE.search(text) or ((_ABOUT_RE.search(prompt) or re.search(r"dosya|\bsil", prompt, re.IGNORECASE)) and _PASSIVE_RE.search(text)))


def about_the_project_work(prompt: str) -> bool:
    """A message about running, testing or sending things, answered as plain talk: the note belongs there whatever it says."""
    own = _QUOTED_TEXT_RE.sub(" ", prompt)
    return len(prompt) <= 600 and bool(_ABOUT_RE.search(own)) and not _ASKS_ABOUT_RE.search(own)


def instruction() -> str:
    listing = "\n".join(f"- {name}: {what}" for name, (what, _, _) in ACTIONS.items())
    return load_prompt("intent.txt").replace("__ACTIONS__", listing)


def chosen(raw: str) -> str:
    action = str((json_repair.loads_top(raw) or {}).get("action") or "")
    return action if action in ACTIONS else ""


def not_understood(action: str) -> str:
    """What to say when a command is guessed but must not run on a guess, or is not understood at all."""
    if action:
        what, words, _ = ACTIONS[action]
        return f"Sanırım şunu istiyorsun: **{what}**. Tahmin üzerine bir şey değiştirmiyorum; hiçbir işlem yapmadım. Doğruysa şunu yaz: `{words}`"
    some = ", ".join(f"`{words}`" for _, words, _ in list(ACTIONS.values())[:6])
    return f"Bunu bir komut olarak anlayamadım ve **hiçbir işlem yapmadım**. Örnekler: {some}. Başka bir iş içinse `sen yap: ...` yaz."


async def classify(prompt: str) -> str:
    """The command the message asks for, as the model reads it; "" when it is none of them."""
    import workspace_builder as wb

    model = await wb.pick_coder_model(None)
    return chosen(await wb._ollama_generate(model, instruction(), prompt, num_predict=60, temperature=0.0))


def _event(chunk: Any) -> dict[str, Any]:
    text = chunk.decode("utf-8", errors="ignore") if isinstance(chunk, (bytes, bytearray)) else str(chunk)
    if not text.startswith("data: "):
        return {}
    try:
        found = json.loads(text[6:].strip())
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


FROM_MEMORY = ("\n\n---\n**Not:** bu cevabı bir kaynağa dayandıramadım; yerel modelin belleğinden geliyor ve ad, sayı ya da ayrıntı yanlış olabilir. "
               "Önemliyse doğrula ya da `araştır: ...` diye sor.")


def unsourced(prompt: str, answer: str) -> bool:
    """A knowledge question answered at length without a single source."""
    import research_context

    return len(answer) > 200 and research_context.is_knowledge_question(prompt) and not re.search(r"https?://|\[S\d", answer)


_MEDIA_LINK_RE = re.compile(r"/api/assistant/media/([\w.-]+)")
NO_SUCH_FILE = "\n\n---\n**Düzeltme:** yukarıdaki indirme bağlantısı çalışmaz; öyle bir dosya OLUŞTURULMADI. Dosyayı gerçekten istiyorsan türünü söyleyerek yeniden iste (ör. `bunu word dosyası olarak hazırla`)."


def dead_link(answer: str) -> bool:
    """The answer offers a download that does not exist."""
    import config

    return any(not (config.DATA_DIR / "media" / name.rstrip(".")).is_file() for name in _MEDIA_LINK_RE.findall(answer))


async def honest(source: AsyncIterator[Any], prompt: str = "") -> AsyncIterator[Any]:
    """Pass an answer through; add what must be known: that nothing was done, or that nothing backs it."""
    said: list[str] = []
    async for chunk in source:
        event = _event(chunk)
        if event.get("type") == "token":
            said.append(str(event.get("content") or ""))
        elif event.get("type") == "done" and dead_link("".join(said)):
            yield "data: " + json.dumps({"type": "token", "content": NO_SUCH_FILE}, ensure_ascii=False) + "\n\n"
        elif event.get("type") == "done" and event.get("task_type") not in ("proje", "analiz", "gorsel", "hesaplama", "dokuman", "grafik"):
            answer = "".join(said).split("**Doğrulama:**")[0]  # the platform's own report of what it ran is not the model's claim
            for note in [NOTHING_DONE] * (claims_an_action(answer, prompt) or about_the_project_work(prompt)) + [FROM_MEMORY] * unsourced(prompt, answer):
                yield "data: " + json.dumps({"type": "token", "content": note}, ensure_ascii=False) + "\n\n"
        yield chunk

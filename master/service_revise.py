"""Changes to a backend service from the chat: another language, a screen and its look, a new function, a business
rule. Each one is proven by running the service before it is reported as done.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path

import chat_stream
import service_builder
import service_extend
import service_kit
import service_run
import service_ui
from prompt_loader import load_prompt

_LANGUAGE_RE = re.compile(r"\b(?:python|node(?:\.?js)?|javascript|golang|go|java|rust|c#|csharp|\.net)\b", re.IGNORECASE)
_REWRITE_RE = re.compile(r"beğenmedim|begenmedim|sevmedim|istemiyorum|\byaz\w*|çevir|dönüştür|değiştir|olsun|geç\w*|taşı", re.IGNORECASE)
_DIALECT_RE = re.compile(r"\bdil(?:i|ini|le|de)?\b|programlama dili", re.IGNORECASE)
_DESIGN_RE = re.compile(r"tasarım|görünüm|arayüz|ekran|tema|renk|menü|yönetim paneli|\bui\b|daha (?:modern|güzel|sade|koyu|açık)", re.IGNORECASE)
_FUNCTION_RE = re.compile(r"hesapla|sırala|raporla|rapor\b|algoritma|işlev|fonksiyon|özellik|listele|bulsun|getirsin|öner\w*|tahmin|filtrele|arama|istatistik|en (?:çok|az|yüksek|düşük)|toplam|ortalama", re.IGNORECASE)
_CHANGE_RE = re.compile(r"ekle|kaldır|sil\b|değiştir|düzelt|güncelle|olsun|yap\b|beğenmedim|çalışmıyor|eksik|alan", re.IGNORECASE)
_OTHER_RE = re.compile(r"nedir|nasıl|açıkla|\?\s*$|yeni (?:bir )?(?:proje|uygulama|servis)", re.IGNORECASE)


def _meta(ws_dir: Path) -> dict:
    import workspace_builder as wb

    return wb.load_workspace_meta(ws_dir)


def kind_of(ws_dir: Path, prompt: str) -> str:
    """"language", "design", "function" or "rule" for a service; "" when the message is none of them."""
    service = _meta(ws_dir).get("service")
    if not service or _OTHER_RE.search(prompt):
        return ""
    if (_LANGUAGE_RE.search(prompt) and _REWRITE_RE.search(prompt)) or (_DIALECT_RE.search(prompt) and re.search(r"beğenmedim|sevmedim|başka|değiştir|farklı", prompt, re.IGNORECASE)):
        return "language"
    if _DESIGN_RE.search(prompt) and (service["kind"] == "payment" or not _FUNCTION_RE.search(prompt)):
        return "design"
    if service["kind"] != "crud":  # a payment service takes new read-and-compute functions in Python and Node.js
        wanted = _FUNCTION_RE.search(prompt) or _CHANGE_RE.search(prompt)
        return "" if not wanted else "function" if service["language"] in service_kit.RULE_LANGUAGES else "unsupported"
    if service_builder._RULE_RE.search(prompt) and service["language"] in service_kit.RULE_LANGUAGES:
        return "rule"
    if _FUNCTION_RE.search(prompt):
        return "function"
    return "unsupported" if _CHANGE_RE.search(prompt) else ""


def no_other_language(ws_dir: Path, prompt: str) -> str:
    """The honest answer when another language is asked for something that is not a backend service."""
    meta = _meta(ws_dir)
    if (other := service_run.unsupported_language(prompt)) and not _OTHER_RE.search(prompt):
        return service_run.refusal(other)
    if meta.get("service") or meta.get("plan_only") or _OTHER_RE.search(prompt):
        return ""
    asked = _DIALECT_RE.search(prompt) or _LANGUAGE_RE.search(prompt)
    if not (asked and re.search(r"beğenmedim|sevmedim|istemiyorum|başka|ile yaz|diline|dilinde|dilde|çevir", prompt, re.IGNORECASE)):
        return ""
    what = "Python ile yazılı bir dosya işleme uygulaması" if meta.get("file_app") else "tarayıcıda çalıştığı için HTML ve JavaScript ile yazılı bir web uygulaması"
    return (f"Bu proje {what}; bunu başka bir dile çeviremiyorum, çevirmiş gibi de yapmayacağım.\n\nYapabildiğim: aynı konu için **backend servisini** istediğin dilde kurmak "
            "(Python, Node.js, Go, Java, Rust, C#) ve ona yönetim ekranı eklemek. Örnek: `bu konu için go ile bir REST servisi oluştur`.")


def check(ws_dir: Path) -> list[str]:
    """What the service's own black-box test finds after an edit (empty for other projects or when Docker is off)."""
    service = _meta(ws_dir).get("service")
    if not service:
        return []
    language = service_run.LANGUAGES[service["language"]]
    if not service_run.available(language):
        return []
    passed, report = service_run.verify(ws_dir, language)
    if passed:
        return []
    failed = [line for line in report.splitlines() if line.startswith("FAIL ")] or report.splitlines()[:2]
    return [f"Servis testleri başarısız: {' | '.join(failed[:3])[:300]}"]


def _save(ws_dir: Path, meta: dict, label: str) -> None:
    import workspace_builder as wb

    version = wb.create_snapshot(ws_dir, label[:60])
    meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
    wb.save_workspace_meta(ws_dir, meta)


def _target_language(prompt: str, current: str) -> str:
    named = [service_run.language_of(m) for m in _LANGUAGE_RE.findall(prompt)]
    other = [key for key in named if key != current]
    return other[-1] if other else ""


_WRITTEN = ("handler.py", "handler.js", "handler.go", "Handler.java", "main.rs", "sha.rs", "http.rs", "Program.cs", "app.csproj", "server.py", "server.js", "server.go", "Main.java",
            "Json.java", "store.py", "store.js", "store.go", "Store.java", "store.rs", "Store.cs", "Cargo.toml", "Cargo.lock", "go.mod", "go.sum", "rules.py", "rules.js", "auth.py", "auth.js", "extra.py", "extra.js", "extra_checks.json", "refused.json")


def _rebuild(ws_dir: Path, meta: dict, target: str) -> tuple[list[str], bool]:
    """Swap the service's files for the other language's skeleton; (what was custom and is gone, had sign-in)."""
    old = meta["service"]["language"]
    lost = [name for name in ("rules", "extra") if _customised(ws_dir, name, old)]
    sign_in = any("auth_users" in p.read_text(encoding="utf-8") for p in ws_dir.glob("auth.*"))
    for name in _WRITTEN:
        (ws_dir / name).unlink(missing_ok=True)
    service_kit.install(ws_dir, target, meta["service"]["kind"], sign_in=sign_in)
    meta["service"].update(language=target, database=meta["service"].get("database", "") if target == "python" else "")
    meta["entry_point"] = service_run.LANGUAGES[target].source
    _save(ws_dir, meta, f"dil: {old} -> {target}")
    _forget_buttons(ws_dir)
    return lost, sign_in


async def _switch(ws_dir: Path, meta: dict, prompt: str) -> AsyncIterator[str]:
    current = meta["service"]["language"]
    target = _target_language(prompt, current)
    if not target:
        names = ", ".join(k for k in service_run.LANGUAGES if k != current)
        yield f"Servis şu an **{current}** ile yazılı. Hangisini istersin? {names}. Örnek: `go ile yaz`."
        return
    language = service_run.LANGUAGES[target]
    if not await asyncio.to_thread(service_run.available, language):
        yield f"{target} imajı yok ya da Docker kapalı; denemeden dil değiştirmiyorum. `docker durumu` yaz."
        return
    yield f"Servis {current} dilinden **{target}** diline yeniden kuruluyor; aynı kaynaklar ve aynı testler...\n\n"
    lost, sign_in = _rebuild(ws_dir, meta, target)
    passed, report = await asyncio.to_thread(service_run.verify, ws_dir, language)
    tally = next((line.replace("SONUC ", "") for line in report.splitlines() if line.startswith("SONUC")), "çalışmadı")
    notes = []
    if lost:
        notes.append("Dikkat: eski dile özel " + " ve ".join({"rules": "iş kuralları", "extra": "ek işlevler"}[n] for n in lost) + " taşınmadı; yeniden istemen gerekir (eski sürüme `geri al` ile dönebilirsin).")
    if sign_in and not service_kit.supports_auth(target):
        notes.append(f"Dikkat: kullanıcı girişi {target} dilinde yok.")
    if target not in ("python", "node"):
        notes.append(f"{target} sürümü verileri SQLite (data/app.db) içinde saklar; ek işlev ve kural yalnız Python/Node'da eklenebilir.")
    yield f"**Servis artık {target} ile yazılı** — testler {tally}{' (hepsi geçti)' if passed else ''}.\n" + "".join(f"\n> {n}" for n in notes)


def _customised(ws_dir: Path, name: str, language: str) -> bool:
    path = ws_dir / f"{name}.{'py' if language == 'python' else 'js'}"
    if not path.is_file():
        return False
    plain = load_prompt(f"svc_{name}_{'python.py' if language == 'python' else 'node.js'}.txt")
    return path.read_text(encoding="utf-8").strip() != plain.strip()


def _forget_buttons(ws_dir: Path) -> None:
    """The added functions did not move to the new language, so their buttons go too."""
    stored = ws_dir / "ui" / "actions.json"
    if stored.is_file():
        stored.write_text("[]", encoding="utf-8")


async def _design(ws_dir: Path, meta: dict, prompt: str) -> AsyncIterator[str]:
    import workspace_builder as wb

    model = await wb.pick_coder_model(None)

    async def ask(system: str, user: str) -> str:
        return await wb._ollama_generate(model, system, user, num_predict=300, temperature=0.6)

    yield await service_ui.design(ws_dir, str(meta.get("name") or "Yönetim"), prompt, ask)
    _save(ws_dir, meta, prompt)


def _refresh_ui_fields(ws_dir: Path) -> None:
    screen = ws_dir / "ui" / "resources.json"
    if screen.is_file():
        screen.write_text((ws_dir / "resources.json").read_text(encoding="utf-8"), encoding="utf-8")


def _open_for_functions(ws_dir: Path, language: str) -> None:
    """A payment service built before functions could be added gets the current skeleton and its test (neither is ever hand-written)."""
    suffix = "py" if language == "python" else "js"
    if (ws_dir / f"extra.{suffix}").is_file():
        return
    service_kit.install(ws_dir, language, "payment")
    (ws_dir / "test_api.py").write_text(service_builder.payment_contract().test, encoding="utf-8")


async def _function(ws_dir: Path, meta: dict, prompt: str) -> AsyncIterator[str]:
    import workspace_builder as wb

    language = service_run.LANGUAGES[meta["service"]["language"]]
    if language.key not in service_kit.RULE_LANGUAGES:
        yield f"Yeni işlevi güvenilir yazabildiğim diller Python ve Node.js; servis şu an {language.key}. `python ile yaz` dersen geçip işlevi eklerim."
        return
    if not await asyncio.to_thread(service_run.available, language):
        yield "Docker çalışmadığı için işlevi deneyemem; `docker aç` yazıp tekrar iste."
        return
    model = await wb.pick_coder_model("qwen3.5:9b")

    async def generate(system: str, ask: str) -> str:
        return await wb._ollama_generate(model, system, ask, num_predict=6000, temperature=0.2)

    if meta["service"]["kind"] == "payment":
        _open_for_functions(ws_dir, language.key)
    async for event in service_extend.add(ws_dir, language, prompt, generate):
        if event["type"] == "status":
            yield f"{event['message']}\n\n"
        elif not event["kept"]:
            yield f"**İşlev EKLENEMEDİ:** deneme örneği tutmadı; servis eski haliyle çalışıyor.\n```\n{event['report'][-500:]}\n```\nİşlevi daha küçük ve açık anlatırsan tekrar denerim."
        else:
            service_extend.remember_actions(ws_dir, event["actions"])
            _refresh_ui_fields(ws_dir)
            _save(ws_dir, meta, prompt)
            proof = event["check"]
            paths = ", ".join(f"`{a.get('method', 'GET')} {a['path']}`" for a in event["actions"])
            if added := event.get("new_fields"):
                yield "**Yeni alan eklendi** (veritabanında sütunu da açılır; eski kayıtlarda boş kalır): " + ", ".join(f"`{f['resource']}.{f['name']}` ({f['type']})" for f in added) + "\n\n"
            yield (f"**İşlev eklendi:** {paths}. Kanıt: {len(proof['setup'])} örnek kayıtla `{proof['path']}` çağrıldı, {proof['expect']} döndü; eski testler de geçti.\n"
                   "Bu örnek her durumu kanıtlamaz; kendi verinle de dene. Yönetim ekranında düğmesi var.")


async def _rule(ws_dir: Path, meta: dict, prompt: str) -> AsyncIterator[str]:
    import workspace_builder as wb

    language = service_run.LANGUAGES[meta["service"]["language"]]
    if not await asyncio.to_thread(service_run.available, language):
        yield "Docker çalışmadığı için kuralı kanıtlayamam; `docker aç` yazıp tekrar iste."
        return
    model = await wb.pick_coder_model(None)
    contract = service_builder.Contract(str(meta.get("name")), "crud", "", "", (ws_dir / "resources.json").read_text(encoding="utf-8"))
    refused = ws_dir / "refused.json"
    earlier_examples = refused.read_text(encoding="utf-8") if refused.is_file() else ""

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("service_rules.txt"), ask, num_predict=2500, temperature=0.2)

    wish = f"{prompt}\nÖnceki kurallar korunmalı." if earlier_examples else prompt
    async for event in service_builder.write_rules(ws_dir, wish, contract, language, generate):
        if event["type"] == "status":
            yield f"{event['message']}\n\n"
        elif not event["kept"]:
            if earlier_examples:  # write_rules restored the file; the old examples come back too
                refused.write_text(earlier_examples, encoding="utf-8")
            yield "**Kural UYGULANAMADI:** güvenilir biçimde yazılamadı, servis eski haliyle duruyor. Kuralı daha açık yazabilirsin."
        else:
            _save(ws_dir, meta, prompt)
            yield "**Kural eklendi;** testler ve örnek ihlaller geçti. Çalışıyorsa `projeyi çalıştır` ile yeniden başlat."


async def _unsupported(_ws_dir: Path, meta: dict, _prompt: str) -> AsyncIterator[str]:
    """Nothing is edited by guesswork: a service changes only in ways that can be proven by running it."""
    if meta["service"]["kind"] == "payment":
        can = "başka dile geçmek (`java ile yaz`), ödeme ekranı ve tasarımı (`koyu tema bir ekran yap`)"
    else:
        can = "başka dile geçmek, yönetim ekranı ve tasarımı, yeni rapor/hesap işlevi (`... listeleyen bir rapor ekle`), iş kuralı (`stok eksi olamaz`)"
    yield f"**Hiçbir dosyayı değiştirmedim.** Bu isteği serviste kanıtlayarak uygulayamıyorum. Yapabildiklerim: {can}."


_STEPS = {"unsupported": _unsupported, "language": _switch, "design": _design, "function": _function, "rule": _rule}


async def _events(ws_dir: Path, kind: str, prompt: str) -> AsyncIterator[str]:
    import assistant_stream_fastpaths as fp
    import github_flow
    import workspace_builder as wb

    meta = _meta(ws_dir)
    async for piece in _STEPS[kind](ws_dir, meta, prompt):
        yield piece
    if note := await asyncio.to_thread(github_flow.after_change, ws_dir, prompt, push=False):
        yield f"\n\n{note}"
    yield fp._attach_workspace_flags(wb, wb.load_workspace_meta(ws_dir), wb.build_file_tree(ws_dir))


def stream(ws_dir: Path, kind: str, prompt: str):
    return chat_stream.reply(_events(ws_dir, kind, prompt), f"servis-{kind}", "proje")

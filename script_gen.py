# -*- coding: utf-8 -*-
"""Idea -> storyboard. Uses Pollinations' free text endpoint (no key); falls back
to a safe template when the service is rate limited."""
import json, re, time, urllib.parse, urllib.request

BANNED = re.compile(r"\b(hijab|niqab|burqa|islamic dress|veil)\b", re.I)

PROMPT = """أنت كاتب سكربتات لفيديوهات عربية قصيرة.
الفكرة: {idea}
اعمل سكربت لـ {n} مشاهد، مدة التعليق الكلي حوالي {sec} ثانية، عربية فصحى بسيطة وسهلة.

قواعد صارمة:
- أي آية أو حديث لازم يكون بنص صحيح ١٠٠% ومكتوب معاه المصدر في حقل source. لو مش متأكد، اكتب source فاضي ومتحطش أي اقتباس ديني.
- حقل image_prompt بالإنجليزي: وصف مشهد دافي وإنساني، أشخاص عرب/شرق أوسطيين، إضاءة ذهبية، بدون أي كتابة داخل الصورة.
- في وصف الصور متستخدمش أبدًا كلمات: hijab, niqab, veil, islamic dress. استخدم بدالها: "a soft shawl draped over her hair, face fully visible".
- أي ست في الوصف: شعرها ورقبتها متغطيين بوشاح، لبس واسع، والوش ظاهر بالكامل.

ارجع JSON فقط بهذا الشكل بدون أي كلام إضافي:
{{"title":"عنوان قصير","scenes":[{{"narration":"جملة أو جملتين تتحكا","headline":"٤ كلمات كحد أقصى","sub":"سطر قصير","source":"","image_prompt":"english prompt"}}]}}"""


def _call(prompt, tries=4):
    url = "https://text.pollinations.ai/" + urllib.parse.quote(prompt)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            m = re.search(r"Retry after (\d+)s", str(e))
            time.sleep((int(m.group(1)) + 3) if m else 8 + i * 6)
    return ""


def _parse(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except Exception:
        return None
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 2:
        return None
    out = []
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            return None
        narration = str(s.get("narration", "")).strip()
        if len(narration) < 8:
            return None
        out.append({
            "id": i,
            "narration": narration,
            "headline": str(s.get("headline", "")).strip(),
            "sub": str(s.get("sub", "")).strip(),
            "source": str(s.get("source", "")).strip(),
            "image_prompt": BANNED.sub("", str(s.get("image_prompt", "")).strip()),
        })
    return {"title": str(data.get("title", "")).strip(), "scenes": out}


def _fallback(idea, n):
    idea = idea.strip().rstrip(".، ")
    plan = [
        (idea, "النهارده بنتكلم عن %s" % idea),
        ("ليه بتفرق", "الفكرة دي بتغيّر حاجات صغيرة في يومنا"),
        ("خطوة صغيرة", "مش لازم تبدأ كبير، خطوة واحدة كفاية"),
        ("استمر", "الاستمرار هو اللي بيوصل في الآخر"),
        ("الخلاصة", "%s تستاهل إنك تبدأ بيها" % idea),
        ("ابدأ الآن", "النهارده أحسن من بكرة"),
    ]
    scenes = []
    for i in range(n):
        h, narration = plan[i % len(plan)]
        scenes.append({
            "id": i + 1,
            "narration": narration + ".",
            "headline": h,
            "sub": "" if i else "فيديو قصير",
            "source": "",
            "image_prompt": "warm human moment about %s, arab middle eastern setting, soft golden light" % idea,
        })
    return {"title": idea, "scenes": scenes}


def generate(idea, n_scenes=5, seconds=38):
    text = _call(PROMPT.format(idea=idea.strip(), n=n_scenes, sec=int(seconds)))
    data = _parse(text)
    if not data:
        data = _fallback(idea, n_scenes)
    scenes = data["scenes"][:n_scenes]
    for i, s in enumerate(scenes, 1):
        s["id"] = i
        if not s["image_prompt"]:
            s["image_prompt"] = "warm cinematic scene about %s, arab middle eastern setting, golden light" % (
                s["headline"] or idea)
    return {"title": data.get("title") or idea.strip(), "scenes": scenes}

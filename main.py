import os, sys, json, re, html, base64, time, calendar, datetime
import requests, feedparser
from playwright.sync_api import sync_playwright

FEEDS = [
    "https://www.xxlmag.com/feed/",
    "https://thesource.com/feed/",
    "https://allhiphop.com/feed/",
    "https://hiphopwired.com/feed/",
]
GEMINI_MODEL = "gemini-2.5-flash"   # если не работает, возьми актуальную flash-модель из AI Studio
GRAPH_VERSION = "v23.0"             # проверь актуальную версию в документации Meta
CHANNEL = "@hiphopmusicnew"
USE_PHOTO = True                    # фото из статьи: поставь False, если не хочешь рисковать авторскими правами
UA = {"User-Agent": "Mozilla/5.0"}
MONTHS = ["ЯНВ","ФЕВ","МАР","АПР","МАЙ","ИЮН","ИЮЛ","АВГ","СЕН","ОКТ","НОЯ","ДЕК"]


def collect():
    items, cutoff = [], time.time() - 36 * 3600
    for url in FEEDS:
        try:
            f = feedparser.parse(url)
            for e in f.entries[:15]:
                t = calendar.timegm(e.published_parsed) if e.get("published_parsed") else time.time()
                if t < cutoff:
                    continue
                raw = e.content[0].value if e.get("content") else e.get("summary", "")
                text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
                items.append({"title": e.title, "link": e.link, "text": re.sub(r"\s+", " ", text)[:900],
                              "src": f.feed.get("title", url)})
        except Exception as ex:
            print("feed failed:", url, ex)
    return items


def pick(items):
    posted = json.load(open("posted.json"))
    items = [i for i in items if i["link"] not in posted][:40]
    if not items:
        sys.exit("нет новых новостей")
    lst = "\n\n".join(f"[{n}] {i['title']} ({i['src']})\n{i['text']}" for n, i in enumerate(items))
    prompt = f"""Ты редактор новостного канала про западный хип-хоп на русском языке.
Из списка ниже выбери ОДНУ самую виральную новость (скандалы, суды, рекорды, громкие релизы, конфликты артистов).
Используй ТОЛЬКО факты из присланных текстов, ничего не выдумывай. В спорных историях пиши «по иску», «по сообщениям».
Не повторяй оскорбительных высказываний. Имена артистов оставляй латиницей.
Верни ТОЛЬКО JSON:
{{"index": число, "label": "СРОЧНО или НОВЫЙ АЛЬБОМ или СКАНДАЛЬНО или ИТОГИ",
"headline": "заголовок капсом до 9 слов", "red_word": "слово или сумма из заголовка для красного выделения",
"stat_left_value": "короткое число или слово или пустая строка", "stat_left_caption": "...",
"stat_right_value": "...", "stat_right_caption": "...",
"bottom_text": "1-2 предложения, только важное",
"caption_tg": "описание до 900 символов: эмодзи, 2-3 пункта, вопрос к аудитории в конце, 4-6 хэштегов",
"caption_ig": "то же, до 500 символов"}}

Новости:
{lst}"""
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
        params={"key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4}},
        timeout=120)
    r.raise_for_status()
    data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    return items[int(data["index"])], data


def photo(link):
    if not USE_PHOTO:
        return ""
    try:
        h = requests.get(link, headers=UA, timeout=20).text
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', h)
        if not m:
            return ""
        b = requests.get(html.unescape(m.group(1)), headers=UA, timeout=20)
        mime = b.headers.get("content-type", "image/jpeg")
        return f"data:{mime};base64," + base64.b64encode(b.content).decode()
    except Exception:
        return ""


PAGE = """<html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@500;700&family=Roboto:wght@500;700&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0}
body{width:1080px;height:1350px;background:#0a0a0a;color:#fff;font-family:Roboto,sans-serif;position:relative;overflow:hidden;padding:60px}
.tag{display:inline-block;background:#e11d1d;padding:8px 26px;border-radius:14px;font:700 40px Oswald;letter-spacing:1px}
h1{font:700 80px/1.03 Oswald;text-transform:uppercase;margin:24px 0}
h1 span{color:#ff2a2a}
.photo{height:380px;border-radius:18px;background:linear-gradient(135deg,#2a0000,#111) center/cover;border-bottom:6px solid #e11d1d}
.stats{display:flex;gap:20px;margin-top:22px}
.st{flex:1;background:#141414;border:2px solid #2a2a2a;border-radius:18px;padding:16px 22px}
.st b{display:block;font:700 70px/1.05 Oswald;text-transform:uppercase}
.st:first-child b{color:#ff2a2a}
.st i{font-style:normal;font-size:27px;color:#ddd;line-height:1.2;display:block}
.txt{margin-top:20px;background:#1a1a1a;border-radius:18px;padding:22px 28px;font-size:33px;line-height:1.3}
.foot{position:absolute;left:60px;right:60px;bottom:46px;display:flex;justify-content:space-between;color:#888;font-size:24px}
</style></head><body>
<div class="tag">__TAG__</div>
<h1>__HEAD__</h1>
<div class="photo" style="__BG__"></div>
__STATS__
<div class="txt">__TEXT__</div>
<div class="foot"><span>По данным __SRC__</span><span>__CHANNEL__</span></div>
</body></html>"""


def render(item, d, img):
    e = html.escape
    now = datetime.datetime.utcnow()
    head = e(d["headline"])
    rw = e(d.get("red_word", ""))
    if rw and rw in head:
        head = head.replace(rw, f"<span>{rw}</span>", 1)
    stats = ""
    if d.get("stat_left_value") and d.get("stat_right_value"):
        stats = ('<div class="stats">'
                 f'<div class="st"><b>{e(d["stat_left_value"])}</b><i>{e(d["stat_left_caption"])}</i></div>'
                 f'<div class="st"><b>{e(d["stat_right_value"])}</b><i>{e(d["stat_right_caption"])}</i></div></div>')
    page = (PAGE.replace("__TAG__", e(d["label"]) + f" · {now.day} {MONTHS[now.month-1]}")
            .replace("__HEAD__", head)
            .replace("__BG__", f"background-image:url({img})" if img else "")
            .replace("__STATS__", stats)
            .replace("__TEXT__", e(d["bottom_text"]))
            .replace("__SRC__", e(item["src"]))
            .replace("__CHANNEL__", CHANNEL))
    os.makedirs("out", exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1350})
        pg.set_content(page, wait_until="networkidle")
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(700)
        pg.screenshot(path="out/post.jpg", type="jpeg", quality=92)
        b.close()


def generate():
    item, d = pick(collect())
    render(item, d, photo(item["link"]))
    r = requests.post(
        f"https://api.telegram.org/bot{os.environ['TG_BOT_TOKEN']}/sendPhoto",
        data={"chat_id": os.environ["TG_CHAT_ID"], "caption": d["caption_tg"][:1024]},
        files={"photo": open("out/post.jpg", "rb")})
    print(r.text)
    json.dump({"caption_ig": d["caption_ig"]}, open("out/meta.json", "w"), ensure_ascii=False)
    posted = json.load(open("posted.json")) + [item["link"]]
    json.dump(posted[-200:], open("posted.json", "w"))


def instagram():
    if not os.environ.get("IG_TOKEN"):
        return print("Instagram пропущен: нет токена")
    cap = json.load(open("out/meta.json"))["caption_ig"]
    base = f"https://graph.instagram.com/{GRAPH_VERSION}/{os.environ['IG_USER_ID']}"
    tok = os.environ["IG_TOKEN"]
    time.sleep(30)  # даём GitHub раздать файл
    c = requests.post(f"{base}/media", data={"image_url": os.environ["IMG_URL"], "caption": cap, "access_token": tok}).json()
    print(c)
    time.sleep(10)
    print(requests.post(f"{base}/media_publish", data={"creation_id": c["id"], "access_token": tok}).json())


if __name__ == "__main__":
    {"generate": generate, "instagram": instagram}[sys.argv[1]]()

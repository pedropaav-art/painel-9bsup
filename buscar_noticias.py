"""Busca notícias públicas do Exército em fontes oficiais. Só biblioteca padrão. Uso: python buscar_noticias.py noticias.json
Fonte fora do ar não apaga nada: o que já estava no arquivo continua, até vencer o prazo."""
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

MS = timezone(timedelta(hours=-4))        # Campo Grande
DIAS, POR_FONTE, TOTAL = 45, 8, 24
EB, GPT = "https://www.eb.mil.br", "https://9gptlog.eb.mil.br"
MD, AB = "https://www.gov.br/defesa/pt-br/centrais-de-conteudo/noticias", "https://agenciabrasil.ebc.com.br"
TEMA = re.compile(r"ex[ée]rcito|for[çc]as armadas|militar|soldado|alistamento", re.I)
FORA = re.compile(r"\bmort[eoa]s?\b|\bmorre|assassin|\bpres[oa]s?\b|pris[ãa]o|golpe|elei[çc]|pol[íi]ci|\bPM\b", re.I)     # a Agência Brasil é geral
limpa = lambda s: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def baixa(url):
    q = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (leitor de noticias publicas)"})
    with urllib.request.urlopen(q, timeout=25) as r:
        return r.read()


def rss(url, fonte, filtra=False):
    sai = []
    for i in ET.fromstring(baixa(url).strip()).iter("item"):
        t = limpa(i.findtext("title") or "")
        if not filtra or (TEMA.search(t) and not FORA.search(t)):
            sai.append({"data": parsedate_to_datetime(i.findtext("pubDate").strip()).astimezone(MS).date().isoformat(), "fonte": fonte, "titulo": t, "url": (i.findtext("link") or "").strip()})
    return sai


def exercito(conhecidas):
    """A capa traz título e link; a data está dentro de cada notícia (só abre as que ainda não conhece)."""
    s, achadas = baixa(EB).decode("utf-8", "replace"), {}
    for u, corpo in re.findall(r'<a[^>]+href="(?:https://www\.eb\.mil\.br)?(/web/noticias/w/[^"?]+)[^"]*"[^>]*>(.*?)</a>', s, re.S):
        achadas.setdefault(EB + u, None)

    def uma(u):
        if u in conhecidas:
            return conhecidas[u]
        p = baixa(u).decode("utf-8", "replace")
        t, d = re.search(r'property="og:title" content="([^"]+)"', p), re.search(r"Publicado em (\d\d)/(\d\d)/(\d{4})", p)
        return t and d and {"data": f"{d[3]}-{d[2]}-{d[1]}", "fonte": "Exército Brasileiro", "titulo": limpa(t[1]), "url": u}

    def tenta(u):
        try:
            return uma(u)
        except Exception:
            return None
    with ThreadPoolExecutor(4) as ex:
        return [n for n in ex.map(tenta, list(achadas)[:14]) if n]


def defesa():
    s = baixa(MD).decode("utf-8", "replace")
    r = re.findall(r'<h2 class="titulo">\s*<a href="(https://www\.gov\.br/defesa/[^"]+)">(.*?)</a>.*?class="data">\s*(\d\d)/(\d\d)/(\d{4})', s, re.S)
    return [{"data": f"{a}-{m}-{d}", "fonte": "Ministério da Defesa", "titulo": limpa(t), "url": u} for u, t, d, m, a in r if TEMA.search(limpa(t))]


def main(arq):
    try:
        antes = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        antes = {}
    velhas = antes.get("itens", [])
    por_url = {n["url"]: n for n in velhas}
    fontes = {
        "Exército Brasileiro": lambda: exercito(por_url),
        "9º Gpt Log": lambda: rss(f"{GPT}/index.php/institucional2/leia-mais?format=feed&type=rss", "9º Gpt Log"),
        "Ministério da Defesa": defesa,
        "Agência Brasil": lambda: rss(f"{AB}/rss/geral/feed.xml", "Agência Brasil", True) + rss(f"{AB}/rss/ultimasnoticias/feed.xml", "Agência Brasil", True),
    }
    ok = 0
    with ThreadPoolExecutor(4) as ex:
        for nome, f in {k: ex.submit(v) for k, v in fontes.items()}.items():
            try:
                novas = f.result()
                por_url.update({n["url"]: n for n in novas})
                ok += 1
                print(f"{nome}: {len(novas)}")
            except Exception as e:
                print(f"{nome}: fora do ar ({type(e).__name__}: {e})")
    agora = datetime.now(MS)
    de, ate, conta, titulos, itens = (agora - timedelta(DIAS)).date().isoformat(), agora.date().isoformat(), {}, set(), []
    for n in sorted(por_url.values(), key=lambda n: n["data"], reverse=True):
        t = n["titulo"].lower()
        if de <= n["data"] <= ate and len(t) >= 20 and t not in titulos and n["url"].startswith("https://") and conta.get(n["fonte"], 0) < POR_FONTE:
            titulos.add(t)
            conta[n["fonte"]] = conta.get(n["fonte"], 0) + 1
            itens.append(n)
    # sem nenhuma fonte no ar, a hora da última busca boa não muda
    novo = {**antes, "em": agora.isoformat(timespec="minutes") if ok else antes.get("em"), "itens": itens[:TOTAL] or velhas}
    arq.write_text(json.dumps(novo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(novo["itens"]), "notícias,", ok, "de", len(fontes), "fontes no ar")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1])) else 1)

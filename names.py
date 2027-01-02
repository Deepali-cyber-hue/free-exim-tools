"""Company-name comparison, shared by the screening and company report tools."""
import re
import unicodedata

LEGAL_WORDS = set("ltd limited co company inc incorporated llc llp lp plc corp corporation gmbh ag sa srl spa bv nv "
                  "pvt private pte pty ulc the and of for".split())


def plain(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text.replace("&", " and ").replace("'", "")).strip()


def name_tokens(name):
    tokens = plain(name).split()
    return [t for t in tokens if t not in LEGAL_WORDS] or tokens


def trigrams(tokens):
    text = f"  {' '.join(tokens)} "
    return {text[i:i + 3] for i in range(len(text) - 2)}


def name_score(query, listed):
    """0-100. Each argument is (token set, trigram set)."""
    (q_words, q_tri), (l_words, l_tri) = query, listed
    score = 2 * len(q_tri & l_tri) / (len(q_tri) + len(l_tri))
    shorter = min(q_words, l_words, key=len)
    if q_words <= l_words or l_words <= q_words:
        score = max(score, 0.9 if len(shorter) > 1 else 0.75 if len(next(iter(shorter))) > 5 else 0)
    return round(100 * score)

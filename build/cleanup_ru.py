"""Чистка OCR в русском корпусе: семь независимых проходов.

1. ``nfc`` — Unicode NFC. Русских разложенных «ё»/«й» в корпусе нет; меняются
   греческие буквы (оксия U+1F77 → тонос U+03AF: выдержка, набранная с тоносом,
   не совпадала с текстом) и латинские «ü», «ó» (u + U+0308: знак — не буква, и
   сверка выдержек режет «Düring» на «du ring»).
2. ``brackets`` — потерянные угловые скобки вставок издателя: PDF-овские ⟨…⟩
   распознаны как латинские ``h…i`` (``hвоспоминаниеi`` → ``⟨воспоминание⟩``).
3. ``hyphens`` — слова, разорванные дефисом (или мягким переносом U+00AD) на
   конце строки. Жёсткие переносы строк сами по себе безвредны (перевод строки —
   разделитель), но ``го-\nворит`` сверка выдержек видит как два слова.
4. ``fixups`` — точечные правки по таблице FIXUPS: (файл, старый фрагмент, новый
   фрагмент) для известных искажений в словах из EXCLUDE (пауке → науке, Припять →
   принять). Старый фрагмент найден в теле ровно один раз — заменяется; старого нет,
   новый есть — уже сделано; иначе ошибка, и с ``--fix`` код возврата не нулевой.
   Frontmatter не трогается.
5. ``words`` — одиночные замены похожих букв по частотам самого корпуса: редкое
   написание (до двух раз) заменяется на отличающееся одной «похожей» буквой,
   если то встречается не реже пяти раз и втрое чаще.
6. ``words2`` — то же для слов с двумя такими подменами (``сказаппое`` →
   ``сказанное``), пороги те же. Слово пропускается, если ему подходит замена
   одной буквой (это дело ``words``), если цель сама не самая частая в своей
   окрестности до двух подмен (``имеппо`` рядом с ``именно``) или если подходящих
   целей несколько. Регистр сохраняется, как у ``words``.
7. ``frequent`` — частые искажения: слово встречается от 3 до 40 раз, а его двойник
   в одну-две подмены — не реже чем в десять раз чаще (``одип`` → ``один``). Те же
   защиты, что у ``words2``: двойник — самая частая форма в своей окрестности,
   подходящий двойник один, длина не меньше MIN_LEN. Диапазон частот не пересекается
   с ``words``/``words2`` (до двух раз). Настоящие слова — в множестве EXCLUDE, их не
   переписывает ни один из проходов. Frontmatter проход не трогает.

Словаря русского языка в системе нет, поэтому опора — на сам корпус. Для
переносов: если склеенная форма ``LR`` встречается в корпусе явно чаще, чем
``L-R`` (и наоборот), побеждает частая; если обе не встречаются — дефис
остаётся у русских частиц и приставок (-то, -либо, -нибудь, -таки, кое-,
по-…ски/…ому/…ему) и у составных слов, где в левой части уже есть дефис, иначе
отбрасывается. Всё остальное, где выбор неоднозначен, не трогается и попадает
в отчёт.

По умолчанию ничего не пишется; правки применяются только с ``--fix``. Повторный
``--fix`` ничего не меняет: проходы ``words``, ``words2`` и ``frequent`` повторяются, пока находят
кандидатов (замена меняет частоты, от них зависят пороги). Frontmatter у проходов ``fixups``,
``brackets`` и ``hyphens`` не затрагивается.

Запуск:
    venv/bin/python cleanup_ru.py --report ../corpus-ru
    venv/bin/python cleanup_ru.py --report ../corpus-ru --fix
    venv/bin/python cleanup_ru.py --report ../corpus-ru --fix --passes nfc,brackets,hyphens
"""
import argparse
import itertools
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import NamedTuple

# Буквы, которые OCR путает между собой: кириллица н/п/и, греческая π,
# латиница, похожая на кириллицу. Замена всегда однобуквенная.
CONFUSABLE = {
    # н/п/и и греческая π — главные ошибки распознавания русских букв.
    "н": ("п", "h"),
    "п": ("н", "и", "π"),
    "и": ("п", "π"),
    "π": ("и", "п", "н"),
    # латиница внутри русского слова — только одноимённые кириллические
    # буквы; гласные а/о/е между собой НЕ меняем: это обычно не OCR, а
    # другое окончание или падеж.
    "а": ("a",), "о": ("o",), "е": ("e",), "с": ("c",), "р": ("p",),
    "х": ("x",), "у": ("y",), "к": ("k",), "т": ("t",), "в": ("b",),
    "м": ("m",), "і": ("i", "l"),
    "a": ("а",), "o": ("о",), "e": ("е",), "c": ("с",), "p": ("р",),
    "x": ("х",), "y": ("у",), "k": ("к",), "t": ("т",), "h": ("н",),
    "b": ("в",), "m": ("м",), "i": ("і",), "l": ("і",),
}

WORD_CHARS = "А-Яа-яЁёA-Za-zπ"
WORD_RE = re.compile(rf"[{WORD_CHARS}]+")
MIN_LEN = 4          # короткие слова слишком легко «исправить» не туда
MAX_BAD = 2          # искажённая форма должна быть редкой
MIN_GOOD = 5         # правильная — частой
RATIO = 3            # и заметно чаще искажённой

# Проход frequent: искажение, которое по частоте уже не «редкое», но двойник в
# разы чаще. Диапазон не пересекается с MAX_BAD, так что words/words2 и frequent
# никогда не берут одно и то же слово.
FREQ_MIN_BAD = MAX_BAD + 1
FREQ_MAX_BAD = 40
FREQ_RATIO = 10

# Настоящие слова, которые нельзя переписывать, даже если они подходят по частотам
# (н/п/и — пары, где обе формы существуют). Только строчные формы; проверяет каждый
# проход, который заменяет слова. Заполнено по ручному просмотру всех кандидатов
# прохода frequent, причина у каждого слова в комментарии.
EXCLUDE = frozenset({
    # нерв: «между нервом и веной» («История животных» III.6), «между мясом и
    # нервом» («О частях животных» II.1), «каким-то нервом или костью» («О
    # возникновении животных» I.1); искажение «первом» — лишь одно (О душе III.3)
    "нервом",
    # парод: песнь хора при выходе, «парод есть первая целая речь хора»
    # («Поэтика» 12); в «Политике» и «Этике» это искажённое «народ»
    "парод",
    "парода",   # то же, родительный падеж: «до хорового парода»
    # настоящие слова и имена, которые в этом корпусе везде оказались искажёнными
    # «науке», «наши», «свои», «принять», но правило не должно их переписывать:
    "пауке",    # паук, дат./предл. падеж
    "паши",     # паша (титул), мн. число и род. падеж
    "своп",     # своп (swap)
    "припять",  # Припять — название реки и города (в корпусе: «Припять за роды»)
})

# Точечные правки: (путь от corpus-ru, старый фрагмент, новый фрагмент). Для слов из
# EXCLUDE, которые нельзя править правилом, но в тексте они — известные искажения
# (прочие вхождения тех же слов настоящие и не тронуты). Фрагмент достаточно длинный,
# чтобы встретиться в теле главы ровно один раз; правила в ``apply_fixups``.
FIXUPS = (
    # «если их принять за роды» (Метафизика XI.1): Припять — название реки и города; здесь искажённое «принять»
    ("metaphysics/xi/01.md", "если их Припять за роды", "если их принять за роды"),
    # «можно принять за противоположность» (Метафизика XI.11): Припять — название реки и города; здесь искажённое «принять»
    ("metaphysics/xi/11.md", "можно Припять за противоположность", "можно принять за противоположность"),
    # «принять во внимание назначение человека» (Этика I.7): Припять — название реки и города; здесь искажённое «принять»
    ("nicomachean-ethics/i/07.md", "если Припять во внимание", "если принять во внимание"),
    # «следует принять во внимание» (Политика V.1): Припять — название реки и города; здесь искажённое «принять»
    ("politics/v/01.md", "следует Припять во внимание", "следует принять во внимание"),
    # «или принять за исходное положение» (Вторая аналитика I.6): Припять — название реки и города; здесь искажённое «принять»
    ("posterior-analytics/i/06.md", "или Припять за исходное", "или принять за исходное"),
    # «ибо если принять, что оно присуще» (Вторая аналитика I.16): Припять — название реки и города; здесь искажённое «принять»
    ("posterior-analytics/i/16.md", "ибо если Припять, что оно", "ибо если принять, что оно"),
    # «если же принять, что В присуще» (Вторая аналитика I.16): Припять — название реки и города; здесь искажённое «принять»
    ("posterior-analytics/i/16.md", "Если же припять, что В присуще всему А", "Если же принять, что В присуще всему А"),
    # «если же принять, что А не присуще» (Первая аналитика II.8): Припять — название реки и города; здесь искажённое «принять»
    ("prior-analytics/ii/08.md", "Если же Припять,", "Если же принять,"),
    # «и если принять, что А не присуще» (Первая аналитика II.8): Припять — название реки и города; здесь искажённое «принять»
    ("prior-analytics/ii/08.md", "И если припять, что", "И если принять, что"),
    # «ибо если принять, что А присуще» (Первая аналитика II.17): Припять — название реки и города; здесь искажённое «принять»
    ("prior-analytics/ii/17.md", "Ибо если Припять, что", "Ибо если принять, что"),
    # «какой науке надлежит рассмотреть» (Метафизика III.1): пауке — «паук» в дат./предл. падеже; здесь искажённое «науке»
    ("metaphysics/iii/01.md", "какой пауке", "какой науке"),
    # «объяснять одной науке» (Метафизика IV.2): пауке — «паук» в дат./предл. падеже; здесь искажённое «науке»
    ("metaphysics/iv/02.md", "пауке (а это", "науке (а это"),
    # «не тождественно науке о домохозяйстве» (Политика I.3): пауке — «паук» в дат./предл. падеже; здесь искажённое «науке»
    ("politics/i/03.md", "не тождественно пауке о домохозяйстве", "не тождественно науке о домохозяйстве"),
    # «относится к иной науке» (Вторая аналитика I.9): пауке — «паук» в дат./предл. падеже; здесь искажённое «науке»
    ("posterior-analytics/i/09.md", "к иной пауке (ибо", "к иной науке (ибо"),
    # «в каждой науке по незнанию» (Вторая аналитика I.12): пауке — «паук» в дат./предл. падеже; здесь искажённое «науке»
    ("posterior-analytics/i/12.md", "в каждой пауке по", "в каждой науке по"),
    # «имеющее и свои особенности» (Метафизика I.6): своп — англ. swap; здесь искажённое «свои»
    ("metaphysics/i/06.md", "и своп особенности", "и свои особенности"),
    # «давать свои определения» (Метафизика XI.7): своп — англ. swap; здесь искажённое «свои»
    ("metaphysics/xi/07.md", "давать своп определения", "давать свои определения"),
    # «у каждой из других планет свои» (Метафизика XII.8): своп — англ. swap; здесь искажённое «свои»
    ("metaphysics/xii/08.md", "из других планет своп, а у", "из других планет свои, а у"),
    # «совершает свои повороты Солнце» (Метеорологика II.4): своп — англ. swap; здесь искажённое «свои»
    ("meteorology/ii/04.md", "своп повороты Солнце", "свои повороты Солнце"),
    # «не высказали ли наши предшественники» (Этика X.9): паши — «паша» во мн. числе; здесь искажённое «наши»
    ("nicomachean-ethics/x/09.md", "ли паши предшественники", "ли наши предшественники"),
    # «как наши предшественники приноравливали» (О душе II.2): паши — «паша» во мн. числе; здесь искажённое «наши»
    ("on-the-soul/ii/02.md", "паши предшественники приноравливали", "наши предшественники приноравливали"),
    # «как и в наши дни у иллирийцев» (Поэтика 25): паши — «паша» во мн. числе; здесь искажённое «наши»
    ("poetics/25.md", "паши дни у иллирийцев", "наши дни у иллирийцев"),
    # «цари извещали народ о выборе» (Этика III.3): парод — термин «Поэтики» 12 (песнь хора); здесь искажённое «народ»
    ("nicomachean-ethics/iii/03.md", "извещали парод о выборе", "извещали народ о выборе"),
    # «простой народ, являясь монархом» (Политика IV.4): парод — термин «Поэтики» 12 (песнь хора); здесь искажённое «народ»
    ("politics/iv/04.md", "простой парод, являясь", "простой народ, являясь"),
    # «в Халкиде простой народ» (Политика V.3): парод — термин «Поэтики» 12 (песнь хора); здесь искажённое «народ»
    ("politics/v/03.md", "простой парод, покончивший", "простой народ, покончивший"),
    # «народ же берет и вместе с тем снова нуждается» (Политика VI.3): парод — термин «Поэтики» 12 (песнь хора); здесь искажённое «народ»
    ("politics/vi/03.md", "парод же берет", "народ же берет"),
    # «расположили к себе народ» (Политика VI.3): парод — термин «Поэтики» 12 (песнь хора); здесь искажённое «народ»
    ("politics/vi/03.md", "к себе парод;", "к себе народ;"),
    # «приносит для народа пурпурный ковер» (Этика IV.2): парода — термин «Поэтики» 12 (песнь хора); здесь искажённое «народа»
    ("nicomachean-ethics/iv/02.md", "для парода пурпурный", "для народа пурпурный"),
    # «людей из простого народа» (Политика VI.3): парода — термин «Поэтики» 12 (песнь хора); здесь искажённое «народа»
    ("politics/vi/03.md", "из простого парода", "из простого народа"),
    # «в первом случае движение будет истинным» (О душе III.3): нервом — «нерв» в тв. падеже; здесь искажённое «первом»
    ("on-the-soul/iii/03.md", "В нервом случае", "В первом случае"),
)


def _variants(word: str):
    """Все однобуквенные замены слова на «похожие» буквы."""
    yield word
    for i, ch in enumerate(word):
        for repl in CONFUSABLE.get(ch, ()):
            yield word[:i] + repl + word[i + 1:]


def suggest(text: str) -> list[tuple[str, str, int]]:
    """Кандидаты на замену: ``[(искажённое, правильное, сколько_раз)]``."""
    counts = Counter(w.lower() for w in WORD_RE.findall(text))
    best: dict[str, tuple[str, str, int]] = {}
    for wrong, bad_count in counts.items():
        if bad_count > MAX_BAD or len(wrong) < MIN_LEN or wrong in EXCLUDE:
            continue
        for variant in _variants(wrong):
            if variant == wrong:
                continue
            good_count = counts.get(variant, 0)
            if (good_count < MIN_GOOD or good_count < RATIO * bad_count):
                continue
            prev = best.get(wrong)
            if prev is None or good_count > counts[prev[1]]:
                best[wrong] = (wrong, variant, bad_count)
    # Не предлагаем замену, если «правильная» форма сама попала в кандидаты
    # или выглядит искажённой: иначе получится цепочка
    # «бескопечпое -> бесконечпое -> бесконечное».
    wrongs = set(best)
    return sorted(
        (item for item in best.values()
         if item[1] not in wrongs and not _suspicious(item[1], counts)),
        key=lambda item: (-item[2], item[0]))


def _suspicious(word: str, counts: Counter) -> bool:
    """Слово само похоже на OCR-ошибку: рядом есть заметно более частое."""
    own = counts[word]
    for variant in _variants(word):
        if variant != word and counts[variant] >= max(20, RATIO * own):
            return True
    return False


def _variants2(word: str):
    """Все замены ровно в двух разных позициях (каждая — из той же таблицы)."""
    slots = [(i, CONFUSABLE[ch]) for i, ch in enumerate(word) if ch in CONFUSABLE]
    for (i, first), (j, second) in itertools.combinations(slots, 2):
        for a in first:
            for b in second:
                yield word[:i] + a + word[i + 1:j] + b + word[j + 1:]


def _dominant(word: str, counts: Counter) -> bool:
    """Слово — самое частое в своей окрестности (до двух подмен), а не искажение.

    «имеппо» (11 раз) отстоит на две подмены от «именно» (сотни раз), поэтому
    целью замены быть не может, хотя по порогам частоты подходит.
    """
    own = counts[word]
    return all(counts.get(variant, 0) <= own
               for variant in itertools.chain(_variants(word), _variants2(word))
               if variant != word)


class Suggest2(NamedTuple):
    candidates: list     # [(искажённое, правильное, сколько_раз)]
    garbled: list        # цели по порогам есть, но все сами искажены: [(слово, [цели], n)]
    ambiguous: list      # подходящих целей две и больше: [(слово, [цели], n)]


def suggest2(text: str) -> Suggest2:
    """Слова, которые становятся частым словом после ровно двух подмен.

    Пороги те же, что у ``suggest`` (MIN_LEN, MAX_BAD, MIN_GOOD, RATIO). Слово
    пропускается, если ему подходит однобуквенная замена (это дело ``suggest``),
    если цель сама не самая частая в окрестности (``_dominant``) или если после
    этого подходящих целей больше одной.
    """
    counts = Counter(w.lower() for w in WORD_RE.findall(text))

    def good(variant: str, bad_count: int) -> bool:
        count = counts.get(variant, 0)
        return count >= MIN_GOOD and count >= RATIO * bad_count

    candidates, garbled, ambiguous = [], [], []
    for wrong, bad_count in counts.items():
        if bad_count > MAX_BAD or len(wrong) < MIN_LEN or wrong in EXCLUDE:
            continue
        if any(good(v, bad_count) for v in _variants(wrong) if v != wrong):
            continue
        targets = {v for v in _variants2(wrong) if v != wrong and good(v, bad_count)}
        if not targets:
            continue
        dominant = sorted(t for t in targets if _dominant(t, counts))
        if len(dominant) == 1:
            candidates.append((wrong, dominant[0], bad_count))
        elif dominant:
            ambiguous.append((wrong, dominant, bad_count))
        else:
            garbled.append((wrong, sorted(targets), bad_count))
    key = lambda item: (-item[2], item[0])
    return Suggest2(sorted(candidates, key=key), sorted(garbled, key=key),
                    sorted(ambiguous, key=key))


class SuggestFrequent(NamedTuple):
    candidates: list     # [(искажённое, правильное, сколько_раз)]
    garbled: list        # двойники по порогу есть, но все сами искажены
    ambiguous: list      # подходящих двойников два и больше
    excluded: list       # подходило бы, но слово в EXCLUDE: [(слово, [цели], n)]


def suggest_frequent(text: str) -> SuggestFrequent:
    """Частые искажения: слово встречается FREQ_MIN_BAD…FREQ_MAX_BAD раз, а двойник
    в одну-две подмены из CONFUSABLE — не реже чем в FREQ_RATIO раз чаще.

    Те же защиты, что у ``suggest2``: двойник должен быть самой частой формой в
    своей окрестности до двух подмен (``_dominant``), подходящих двойников не больше
    одного, длина не меньше MIN_LEN; слова из EXCLUDE не трогаются никогда.
    Диапазон частот не пересекается с ``words``/``words2`` (там до MAX_BAD раз).
    """
    counts = Counter(w.lower() for w in WORD_RE.findall(text))
    candidates, garbled, ambiguous, excluded = [], [], [], []
    for wrong, n in counts.items():
        if not FREQ_MIN_BAD <= n <= FREQ_MAX_BAD or len(wrong) < MIN_LEN:
            continue
        targets = {v for v in itertools.chain(_variants(wrong), _variants2(wrong))
                   if v != wrong and counts.get(v, 0) >= FREQ_RATIO * n}
        if not targets:
            continue
        dominant = sorted(t for t in targets if _dominant(t, counts))
        if wrong in EXCLUDE:
            excluded.append((wrong, dominant or sorted(targets), n))
        elif len(dominant) == 1:
            candidates.append((wrong, dominant[0], n))
        elif dominant:
            ambiguous.append((wrong, dominant, n))
        else:
            garbled.append((wrong, sorted(targets), n))
    key = lambda item: (-item[2], item[0])
    return SuggestFrequent(sorted(candidates, key=key), sorted(garbled, key=key),
                           sorted(ambiguous, key=key), sorted(excluded, key=key))


def apply_fixes_body(text: str, candidates) -> str:
    """То же, что ``apply_fixes``, но frontmatter (названия, имена) не трогается."""
    head, body = split_frontmatter(text)
    return head + apply_fixes(body, candidates)


class Fixups(NamedTuple):
    applied: list      # [(путь, старый, новый)] — заменено (при отчёте: будет заменено)
    already: list      # старого нет, новый есть: правка уже сделана
    errors: list       # [(путь, старый, новый, причина)] — не применено


def _fixup_key(texts: dict, rel: str, root):
    if root is not None:
        key = Path(root) / rel
        return key if key in texts else None
    found = [k for k in texts if Path(k).as_posix() == rel or Path(k).as_posix().endswith("/" + rel)]
    return found[0] if len(found) == 1 else None


def apply_fixups(texts: dict, fixups, root=None, apply: bool = True) -> tuple[dict, Fixups]:
    """Точечные правки по таблице ``FIXUPS``; frontmatter не трогается и не ищется.

    Старый фрагмент найден в теле ровно один раз — заменяется; старого нет, а новый
    есть — правка уже сделана (повторный запуск ничего не меняет); иначе (нет или
    больше одного вхождения) это ошибка, текст не меняется. ``apply=False`` только
    проверяет таблицу. Правки одного файла выполняются по порядку.
    """
    texts = dict(texts)
    applied, already, errors = [], [], []
    for rel, old, new in fixups:
        key = _fixup_key(texts, rel, root)
        if key is None:
            errors.append((rel, old, new, "нет файла"))
            continue
        head, body = split_frontmatter(texts[key])
        found = body.count(old)
        if found == 1:
            applied.append((rel, old, new))
            if apply:
                texts[key] = head + body.replace(old, new)
        elif found == 0 and new in body:
            already.append((rel, old, new))
        else:
            errors.append((rel, old, new, "не найдено" if found == 0 else f"найдено {found} раза"))
    return texts, Fixups(applied, already, errors)


def _replace_word(match: re.Match, right: str) -> str:
    word = match.group(0)
    if word.isupper():
        return right.upper()
    if word[:1].isupper():
        return right[:1].upper() + right[1:]
    return right


def apply_fixes(text: str, candidates) -> str:
    """Заменяет целые слова, сохраняя регистр; границы — не буквы."""
    for wrong, right, _ in candidates:
        pattern = re.compile(
            rf"(?<![{WORD_CHARS}]){re.escape(wrong)}(?![{WORD_CHARS}])",
            re.IGNORECASE)
        text = pattern.sub(lambda m, r=right: _replace_word(m, r), text)
    return text


PASSES = ("nfc", "brackets", "hyphens", "fixups", "words", "words2", "frequent")

CYR = "А-Яа-яЁё"
LAT = "A-Za-z"


def split_frontmatter(text: str) -> tuple[str, str]:
    """``(frontmatter с закрывающей чертой, тело)``; без frontmatter — ``("", text)``.

    Незакрытый frontmatter считается целиком frontmatter: лучше не тронуть,
    чем испортить.
    """
    if not text.startswith("---\n"):
        return "", text
    end = text.find("\n---\n", 3)
    if end == -1:
        return text, ""
    return text[:end + 5], text[end + 5:]


# --- 1. Unicode NFC ----------------------------------------------------------

def to_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


# --- 2. Угловые скобки: hвоспоминаниеi -> ⟨воспоминание⟩ -----------------------

# Открывающая: латинская h перед кириллической буквой, не приклеенная к слову.
# Закрывающая: латинская i после кириллической буквы или знака препинания,
# не перед буквой. Пара — только открывающая + ближайшая закрывающая без пустой
# строки между ними; одинокие h и i не трогаются.
_BRACKET_EVENT = re.compile(
    rf"(?P<open>(?<![{CYR}{LAT}])h(?=[{CYR}]))"
    rf"|(?P<close>(?<=[{CYR}.,;:!?…»”)\]])i(?![{CYR}{LAT}]))")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


def restore_angle_brackets(text: str) -> tuple[str, int]:
    """Заменяет пары ``h…i`` на ⟨…⟩ (U+27E8/U+27E9); возвращает текст и число пар."""
    chars = list(text)
    pending = None
    count = 0
    for match in _BRACKET_EVENT.finditer(text):
        if match.lastgroup == "open":
            pending = match.start()   # новая открывающая сбрасывает незакрытую
        elif pending is not None:
            if _BLANK_LINE.search(text, pending, match.start()):
                pending = None
                continue
            chars[pending] = "⟨"
            chars[match.start()] = "⟩"
            pending = None
            count += 1
    return "".join(chars), count


# --- 3. Переносы слов на конце строки -----------------------------------------

HYPHENS = "-\u00ad"      # дефис и мягкий перенос (U+00AD)
HYPHEN_RATIO = 2           # «явно чаще»: вдвое и больше (RATIO выше — порог прохода words)
# «-ка» сюда нарочно не входит: в этом корпусе «ка» в начале строки почти всегда
# окончание («колокольчи-/ка», «отрыв-/ка»); настоящее «ну-ка» подхватит словарь.
PARTICLES = {"то", "либо", "нибудь", "таки"}

_TOKEN = re.compile(rf"[{CYR}{LAT}]+(?:-[{CYR}{LAT}]+)*")
# Левая часть: хвост строки «буквы[-буквы…]» + дефис/мягкий перенос в самом конце.
_TAIL = re.compile(rf"((?:[{CYR}{LAT}]+-)*[{CYR}{LAT}]+)([{HYPHENS}])$")
# Первый токен следующей строки: слово, затем (необязательно) номер сноски
# из 1–3 цифр и закрывающая пунктуация (в том числе ⟩ и тире), и пробел или конец.
_PUNCT = r"[.,;:!?…»”)\]⟩—–]*"
_NEXT_CYR = re.compile(rf"([а-яё]+(?:-[а-яё]+)*)(\d{{0,3}}{_PUNCT})(?=\s|$)")
_NEXT_LAT = re.compile(rf"([a-z]+(?:-[a-z]+)*)(\d{{0,3}}{_PUNCT})(?=\s|$)")


class Join(NamedTuple):
    kind: str      # drop-dict | keep-dict | drop-unseen | keep-rule | tie-drop | tie-keep
    hyphen: str    # какой знак стоял в конце строки: "-" или U+00AD
    left: str
    right: str
    result: str    # слово после склейки


class Skip(NamedTuple):
    reason: str    # next-blank | next-not-word | next-compound | mixed-script | left-upper | heading
    line: str


class Dehyphenated(NamedTuple):
    text: str
    joins: list
    skipped: list


def _key(word: str) -> str:
    """Ключ частотного словаря: регистр и «ё» не различаются (как в сверке)."""
    return word.lower().replace("ё", "е")


def hyphen_counts(texts) -> Counter:
    """Сколько раз каждое слово (в том числе через дефис) встречается в текстах."""
    counts: Counter = Counter()
    for text in texts:
        counts.update(_key(word) for word in _TOKEN.findall(text))
    return counts


def _keeps_hyphen(left: str, right: str) -> bool:
    """Дефис остаётся там, где русская орфография требует его в любом случае."""
    left, right = _key(left), _key(right)
    if "-" in left or right in PARTICLES or left == "кое":
        return True
    return left == "по" and right.endswith(("ски", "ому", "ему"))


def _decide(left: str, right: str, counts: Counter) -> tuple[str, bool]:
    """``(kind, оставить_дефис)`` по частотам корпуса, иначе по правилу."""
    joined = counts[_key(left + right)]
    hyphenated = counts[_key(left + "-" + right)]
    if joined >= HYPHEN_RATIO * hyphenated and (joined or hyphenated):
        return "drop-dict", False
    if hyphenated >= HYPHEN_RATIO * joined and (joined or hyphenated):
        return "keep-dict", True
    seen = "tie" if (joined or hyphenated) else None
    if _keeps_hyphen(left, right):
        return ("tie-keep" if seen else "keep-rule"), True
    return ("tie-drop" if seen else "drop-unseen"), False


def dehyphenate(body: str, counts: Counter) -> Dehyphenated:
    """Склеивает слова, разорванные на конце строки; тело главы без frontmatter.

    Первый токен следующей строки переезжает на строку с дефисом вместе с
    завершающей пунктуацией; остаток следующей строки остаётся строкой (если
    остатка нет — строка исчезает). Через пустую строку, заголовок и строку,
    начинающуюся не со строчного слова того же алфавита, не склеиваем.
    """
    lines = body.split("\n")
    out: list[str] = []
    joins: list[Join] = []
    skipped: list[Skip] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        match = _TAIL.search(line) if line[-1:] in HYPHENS and line else None
        if match is None:
            out.append(line)
            i += 1
            continue
        reason = None
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        left, hyphen = match.group(1), match.group(2)
        if line.startswith("#"):
            reason = "heading"
        elif left[-1].isupper():
            reason = "left-upper"
        elif not nxt.strip():
            reason = "next-blank"
        else:
            latin = left[-1] in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
            token = (_NEXT_LAT if latin else _NEXT_CYR).match(nxt)
            if token is None:
                other = _NEXT_CYR if latin else _NEXT_LAT
                reason = "mixed-script" if other.match(nxt) else "next-not-word"
        if reason is not None:
            skipped.append(Skip(reason, line))
            out.append(line)
            i += 1
            continue
        right = token.group(1)
        kind, keep = _decide(left, right, counts)
        if "-" in right and kind in ("drop-unseen", "tie-drop"):
            # «сама-/по-себе-десятка»: дефис на разрыве может быть и частью
            # составного слова; без подтверждения корпусом не склеиваем
            skipped.append(Skip("next-compound", line))
            out.append(line)
            i += 1
            continue
        sep = "-" if keep else ""
        out.append(line[:match.end(1)] + sep + nxt[:token.end()])
        joins.append(Join(kind, hyphen, left, right, left + sep + right))
        rest = nxt[token.end():].lstrip(" ")
        if rest:
            lines[i + 1] = rest
            i += 1
        else:
            i += 2
    return Dehyphenated("\n".join(out), joins, skipped)


# --- конвейер -----------------------------------------------------------------

class Report(NamedTuple):
    nfc_files: list           # пути, где NFC что-то поменял
    bracket_pairs: int
    bracket_files: list
    joins: list               # [(путь, Join)]
    skipped: list             # [(путь, Skip)]
    candidates: list          # words: [(искажённое, правильное, сколько_раз)]
    candidates2: list         # words2: то же, две подмены
    garbled: list             # words2: цель сама искажена
    ambiguous: list           # words2: подходящих целей две и больше
    frequent: list            # frequent: [(искажённое, правильное, сколько_раз)]
    frequent_garbled: list    # frequent: двойник сам искажён
    frequent_ambiguous: list  # frequent: двойников два и больше
    frequent_excluded: list   # frequent: подходит, но слово в EXCLUDE
    fixups: Fixups            # fixups: применено / уже применено / ошибки


MAX_WORD_ROUNDS = 5     # замена поднимает частоты и может открыть следующую


def clean(texts: dict, passes=PASSES, apply_words: bool = True, root=None) -> tuple[dict, Report]:
    """Прогоняет выбранные проходы по ``{путь: текст}``; возвращает новые тексты.

    ``apply_words=False`` только ищет кандидатов прохода ``words`` и не применяет
    замены: отчёту они не нужны, а применение по всему корпусу занимает минуты.
    """
    texts = dict(texts)
    nfc_files, bracket_files, joins, skipped = [], [], [], []
    bracket_pairs = 0

    if "nfc" in passes:
        for path, text in texts.items():
            fixed = to_nfc(text)
            if fixed != text:
                nfc_files.append(path)
                texts[path] = fixed

    if "brackets" in passes:
        for path, text in texts.items():
            head, body = split_frontmatter(text)
            body, count = restore_angle_brackets(body)
            if count:
                bracket_files.append(path)
                bracket_pairs += count
                texts[path] = head + body

    if "hyphens" in passes:
        counts = hyphen_counts(split_frontmatter(t)[1] for t in texts.values())
        for path, text in texts.items():
            head, body = split_frontmatter(text)
            result = dehyphenate(body, counts)
            joins.extend((path, j) for j in result.joins)
            skipped.extend((path, s) for s in result.skipped)
            if result.joins:
                texts[path] = head + result.text

    fixups = Fixups([], [], [])
    if "fixups" in passes:
        # до проходов по частотам: правки точечные, а частоты считаются уже по ним
        texts, fixups = apply_fixups(texts, FIXUPS, root, apply=apply_words)

    candidates, candidates2, garbled, ambiguous = [], [], [], []
    frequent, f_garbled, f_ambiguous, f_excluded = [], [], [], []
    # Замены меняют частоты слов, а от них зависят пороги, поэтому проходы
    # повторяются до неподвижной точки: тогда повторный запуск ничего не найдёт.
    # Без применения (отчёт) достаточно одного круга.
    for _ in range(MAX_WORD_ROUNDS if apply_words else 1):
        changed = False
        if "words" in passes:
            found = suggest("\n".join(texts.values()))
            candidates.extend(found)
            if found and apply_words:
                texts = {path: apply_fixes(text, found) for path, text in texts.items()}
                changed = True
        if "words2" in passes:
            found2 = suggest2("\n".join(texts.values()))
            candidates2.extend(found2.candidates)
            garbled, ambiguous = found2.garbled, found2.ambiguous   # состояние на последнем круге
            if found2.candidates and apply_words:
                texts = {path: apply_fixes(text, found2.candidates)
                         for path, text in texts.items()}
                changed = True
        if "frequent" in passes:
            found3 = suggest_frequent("\n".join(texts.values()))
            frequent.extend(found3.candidates)
            f_garbled, f_ambiguous, f_excluded = found3.garbled, found3.ambiguous, found3.excluded
            if found3.candidates and apply_words:
                texts = {path: apply_fixes_body(text, found3.candidates)
                         for path, text in texts.items()}
                changed = True
        if not changed:
            break

    return texts, Report(nfc_files, bracket_pairs, bracket_files, joins,
                         skipped, candidates, candidates2, garbled, ambiguous,
                         frequent, f_garbled, f_ambiguous, f_excluded, fixups)


def _passes_arg(value: str) -> tuple:
    chosen = tuple(item for item in value.split(",") if item)
    unknown = [item for item in chosen if item not in PASSES]
    if unknown or not chosen:
        raise argparse.ArgumentTypeError(
            f"неизвестные проходы {unknown or value!r}; допустимы: {', '.join(PASSES)}")
    return chosen


def print_report(report: Report, files: int, passes) -> None:
    print(f"файлов: {files}")
    if "nfc" in passes:
        print(f"NFC: файлов с разложенными символами — {len(report.nfc_files)}")
    if "brackets" in passes:
        print(f"скобки ⟨…⟩: восстановлено вставок {report.bracket_pairs} "
              f"в {len(report.bracket_files)} файлах")
    if "hyphens" in passes:
        kinds = Counter(j.kind for _, j in report.joins)
        hyphens = Counter(j.hyphen for _, j in report.joins)
        reasons = Counter(s.reason for _, s in report.skipped)
        print(f"переносы: склеено {len(report.joins)} "
              f"(дефис «-»: {hyphens['-']}, мягкий U+00AD: {hyphens[chr(0xAD)]})")
        for kind in ("drop-dict", "keep-dict", "drop-unseen", "keep-rule",
                     "tie-drop", "tie-keep"):
            print(f"    {kind:12s} {kinds[kind]}")
        print(f"переносы: не тронуто {len(report.skipped)} "
              f"({', '.join(f'{r}: {n}' for r, n in sorted(reasons.items())) or '—'})")
    if "fixups" in passes:
        fx = report.fixups
        print(f"fixups: применимо {len(fx.applied)}, уже применено {len(fx.already)}, "
              f"ошибок {len(fx.errors)}")
        for rel, old, new, reason in fx.errors:
            print(f"    ошибка: {rel}: {old!r} — {reason}")
    if "words" in passes:
        print(f"слова: кандидатов {len(report.candidates)}")
        for wrong, right, count in report.candidates[:50]:
            print(f"{count:4d}  {wrong} -> {right}")
    if "words2" in passes:
        print(f"слова (две подмены): кандидатов {len(report.candidates2)}; не тронуто: "
              f"цель сама искажена {len(report.garbled)}, неоднозначно {len(report.ambiguous)}")
        for wrong, right, count in report.candidates2[:50]:
            print(f"{count:4d}  {wrong} -> {right}")
    if "frequent" in passes:
        print(f"слова (частые искажения): кандидатов {len(report.frequent)}; не тронуто: "
              f"двойник сам искажён {len(report.frequent_garbled)}, "
              f"неоднозначно {len(report.frequent_ambiguous)}, "
              f"в списке исключений {len(report.frequent_excluded)}")
        for wrong, right, count in report.frequent[:50]:
            print(f"{count:4d}  {wrong} -> {right}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Чистка OCR в русском корпусе")
    parser.add_argument("--report", required=True,
                        help="каталог корпуса (рекурсивно ищутся *.md)")
    parser.add_argument("--fix", action="store_true",
                        help="записать правки (без него — только отчёт)")
    parser.add_argument("--passes", type=_passes_arg, default=PASSES,
                        metavar="СПИСОК",
                        help=f"какие проходы выполнять через запятую (по умолчанию все): "
                             f"{','.join(PASSES)}")
    args = parser.parse_args(argv)

    root = Path(args.report)
    files = sorted(root.rglob("*.md"))
    if not files:
        print(f"в {root} нет файлов *.md")
        return 0

    original = {path: path.read_text(encoding="utf-8") for path in files}
    fixed, report = clean(original, args.passes, apply_words=args.fix, root=root)

    if args.fix:
        for path in files:
            if fixed[path] != original[path]:
                path.write_text(fixed[path], encoding="utf-8", newline="\n")

    print_report(report, len(files), args.passes)
    # с --fix ошибка в таблице правок — ненулевой код возврата (остальное записано)
    return 1 if args.fix and report.fixups.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

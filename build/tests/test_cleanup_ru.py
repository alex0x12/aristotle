from pathlib import Path

import pytest

import cleanup_ru


def test_suggest_uses_frequency_for_n_p_confusion():
    text = " ".join(["познанию"] * 5 + ["познапию"])
    assert ("познапию", "познанию", 1) in cleanup_ru.suggest(text)


def test_suggest_skips_forms_that_are_both_frequent():
    text = " ".join(["познанию"] * 5 + ["познапию"] * 5)
    assert cleanup_ru.suggest(text) == []


def test_suggest_fixes_greek_pi_from_frequency():
    text = " ".join(["познание"] * 5 + ["познаπие"])
    assert ("познаπие", "познание", 1) in cleanup_ru.suggest(text)


def test_suggest_fixes_latin_letter_inside_russian_word():
    text = " ".join(["познание"] * 5 + ["познaние"])
    assert ("познaние", "познание", 1) in cleanup_ru.suggest(text)


def test_suggest_leaves_unknown_terms_alone():
    text = "энтелехпя энтелехпя"
    assert all(bad != "энтелехпя" for bad, _, _ in cleanup_ru.suggest(text))


def chapter(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_fix_only_applies_unambiguous_replacement(tmp_path):
    clean = chapter(tmp_path, "a.md", "\n".join(["познанию"] * 5 + ["познапию"]) + "\n")
    ambiguous = chapter(tmp_path, "b.md", "\n".join(["нога"] * 5 + ["пога"] * 5) + "\n")
    term = chapter(tmp_path, "c.md", "энтелехпя\n")

    rc = cleanup_ru.main(["--report", str(tmp_path), "--fix"])

    assert rc == 0
    assert "познапию" not in clean.read_text(encoding="utf-8")
    assert clean.read_text(encoding="utf-8").count("познанию") == 6
    assert "пога" in ambiguous.read_text(encoding="utf-8")
    assert term.read_text(encoding="utf-8") == "энтелехпя\n"


def test_report_does_not_write_files(tmp_path):
    path = chapter(tmp_path, "a.md", "\n".join(["познанию"] * 5 + ["познапию"]) + "\n")
    before = path.read_bytes()
    assert cleanup_ru.main(["--report", str(tmp_path)]) == 0
    assert path.read_bytes() == before


def test_fix_preserves_case_and_punctuation(tmp_path):
    path = chapter(tmp_path, "a.md", "Познанию, познанию, познанию, познанию, познанию. Познапию!\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    assert path.read_text(encoding="utf-8").endswith("Познанию!\n")


# --- Юникод: NFC -------------------------------------------------------------

def test_nfc_composes_decomposed_yo_and_short_i():
    assert cleanup_ru.to_nfc("\u0435\u0308\u0436 \u0438\u0306") == "\u0451\u0436 \u0439"


def test_nfc_replaces_greek_oxia_with_tonos():
    # издание печатает греческие слова с оксией (U+1F77); модель набирает тонос
    assert cleanup_ru.to_nfc("γνωρ\u03af\u03b6ει") == "γνωρ\u03af\u03b6ει"
    assert cleanup_ru.to_nfc("γνωρ\u1f77\u03b6ει") == "γνωρ\u03af\u03b6ει"


def test_nfc_composes_latin_letters_with_combining_marks():
    assert cleanup_ru.to_nfc("Du\u0308ring") == "D\u00fcring"
    assert cleanup_ru.to_nfc("чт" + "o\u0301") == "чт" + "\u00f3"


def test_nfc_is_a_noop_for_composed_text():
    assert cleanup_ru.to_nfc("\u0432\u0441\u0451, \u0447\u0435\u0439") == "\u0432\u0441\u0451, \u0447\u0435\u0439"


# --- Угловые скобки вставок: hвоспоминаниеi -> ⟨воспоминание⟩ --------------------

def brackets(text):
    fixed, count = cleanup_ru.restore_angle_brackets(text)
    return fixed, count


def test_brackets_restored_around_single_word():
    assert brackets("и hвоспоминаниеi, и") == ("и ⟨воспоминание⟩, и", 1)


def test_brackets_use_mathematical_angle_not_ascii():
    fixed, _ = brackets("hоi")
    assert "⟨" in fixed and "⟩" in fixed
    assert "<" not in fixed and ">" not in fixed


def test_brackets_span_several_words():
    assert brackets("hвоспоминание о чем-тоi.") == ("⟨воспоминание о чем-то⟩.", 1)


def test_brackets_span_a_line_break():
    text = "hВозьмем для\nпримера треугольникi"
    assert brackets(text) == ("⟨Возьмем для\nпримера треугольник⟩", 1)


def test_brackets_close_after_punctuation():
    assert brackets("hт. е.i претерпев") == ("⟨т. е.⟩ претерпев", 1)


def test_brackets_pair_each_open_with_its_own_close():
    assert brackets("hаi и hбi") == ("⟨а⟩ и ⟨б⟩", 2)


def test_brackets_leave_ordinary_latin_alone():
    text = "hi hello chi Philip i Thi hat"
    assert brackets(text) == (text, 0)


def test_brackets_need_open_h_not_glued_to_a_word():
    text = "ohвоспоминаниеi"
    assert brackets(text) == (text, 0)


def test_brackets_leave_stray_close_alone():
    for text in ("слово i потом", "землеi2ü2b дельцам", "люi° бом"):
        assert brackets(text) == (text, 0)


def test_brackets_leave_unclosed_open_alone():
    text = "hвоспоминание без конца."
    assert brackets(text) == (text, 0)


def test_brackets_never_span_a_blank_line():
    text = "hа\n\nбi"
    assert brackets(text) == (text, 0)


def test_brackets_close_after_latin_capital_is_not_matched():
    # «hдвижениям AB и BEi» — закрывающая i после латинской буквы: по строгому
    # правилу не трогаем, остаётся в отчёте
    text = "hдвижениям AB и BEi. Потом"
    assert brackets(text) == (text, 0)


def test_brackets_second_open_restarts_an_unclosed_first():
    assert brackets("hа и hбi") == ("hа и ⟨б⟩", 1)


# --- Жёсткие переносы --------------------------------------------------------

def dehyphenate(body, words=""):
    """Прогон по телу главы; словарь — слова из ``words`` (строка)."""
    counts = cleanup_ru.hyphen_counts([words])
    result = cleanup_ru.dehyphenate(body, counts)
    return result.text, result


KNOWN = " ".join(["говорит"] * 5)


def test_hyphen_dropped_when_joined_form_is_frequent():
    text, result = dehyphenate("он го-\nворит, что\nесть", KNOWN)
    assert text == "он говорит,\nчто\nесть"
    assert [j.kind for j in result.joins] == ["drop-dict"]


def test_hyphen_kept_when_hyphenated_form_is_frequent():
    words = " ".join(["физико-математический"] * 3)
    text, result = dehyphenate("это физико-\nматематический метод", words)
    assert text == "это физико-математический\nметод"
    assert [j.kind for j in result.joins] == ["keep-dict"]


def test_seen_hyphenated_form_beats_unseen_joined_one():
    words = "из-за из-за"
    text, _ = dehyphenate("слово из-\nза дома", words)
    assert text == "слово из-за\nдома"


def test_unseen_particle_to_keeps_hyphen():
    text, result = dehyphenate("есть что-\nто важное")
    assert text == "есть что-то\nважное"
    assert [j.kind for j in result.joins] == ["keep-rule"]


def test_unseen_particles_and_prefixes_keep_hyphen():
    for left, right in [("кто", "нибудь"), ("какой", "либо"),
                        ("всё", "таки"), ("кое", "как"), ("по", "гречески"),
                        ("по", "нашему"), ("по", "иному")]:
        text, _ = dehyphenate(f"так {left}-\n{right} вот")
        assert text == f"так {left}-{right}\nвот", (left, right)


def test_unseen_ka_is_a_word_ending_not_a_particle():
    # «колокольчи-\nка», «отрыв-\nка» — окончания, не частица «-ка»
    for left, right, want in [("колокольчи", "ка", "колокольчика"),
                              ("отрыв", "ка", "отрывка")]:
        text, result = dehyphenate(f"тут {left}-\n{right} вот")
        assert text == f"тут {want}\nвот"
        assert [j.kind for j in result.joins] == ["drop-unseen"]


def test_seen_ka_particle_is_kept_by_the_dictionary():
    text, result = dehyphenate("ну-\nка вот", "ну-ка ну-ка ну-ка")
    assert text == "ну-ка\nвот"
    assert [j.kind for j in result.joins] == ["keep-dict"]


def test_unseen_compound_right_part_is_left_alone():
    # «сама-\nпо-себе-десятка»: дефис на разрыве может быть и частью составного
    body = "это сама-\nпо-себе-десятка вот"
    text, result = dehyphenate(body)
    assert text == body
    assert [s.reason for s in result.skipped] == ["next-compound"]


def test_seen_compound_right_part_is_joined_by_the_dictionary():
    words = "какие-то какие-то какие-то"
    text, _ = dehyphenate("это ка-\nкие-то вот", words)
    assert text == "это какие-то\nвот"


def test_unseen_compound_with_hyphen_in_left_part_keeps_hyphen():
    text, result = dehyphenate("само-по-себе-\nсущее вот")
    assert text == "само-по-себе-сущее\nвот"
    assert [j.kind for j in result.joins] == ["keep-rule"]


def test_unseen_ordinary_word_drops_hyphen_and_is_counted_separately():
    text, result = dehyphenate("есть неподвиж-\nность вот")
    assert text == "есть неподвижность\nвот"
    assert [j.kind for j in result.joins] == ["drop-unseen"]


def test_unclear_frequencies_fall_back_to_the_rule():
    # joined 2, hyphenated 2 — ни одна форма не «явно чаще»
    words = "столик столик сто-лик сто-лик"
    text, result = dehyphenate("тут сто-\nлик вот", words)
    assert text == "тут столик\nвот"
    assert [j.kind for j in result.joins] == ["tie-drop"]


def test_soft_hyphen_is_treated_like_hyphen_and_never_survives():
    text, result = dehyphenate("он го\u00ad\nворит, что", KNOWN)
    assert text == "он говорит,\nчто"
    assert "\u00ad" not in text
    assert result.joins[0].hyphen == "\u00ad"


def test_kept_soft_hyphen_becomes_ordinary_hyphen():
    text, _ = dehyphenate("есть что\u00ad\nто важное")
    assert text == "есть что-то\nважное"


def test_next_line_fully_consumed_when_it_was_just_the_token():
    text, _ = dehyphenate("он го-\nворит\nдальше идёт", KNOWN)
    assert text == "он говорит\nдальше идёт"


def test_trailing_punctuation_travels_with_the_token():
    text, _ = dehyphenate("он го-\nворит), а он", KNOWN)
    assert text == "он говорит),\nа он"


def test_dash_glued_after_the_token_travels_with_it():
    text, _ = dehyphenate("это пер\u00ad\nвая— это сфера")
    assert text == "это первая—\nэто сфера"


def test_closing_angle_bracket_after_the_token_travels_with_it():
    text, _ = dehyphenate("те \u27e8вос-\nпринимать\u27e9 те вещи")
    assert text == "те \u27e8воспринимать\u27e9\nте вещи"


def test_footnote_digits_glued_to_the_token_travel_with_it():
    text, _ = dehyphenate("нам кажет-\nся5 , в равной")
    assert text == "нам кажется5\n, в равной"
    text, _ = dehyphenate("есть со-\nстояние11 . Ведь")
    assert text == "есть состояние11\n. Ведь"


def test_four_digits_are_not_a_footnote_mark():
    body = "это со-\nстояние1234 дальше"
    assert dehyphenate(body)[0] == body


def test_no_join_across_blank_line():
    body = "он го-\n\nворит"
    assert dehyphenate(body, KNOWN)[0] == body


def test_no_join_when_next_line_does_not_start_with_a_lowercase_word():
    for nxt in ("Ворит дальше", "12 дальше", "* дальше", "«ворит» дальше",
                "ПЫХ]. дальше", "|", ""):
        body = f"он го-\n{nxt}"
        text, result = dehyphenate(body, KNOWN)
        assert text == body, nxt
        assert result.joins == []


def test_skipped_hyphen_lines_are_reported_with_a_reason():
    _, result = dehyphenate("он го-\n12 дальше\nа ещё и-\n\nвсё")
    assert [s.reason for s in result.skipped] == ["next-not-word", "next-blank"]


def test_no_join_when_hyphen_is_not_after_a_letter():
    body = "он — \nворит -\nдальше ,-\nещё"
    assert dehyphenate(body, KNOWN)[0] == body


def test_no_join_between_cyrillic_and_latin():
    body = "озе-\npax и"
    assert dehyphenate(body)[0] == body


def test_latin_transliteration_is_joined_too():
    text, _ = dehyphenate("(apho-\nbia) нет")
    assert text == "(aphobia)\nнет"


def test_heading_line_is_not_joined():
    body = "# Заголов-\nок вот"
    assert dehyphenate(body)[0] == body


def test_dehyphenate_is_idempotent():
    once, _ = dehyphenate("он го-\nворит, что\nесть неподвиж-\nность и что-\nто", KNOWN)
    twice, result = dehyphenate(once, KNOWN)
    assert twice == once and result.joins == []


def test_hyphen_counts_count_whole_words_and_fold_case_and_yo():
    counts = cleanup_ru.hyphen_counts(["Всё всё, все. физико-математический ФИЗИКО-математический"])
    assert counts["все"] == 3
    assert counts["физико-математический"] == 2


# --- Конвейер ----------------------------------------------------------------

DIRTY = (
    '---\ntitle: "Заголов-"\nnote: аб-\nвы\n---\n'
    "Он го-\nворит о hвоспоминаниеi и \u0435\u0308же.\n" + "\n".join(["говорит"] * 5) + "\n"
)


def test_passes_run_together_and_leave_frontmatter_alone(tmp_path):
    path = chapter(tmp_path, "a.md", DIRTY)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    fixed = path.read_text(encoding="utf-8")
    assert fixed.startswith('---\ntitle: "Заголов-"\nnote: аб-\nвы\n---\n')
    assert fixed.endswith("Он говорит\nо ⟨воспоминание⟩ и \u0451же.\n" + "говорит\n" * 5)
    assert "\u0308" not in fixed


def test_second_fix_changes_nothing(tmp_path):
    path = chapter(tmp_path, "a.md", DIRTY)
    chapter(tmp_path, "b.md", "\n".join(["познанию"] * 5 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    first = {p.name: p.read_bytes() for p in tmp_path.glob("*.md")}
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    second = {p.name: p.read_bytes() for p in tmp_path.glob("*.md")}
    assert first == second


def test_passes_flag_selects_passes(tmp_path):
    path = chapter(tmp_path, "a.md", DIRTY)
    chapter(tmp_path, "b.md", "\n".join(["познанию"] * 5 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "brackets"]) == 0
    fixed = path.read_text(encoding="utf-8")
    assert "⟨воспоминание⟩" in fixed
    assert "го-\nворит" in fixed          # переносы не тронуты
    assert "\u0308" in fixed              # NFC не применялся
    assert "познапию" in (tmp_path / "b.md").read_text(encoding="utf-8")


def test_unknown_pass_is_rejected(tmp_path, capsys):
    chapter(tmp_path, "a.md", "текст\n")
    try:
        cleanup_ru.main(["--report", str(tmp_path), "--passes", "nope"])
    except SystemExit as exc:
        assert exc.code != 0
    else:
        raise AssertionError("ожидали SystemExit")


def test_report_prints_pass_statistics_and_writes_nothing(tmp_path, capsys):
    path = chapter(tmp_path, "a.md", DIRTY)
    before = path.read_bytes()
    assert cleanup_ru.main(["--report", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert path.read_bytes() == before
    assert "скобки" in out and "переносы" in out and "NFC" in out


def test_report_without_fix_does_not_apply_word_replacements(tmp_path, monkeypatch):
    # отчёту нужны только кандидаты; применять замены по всему корпусу — минуты впустую
    chapter(tmp_path, "a.md", "\n".join(["познанию"] * 5 + ["познапию"]) + "\n")
    calls = []
    real = cleanup_ru.apply_fixes
    monkeypatch.setattr(cleanup_ru, "apply_fixes", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert cleanup_ru.main(["--report", str(tmp_path)]) == 0
    assert calls == []
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    assert calls != []


# --- пороги прохода words не затираются порогом переносов -----------------------

def test_word_rule_keeps_its_own_ratio():
    # пять правильных против двух искажённых — мало: 5 < RATIO * 2 при RATIO = 3
    text = " ".join(["познанию"] * 5 + ["познапию"] * 2)
    assert cleanup_ru.suggest(text) == []
    assert cleanup_ru.RATIO == 3


def test_hyphen_rule_has_its_own_ratio():
    assert cleanup_ru.HYPHEN_RATIO == 2


# --- words2: две подмены из той же таблицы CONFUSABLE --------------------------

def words2(text):
    return cleanup_ru.suggest2(text)


def test_words2_is_a_selectable_pass():
    assert "words2" in cleanup_ru.PASSES


def test_words2_finds_a_word_with_two_substitutions():
    text = " ".join(["сказанное"] * 5 + ["сказаппое"])
    assert ("сказаппое", "сказанное", 1) in words2(text).candidates


def test_words2_fixes_the_example_from_the_review():
    text = " ".join(["последней"] * 6 + ["иоследпей"])
    assert ("иоследпей", "последней", 1) in words2(text).candidates


def test_words2_leaves_a_single_substitution_to_the_words_pass():
    text = " ".join(["познанию"] * 5 + ["познапию"])
    assert words2(text).candidates == []
    assert ("познапию", "познанию", 1) in cleanup_ru.suggest(text)


def test_words2_keeps_the_frequency_thresholds():
    target_too_rare = " ".join(["сказанное"] * 4 + ["сказаппое"])        # MIN_GOOD = 5
    form_not_rare = " ".join(["сказанное"] * 20 + ["сказаппое"] * 3)     # MAX_BAD = 2
    ratio_too_low = " ".join(["сказанное"] * 5 + ["сказаппое"] * 2)      # RATIO = 3
    for text in (target_too_rare, form_not_rare, ratio_too_low):
        assert words2(text).candidates == [], text


def test_words2_skips_short_words():
    text = " ".join(["пин"] * 10 + ["нип"])
    assert words2(text).candidates == []


def test_words2_fixes_toward_the_dominant_form():
    text = " ".join(["именно"] * 400 + ["имеппо"] * 2)
    assert ("имеппо", "именно", 2) in words2(text).candidates


def test_words2_target_must_not_be_a_garbled_form():
    # «имеиио» → «имеппо», но «имеппо» (11 раз) само искажение частой «именно»
    text = " ".join(["именно"] * 400 + ["имеппо"] * 11 + ["имеиио"])
    result = words2(text)
    assert [w for w, _, _ in result.candidates if w == "имеиио"] == []
    assert "имеиио" in [w for w, _, _ in result.garbled]


def test_words2_prefers_the_dominant_target_over_its_garbled_sibling():
    # «ппка» отстоит на две подмены и от «ннка» (20), и от «ππка» (6);
    # вторая сама отстоит от первой на две подмены и в её окрестности не главная
    text = " ".join(["ннка"] * 20 + ["ππка"] * 6 + ["ппка"])
    result = words2(text)
    assert ("ппка", "ннка", 1) in result.candidates
    assert result.garbled == [] and result.ambiguous == []


def test_words2_skips_a_word_with_two_qualifying_targets():
    text = " ".join(["ннка"] * 6 + ["инка"] * 6 + ["ппка"])
    result = words2(text)
    assert result.candidates == []
    assert [w for w, _, _ in result.ambiguous] == ["ппка"]


def test_words2_fix_preserves_case_like_words(tmp_path):
    path = chapter(tmp_path, "a.md",
                   "\n".join(["сказанное"] * 6 + ["Сказаппое", "СКАЗАППОЕ"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "words2"]) == 0
    assert path.read_text(encoding="utf-8").split("\n")[-3:-1] == ["Сказанное", "СКАЗАННОЕ"]


def test_words2_runs_alone_and_leaves_one_substitution_words_alone(tmp_path):
    path = chapter(tmp_path, "a.md", "\n".join(
        ["сказанное"] * 6 + ["сказаппое"] + ["познанию"] * 5 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "words2"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "сказаппое" not in text and "познапию" in text


def test_words_alone_leaves_two_substitution_words_alone(tmp_path):
    path = chapter(tmp_path, "a.md", "\n".join(
        ["сказанное"] * 6 + ["сказаппое"] + ["познанию"] * 5 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "words"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "сказаппое" in text and "познапию" not in text


def test_default_run_applies_both_word_passes(tmp_path):
    path = chapter(tmp_path, "a.md", "\n".join(
        ["сказанное"] * 6 + ["сказаппое"] + ["познанию"] * 5 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "сказаппое" not in text and "познапию" not in text


def test_one_run_reaches_the_fixpoint_when_a_fix_raises_a_count(tmp_path):
    # «познапие» (2) ждёт, пока «познание» станет частой вдвое-втрое: 5 < 3*2;
    # двухподменная «позпапие» добавит единицу, и тогда замена станет допустимой
    path = chapter(tmp_path, "a.md", "\n".join(
        ["познание"] * 5 + ["познапие"] * 2 + ["позпапие"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    first = path.read_bytes()
    assert first.decode("utf-8").split() == ["познание"] * 8
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    assert path.read_bytes() == first


def test_report_mentions_the_two_substitution_pass(tmp_path, capsys):
    chapter(tmp_path, "a.md", "\n".join(["сказанное"] * 6 + ["сказаппое"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "две подмены" in out and "сказаппое" in out


# --- frequent: частые искажения (3–40 раз) с двойником, который в десять раз чаще ---

def freq(text):
    return cleanup_ru.suggest_frequent(text)


def test_frequent_is_a_selectable_pass():
    assert "frequent" in cleanup_ru.PASSES


def test_frequent_finds_a_garble_seen_many_times():
    text = " ".join(["один"] * 500 + ["одип"] * 30)
    assert ("одип", "один", 30) in freq(text).candidates


def test_frequent_finds_a_two_substitution_garble():
    text = " ".join(["относительно"] * 800 + ["отпосительпо"] * 12)
    assert ("отпосительпо", "относительно", 12) in freq(text).candidates


def test_frequent_keeps_its_own_thresholds():
    rare = " ".join(["один"] * 500 + ["одип"] * 2)          # до двух раз — дело words
    too_common = " ".join(["один"] * 5000 + ["одип"] * 41)   # больше 40 раз — уже не искажение
    twin_not_10x = " ".join(["один"] * 299 + ["одип"] * 30)  # 299 < 10 * 30
    short = " ".join(["пин"] * 500 + ["нип"] * 30)            # MIN_LEN = 4
    for text in (rare, too_common, twin_not_10x, short):
        assert freq(text).candidates == [], text


def test_frequent_never_takes_words_that_belong_to_words_and_words2():
    # слова до двух раз остаются проходам words и words2: диапазоны не пересекаются
    for n in (1, 2):
        text = " ".join(["один"] * 500 + ["одип"] * n)
        assert freq(text).candidates == []


def test_frequent_target_must_not_be_a_garbled_form():
    # «имеиио» (12) → «имеппо» (150), но «имеппо» само искажение «именно» (2000)
    text = " ".join(["именно"] * 2000 + ["имеппо"] * 150 + ["имеиио"] * 12)
    result = freq(text)
    assert [w for w, _, _ in result.candidates if w == "имеиио"] == []
    assert "имеиио" in [w for w, _, _ in result.garbled]


def test_frequent_prefers_the_dominant_target_over_its_garbled_sibling():
    text = " ".join(["ннка"] * 300 + ["ππка"] * 150 + ["ппка"] * 12)
    result = freq(text)
    assert ("ппка", "ннка", 12) in result.candidates
    assert result.garbled == [] and result.ambiguous == []


def test_frequent_skips_a_word_with_two_qualifying_targets():
    text = " ".join(["ннка"] * 200 + ["инка"] * 200 + ["ппка"] * 12)
    result = freq(text)
    assert result.candidates == []
    assert [w for w, _, _ in result.ambiguous] == ["ппка"]


def test_exclude_keeps_a_real_word_from_being_rewritten(monkeypatch):
    text = " ".join(["один"] * 500 + ["одип"] * 30)
    monkeypatch.setattr(cleanup_ru, "EXCLUDE", frozenset({"одип"}))
    result = freq(text)
    assert result.candidates == []
    assert [w for w, _, _ in result.excluded] == ["одип"]


def test_exclude_also_covers_the_rare_word_passes(monkeypatch):
    monkeypatch.setattr(cleanup_ru, "EXCLUDE", frozenset({"познапию", "сказаппое"}))
    one = " ".join(["познанию"] * 6 + ["познапию"])
    two = " ".join(["сказанное"] * 6 + ["сказаппое"])
    assert cleanup_ru.suggest(one) == []
    assert cleanup_ru.suggest2(two).candidates == []


def test_exclude_entries_are_lowercase_words():
    assert cleanup_ru.EXCLUDE, "список исключений не должен быть пустым"
    for word in cleanup_ru.EXCLUDE:
        assert word == word.lower() and len(word) >= cleanup_ru.MIN_LEN, word


def test_frequent_fix_preserves_case_like_the_other_passes(tmp_path):
    path = chapter(tmp_path, "a.md",
                   "\n".join(["один"] * 200 + ["одип"] * 10 + ["Одип", "ОДИП"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "frequent"]) == 0
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[-3:-1] == ["Один", "ОДИН"]
    assert "одип" not in "\n".join(lines).lower()


def test_frequent_runs_alone_and_leaves_the_rare_word_passes_alone(tmp_path):
    path = chapter(tmp_path, "a.md", "\n".join(
        ["один"] * 200 + ["одип"] * 10 + ["познанию"] * 6 + ["познапию"]) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "frequent"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "одип" not in text and "познапию" in text


def test_frequent_does_not_touch_frontmatter(tmp_path):
    head = '---\ntitle: "одип"\n---\n'
    path = chapter(tmp_path, "a.md", head + "\n".join(["один"] * 200 + ["одип"] * 10) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "frequent"]) == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith(head)
    assert "одип" not in text[len(head):]


def test_one_run_reaches_the_fixpoint_when_a_frequent_fix_raises_a_count(tmp_path):
    # G2 (20) нужен двойник не меньше 200, а у T 195; после замены G1 (10) их 205
    latin_o = "сущнoсть"
    path = chapter(tmp_path, "a.md", "\n".join(
        ["сущность"] * 195 + ["сущпость"] * 10 + [latin_o] * 20) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    first = path.read_bytes()
    assert first.decode("utf-8").split() == ["сущность"] * 225
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    assert path.read_bytes() == first


def test_report_mentions_the_frequent_pass(tmp_path, capsys):
    chapter(tmp_path, "a.md", "\n".join(["один"] * 200 + ["одип"] * 10) + "\n")
    assert cleanup_ru.main(["--report", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "частые искажения" in out and "одип" in out


# --- fixups: точечные правки по таблице FIXUPS -----------------------------------

REAL_FIXUPS = getattr(cleanup_ru, "FIXUPS", ())
CORPUS_RU = Path(__file__).resolve().parents[2] / "corpus-ru"


@pytest.fixture(autouse=True)
def _no_real_fixups(monkeypatch):
    # таблица относится к настоящему корпусу; в тестах с временными каталогами её нет
    monkeypatch.setattr(cleanup_ru, "FIXUPS", (), raising=False)


FIXUP = (("a.md", "если их Припять за роды", "если их принять за роды"),)
BODY = "Так.\nС другой стороны, если их Припять за роды,\nто так.\n"
FIXED = BODY.replace("Припять", "принять")


def test_fixups_is_a_selectable_pass():
    assert "fixups" in cleanup_ru.PASSES


def test_fixup_replaces_a_unique_fragment(tmp_path, monkeypatch):
    path = chapter(tmp_path, "a.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 0
    assert path.read_text(encoding="utf-8") == FIXED


def test_fixup_is_idempotent_and_counted_as_already_applied(tmp_path, monkeypatch, capsys):
    path = chapter(tmp_path, "a.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 0
    first = path.read_bytes()
    capsys.readouterr()
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 0
    assert path.read_bytes() == first
    out = capsys.readouterr().out
    assert "применимо 0" in out and "уже применено 1" in out and "ошибок 0" in out


def test_fixup_with_missing_context_is_an_error_and_is_not_applied(tmp_path, monkeypatch, capsys):
    text = "Совсем другой текст.\n"
    path = chapter(tmp_path, "a.md", text)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 1
    assert path.read_text(encoding="utf-8") == text
    out = capsys.readouterr().out
    assert "ошибок 1" in out and "если их Припять за роды" in out and "не найдено" in out


def test_fixup_with_ambiguous_context_is_an_error_and_is_not_applied(tmp_path, monkeypatch, capsys):
    text = BODY + BODY
    path = chapter(tmp_path, "a.md", text)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 1
    assert path.read_text(encoding="utf-8") == text
    assert "2 раза" in capsys.readouterr().out


def test_fixup_for_a_missing_file_is_an_error(tmp_path, monkeypatch, capsys):
    chapter(tmp_path, "b.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 1
    assert "нет файла" in capsys.readouterr().out


def test_fixup_never_touches_frontmatter(tmp_path, monkeypatch):
    head = '---\ntitle: "если их Припять за роды"\n---\n'
    both = chapter(tmp_path, "a.md", head + BODY)
    only_head = chapter(tmp_path, "b.md", head + "Другой текст.\n")
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP + (("b.md",) + FIXUP[0][1:],))
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 1
    assert both.read_text(encoding="utf-8") == head + FIXED      # тело исправлено, шапка цела
    assert only_head.read_text(encoding="utf-8") == head + "Другой текст.\n"   # в шапке не ищем


def test_a_bad_fixup_does_not_stop_the_others(tmp_path, monkeypatch):
    path = chapter(tmp_path, "a.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", (("a.md", "нет такого", "и этого нет"),) + FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 1
    assert path.read_text(encoding="utf-8") == FIXED


def test_two_fixups_in_one_file_apply_one_after_another(tmp_path, monkeypatch):
    path = chapter(tmp_path, "a.md", "один пауке, два пауке два.\n")
    monkeypatch.setattr(cleanup_ru, "FIXUPS", (("a.md", "один пауке", "один науке"),
                                               ("a.md", "два пауке два", "два науке два")))
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 0
    assert path.read_text(encoding="utf-8") == "один науке, два науке два.\n"


def test_report_without_fix_writes_nothing_and_reports_what_would_apply(tmp_path, monkeypatch, capsys):
    path = chapter(tmp_path, "a.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--passes", "fixups"]) == 0
    assert path.read_text(encoding="utf-8") == BODY
    assert "применимо 1" in capsys.readouterr().out


def test_fixups_run_alone_and_leave_the_other_passes_alone(tmp_path, monkeypatch):
    path = chapter(tmp_path, "a.md", BODY + "\n".join(["один"] * 200 + ["одип"] * 10) + "\n")
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix", "--passes", "fixups"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "принять" in text and "одип" in text


def test_a_full_run_applies_fixups_and_is_stable(tmp_path, monkeypatch):
    path = chapter(tmp_path, "a.md", BODY)
    monkeypatch.setattr(cleanup_ru, "FIXUPS", FIXUP)
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    first = path.read_bytes()
    assert first.decode("utf-8") == FIXED
    assert cleanup_ru.main(["--report", str(tmp_path), "--fix"]) == 0
    assert path.read_bytes() == first


def test_real_table_is_well_formed():
    assert len(REAL_FIXUPS) == 30
    assert len({(p, old) for p, old, _ in REAL_FIXUPS}) == 30
    for rel, old, new in REAL_FIXUPS:
        assert rel.endswith(".md") and not rel.startswith("/"), rel
        assert old != new and len(old) == len(new), (rel, old)
        # меняются только буквы из таблицы CONFUSABLE (регистр — отдельно)
        for a, b in zip(old, new):
            if a != b:
                assert a.lower() == b.lower() or b.lower() in cleanup_ru.CONFUSABLE[a.lower()], (rel, old)


def test_real_table_leaves_the_real_uses_alone():
    # нерв — три места; парод и парода — термин «Поэтики» 12
    real = {"generation-of-animals/i/01.md", "history-of-animals/iii/06.md",
            "parts-of-animals/ii/01.md", "poetics/12.md"}
    assert real.isdisjoint({rel for rel, _, _ in REAL_FIXUPS})


@pytest.mark.skipif(not CORPUS_RU.is_dir(), reason="нет каталога corpus-ru")
def test_real_table_matches_the_committed_corpus():
    texts = {CORPUS_RU / rel: (CORPUS_RU / rel).read_text(encoding="utf-8")
             for rel in sorted({rel for rel, _, _ in REAL_FIXUPS})}
    _, result = cleanup_ru.apply_fixups(texts, REAL_FIXUPS, root=CORPUS_RU, apply=False)
    assert result.errors == []
    assert len(result.applied) + len(result.already) == 30

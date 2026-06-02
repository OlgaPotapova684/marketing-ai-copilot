from app.services.compliance import find_compliance_hits, violations_count


def test_empty_text_has_no_hits():
    assert find_compliance_hits("") == []
    assert violations_count("") == 0


def test_detects_simple_forbidden_word_case_insensitive():
    hits = find_compliance_hits("Этот продукт ЛЕЧИТ простуду.")
    assert any("лечит" in h.match.lower() for h in hits)


def test_detects_phrase_prevention_of_diseases():
    hits = find_compliance_hits("Подходит для профилактики заболеваний в сезон.")
    assert len(hits) >= 1


def test_detects_guarantee():
    hits = find_compliance_hits("Гарантирует результат за 7 дней.")
    assert len(hits) >= 1


def test_hits_have_spans_and_are_sorted():
    text = "Лечит и гарантирует эффект."
    hits = find_compliance_hits(text)
    assert len(hits) >= 2
    assert all(0 <= h.start < h.end <= len(text) for h in hits)
    # sorted by start asc
    assert hits == sorted(hits, key=lambda h: (h.start, -(h.end - h.start)))


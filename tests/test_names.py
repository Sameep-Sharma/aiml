from timetable.names import normalize_name


def test_normalize_name_handles_known_variants():
    assert normalize_name("Dr. H. Kavitha") == "h kavitha"
    assert normalize_name("R B Sowmya") == "r b sowmya"
    assert normalize_name("Sharathkumar S") == "sharathkumar s"

from timetable.slots import daytime_slots, valid_block_starts


def test_daytime_slots_have_39_entries_and_saturday_has_four():
    slots = daytime_slots()
    assert len(slots) == 39
    assert sum(slot.day == "Saturday" for slot in slots) == 4


def test_block_starts_do_not_cross_breaks():
    assert valid_block_starts(2) == ("P1", "P3", "P5", "P6")
    assert valid_block_starts(3) == ("P5",)

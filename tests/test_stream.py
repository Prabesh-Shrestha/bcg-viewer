from bcg_viewer.sources import Stream


def test_gap_and_restart_counting():
    s = Stream(seconds=4)
    s.ignore_gaps_until = 0
    for seq in (0, 1, 2, 5, 6):
        s.feed_line(f"S,{seq},{seq * 3906},005008c2004a07d4,004307c8009a0071")
    assert s.snapshot()[4] == 1                  # one gap (2 -> 5)
    s.feed_line("S,0,10,005008c2004a07d4,004307c8009a0071")   # device restarted
    t, raw, filt, count, gaps = s.snapshot()
    assert gaps == 1 and len(t) == 1


def test_info_line_sets_device():
    s = Stream()
    s.feed_line("I,BCG-EF1C,v1.0.0,-,setup")
    assert s.info.device_id == "BCG-EF1C" and s.info.state == "setup"


def test_recording_roundtrip(tmp_path):
    s = Stream()
    p = tmp_path / "rec.csv"
    s.start_recording(str(p))
    for seq in range(10):
        s.feed_line(f"S,{seq},{seq * 3906},005008c2004a07d4,004307c8009a0071")
    s.stop_recording()
    lines = p.read_text().splitlines()
    assert len(lines) == 11 and lines[0].startswith("seq,t_us,chain1_raw")

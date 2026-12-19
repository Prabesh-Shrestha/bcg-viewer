from bcg_viewer.protocol import parse_beacon, parse_info, parse_sample, split_chain


def test_split_chain_msb_first():
    assert split_chain(0x0001000200030004) == [1, 2, 3, 4]


def test_parse_sample():
    s = parse_sample("S,7,123456,005008c2004a07d4,004307c8009a0071")
    assert s.seq == 7 and s.t_us == 123456
    assert s.words["ch1_W0"] == 0x0050 and s.words["ch1_W3"] == 0x07D4
    assert s.words["ch2_W2"] == 0x009A


def test_sample_inside_log_text_is_recovered():
    # a log message printed into the middle of a sample line (seen on real hardware)
    line = "I (641) bcg_wifi: Starting setup network 'BCG-Setup-EF1S,88,365471,005008c4004a07d7,004307cc009b0071"
    s = parse_sample(line)
    assert s is not None and s.seq == 88


def test_garbage_is_ignored():
    assert parse_sample("I (22) boot: ESP-IDF v6.0.1") is None
    assert parse_sample("S,1,2,zz,yy") is None


def test_parse_info_and_beacon():
    i = parse_info("I,BCG-EF1C,v1.0.0,192.168.1.5,online")
    assert (i.device_id, i.firmware, i.ip, i.state) == ("BCG-EF1C", "v1.0.0", "192.168.1.5", "online")
    assert parse_info("I (512) main_task: Calling app_main()") is None
    assert parse_beacon(b"BCGBEACON,BCG-EF1C,v1.0.0,192.168.1.5,3333") == ("BCG-EF1C", "v1.0.0", "192.168.1.5", 3333)
    assert parse_beacon(b"hello") is None

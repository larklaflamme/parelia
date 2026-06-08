"""mmap round-trip, sentinel→stale, double-buffer, config flow."""
import math

from parelia.shared_state import SharedState, SharedStateReader
from parelia.vitals import Metric


def _full(beat, phi):
    return {
        "heartbeat": {"beat_number": Metric(beat), "frequency_hz": Metric(1.0)},
        "phi": {"phi_raw": Metric(phi), "phi_smoothed": Metric(phi)},
        "state": {"state_vector": Metric([1, 2, 3], tier=2)},
    }


def _hot(beat, phi):
    return {"beat_number": beat, "phi_raw": phi, "phi_smoothed": phi, "node_count": 32}


def test_unwritten_reads_none(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    r = SharedStateReader(path)
    assert r.read_hot() is None       # sentinel → not yet written
    assert r.read_full() is None
    r.close(); ss.close()


def test_roundtrip(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    ss.write(_hot(7, 0.42), _full(7, 0.42), config_id=0xABCD)
    r = SharedStateReader(path)
    hot = r.read_hot()
    assert hot["beat_number"] == 7
    assert abs(hot["phi_raw"] - 0.42) < 1e-9
    assert hot["node_count"] == 32
    assert hot["config_id"] == 0xABCD
    full = r.read_full()
    assert full["heartbeat"]["beat_number"]["value"] == 7
    assert full["state"]["state_vector"]["tier"] == 2
    r.close(); ss.close()


def test_sentinel_fields_are_nan(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    # only write beat + phi; leave e.g. theta unwritten → NaN sentinel
    ss.write({"beat_number": 1, "phi_raw": 0.3}, _full(1, 0.3), config_id=1)
    r = SharedStateReader(path)
    hot = r.read_hot()
    assert math.isnan(hot["theta"])   # never written → sentinel NaN
    r.close(); ss.close()


def test_double_buffer_latest_wins(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    for b in range(1, 6):
        ss.write(_hot(b, b / 10), _full(b, b / 10), config_id=1)
    r = SharedStateReader(path)
    assert r.read_hot()["beat_number"] == 5
    assert r.read_full()["heartbeat"]["beat_number"]["value"] == 5
    r.close(); ss.close()


def test_config_flow(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    assert ss.read_config() is None           # nothing proposed yet
    seq = ss.write_config({"OMEGA": 64, "PHI_TRIALS": 48}, config_id=0x1234)
    got = ss.read_config(last_seq=0)
    assert got["seq"] == seq
    assert got["config_id"] == 0x1234
    assert got["values"]["OMEGA"] == 64
    # already-seen seq returns None (no re-adoption)
    assert ss.read_config(last_seq=seq) is None
    ss.close()


def test_config_crc_rejects_corruption(tmp_path):
    path = str(tmp_path / "p.mmap")
    ss = SharedState(path)
    ss.write_config({"OMEGA": 64}, config_id=1)
    # corrupt the payload region directly
    from parelia.shared_state import REGION_C_OFF, _C_HEADER_SIZE
    ss._mm[REGION_C_OFF + _C_HEADER_SIZE] ^= 0xFF
    assert ss.read_config(last_seq=0) is None  # CRC mismatch → rejected
    ss.close()

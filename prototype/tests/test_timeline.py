from avfs.timeline import sample_actor

def test_midpoint_interpolation():
    actor = {"keyframes": [
        {"time": 0, "transform": {"position": [0, 0, 0]}},
        {"time": 2, "transform": {"position": [2, 4, 6]}}
    ]}
    assert sample_actor(actor, 1)["position"] == [1.0, 2.0, 3.0]

def test_endpoint_hold():
    actor = {"keyframes": [{"time": 1, "transform": {"position": [1, 2, 3]}}]}
    assert sample_actor(actor, 0)["position"] == [1.0, 2.0, 3.0]
    assert sample_actor(actor, 4)["position"] == [1.0, 2.0, 3.0]

import numpy as np
import pytest

from truerig import audit, geometry as g, solver
from truerig.robots import PANDA, JointRobot, PoseRobot, carried, chain_from_urdf
from truerig.sim import world


def urdf(rows):
    x, prev = "<robot name='p'>", "base"
    for i, (xyz, rpy, kind) in enumerate(rows):
        x += f"<joint name='j{i}' type='{kind}'><parent link='{prev}'/><child link='l{i}'/><origin xyz='{xyz}' rpy='{rpy}'/><axis xyz='0 0 1'/></joint>"
        prev = f"l{i}"
    return x + "</robot>"


PANDA_URDF = urdf([("0 0 0.333", "0 0 0", "revolute"), ("0 0 0", "-1.5707963 0 0", "revolute"), ("0 -0.316 0", "1.5707963 0 0", "revolute"),
                   ("0.0825 0 0", "1.5707963 0 0", "revolute"), ("-0.0825 0.384 0", "-1.5707963 0 0", "revolute"), ("0 0 0", "1.5707963 0 0", "revolute"),
                   ("0.088 0 0", "1.5707963 0 0", "revolute"), ("0 0 0.107", "0 0 0", "fixed")])


def test_urdf_and_built_in_chain_agree():
    q = np.random.default_rng(0).uniform(-1.5, 1.5, (30, 7))
    t = np.arange(30) / 15
    a, b = JointRobot(t, q, PANDA), JointRobot(t, q, chain_from_urdf(PANDA_URDF))
    assert np.abs(a.tip(t) - b.tip(t)).max() < 1e-5


def test_known_panda_pose():
    # zero pose of the Panda flange, from the maker's geometry
    T = JointRobot([0, 1], np.zeros((2, 7))).tip(np.array([0.0]))[0]
    assert np.allclose(T[:3, 3], [0.088, 0, 0.333 + 0.316 + 0.384 - 0.107], atol=1e-9)


@pytest.mark.parametrize("bad", ["<!DOCTYPE x><robot/>", "<robot></robot>", PANDA_URDF.replace("revolute", "prismatic", 1)])
def test_bad_urdf_is_refused(bad):
    with pytest.raises(Exception):
        chain_from_urdf(bad)


def test_stamps_that_go_back_are_dropped():
    r = JointRobot([0, .1, .05, .2, .2, .3], np.random.default_rng(1).normal(0, 1, (6, 7)))
    assert (np.diff(r.t) > 0).all() and len(r.t) == 4


@pytest.mark.parametrize("arm", [False, True])
def test_jacobian_matches_finite_differences(arm):
    d, rob, cam = world(3, arm, tracks=60, junk=0)
    cam = cam.copy(k1=0.02, zero=np.zeros(7), tau=.02)
    rng = np.random.default_rng(0)
    lab = np.zeros(d.n, int) if arm else rng.integers(0, 6, d.n)
    q = rng.normal(0, .05, (d.n, 3)) + ([.4, 0, .05] if arm else 0)
    mo = d.motion(d.times + cam.tau, cam.zero)
    r0, _, S, Q = solver._jacobians(d, cam, lab, q, mo, 7)
    h = 1e-6
    for i in list(range(12)) + [13, 15, 17]:
        def at(s):
            c = cam.copy(zero=cam.zero.copy())
            v = np.zeros(6)
            if i < 6:
                v[i] = s
                c.A = g.small_motion(v[:3], v[3:]) @ cam.A
            elif i == 6: c.f = cam.f * np.exp(s)
            elif i in (7, 8): c.c = cam.c + np.eye(2)[i - 7] * s
            elif i == 9: c.k1 = cam.k1 + s
            elif i == 10: c.tau = cam.tau + s
            elif i == 11: c.rho = cam.rho + s
            else: c.zero[i - 12] += s
            return solver._jacobians(d, c, lab, q, d.motion(d.times + c.tau, c.zero), 0)[0]
        step = 1e-4 if i == 10 else h
        num = (at(step) - at(-step)) / (2 * step)
        scale = np.abs(S[:, :, i]).max()
        # rolling-shutter coupling into rotation-only joint terms is dropped on purpose, hence 2%
        assert np.median(np.abs(num - S[:, :, i])) < 2e-2 * scale + 1e-6, i


@pytest.mark.parametrize("seed,arm,tau", [(1, False, .045), (2, True, -.03)])
def test_finds_camera_and_clock_without_a_guess(seed, arm, tau):
    d, rob, cam = world(seed, arm, tau)
    r = audit.check_camera(audit.Shot("c", d, rob, arm, None, 730. if arm else 530.), use_log=False)
    mm, deg = g.pose_gap(np.array(r["found"]["pose"]), g.inverse(cam.A))
    assert mm < 6 and deg < .5 and abs(r["clock"]["offset_ms"] - tau * 1e3) < 2
    assert r["clock"]["verdict"] == "fail"


def test_clean_recording_passes():
    d, rob, cam = world(4)
    r = audit.check_camera(audit.Shot("c", d, rob, False, cam.A, 530.))
    assert r["verdict"] == "pass" and r["place"]["off_mm"] < 8


@pytest.mark.parametrize("name,spoil", [("inverted", g.inverse), ("axes", lambda A: audit.GL @ A), ("upside_down", lambda A: audit.FLIP @ A),
                                        ("millimetres", lambda A: audit._scaled(A, 1e3)), ("moved", lambda A: g.small_motion([0, .1, 0], [.1, 0, 0]) @ A)])
def test_names_the_cause(name, spoil):
    _, _, cam = world(5)
    assert audit.likely_cause(spoil(cam.A), cam.A)["key"] == name


def test_swapped_cameras_are_named():
    _, _, a = world(6)
    _, _, b = world(7)
    c = audit.likely_cause(b.A, a.A, [("left", a.A)])
    assert c["key"] == "swapped" and "left" in c["text"]


def test_junk_only_gives_no_answer():
    d, rob, cam = world(8, junk=1.0)
    assert audit.check_camera(audit.Shot("c", d, rob, False, cam.A, 530.))["verdict"] == "unsure"


def test_still_arm_gives_no_answer():
    d, rob, cam = world(9, turn=0.0)
    assert audit.check_camera(audit.Shot("c", d, rob, False, cam.A, 530.))["verdict"] != "pass"


def test_judge_never_guesses():
    assert audit.judge(5, 3, 10) == "pass" and audit.judge(20, 3, 10) == "fail" and audit.judge(9, 3, 10) == audit.judge(12, 3, 10) == "unsure"


def test_pose_robot_gives_the_same_hand():
    d, rob, cam = world(1)
    p = PoseRobot(rob.t, rob.tip(rob.t))
    s = np.linspace(1, 15, 40)
    assert np.abs(p.tip(s)[:, :3, 3] - rob.tip(s)[:, :3, 3]).max() < 2e-3
    m = carried(rob.at(s))
    assert np.abs(m.pose[0] @ rob.tip(s) - np.eye(4)).max() < 1e-9


def test_upside_down_wrist_camera_fails():
    d, rob, cam = world(2, True)
    r = audit.check_camera(audit.Shot("w", d, rob, True, audit.FLIP @ cam.A, 730.))
    assert r["verdict"] == "fail" and r["cause"]["key"] == "upside_down"


def test_rig_pooling_is_sharper_and_sees_a_move():
    from types import SimpleNamespace as N

    from truerig.run import pool_rigs
    rng = np.random.default_rng(0)
    d, rob, cam = world(1)
    logged = g.small_motion([0, 0, 0], [.012, 0, 0]) @ cam.A
    cov = np.diag([.004 ** 2] * 3 + [.004 ** 2] * 3)

    def answer(moved=0.0):
        v = rng.multivariate_normal(np.zeros(6), cov)
        A = g.small_motion(v[:3], v[3:] + [0, moved, 0]) @ cam.A
        return dict(verdict="unsure", cameras=[dict(verdict="unsure", clock=dict(verdict="pass"), place=dict(verdict="unsure"), doubts=[], found=dict(pose=g.inverse(A).tolist(), cov=cov.tolist()))])
    recs = [N(robot=rob, cameras=[N(name="c", carried=False, logged=logged)]) for _ in range(8)]
    res = [answer() for _ in range(8)]
    rig, = pool_rigs(recs, res, audit.Limits(10, 25))
    assert rig["steady"] and abs(rig["off_mm"] - 12) < 5 and rig["verdict"] == "pass" and res[0]["verdict"] == "pass"
    res = [answer() for _ in range(7)] + [answer(.2)]
    rig, = pool_rigs(recs, res, audit.Limits(10, 25))
    assert rig["apart"] == [7] and res[7]["verdict"] == "unsure"


def test_points_stay_while_the_arm_rests():
    from truerig.scene import still_spans
    hand = np.tile(np.eye(4), (30, 1, 1))
    hand[10:, 0, 3] = np.r_[np.linspace(0.02, 0.2, 10), np.full(10, 0.2)]
    out = still_spans([[0, 0, 1, 9, 19], [0, 0, 1, 12, 14]], hand)
    assert out[0][3:] == [0, 29] and out[1][3:] == [12, 14]

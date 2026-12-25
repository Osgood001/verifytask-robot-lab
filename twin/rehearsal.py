"""Offline-only lid and loose-tray contact study. No controller transport."""
import xml.etree.ElementTree as ET
from simulate import *

FULL_CYCLE_DEFAULTS = dict(
    guide=True,
    amp=10.0,
    hz=3.6,
    close=86.0,
    friction=0.67,
    mass=36.0,
    offset_mm=0.0,
    max_force=12.0,
    axis=0,
    spacing=133.0,
    comp=True,
)


def bench_model(dt, guide):
    # Keep the original fitted shell. Make the tray a free body, with an
    # optional hypothetical annular seat. It never attaches to the lid.
    root = ET.parse(ROOT / 'model/scene.xml').getroot()
    root.find('compiler').set('meshdir', str(ROOT / 'assets'))
    world = root.find('worldbody')
    tray = world.find("body[@name='tray']")
    world.remove(tray)
    world.append(tray)
    root.remove(root.find('keyframe'))
    ET.SubElement(tray, 'freejoint')
    ET.SubElement(tray, 'inertial', mass='.026', pos='0 0 .008', diaginertia='.000028 .000028 .000045')
    # Coplanar support pads avoid resting a free cylinder on a single mesh vertex.
    floor = tray.find("geom[@name='tray_floor']")
    floor.set('size', '.053 .00275')
    floor.set('pos', '0 0 .00325')
    for j in range(8):
        a = pi * j / 4
        ET.SubElement(
            tray, 'geom', name=f'foot{j}', type='box', size='.003 .003 .0005',
            pos=fmt([.041 * np.cos(a), .041 * np.sin(a), .0005]),
            friction='.37 .0008 .0001'
        )
    for j in range(40):
        rim = tray.find(f"geom[@name='rim{j}']")
        rim.set('priority', '1')
        rim.set('friction', '.52 .0004 .0001')
        if guide:
            a = 2 * pi * j / 40
            rim.set('size', '.00125 .0042 .009')
            rim.set('pos', fmt([.05175 * np.cos(a), .05175 * np.sin(a), .015]))
            ET.SubElement(
                tray, 'geom', name=f'seat{j}', type='box', size='.0035 .004 .004',
                pos=fmt([.048 * np.cos(a), .048 * np.sin(a), .010]),
                quat=rim.get('quat'), priority='1', friction='.52 .0004 .0001'
            )
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))
    model.opt.timestep = dt
    assert model.nq == 29 and model.neq == 0 and model.jnt_qposadr[-1] == 22
    return model


@functools.lru_cache(16)
def spline(x0, y0, z0, x1, y1, z1, yaw):
    u = np.linspace(0, 1, 10)
    q = q0
    knots = []
    for a in u:
        q = ik((1 - a) * np.array([x0, y0, z0]) + a * np.array([x1, y1, z1]), yaw, q)
        knots.append(q)
    return CubicSpline(u, knots)


def die_face(quat):
    """Map die unit quaternion [w, x, y, z] to top face 1..6 (+Z=1,-Z=6,+X=2,-X=5,+Y=3,-Y=4)."""
    q = np.asarray(quat, dtype=float)
    n = np.linalg.norm(q)
    if n < 1e-12:
        return 1
    w, x, y, z = q / n
    # World +Z expressed in die local frame (3rd row of R)
    up_local = np.array([2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)])
    axis_idx = int(np.argmax(np.abs(up_local)))
    val = up_local[axis_idx]
    if axis_idx == 2:
        return 1 if val >= 0 else 6
    if axis_idx == 0:
        return 2 if val >= 0 else 5
    return 3 if val >= 0 else 4


def run_full_cycle(config=None, dt=0.001, save=True, debug=False):
    """Complete end-to-end grasp -> shake -> settle -> open -> reveal -> retract cycle."""
    raw = FULL_CYCLE_DEFAULTS | (config or {})
    guide = bool(raw['guide'])
    amp = float(raw['amp'])
    hz = float(raw['hz'])
    closed = float(raw['close'])
    mu = float(raw['friction'])
    mass = float(raw['mass'])
    offset_mm = float(raw['offset_mm'])
    max_force = float(raw['max_force'])
    axis = int(raw['axis'])
    spacing = float(raw.get('spacing', 133.0))
    comp = bool(raw.get('comp', True))

    cfg = defaults | dict(
        close=closed,
        friction=mu,
        mass=mass,
        guide=guide,
        amp=amp,
        hz=hz,
        offset_mm=offset_mm,
        max_force=max_force,
        axis=axis,
    )

    # Entirely synthetic experiment. No camera-to-base mapping.
    x, y, z = .475, -.180, .037
    b = x + spacing * .001
    aim = .014 if guide else .024
    yaw = pi / 2
    total_t = 17.35
    t = np.arange(round(total_t / dt) + 1) * dt
    stages = [
        [0.00, '起姿'],
        [0.25, '接近'],
        [4.25, '夹持'],
        [5.20, '试提'],
        [6.40, '提升'],
        [7.80, '横移'],
        [9.35, '盖合'],
        [11.35, '摇晃'],
        [13.55, '放置静置'],
        [14.15, '开盖'],
        [15.35, '移开盖子展示'],
        [16.55, '撤离'],
    ]

    m = bench_model(dt, guide)
    m.body('lid').inertia[:] *= mass / 36.0
    m.body('lid').mass[0] = mass * 0.001
    for n in ['plus', 'minus']:
        m.geom(n).friction[0] = mu

    d = mj.MjData(m)
    mj.mj_setConst(m, d)
    d.qpos[:8] = np.r_[q0, .017, .017]
    d.qpos[8:11] = [b + .006, y + offset_mm * .001, .006 + D['die_side_R'] * D['radius_m'] / 2 + .0001]
    d.qpos[15:18] = [x, y, .0001]
    d.qpos[22:25] = [b, y + offset_mm * .001, .00005]
    mj.mj_forward(m, d)

    initial_face = die_face(d.qpos[11:15])

    approach = smooth((t - .25) / 2.4)
    heights = .21 + (z - .21) * smooth((t - 2.65) / 1.6) + .015 * smooth((t - 5.2) / .75) + .085 * smooth((t - 6.4) / 1.25)
    qs = q0 + (path(x, y, z, yaw)(heights) - q0) * approach[:, None]
    qs[:, 4] -= .72 * np.sin(pi * approach) ** 2

    f = t >= 7.8
    qs[f] = spline(x, y, z + .1, b, y, z + .1, yaw)(smooth((t[f] - 7.8) / 1.45))

    f = t >= 9.35
    place = z + aim - .0004
    qs[f] = spline(b, y, z + .1, b, y, place, yaw)(smooth((t[f] - 9.35) / 1.65))

    # Shake phase: 11.35s - 13.55s
    f = (t >= 11.35) & (t <= 13.55)
    local = t[f] - 11.35
    wiggle = np.sin(2 * pi * hz * local) * smooth(local / .38) * smooth((2.2 - local) / .38)
    span = max(0.024, amp * 0.001 + 0.006)
    if axis == 1:
        qs[f] = spline(b, y - span, place, b, y + span, place, yaw)(.5 + (amp * 0.001) / (2 * span) * wiggle)
    else:
        qs[f] = spline(b - span, y, place, b + span, y, place, yaw)(.5 + (amp * 0.001) / (2 * span) * wiggle)

    # Settle phase: 13.55s - 14.15s (hold still at place so tray & die settle)
    f = t > 13.55
    q_hold = spline(b, y, z + .1, b, y, place, yaw)(1.0)
    qs[f] = q_hold

    # Open phase: 14.15s - 15.25s (keep holding lid, lift straight up +105 mm)
    open_z = place + 0.105
    f = t >= 14.15
    qs[f] = spline(b, y, place, b, y, open_z, yaw)(smooth((t[f] - 14.15) / 1.10))

    # Move lid aside to reveal die: 15.35s - 16.45s (-110 mm in X, back toward start)
    aside_x = b - 0.110
    f = t >= 15.35
    qs[f] = spline(b, y, open_z, aside_x, y, open_z, yaw)(smooth((t[f] - 15.35) / 1.10))

    # Retract / hold cleanly above & beside tray: 16.55s - 17.35s (+20 mm in Z)
    f = t >= 16.55
    qs[f] = spline(aside_x, y, open_z, aside_x, y, open_z + 0.020, yaw)(smooth((t[f] - 16.55) / 0.70))

    if comp:
        # Inverse dynamics compensation for the SIMULATED position servos during shake.
        follower = mj.MjData(m)
        mj.mj_resetData(m, follower)
        follower.qpos[:] = d.qpos
        follower.qpos[6:8] = .005
        speed = np.gradient(qs, dt, axis=0)
        accel = np.gradient(speed, dt, axis=0)
        active = np.flatnonzero((t > 11.32) & (t < 13.58))
        for row in active[::4]:
            follower.qpos[:6] = qs[row]
            follower.qvel[:6] = speed[row]
            mj.mj_fwdPosition(m, follower)
            mj.mj_fwdVelocity(m, follower)
            follower.qacc[:6] = accel[row]
            torque = np.zeros(m.nv)
            mj.mj_rne(m, follower, 1, torque)
            accel[row] = (torque[:6] - follower.qfrc_passive[:6] + speed[row] * (-m.actuator_biasprm[:6, 2])) / m.actuator_gainprm[:6, 0]
        qs[active] += CubicSpline(t[active[::4]], accel[active[::4]])(t[active])

    # Keep gripper closed from 4.25s through open & reveal so lid stays cleanly held
    js = .017 + (closed * .0005 - .057) * smooth((t - 4.25) / .76)

    arm = {m.body(k).id for k in links[1:] + ['tool', 'plus', 'minus']}
    lid = m.body('lid').id
    tray = m.body('tray').id
    jaws = [m.body('plus').id, m.body('minus').id]
    force = np.zeros(6)
    forces = [0., 0.]
    body = m.geom_bodyid
    not_allowed = set()
    frames = []
    measures = []

    gated = placed = False
    stopped = None
    peak = pen = 0.0
    why = ''
    die_scattered = False
    die_spin_deg = 0.0
    prev_die_q = None
    max_open_lift = 0.0
    tray_knocked = False
    sample_step = max(1, round(.004 / dt))
    frame_step = max(1, round(.02 / dt))

    for i, sec in enumerate(t):
        if stopped is None:
            d.ctrl[:6] = qs[i]
            d.ctrl[6:] = js[i]
        mj.mj_step(m, d)
        if i % sample_step == 0:
            forces = [0., 0.]
            seat = False
            for j, c in enumerate(d.contact):
                a, bid = map(int, body[c.geom])
                if lid in (a, bid) and tray in (a, bid):
                    seat = True
                if a not in arm and bid not in arm:
                    continue
                if lid in (a, bid) and (a in jaws or bid in jaws):
                    mj.mj_contactForce(m, d, j, force)
                    forces[jaws.index(a if a in jaws else bid)] += float(force[0])
                    pen = max(pen, -c.dist)
                else:
                    not_allowed.add((m.geom(c.geom1).name, m.geom(c.geom2).name))
            peak = max(peak, *forces)
            tilt = float(np.degrees(np.arccos(np.clip(d.xmat[lid, 8], -1, 1))))
            tray_tilt = float(np.degrees(np.arccos(np.clip(d.xmat[tray, 8], -1, 1))))
            clearance = float(np.linalg.norm(d.qpos[15:17] - d.qpos[22:24]))
            gap = float(d.qpos[17] - d.qpos[24] - aim)
            die_offset = float(np.linalg.norm(d.qpos[8:10] - d.qpos[22:24]))
            die_z = float(d.qpos[10])
            enclosed = abs(gap) < .0025 and clearance < .003 and tilt < 3 and die_offset < .043

            # Track die scatter & tumble during/after shake & open
            if sec >= 11.35:
                if die_offset > 0.044 or die_z > 0.038:
                    die_scattered = True
                if sec <= 14.15:
                    q_cur = d.qpos[11:15].copy()
                    qn = np.linalg.norm(q_cur)
                    if qn > 1e-12:
                        q_cur /= qn
                        if prev_die_q is not None:
                            dot = float(np.clip(abs(np.dot(prev_die_q, q_cur)), 0.0, 1.0))
                            die_spin_deg += 2.0 * float(np.degrees(np.arccos(dot)))
                        prev_die_q = q_cur

            # Track clean lid opening after shake
            if sec >= 14.15:
                lid_above_tray = float(d.qpos[17] - d.qpos[24])
                if lid_above_tray > max_open_lift:
                    max_open_lift = lid_above_tray
                if tray_tilt > 10.0:
                    tray_knocked = True

            measures.append([
                sec, d.qpos[17], clearance, gap, tilt, die_offset, seat,
                *d.qpos[22:25], *d.qpos[8:11], min(forces), enclosed
            ])
            if debug and i % round(.4 / dt) == 0:
                print(round(sec, 2), d.qpos[15:18].round(4), d.qpos[22:25].round(4),
                      round(tilt, 2), seat, round(min(forces), 2), round(clearance, 4))

            if stopped is None:
                if not_allowed:
                    why = '非预期接触'
                if 6.24 <= sec < 6.25:
                    gated = bool(d.qpos[17] > .011 and min(forces) > .1)
                    if not gated:
                        why = '试提失败'
                if 11.28 <= sec < 11.29:
                    placed = bool(enclosed and any(r[6] for r in measures[-30:]))
                    if not placed:
                        why = '盖合未验证'
                if 11.35 < sec < 13.55 and not enclosed:
                    why = '摇晃时失去对中'
                if why:
                    stopped = float(sec)

        if save and i % frame_step == 0:
            frames.append([
                round(float(n), 5)
                for n in [
                    sec, *d.qpos[:22], *d.site('tcp').xpos, *forces,
                    *d.actuator_force[:6], *d.qvel[:6], *d.qpos[22:29]
                ]
            ])
        if stopped is not None and sec >= stopped + .32:
            break

    arr = np.asarray(measures)
    part = arr[(arr[:, 0] >= 11.35) & (arr[:, 0] < 13.55)]
    tray_dx = 0.0
    roll = 0.0
    if len(part) > 1:
        tray_dx = float(np.ptp(part[:, 7 + axis]) * 1000.0)
        roll = float(np.max(np.linalg.norm(
            (part[:, 10:12] - part[:, 7:9]) - (part[0, 10:12] - part[0, 7:9]), axis=1
        )) * 1000.0)

    final_face = die_face(d.qpos[11:15])
    tumbled = bool(die_spin_deg > 45.0 or initial_face != final_face)
    peak_pen_mm = pen * 1000.0
    crush_risk = bool(peak > max_force or peak_pen_mm > 1.8)
    opened = bool(stopped is None and max_open_lift >= 0.085 and not tray_knocked and not die_scattered)
    collisions = sorted(not_allowed)
    safe = bool(not collisions and not crush_risk and not die_scattered)
    settled = bool(placed and stopped is None and not tray_knocked and not die_scattered)
    success = bool(
        safe and gated and placed and opened and tray_dx >= amp * 0.7 and roll > 2.0
    )

    if not success and not why:
        if crush_risk:
            why = f'捏力超限 ({peak:.1f} N / {peak_pen_mm:.2f} mm)'
        elif die_scattered:
            why = '骰子散落出盘'
        elif not opened:
            why = '开盖未达安全高度或撞倒托盘'
        elif tray_dx < amp * 0.7 or roll <= 2.0:
            why = '骰子或底盘位移不足'
        else:
            why = '未满足全流程通过条件'

    if stopped is not None:
        stages = [s for s in stages if s[0] < stopped] + [[round(stopped, 2), '停止']]

    summary = dict(
        success=success,
        safe=safe,
        gate=gated,
        placed=placed,
        settled=settled,
        opened=opened,
        reason=why,
        stop=stopped,
        height=round(float(d.qpos[17]) * 1000, 3),
        peakLift=round(float(arr[:, 1].max()) * 1000, 2),
        openLift=round(max_open_lift * 1000, 2),
        peakForce=round(float(peak), 2),
        maxSafeForceN=round(float(max_force), 2),
        peakPen=round(float(peak_pen_mm), 3),
        crushRisk=crush_risk,
        dieScattered=die_scattered,
        initialFace=int(initial_face),
        finalFace=int(final_face),
        dieSpinDeg=round(float(die_spin_deg), 1),
        tumbled=tumbled,
        trayTravel=round(tray_dx, 3),
        dieTravel=round(roll, 3),
        finalError=round(float(arr[-1, 2]) * 1000, 3),
        dt=dt,
        collisions=collisions,
    )
    return dict(
        kind='episode',
        axis=axis,
        comp=comp,
        guide=guide,
        amplitude=amp,
        hz=hz,
        spacing=spacing,
        offset=offset_mm,
        summary=summary,
        config=cfg,
        frames=frames,
        stages=stages,
    )


def run_episode(guide=False, amp=9., hz=3.6, dt=.001, save=False, offset_mm=0,
                spacing=133., mu=.67, closed=86, debug=False, axis=0, comp=False,
                mass=36.0, max_force=12.0):
    """Backward-compatible wrapper that executes the full grasp-shake-place-open workflow."""
    return run_full_cycle(
        config=dict(
            guide=guide,
            amp=amp,
            hz=hz,
            close=closed,
            friction=mu,
            mass=mass,
            offset_mm=offset_mm,
            max_force=max_force,
            axis=axis,
            spacing=spacing,
            comp=comp,
        ),
        dt=dt,
        save=save,
        debug=debug,
    )


if __name__ == '__main__':
    for name, cfg in [
        ('seat', dict(guide=True)),
        ('flat', dict(guide=False)),
        ('crush', dict(guide=True, close=70, max_force=12.0)),
    ]:
        r = run_full_cycle(cfg, save=True)
        print(name, r['summary'], flush=True)
        (ROOT / 'output' / f'cycle_{name}.json').write_text(
            json.dumps(r, ensure_ascii=False, separators=(',', ':'))
        )

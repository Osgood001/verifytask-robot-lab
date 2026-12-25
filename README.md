# UR5 Dice Lab (`robot.verifytask.cn`)

Remote UR5 CB3 dice-cup robotics testbed featuring an ultra-lightweight edge-served **Isaac Sim 14s 3D playback** (~260 KB gzipped), live **RealSense D455 RGB-D** streaming, **10-minute exclusive lease** scheduling, and a **multi-layer safe remote control API**.

- **Live Portal**: https://robot.verifytask.cn/
- **Collaborator API Guide**: [twin/cloud/API_GUIDE.md](twin/cloud/API_GUIDE.md)

## Architecture

1. **Edge Frontend (`twin/ui/lab.html`, `lab.css`, `lab.js`, `twin/cloud/pages/`)**:
   - Served 100% from Cloudflare Pages CDN (~1.2 MB raw / ~260 KB gzipped, zero heavy MP4/DAE downloads).
   - Plays back the verified 4800 Hz 67,200-step Isaac Sim `DiceRegrip` trajectory (`regrip_playback.json`, 10.5 KB gzipped) with procedural Three.js UR5 + 4-bar parallel gripper + blue cup/tray + dice.
   - Automatically pauses playback and switches to **Live Real-Time UR5 Pose + 3D Safe Geofence + Current D455 Scene** (`real_scene_layout.json`) when a user acquires a 10-minute exclusive lease.
2. **Exclusive Lease & Relay (`twin/cloud/link/broker.js`, `live.js`)**:
   - Cloudflare Durable Object (`RobotRoom`) enforces atomic 10-minute exclusive leases, daily per-key quotas, one-time WebSocket tickets for live D455 RGB-D/pose streaming, and outbound WebSocket tunneling.
3. **Local Hardware Safety Gateway (`twin/cloud/remote_gateway.py`, `console.py`, `ur5.py`, `move_z.py`)**:
   - Connects outbound over TLS WebSocket (`/control`) with zero open inbound ports.
   - Enforces hard 3D workspace geofence (`X ∈ [300, 680] mm`, `Y ∈ [-420, 50] mm`, `Z ∈ [40, 450] mm`), `≤ 30 mm` step cap, conservative velocity/acceleration, `.motion.lock`, and URScript `is_within_safety_limits()` checks.
4. **RGB-D Scene Alignment (`twin/vision_align.py`)**:
   - Extracts live cup/dice 3D coordinates from RealSense D455 RGB-D into `twin/output/real_scene_layout.json` shared by both Web 3D and Isaac Sim.

## Contributing & CI Guardrails

- Anyone can fork this repository and open a **Pull Request** against `main`. Only the repository owner can merge to `main`.
- Every PR runs automated CI (`.github/workflows/ci.yml`) checking:
  - **No leaked secrets** (`rvt_` keys, passwords, private keys)
  - **Strict performance & bundle size budget** (no files > 1.5 MB, no `.mp4`/`.dae`/`.npz` in frontend, `regrip_playback.json ≤ 150 KB`, total edge bundle ≤ 1.6 MB raw)
  - **Python & JS syntax checks**
  - **Safety gateway self-test** (`remote_gateway.py --self-test`, verifying geofence, table-floor guard, step cap, and E-stop)
- Merging to `main` triggers `.github/workflows/deploy.yml` to deploy Cloudflare Worker + Pages when Cloudflare secrets are configured.

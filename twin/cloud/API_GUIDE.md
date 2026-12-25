# UR5 远程控制 API 协作指南（`robot.verifytask.cn`）

本文档面向获得本实验室 API Key 的协作者，说明如何通过 `https://robot.verifytask.cn/api/v1/` 安全地查询状态、执行云端仿真校验、申请 **10 分钟独占控制租约**，并下发交互式点动或批量轨迹任务。

---

## 1. 整体架构与工作流

```text
协作者客户端 (curl / Python)
   │  Authorization: Bearer rvt_xxxxxxxx_...
   ▼
Cloudflare Worker + Durable Object (https://robot.verifytask.cn/api/v1/...)
   ├── 1. Sim-First Validation  ──► BOHR 物理仿真校验（无需独占真机）
   ├── 2. 10-Min Exclusive Lease ──► 全局互斥锁（同一时刻仅 1 人持锁，每次最多 10 分钟）
   └── 3. Control Command Relay  ──► 出站加密 WebSocket (/control)
                                          │
                                          ▼
                         实验室 Mac 本机安全网关 (remote_gateway.py)
                           ├── 3D 工作空间电子围栏 + 桌面防撞保护 (z >= 40 mm)
                           ├── 单步 <= 30 mm / 限速 / .motion.lock / URScript 安全校验
                           └── 默认 dry_run 演练模式（需管理员 --arm-live 才驱动真机）
                                          │
                                          ▼
                            本地 UR5 控制台 (127.0.0.1:8765) & UR5 (30012/30002)
```

推荐操作顺序：**查状态与安全边界 → 仿真预检（Sim-First） → 申请 10 分钟独占租约 → 交互式控制 / 提交任务（含定时心跳） → 完成后释放租约**。

---

## 2. 鉴权方式

所有 `/api/v1/` 接口均需在请求头中携带管理员分发的 API Key（任选一种写法）：

```http
Authorization: Bearer rvt_<8hex>_<24chars>
```
或：
```http
X-API-Key: rvt_<8hex>_<24chars>
```

> 请勿将 API Key 写入公开代码仓库、截图或日志。若泄露请联系管理员立即吊销。

---

## 3. 接口一览（`https://robot.verifytask.cn/api/v1/`）

| 方法与路径 | 是否需持租约 | 说明 |
| --- | :---: | --- |
| `GET /api/v1/status` | 否 | 获取 UR5 实时位姿、六轴角度、安全模式、相机状态、网关模式（`dry_run`/`live`）及当前租约占用情况 |
| `GET /api/v1/robot/limits` | 否 | 获取硬件安全围栏、单步上限、速度/加速度上限与保护策略 |
| `POST /api/v1/sim/validate` | 否 | 提交仿真参数或目标轨迹进行 Sim-First 预检，返回 `validation_id` |
| `POST /api/v1/lease/acquire` | 否 | 申请 **10 分钟独占控制租约**（全局互斥；若已被他人占用返回 `409 Conflict`） |
| `POST /api/v1/lease/heartbeat` | 是 | 租约保活（建议每 30–60 秒调用一次，防止客户端异常断开导致长时间空占） |
| `POST /api/v1/lease/release` | 是 | 主动释放当前独占租约，便于下一位协作者使用 |
| `POST /api/v1/robot/move` | 是 | 下发单步笛卡尔运动（相对增量 `dx_mm/dy_mm/dz_mm` 或绝对目标 `target_xyz_mm`） |
| `POST /api/v1/robot/stop` | 是 | 立即中止当前任务并在 `live` 模式下发送 URScript `stopj(2.0)` |
| `POST /api/v1/jobs/submit` | 是 | 提交经过仿真校验的多航点任务（最多 20 个航点，逐点电子围栏与步长校验） |

---

## 4. 快速上手（`curl` 示例）

先在终端设置环境变量：

```bash
export ROBOT_API="https://robot.verifytask.cn/api/v1"
export ROBOT_KEY="rvt_xxxxxxxx_xxxxxxxxxxxxxxxxxxxxxxxx"
```

### 4.1 查询实时状态与安全边界

```bash
curl -sS -H "Authorization: Bearer $ROBOT_KEY" "$ROBOT_API/status" | python3 -m json.tool
curl -sS -H "Authorization: Bearer $ROBOT_KEY" "$ROBOT_API/robot/limits" | python3 -m json.tool
```

### 4.2 Sim-First 仿真预检

```bash
curl -sS -X POST "$ROBOT_API/sim/validate" \
  -H "Authorization: Bearer $ROBOT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"waypoints":[{"dz_mm":-10},{"dx_mm":15}]}' | python3 -m json.tool
```

### 4.3 申请 10 分钟独占租约、保活与释放

```bash
# 申请 10 分钟独占租约
curl -sS -X POST "$ROBOT_API/lease/acquire" \
  -H "Authorization: Bearer $ROBOT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"note":"dice-cup alignment test"}' | python3 -m json.tool

# 心跳保活
curl -sS -X POST "$ROBOT_API/lease/heartbeat" \
  -H "Authorization: Bearer $ROBOT_KEY" | python3 -m json.tool

# 用完后主动释放
curl -sS -X POST "$ROBOT_API/lease/release" \
  -H "Authorization: Bearer $ROBOT_KEY" | python3 -m json.tool
```

### 4.4 单步移动、提交任务与急停

```bash
# 相对增量移动（向下 10 mm）
curl -sS -X POST "$ROBOT_API/robot/move" \
  -H "Authorization: Bearer $ROBOT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"dz_mm": -10}' | python3 -m json.tool

# 或绝对坐标移动（须距当前位姿 <= 30 mm 且在安全围栏内）
curl -sS -X POST "$ROBOT_API/robot/move" \
  -H "Authorization: Bearer $ROBOT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"target_xyz_mm": [480.0, -200.0, 210.0]}' | python3 -m json.tool

# 提交多航点任务
curl -sS -X POST "$ROBOT_API/jobs/submit" \
  -H "Authorization: Bearer $ROBOT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"validation_id":"val_001","waypoints":[{"dz_mm":-10},{"dx_mm":15}]}' | python3 -m json.tool

# 立即停止
curl -sS -X POST "$ROBOT_API/robot/stop" \
  -H "Authorization: Bearer $ROBOT_KEY" | python3 -m json.tool
```

---

## 5. Python 完整客户端示例

```python
import os
import requests

BASE = "https://robot.verifytask.cn/api/v1"
HEADERS = {
    "Authorization": f"Bearer {os.environ['ROBOT_KEY']}",
    "Content-Type": "application/json",
}

def main():
    # 1. 查看状态与安全边界
    status = requests.get(f"{BASE}/status", headers=HEADERS, timeout=10).json()
    print("Gateway mode:", status.get("mode"), "Pose(mm):", status.get("pose_xyz_mm"))

    # 2. Sim-First 仿真校验
    val = requests.post(
        f"{BASE}/sim/validate",
        headers=HEADERS,
        json={"waypoints": [{"dz_mm": -10}, {"dx_mm": 15}]},
        timeout=30,
    ).json()
    validation_id = val.get("validation_id")

    # 3. 申请 10 分钟独占租约
    lease = requests.post(f"{BASE}/lease/acquire", headers=HEADERS, json={}, timeout=10)
    lease.raise_for_status()
    print("Lease acquired:", lease.json())

    try:
        # 4. 单步点动（干跑或真机取决于本机网关模式）
        move_res = requests.post(
            f"{BASE}/robot/move",
            headers=HEADERS,
            json={"dz_mm": -10.0},
            timeout=30,
        ).json()
        print("Move result:", move_res)

        # 5. 提交多航点任务
        job_res = requests.post(
            f"{BASE}/jobs/submit",
            headers=HEADERS,
            json={"validation_id": validation_id, "waypoints": [{"dz_mm": -10}, {"dx_mm": 10}]},
            timeout=60,
        ).json()
        print("Job result:", job_res)
    finally:
        # 6. 务必释放租约
        requests.post(f"{BASE}/lease/release", headers=HEADERS, timeout=10)
        print("Lease released.")

if __name__ == "__main__":
    main()
```

---

## 6. 安全护栏与本机运维说明

### 6.1 硬件安全包络（本机网关强制校验，云端不可绕过）

- **3D 工作空间电子围栏（UR5 基坐标系）**：
  - `X`: `0.30 m ~ 0.68 m`（`300 ~ 680 mm`）
  - `Y`: `-0.42 m ~ 0.05 m`（`-420 ~ 50 mm`）
  - `Z`: `0.04 m ~ 0.45 m`（`40 ~ 450 mm`，含 **40 mm 桌面防撞下限**）
- **步长与速度限制**：
  - 单次交互式移动每轴 `[-30, +30] mm`，欧氏总步长 `<= 30 mm`。
  - 最大允许速度 `0.03 m/s`、加速度 `0.08 m/s²`（真机执行固定采用保守参数 `v=0.015 m/s, a=0.05 m/s²`）。
- **多重防撞与互斥锁**：
  - 每次运动前核验 UR5 处于 `live / connected / enabled / powered / safety_mode == 1 / stationary`。
  - 占用本机 `/Users/dp/Downloads/UR5-console/.motion.lock`，防止与本地控制台并发下发指令。
  - 按 `5 mm` 间距插值生成航点，并在 URScript 内逐点调用 `is_within_safety_limits()`。

### 6.2 管理员：API Key 管理与切换真机模式

```bash
# 初始化密钥库与本机控制通道密钥（分发单保存在 UR5-console/API_KEYS_LOCAL.txt）
python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py init

# 新增协作者密钥（10 分钟单次租约，每日 30 分钟配额）
python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py create --name collaborator-a --role operator --lease-min 10 --daily-min 30

# 查看与吊销密钥
python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py list
python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py revoke <key_id>

# 导出仅含哈希与配额的公开配置（供 Cloudflare Worker 使用）
python3 /Users/dp/Downloads/UR5-console/twin/cloud/manage_keys.py export-public
```

**启动本机安全网关**（需使用已安装 `websockets` 的专用环境 `~/.config/robot-verifytask/tools/bin/python`）：

```bash
# 1. 默认安全模式（dry_run：全流程校验与真实遥测，不驱动物理电机）
~/.config/robot-verifytask/tools/bin/python /Users/dp/Downloads/UR5-console/twin/cloud/remote_gateway.py

# 2. 离线安全自检（验证电子围栏、桌面保护与步长拦截）
python3 /Users/dp/Downloads/UR5-console/twin/cloud/remote_gateway.py --self-test

# 3. 启用真机执行（仅在现场有人值守且物理急停按钮触手可及的情况下启动！）
~/.config/robot-verifytask/tools/bin/python /Users/dp/Downloads/UR5-console/twin/cloud/remote_gateway.py --arm-live
```

# UR5 工作台运行说明

## 入口

- https://robot.verifytask.cn/ （备用入口 https://robot-verifytask.pages.dev/ ）现已开放免密码只读访问，访客可直接查看实时/历史画面、真机六轴只读姿态和已有仿真回放。触发云端 BOHR 物理重算（`POST /simulate`）仍需管理员账号密码（保存于 Mac 的 UR5-console 目录中的「机器人网站登录.txt」）。不要把凭据放进源码、截图、前端资源或聊天。
- 默认显示控制器六轴姿态。选择「深度」查看配准到彩色视角的深度图，选择「彩色」返回。点「暂停」后只读姿态可以继续更新。视频断开时显示标有时间的局部照片。没有实测夹爪开度。
- https://robot.verifytask.cn/#sim 可改参数并在 BOHR 上计算。https://robot.verifytask.cn/#cycle 打开盖合与摇晃试验。模型的桌面、盖子和托盘位置是假设值。抓住盖子、扣合和持稳摇晃是不同判据。假设存在定位槽的结果不能证明实物有这个结构。
- http://127.0.0.1:8765/ 是 Mac 本机的原工作台。彩色与深度已切入 RealSense D455。点击可读最近采样点的相机 Z 值。页面的「回到中心」只重置采样点。旧控制功能仍只存在本机。云端没有解锁、运动和夹爪控制入口。

## 相机

Windows 枚举到 D455，固件 5.15.0.2，产品 ID 0B5C，本次 USB 连接为 2.1。使用现有 RealSense SDK、Python 3.11 与 camera-console/deps。Windows 的 d455_preview.py 按设备型号和产品 ID 选择唯一一台 D455。use480.flag 存在时使用 480×270 深度，缺省为 640×480。彩色 640×480，同步采集均为 15 帧每秒。深度对齐后保留每 8 像素一个采样点的毫米读数，仅供本地查询。近端采样不可用时显示「无有效深度」。0.2 到 3 米深度色标在近处使用更多色阶。

2026 年 12 月 24 日 20:47 的旧视角下，前盅蓝色小区域的非零覆盖率随深度分辨率调整由 2.8% 提高到 86.3%。该试验的采样位置只适用于当时视角。20:53 的新视角里，两只蓝盅已并排，16 对数据见 output/scene.json。左、右蓝色区域有效采样的逐帧中位数再取中位数分别为 359 和 353 mm。数值是相机光轴上的表面深度。空洞和错误匹配不能靠中位数排除。更换相机后，/board 的旧 GoPro 投影不再适用。

## 依赖与恢复

Mac 当前登录会话需要保持在线，8765 需要能通过既有 SSH 连接访问 Windows。登录代理 cn.verifytask.robot.relay 通过 Playwright 的只读页面读取本地 8765 已解码的 D455 画面。仅允许本地 GET 请求。没有观看需求时关闭预览，WebSocket 保持空闲。没有代理、相机或控制器连接时，网站上的历史照片和 BOHR 仿真仍可独立使用。

- 本机服务在 UR5-console 目录用 python3 console.py 启动。先检查当前端口，避免打开第二个实例。登录代理文件位于 ~/Library/Application Support/VerifyTaskRobot。查看 relay.log 中的 request video、request depth、pose 和 request idle。更新代理可在 twin 目录运行 python3 cloud/install_relay.py，依赖 Node 24 和 playwright-core 1.49.1。
- BOHR 项目 playground-eval-pool-1，项目 ID 4844575。节点 robot-verifytask，CLI 编号 1568203，2 核 4 GB，20 GB 磁盘，未设置自动关机。创建时报价每小时 0.4 元，另以实际账单为准。查看状态用 bohr node list。需要终止计算计费时可执行 bohr node stop 1568203，停机后网页主服务会中断。
- 节点上 /opt/twin/app 是仿真代码，/opt/twin/env 是隔离 Python 环境。supervisorctl -c /opt/twin/supervisor.ini status 应显示 ur5-twin 与 ur5-cloudflare 两个进程。仅监听回环地址，节点主动通过 TLS 连接到 Cloudflare。不依赖阿里云的域名入口。管理密钥与发布凭据单独保存在 Mac 的 ~/.config/robot-verifytask，未写入发布包。
- Cloudflare Pages 项目 robot-verifytask。cloud/pages/prepare.py 只复制 Three.js 依赖与公开连杆网格并生成鉴权指纹。Pages 绑定 verifytask-robot-link 的 RobotRoom。每个网页 WebSocket 使用一次性短时凭证。视频、姿态使用内存转发。BOHR 只接收规定的资源读取、物理仿真请求。发布新版本前检查两个域名、鉴权、历史照片、动态计算、暂停、断流和重连。
- python3 cloud/build.py 生成 output/node.tgz，排除原始桌面画面、本机的真机控制代码、密码和 SSH 私钥。运行 node tests/d455.cjs 验证本地预览，node tests/online.cjs 验证网站。测试不发送真机指令。

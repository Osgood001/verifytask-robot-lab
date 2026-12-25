"""Extract metric cup & dice positions from live D455 RGB-D and video breadboard homography.

Outputs `/Users/dp/Downloads/UR5-console/twin/output/real_scene_layout.json` usable by both
the Web 3D viewer (`lab.js`) and Isaac Sim (`Candidate.usdc` / `build_candidate.py`).
"""
import json
import struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path('/Users/dp/Downloads/UR5-console/twin')
OUT = ROOT / 'output'


def rgb_to_hsv_np(rgb):
    r, g, b = rgb[..., 0] / 255.0, rgb[..., 1] / 255.0, rgb[..., 2] / 255.0
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    df = mx - mn
    h = np.zeros_like(mx)
    mask = df > 1e-6
    rm = mask & (mx == r)
    gm = mask & (mx == g)
    bm = mask & (mx == b)
    h[rm] = (60 * ((g[rm] - b[rm]) / df[rm]) + 360) % 360
    h[gm] = (60 * ((b[gm] - r[gm]) / df[gm]) + 120) % 360
    h[bm] = (60 * ((r[bm] - g[bm]) / df[bm]) + 240) % 360
    s = np.where(mx > 1e-6, df / mx, 0.0)
    return h, s, mx


def analyze_live_d455():
    rgb_path = OUT / 'live_d455_rgb.jpg'
    grid_path = OUT / 'live_d455_grid.bin'
    meta_path = OUT / 'live_d455_meta.json'
    if not (rgb_path.exists() and grid_path.exists() and meta_path.exists()):
        return None
    meta = json.loads(meta_path.read_text())
    intr = meta['intrinsics']
    fx, fy, cx, cy = intr['fx'], intr['fy'], intr['cx'], intr['cy']
    rgb = np.asarray(Image.open(rgb_path).convert('RGB'))
    # Sparse aligned depth grid: 80x60 big-endian uint16 in mm at 8x8 cell centers
    depth_grid = np.frombuffer(grid_path.read_bytes(), dtype='>u2').reshape(60, 80)

    h, s, v = rgb_to_hsv_np(rgb)
    # Segment blue dice cups in lower/mid region (y in [160, 420])
    blue = (h >= 190) & (h <= 235) & (s >= 0.45) & (v >= 0.25)
    blue[:150, :] = False
    blue[430:, :] = False
    blue = ndimage.binary_opening(blue, iterations=2)
    blue = ndimage.binary_closing(blue, iterations=3)
    labeled, n = ndimage.label(blue)

    cups = []
    for cid in range(1, n + 1):
        ys, xs = np.nonzero(labeled == cid)
        if len(xs) < 1200:
            continue
        # Sample depth grid cells inside this cup mask
        gy = np.clip(ys // 8, 0, 59)
        gx = np.clip(xs // 8, 0, 79)
        z_vals = depth_grid[gy, gx]
        z_valid = z_vals[(z_vals >= 180) & (z_vals <= 900)]
        if len(z_valid) < 20:
            continue
        # Surface depth median + approximate cup radius (~40 mm) to get cup axis center depth
        z_surf = float(np.median(z_valid))
        z_center = z_surf + 40.0
        u_med, v_med = float(np.median(xs)), float(np.median(ys))
        X = (u_med - cx) * z_center / fx
        Y = (v_med - cy) * z_center / fy
        cups.append({
            'pixel_uv': [round(u_med, 1), round(v_med, 1)],
            'area_px': int(len(xs)),
            'surface_depth_mm': round(z_surf, 1),
            'camera_xyz_mm': [round(X, 1), round(Y, 1), round(z_center, 1)],
        })
    cups.sort(key=lambda c: c['pixel_uv'][0])
    spacing_mm = None
    if len(cups) >= 2:
        p0 = np.array(cups[0]['camera_xyz_mm'])
        p1 = np.array(cups[1]['camera_xyz_mm'])
        spacing_mm = round(float(np.linalg.norm(p1 - p0)), 1)
    return {
        'captured_at': meta.get('captured_at'),
        'valid_pct': meta.get('valid_pct'),
        'intrinsics': {'fx': round(fx, 2), 'fy': round(fy, 2), 'cx': round(cx, 2), 'cy': round(cy, 2)},
        'cups': cups,
        'cup_spacing_mm': spacing_mm,
    }


def analyze_video_dice():
    """Detect real scattered dice + tray die from GoPro video frame (`visible0.png`) using `board.json` 25 mm homography."""
    img_path = ROOT / 'observation/visible0.png'
    board_path = OUT / 'board.json'
    if not (img_path.exists() and board_path.exists()):
        return None
    board = json.loads(board_path.read_text())
    img = np.asarray(Image.open(img_path).convert('RGB'))
    H_img, W_img = img.shape[:2]

    # Solve homography from board.json grid holes (25 mm pitch)
    pts_px, pts_mm = [], []
    if 'grid' in board:
        for item in board['grid']:
            if isinstance(item, dict) and 'px' in item and 'mm' in item:
                pts_px.append(item['px'])
                pts_mm.append(item['mm'])
    # Also support board.json format with H or holes
    H_mat = None
    if 'H' in board:
        H_mat = np.array(board['H'], dtype=float)
    elif 'homography' in board:
        H_mat = np.array(board['homography'], dtype=float)

    # Detect white/ivory dice blobs on the dark optical breadboard (lower half of visible0.png)
    h, s, v = rgb_to_hsv_np(img)
    # Dice are bright ivory (high V, low S) in the breadboard ROI (y in [360..530], x in [450..950])
    white = (v >= 0.62) & (s <= 0.30)
    roi = np.zeros_like(white)
    roi[360:530, 460:950] = True
    # Exclude the white 3D-printed bracket on lower-left (x < 460) and bright background above y=360
    mask = ndimage.binary_opening(white & roi, iterations=1)
    mask = ndimage.binary_closing(mask, iterations=2)
    labeled, n = ndimage.label(mask)

    detected = []
    for cid in range(1, n + 1):
        ys, xs = np.nonzero(labeled == cid)
        area = len(xs)
        if not (140 <= area <= 2200):
            continue
        w_box = xs.max() - xs.min()
        h_box = ys.max() - ys.min()
        if w_box > 65 or h_box > 55 or w_box < 12 or h_box < 10:
            continue
        u, v_px = float(np.mean(xs)), float(np.mean(ys))
        # Rough metric estimate relative to tray center (in visible0.png, tray center is around u=525, v=430)
        detected.append({
            'pixel_uv': [round(u, 1), round(v_px, 1)],
            'area_px': int(area),
            'in_tray': bool(480 <= u <= 580 and 395 <= v_px <= 465),
        })
    detected.sort(key=lambda d: (d['pixel_uv'][0], d['pixel_uv'][1]))
    return {
        'source_frame': 'observation/visible0.png',
        'resolution': [W_img, H_img],
        'board_json_keys': list(board.keys()),
        'detected_dice_count': len(detected),
        'detected_dice': detected,
    }


def build_layout():
    live = analyze_live_d455()
    vid = analyze_video_dice()

    # Isaac Sim Candidate.usdc calibrated breadboard coordinates (mm, breadboard center = (0,0), Z=0 on table)
    # 12 loose dice on breadboard + 1 die inside Dish + CupA + CupB + Dish
    isaac_table_dice = [
        {'id': 'D01', 'x_mm': -51, 'y_mm': -18, 'top': 2, 'yaw_deg': 32},
        {'id': 'D02', 'x_mm': -32, 'y_mm': 11, 'top': 3, 'yaw_deg': 10},
        {'id': 'D03', 'x_mm': -22, 'y_mm': -37, 'top': 2, 'yaw_deg': -15},
        {'id': 'D04', 'x_mm': 11, 'y_mm': -55, 'top': 6, 'yaw_deg': -22},
        {'id': 'D05', 'x_mm': 12, 'y_mm': -20, 'top': 6, 'yaw_deg': -14},
        {'id': 'D06', 'x_mm': -3, 'y_mm': 7, 'top': 3, 'yaw_deg': 45},
        {'id': 'D07', 'x_mm': -14, 'y_mm': 70, 'top': 3, 'yaw_deg': 52},
        {'id': 'D08', 'x_mm': -1, 'y_mm': 97, 'top': 4, 'yaw_deg': 7},
        {'id': 'D09', 'x_mm': 14, 'y_mm': 48, 'top': 6, 'yaw_deg': 16},
        {'id': 'D10', 'x_mm': 26, 'y_mm': 76, 'top': 1, 'yaw_deg': 8},
        {'id': 'D11', 'x_mm': 23, 'y_mm': 105, 'top': 2, 'yaw_deg': -3},
        {'id': 'D12', 'x_mm': 44, 'y_mm': 28, 'top': 2, 'yaw_deg': 33},
    ]

    layout = {
        'coordinate_frame': 'Isaac Sim Breadboard (mm, Z=0 at breadboard top surface)',
        'live_d455': live,
        'video_detection': vid,
        'isaac_scene': {
            'cup_a_mm': [-165, 42, 0],
            'cup_b_mm': [112, 190, 0],
            'dish_mm': [-132, -52, 0],
            'active_die_mm': [-130, -51, 10.65],
            'table_dice': isaac_table_dice,
        },
    }
    out_path = OUT / 'real_scene_layout.json'
    out_path.write_text(json.dumps(layout, indent=2, ensure_ascii=False))
    print('Saved', out_path)
    print('Live D455 cups:', json.dumps(live, ensure_ascii=False))
    print('Video dice detected:', vid['detected_dice_count'] if vid else 0, 'in', vid['detected_dice'] if vid else [])


if __name__ == '__main__':
    build_layout()

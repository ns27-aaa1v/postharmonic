"""MuJoCo Hopper: does a dynamics model learned from friction-randomized data hold up on unseen friction?

  python mj.py CONFIG.json OUT.json [VIDEO.mp4]

Collects rollouts of Gymnasium's Hopper-v5 (MuJoCo) with smooth random actions. Each training episode
scales every contact's friction by a factor drawn from `train_friction` [lo, hi]; the held-out
episodes draw from `test_friction`. A ridge-regression dynamics model maps (state, action) to the
change in state; its error is measured on held-out episodes from the training range (seen) and from
the test range (unseen). Writes metrics to OUT.json and, given VIDEO.mp4, a video of one episode at
the unseen friction. CPU only; a config runs in well under a minute.
"""

import json
import os
import sys
import time

import gymnasium as gym
import numpy as np


def rollouts(env, scales, steps, rng, base_friction, frames=None, on_frame=None):
    xs, us, dxs, lengths = [], [], [], []
    for scale in scales:
        env.unwrapped.model.geom_friction[:] = base_friction * np.array([scale, 1.0, 1.0])
        obs, _ = env.reset(seed=int(rng.integers(1 << 30)))
        act = np.zeros(env.action_space.shape)
        n = 0
        for _ in range(steps):
            # Smooth random actions, so the hopper moves and falls in varied ways instead of jittering.
            act = np.clip(0.8 * act + 0.4 * rng.standard_normal(act.shape), -1, 1)
            nxt, _, term, trunc, _ = env.step(act)
            xs.append(obs)
            us.append(act.copy())
            dxs.append(nxt - obs)
            n += 1
            if frames is not None:
                frames.append(env.render())
                if on_frame:
                    on_frame(frames[-1])
            obs = nxt
            if term or trunc:
                break
        lengths.append(n)
    return np.array(xs), np.array(us), np.array(dxs), lengths


class LiveFrame:
    """Writes every other frame to a JPEG, atomically, paced to real time."""

    def __init__(self, path, fps):
        self.path, self.dt, self.n, self.t = path, 1.0 / fps, 0, time.monotonic()

    def __call__(self, frame):
        import imageio.v3 as iio

        self.n += 1
        if self.n % 2 == 0:
            tmp = self.path + ".tmp.jpg"
            iio.imwrite(tmp, frame, quality=70)
            os.replace(tmp, self.path)
        self.t += self.dt
        time.sleep(max(0.0, self.t - time.monotonic()))


def features(x, u):
    return np.hstack([x, u, np.ones((len(x), 1))])


def main() -> int:
    cfg = json.load(open(sys.argv[1]))
    out_path, video = sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else None)
    t0 = time.monotonic()
    rng = np.random.default_rng(cfg.get("seed", 0))
    # Data episodes end when the hopper falls: once it lies on the ground, friction barely
    # changes its motion, and those steps would hide the effect being measured.
    env = gym.make(cfg.get("env", "Hopper-v5"))
    base = env.unwrapped.model.geom_friction.copy()
    episodes, steps = int(cfg.get("episodes", 200)), int(cfg.get("steps", 200))
    lo, hi = cfg["train_friction"]
    tlo, thi = cfg["test_friction"]

    x, u, dx, train_len = rollouts(env, rng.uniform(lo, hi, episodes), steps, rng, base)
    xs, us, dxs, _ = rollouts(env, rng.uniform(lo, hi, max(10, episodes // 4)), steps, rng, base)
    xu, uu, dxu, _ = rollouts(env, rng.uniform(tlo, thi, max(10, episodes // 4)), steps, rng, base)

    # Ridge regression on standardized features; error is the mean squared error of the predicted
    # state change, in units of each state dimension's spread in the training data.
    mu, sd = x.mean(0), x.std(0) + 1e-6
    scale = dx.std(0) + 1e-6
    phi = features((x - mu) / sd, u)
    lam = float(cfg.get("ridge", 1e-3))
    w = np.linalg.solve(phi.T @ phi + lam * np.eye(phi.shape[1]), phi.T @ (dx / scale))

    def mse(xe, ue, dxe):
        pred = features((xe - mu) / sd, ue) @ w
        return float(np.mean((pred - dxe / scale) ** 2))

    seen, unseen = mse(xs, us, dxs), mse(xu, uu, dxu)
    metrics = {
        "title": cfg.get("title", ""),
        "env": cfg.get("env", "Hopper-v5"),
        "train_friction": [lo, hi],
        "test_friction": [tlo, thi],
        "pred_mse_seen": round(seen, 5),
        "pred_mse_unseen": round(unseen, 5),
        "generalization_gap": round(unseen / seen, 3),
        "train_transitions": int(len(x)),
        "mean_episode_steps": round(float(np.mean(train_len)), 1),
        "seconds": round(time.monotonic() - t0, 1),
    }
    if video:
        import imageio.v3 as iio

        # The video runs the full length, fall included, so it is never a fraction of a second.
        venv = gym.make(cfg.get("env", "Hopper-v5"), render_mode="rgb_array", width=640,
                        height=480, terminate_when_unhealthy=False)
        frames = []
        fps = int(cfg.get("fps", 50))
        live = LiveFrame(os.path.join(os.path.dirname(os.path.abspath(video)), "live.jpg"), fps)
        # One episode at the training friction, then the unseen ones, played in real time so the
        # graph view can watch the sandbox live (it polls live.jpg); the video holds all of them.
        scales = [float(np.mean([lo, hi])), float(np.mean([tlo, thi])), float(tlo)]
        rollouts(venv, scales, steps, rng, base, frames=frames, on_frame=live)
        venv.close()
        iio.imwrite(video, frames, fps=int(cfg.get("fps", 50)))
        metrics["video_frames"] = len(frames)
    env.close()
    json.dump(metrics, open(out_path, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())

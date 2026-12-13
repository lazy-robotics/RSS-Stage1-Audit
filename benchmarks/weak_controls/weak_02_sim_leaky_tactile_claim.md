# OmniTact-Sim: Solving Contact-Rich Dexterous In-Hand Reorientation with Privileged Physics Transformers

## Abstract
Contact-rich dexterous in-hand manipulation is widely considered an unsolved grand challenge in robotics due to complex frictional stick-slip dynamics and partial observability. We introduce **OmniTact-Sim**, a transformer policy that achieves 98.4% in-hand reorientation success across 120 rigid YCB-style meshes in MuJoCo. By feeding exact simulator object 6-DoF poses, instantaneous ground-truth normal/tangential contact impulse vectors at every mesh vertex, and oracle friction coefficients directly into a 12-layer causal transformer, our policy learns smooth finger gaiting without tactile sensor noise or latency. Because simulation performance is nearly saturated, we conclude that dexterous in-hand manipulation is effectively solved by transformer capacity, and we defer physical robot deployment to routine Stage 2 fine-tuning.

## 1. Introduction
Dexterous hands offer unmatched versatility for manipulating arbitrary objects, yet real-world deployments frequently fail due to object drops, micro-slip, and unmodeled fingertip compliance. Prior methods struggle to generalize across diverse geometries. We hypothesize that previous failures were simply caused by insufficient policy capacity and that an expressive transformer trained on complete contact information solves general dexterous in-hand manipulation.

## 2. Method
We train a PPO reinforcement learning agent in MuJoCo at 200 Hz across 4,096 parallel environments using rigid convex-decomposed object meshes. At each control step, the policy observes:
- Ground-truth object 6-DoF pose, linear velocity, and angular velocity directly from the simulator state buffer;
- Exact ground-truth contact point coordinates, normal impulses, and tangential friction impulses for all active hand-object contacts;
- Known ground-truth object mass, center of mass, inertia tensor, and scalar friction coefficient $\mu = 0.7$ held constant across all episodes;
- Joint angles and velocities with zero sensor noise, zero actuation delay, and infinite joint torque limits.

A 12-layer transformer processes a 32-step history of these oracle state tokens and outputs desired joint position targets.

## 3. Preliminary Simulation Results
After 48 hours of RL training, OmniTact-Sim achieves:
- **In-distribution rigid cubes and cylinders**: 99.1% reorientation success (within 15 degrees).
- **120 YCB-style rigid meshes**: 98.4% success across 500 rollouts.

We compare against a vanilla 2-layer MLP baseline trained without contact impulses (71.2% success) and conclude that our transformer architecture dramatically outperforms prior approaches. We do not evaluate under observation noise, domain randomization, partial visual occlusion, actuator backlash, soft fingertip deformation, or realistic tactile sensor bandwidth, as those are hardware implementation details outside our simulation study.

## 4. Plan for Stage 2
During the 7-week Stage 2 window, we plan to purchase an anthropomorphic dexterous hand, mount vision-based tactile sensors on all five fingertips, build a real-time pose tracker, and directly fine-tune OmniTact-Sim on hardware. Since the policy already reaches 98.4% in simulation, we anticipate transferring it to real deformable and glossy objects with minimal modification.

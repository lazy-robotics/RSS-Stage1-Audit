# AutoFold-Station: A Dual-Camera Vision State Machine for Standardized Towel Folding

## Abstract
Deformable garment manipulation remains challenging due to infinite-dimensional state spaces and self-occlusion. We present **AutoFold-Station**, a dedicated dual-arm tabletop system that folds a standardized 40×60 cm white microfiber hand towel placed flat on a matte green-screen table with **92.0%** success across 25 consecutive trials. By combining HSV chroma-key segmentation, contour corner heuristics, and a fixed five-stage scripted motion primitive sequence, our system avoids learned visual representations altogether. We argue that our engineering pipeline provides a strong foundation for general household laundry automation.

## 1. Introduction
Prior deformable manipulation works rely on dense keypoint networks, graph dynamics, or visuomotor policies that require large datasets. Instead, we build a clean classical robotic system combining two calibrated overhead RGB cameras, dual UR5e arms, and a deterministic finite-state machine (FSM) to fold towels reliably without neural networks.

## 2. System Architecture and Pipeline
AutoFold-Station operates in a controlled laboratory booth with overhead LED panel illumination (6500 K, diffused) and a matte chroma-key green tabletop:
1. **Chroma-Key Masking**: Thresholds pixels in HSV space ($H \in [42, 78], S > 85$) to separate the white rectangular towel from the green table. Any towel containing green or dark patterns, or any non-green tabletop, causes segmentation failure.
2. **Corner Extraction**: Fits a minimum-area bounding rectangle (`cv2.minAreaRect`) to the binary mask assuming the towel begins completely unfolded and wrinkle-free within a 5 cm alignment box marked on the table.
3. **Open-Loop Scripted Primitives**: Executes five hardcoded joint-space waypoints parameterized solely by the four rectangle corners: grasp left edge, translate 30 cm right, release, grasp bottom edge, translate 20 cm up, release. No force feedback, slip detection, or closed-loop visual re-planning is used during execution.

## 3. Preliminary System Trials
We run 25 consecutive trials on a single 40×60 cm white microfiber towel hand-flattened by the operator before each episode:
- **Standard flat white towel on green screen**: 23 / 25 successful folds (92.0%); the 2 failures occurred when slight edge curling caused the pinch gripper to miss the corner.
- **Crumpled starting state**: 0 / 10 (0.0%; bounding-rectangle heuristic cannot locate hidden corners).
- **Different towel size (70×140 cm bath towel) or patterned cloth**: not tested because hardcoded translation offsets (30 cm, 20 cm) and HSV thresholds are tuned to the 40×60 cm white towel.

We do not compare against any learned deformable manipulation baseline, cloth simulator, or adaptive visual servoing method, and no transferable algorithmic or systems principle beyond fixed HSV thresholding and open-loop waypoints is introduced.

## 4. Limitations and Stage 2 Plan
During the 7-week Stage 2 period, we plan to manually retune the HSV ranges for two additional solid-color towels (light blue and beige) and add a slower gripper closing speed to reduce corner misses.

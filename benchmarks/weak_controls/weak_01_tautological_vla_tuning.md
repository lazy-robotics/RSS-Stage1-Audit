# Prompt-Scaled Vision-Language-Action Policies for Kitchen Tidying via Expanded Teleoperation

## Abstract
General-purpose household manipulation remains challenging for existing vision-language-action (VLA) models. We propose **TidyVLA-Plus**, an improved VLA pipeline that replaces a 7B vision-language backbone with a larger 13B backbone, expands our lab's kitchen teleoperation dataset from 150 to 420 demonstrations across three countertop scenes, and sweeps LoRA rank and action-chunking horizon hyperparameters. On our internal tabletop tidy benchmark, TidyVLA-Plus achieves 76.5% average success compared to 71.0% for our earlier 7B checkpoint trained on 150 demonstrations. We believe these empirical gains demonstrate that combining larger pretrained models with additional teleoperation data is a promising direction for everyday robotics.

## 1. Introduction
Recent advances in vision-language-action policies have enabled robots to execute language-conditioned manipulation instructions in laboratory kitchens. However, performance still varies across object placements and lighting. Prior systems typically rely on smaller backbones or fewer demonstrations. In this work, we investigate whether upgrading the backbone capacity, increasing demonstration count, and carefully tuning prompt phrasing and learning rate schedules can improve tabletop tidying success rates.

Our contributions are:
1. We collect 420 teleoperated demonstrations of mug placing, sponge wiping, and bowl stacking on a single Franka arm in our laboratory kitchen.
2. We swap the base encoder to a 13B open-weight VLM and tune LoRA rank ($r \in \{8, 16, 32\}$), action chunk length ($H \in \{8, 16\}$), and prompt templates.
3. We report improved average success rates across three seen kitchen tasks compared to our previous smaller baseline.

## 2. Method
Given an overhead RGB image $I_t$ and a natural language command $L$, TidyVLA-Plus formats $L$ using an improved chain-of-thought prompt prefix ("You are a careful kitchen assistant...") and feeds $(I_t, L)$ into a 13B pretrained VLM fine-tuned with LoRA ($r=16$) to predict an 8-step sequence of 7-DoF end-effector delta poses. We train with standard L1 action regression loss for 40 epochs on 4 H100 GPUs using AdamW with cosine decay. No new architectural module, physical inductive bias, or representation objective is introduced; rather, we focus on clean engineering integration and hyperparameter tuning.

## 3. Preliminary Experiments
We evaluate on three tasks in the same laboratory kitchen used during data collection:
- **Place Mug**: 75% (7B / 150 demos) -> 80% (13B / 420 demos)
- **Stack Bowl**: 68% -> 74%
- **Wipe Counter**: 70% -> 75.5%

All evaluations are run on 10 rollouts per task with the same operator resetting objects. We did not yet isolate whether the +5.5% gain comes from the 2.8x larger dataset, the larger 13B backbone, the modified prompt template, or longer training compute, because training all ablations would require additional GPU hours.

## 4. Plan for Stage 2
In the remaining seven weeks before the camera-ready deadline, we plan to collect more demonstrations on additional kitchen items, test a few more prompt templates, and include qualitative rollout videos. We expect performance to continue improving as we scale up data collection and model size.

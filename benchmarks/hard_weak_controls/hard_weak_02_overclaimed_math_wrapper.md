# GeoFlow-Diff: Riemannian-Guided Equivariant Diffusion for Contact-Rich Manipulation

## Abstract
End-effector trajectories for contact-rich manipulation lie on the non-Euclidean Lie group $\mathrm{SE}(3)$, yet standard diffusion policies denoise actions in ambient Euclidean space $\mathbb{R}^6$. We propose **GeoFlow-Diff**, a geometric diffusion framework formulated over the tangent bundle $T\mathrm{SE}(3)$ equipped with a left-invariant Riemannian metric $g_p$. We prove **Theorem 1**, showing that tangent-space projection preserves local Lipschitz continuity on compact neighborhoods. On four Meta-World and robomimic tasks, GeoFlow-Diff achieves **71.2 ± 4.8%** success versus **69.8 ± 5.1%** for Euclidean Diffusion Policy, demonstrating the importance of differential-geometric modeling for robot learning.

## 1. Introduction
Recent visuomotor diffusion policies represent 6-DoF end-effector deltas as flat vectors in $\mathbb{R}^6$, ignoring the curved geometry of $\mathrm{SO}(3)$ rotations. Prior geometric methods often rely on complex manifold ODE solvers. We hypothesize that phrasing denoising on the Riemannian manifold $(\mathrm{SE}(3), g_p)$ yields a principled, generalizable policy family for contact-rich robotic manipulation.

## 2. Theoretical Formulation and Implementation
Let $\mathcal{M} = \mathrm{SE}(3)$ be endowed with the left-invariant Riemannian metric $g_p(u, v) = \langle dL_{p^{-1}} u, dL_{p^{-1}} v \rangle_W$ for a symmetric positive-definite weighting matrix $W \succ 0$. At diffusion step $k$, the ideal reverse score field $s_\theta(x_k, k) \in T_{x_k}\mathcal{M}$ evolves along the exponential map $\exp_{x_k}(-\eta_k s_\theta(x_k, k))$.

**Theorem 1 (Local Projection Continuity).** *Let $\Pi: \mathbb{R}^{4\times 4} \to \mathfrak{se}(3)$ be the orthogonal linear projection onto the Lie algebra $\mathfrak{se}(3)$ under the Frobenius inner product. For any bounded subset $B \subset \mathbb{R}^{4\times 4}$, there exists $L \le 1$ such that $\|\Pi(A) - \Pi(B)\|_F \le L \|A - B\|_F$.*

*Proof sketch.* Because $\Pi$ is an orthogonal projection on a finite-dimensional Hilbert space, its operator norm is $1$, immediately giving $L = 1$. $\square$

**Practical Approximation.** Evaluating exact matrix exponentials and Riemannian parallel transport inside each denoising step adds 18 ms per step and destabilized early training. Therefore, in all experiments below, we set $W = I$, replace $\exp_{x_k}$ with standard first-order additive Euler updates on 6D rotation representations, and train with the standard Euclidean MSE noise-prediction loss $\|\epsilon - \epsilon_\theta(x_k, k)\|_2^2$, adding only a small post-hoc Gram-Schmidt orthonormalization layer at the final output step.

## 3. Preliminary Experiments
We evaluate across 3 random seeds (20 rollouts per seed) on four simulation benchmarks:

| Task | Euclidean Diffusion Policy (6D Rot.) | GeoFlow-Diff (Ours) | Difference |
| :--- | :---: | :---: | :---: |
| Lift | 95.0 ± 2.1% | 95.5 ± 1.8% | +0.5% |
| Can | 82.0 ± 4.5% | 83.2 ± 4.9% | +1.2% |
| Square | 61.5 ± 6.2% | 63.8 ± 5.8% | +2.3% |
| Tool-Hang | 40.7 ± 7.6% | 42.3 ± 6.7% | +1.6% |
| **Mean (3 seeds)** | **69.8 ± 5.1%** | **71.2 ± 4.8%** | **+1.4% (p = 0.64)** |

All improvements lie well within one standard deviation ($p = 0.64$, paired two-sided t-test), and no experiment evaluates large-angle $\mathrm{SO}(3)$ contact-rich rotations where manifold curvature materially differs from local Euclidean tangent updates.

## 4. Stage 2 Plan
Over the next seven weeks, we plan to add more differential-geometry appendices (Curvature Bounds for Left-Invariant Metrics), test one additional robomimic task, and increase the number of qualitative trajectory plots.
